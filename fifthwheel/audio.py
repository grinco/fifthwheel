"""The desktop's volumes and mutes, through `pactl`. It decides nothing itself."""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .apps import APPS, Apps

log = logging.getLogger(__name__)

MIC, SPEAKERS, CHROME, SPOTIFY, GAMES, SLACK, OTHERS = range(9, 16)
FLATPAK = "pipewire.access.portal.app_id"
ANSWER_SECONDS = 2.0
FULL = 65536  # what PulseAudio calls 100%
DEFAULT_MIC = "@DEFAULT_SOURCE@"  # to mute the microphone when none is known
WATCHED = (b"sink", b"source", b"sink-input", b"source-output", b"server")


@dataclass(frozen=True)
class Target:
    """One thing with a volume and a mute."""

    kind: str  # as in pactl's commands: source, sink or sink-input
    id: str
    level: float  # 1 is 100%
    muted: bool
    name: str = field(default="", compare=False)  # as the desktop shows it


Snapshot = dict[int, list[Target]]  # by dial


class Desktop(Protocol):
    """What the app needs. `Audio` below does it on Linux, audio_mac.py on a Mac."""

    apps: Apps

    async def read(self) -> Snapshot | None: ...
    async def set_level(self, target: Target, level: float) -> None: ...
    async def set_muted(self, target: Target, muted: bool) -> None: ...
    async def mute_microphones(self) -> set[str] | None: ...
    def changes(self) -> AsyncIterator[None]: ...


class Audio:
    def __init__(self, server: str | None = None, apps: Apps = APPS) -> None:
        self.apps = apps
        self._env = {**os.environ, "LC_ALL": "C.UTF-8"}
        if server:
            self._env["PULSE_SERVER"] = server

    async def read(self) -> Snapshot | None:
        """What each dial controls now, or None when the audio system does not answer."""
        info, everything = await asyncio.gather(
            self._pactl("-f", "json", "info"), self._pactl("-f", "json", "list")
        )
        if info is None or everything is None:
            return None
        try:
            return sort(json.loads(info), json.loads(everything), self.apps)
        except (ValueError, KeyError) as error:
            log.warning("Could not read the volumes: %r", error)
            return None

    async def playing(self) -> list[tuple[int, list[str]]] | None:
        """The dial and the names of every app that plays, or None as in read()."""
        everything = await self._pactl("-f", "json", "list")
        if everything is None:
            return None
        try:
            return [
                (dial_for(properties, self.apps), names_of(properties))
                for _, properties in streams(json.loads(everything))
                if not is_fifthwheel(properties.get("application.process.id", ""))
            ]
        except (ValueError, KeyError):
            return None

    async def set_level(self, target: Target, level: float) -> None:
        await self._pactl(f"set-{target.kind}-volume", target.id, str(round(level * FULL)))

    async def set_muted(self, target: Target, muted: bool) -> None:
        await self._pactl(f"set-{target.kind}-mute", target.id, str(int(muted)))

    async def mute_microphones(self) -> set[str] | None:
        """Mutes every microphone there is, used or not. Their names once all are confirmed muted."""
        for name, muted in (await self._microphones() or {}).items():
            if not muted:
                await self._pactl("set-source-mute", name, "1")
        found = await self._microphones()
        return None if found is None or not all(found.values()) else set(found)

    async def _microphones(self) -> dict[str, bool] | None:
        """Which are muted, or None when the audio system does not answer."""
        text = await self._pactl("-f", "json", "list", "sources")
        try:
            sources = json.loads(text or "")
            return {s["name"]: s["mute"] for s in sources if not s["monitor_source"]}
        except (ValueError, KeyError) as error:
            log.warning("Could not read the microphones: %r", error)
            return None

    async def changes(self) -> AsyncIterator[None]:
        """Yields whenever something may have changed, until the audio system goes away."""
        try:
            process = await asyncio.create_subprocess_exec(
                "pactl", "subscribe",  # as text, because pactl 16 puts no line breaks in its JSON
                env=self._env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
        except FileNotFoundError:
            return
        assert process.stdout
        try:
            async for line in process.stdout:
                # Every pactl call is itself a new client, so those are left out.
                if line.split(b" on ")[-1].split(b" ")[0] in WATCHED:
                    yield
        finally:
            if process.returncode is None:
                process.terminate()
            await process.wait()

    async def _pactl(self, *command: str) -> str | None:
        try:
            process = await asyncio.create_subprocess_exec(
                "pactl", *command,
                env=self._env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )  # fmt: skip
        except FileNotFoundError:
            return None
        try:
            output, error = await asyncio.wait_for(process.communicate(), ANSWER_SECONDS)
        except TimeoutError:
            process.kill()
            await process.wait()
            log.warning("The audio system did not answer")
            return None
        if process.returncode:
            # Usually an app that stopped playing a moment ago.
            log.debug("pactl %s: %s", " ".join(command), error.decode().strip())
            return None
        return output.decode(errors="replace")


def sort(info: dict[str, Any], everything: dict[str, Any], apps: Apps = APPS) -> Snapshot:
    """Gives every stream and device to one dial."""
    found: Snapshot = {number: [] for number in range(MIC, OTHERS + 1)}
    # Every microphone in use counts, so "muted" is never shown while another one is live.
    in_use = {output["source"] for output in everything["source_outputs"]}
    for source in everything["sources"]:
        wanted = source["name"] == info["default_source_name"] or source["index"] in in_use
        if wanted and not source["monitor_source"]:
            found[MIC].append(_target("source", source["name"], source))
    for sink in everything["sinks"]:
        if sink["name"] == info["default_sink_name"]:
            found[SPEAKERS].append(_target("sink", sink["name"], sink))
    for stream, properties in streams(everything):
        if properties.get("application.process.id") != str(os.getpid()):
            target = _target("sink-input", str(stream["index"]), stream)
            found[dial_for(properties, apps)].append(target)
    return found


def streams(everything: dict[str, Any]) -> Iterator[tuple[dict[str, Any], dict[str, str]]]:
    """Every sound that plays, with all that is known about its app."""
    clients = {str(client["index"]): client["properties"] for client in everything["clients"]}
    for stream in everything["sink_inputs"]:
        yield stream, {**clients.get(str(stream["client"]), {}), **stream["properties"]}


def _target(kind: str, id: str, item: dict[str, Any]) -> Target:
    level = max((side["value"] for side in item["volume"].values()), default=0) / FULL
    return Target(kind, id, level, item["mute"], item.get("description") or id)


def names_of(properties: dict[str, str]) -> list[str]:
    """How an app names itself: its Flatpak id, its program and its own name, in lower case."""
    keys = (FLATPAK, "application.process.binary", "application.name")
    return list(dict.fromkeys(properties[k].lower() for k in keys if properties.get(k)))


def dial_for(properties: dict[str, str], apps: Apps) -> int:
    names = names_of(properties)
    for number, app in apps.items():
        if not app.names.isdisjoint(names):
            return number
    # A Flatpak's process number only means something inside its sandbox.
    process = "" if properties.get(FLATPAK) else properties.get("application.process.id", "")
    for number, app in apps.items():
        if app.steam_games and started_by_steam(process):
            return number
    return OTHERS


def is_fifthwheel(process: str) -> bool:
    """Whether this is the running app, seen from another process."""
    try:
        words = Path(f"/proc/{int(process)}/cmdline").read_bytes().split(b"\0")
    except (OSError, ValueError):
        return False
    return any(word.rpartition(b"/")[2] == b"fifthwheel" for word in words[:2])


def started_by_steam(process: str) -> bool:
    """Steam starts every game below a helper that has SteamLaunch on its command line."""
    while process.isdigit() and int(process) > 1:
        try:
            if b"SteamLaunch" in Path(f"/proc/{process}/cmdline").read_bytes().split(b"\0"):
                return True
            # The name before the parent's number is in brackets and may hold anything.
            status = Path(f"/proc/{process}/stat").read_text()
            process = status.rpartition(")")[2].split()[1]
        except OSError:
            return False
    return False
