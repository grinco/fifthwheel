"""The desktop's volumes and mutes, through `pactl`. It decides nothing itself."""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MIC, SPEAKERS, CHROME, SPOTIFY, GAMES, SLACK, OTHERS = range(9, 16)
# How each app names itself: its Flatpak id, its program or its own name, in lower case.
APPS = {
    CHROME: {"com.google.chrome", "chrome", "google-chrome", "google chrome"},
    SPOTIFY: {"com.spotify.client", "spotify"},
    SLACK: {"com.slack.slack", "slack"},
}
ANSWER_SECONDS = 2.0
FULL = 65536  # what PulseAudio calls 100%
WATCHED = (b"sink", b"source", b"sink-input", b"source-output", b"server")


@dataclass(frozen=True)
class Target:
    """One thing with a volume and a mute."""

    kind: str  # as in pactl's commands: source, sink or sink-input
    id: str
    level: float  # 1 is 100%
    muted: bool


Snapshot = dict[int, list[Target]]  # by dial


class Audio:
    def __init__(self, server: str | None = None) -> None:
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
            return sort(json.loads(info), json.loads(everything))
        except (ValueError, KeyError) as error:
            log.warning("Could not read the volumes: %r", error)
            return None

    async def set_level(self, target: Target, level: float) -> None:
        await self._pactl(f"set-{target.kind}-volume", target.id, str(round(level * FULL)))

    async def set_muted(self, target: Target, muted: bool) -> None:
        await self._pactl(f"set-{target.kind}-mute", target.id, str(int(muted)))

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


def sort(info: dict[str, Any], everything: dict[str, Any]) -> Snapshot:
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
    clients = {str(client["index"]): client["properties"] for client in everything["clients"]}
    for stream in everything["sink_inputs"]:
        properties = {**clients.get(str(stream["client"]), {}), **stream["properties"]}
        if properties.get("application.process.id") != str(os.getpid()):
            target = _target("sink-input", str(stream["index"]), stream)
            found[_dial_for(properties)].append(target)
    return found


def _target(kind: str, id: str, item: dict[str, Any]) -> Target:
    level = max((side["value"] for side in item["volume"].values()), default=0) / FULL
    return Target(kind, id, level, item["mute"])


def _dial_for(properties: dict[str, str]) -> int:
    flatpak = properties.get("pipewire.access.portal.app_id", "")
    names = {
        flatpak.lower(),
        properties.get("application.process.binary", "").lower(),
        properties.get("application.name", "").lower(),
    }
    for number, known in APPS.items():
        if names & known:
            return number
    # A Flatpak's process number only means something inside its sandbox.
    if not flatpak and started_by_steam(properties.get("application.process.id", "")):
        return GAMES
    return OTHERS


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
