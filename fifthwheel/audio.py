"""The desktop's volumes and mutes, through `pactl`. It decides nothing itself."""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol

from .apps import APPS, Apps
from .inputs import is_own
from .waker import GROUP

log = logging.getLogger(__name__)

MIC, SPEAKERS, CHROME, SPOTIFY, GAMES, SLACK, OTHERS = range(9, 16)
FLATPAK = "pipewire.access.portal.app_id"
ANSWER_SECONDS = 2.0
LOOKS, LOOK_SECONDS = 15, 0.1  # at whether another output device has taken over
FOLLOW_LOOKS = 3  # before moving what did not follow by itself
FULL = 65536  # what PulseAudio calls 100%
DEFAULT_MIC = "@DEFAULT_SOURCE@"  # to mute the microphone when none is known
EQUALISER = "fifthwheel-equaliser"  # the output of chain.py, which WirePlumber puts in the path
WATCHED = (b"sink", b"source", b"sink-input", b"source-output", b"server")


@dataclass(frozen=True)
class Target:
    """One thing with a volume and a mute."""

    kind: str  # as in pactl's commands: source, sink or sink-input
    id: str
    level: float  # 1 is 100%
    muted: bool
    name: str = field(default="", compare=False)  # as the desktop shows it
    names: frozenset[str] = field(default=frozenset(), compare=False)  # of the app that plays
    app: str = field(default="", compare=False)  # what its volume is remembered by, see app_key


Snapshot = dict[int, list[Target]]  # by dial


@dataclass(frozen=True)
class Outputs:
    """The output devices to choose from, and the default one, which may be none of them."""

    current: Target | None
    devices: list[Target]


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
        self.outputs: Outputs | None = None  # as last read
        self.everything: dict[str, Any] | None = None  # the same, for the sung take
        self.stay_open = False  # the sound cards, also while nothing plays
        # The default output and the places of its speakers. None also while nobody answers.
        self.speakers: tuple[str, list[str]] | None = None
        self.equalised: str | None = None  # the output that the equaliser plays on
        self.switching = False  # to another output. The equaliser waits for the end of it
        self.is_effect = False  # the default output is itself a filter, such as virtual surround
        self.env = {**os.environ, "LC_ALL": "C.UTF-8"}
        if server:
            self.env["PULSE_SERVER"] = server

    async def read(self) -> Snapshot | None:
        """What each dial controls now, or None when the audio system does not answer."""
        found = await self._look()
        try:
            return sort(*found, self.apps) if found else None
        except KeyError as error:
            log.warning("Could not read the volumes: %r", error)
            return None

    async def _look(self) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """What pactl calls "info" and "list", or None. Also keeps the output devices."""
        texts = await asyncio.gather(
            self._pactl("-f", "json", "info"), self._pactl("-f", "json", "list")
        )
        self.outputs = self.everything = self.speakers = self.equalised = None
        self.stay_open = self.is_effect = False
        if texts[0] is None or texts[1] is None:
            return None
        try:
            info, everything = json.loads(texts[0]), json.loads(texts[1])
            self.outputs = outputs(info, everything)
            self.everything = everything
            self.stay_open = stay_open(everything["sinks"])
            self.speakers = speakers(info, everything)
            self.equalised = equalised(everything)
            self.is_effect = any(
                s["name"] == info["default_sink_name"] != EQUALISER
                and "node.link-group" in s["properties"]
                for s in everything["sinks"]
            )
            return info, everything
        except (ValueError, KeyError) as error:
            log.warning("Could not read the volumes: %r", error)
            return None

    async def use_output(self, name: str) -> str:
        """Makes this device the default. What plays on the one before moves along, and nothing
        else is changed. Returns what went wrong, in words for the page, or nothing.
        """
        self.switching = True
        try:
            return await self._use_output(name)
        finally:
            self.switching = False

    async def _use_output(self, name: str) -> str:
        found = await self._look()
        there = {d.id: d.name for d in self.outputs.devices} if self.outputs else {}
        if not found or name not in there:
            log.warning("The chosen sound device is not there now, so nothing was changed")
            return "That sound device is not there now. Nothing was changed."
        label, old = there[name], found[0]["default_sink_name"]
        if old == name:
            return ""
        if await self._pactl("set-default-sink", name) is None:
            log.warning("The change of the sound device to %s was refused", label)
            return "The sound device could not be changed."
        left: list[str] = []
        moved: set[str] = set()
        for look in range(LOOKS):
            await asyncio.sleep(LOOK_SECONDS)
            found = await self._look()
            if not found or found[0]["default_sink_name"] != name:
                continue
            left = movable(found[1], old)
            if not left:
                log.info("The sound device is now %s", label)
                return ""
            # Most sound follows the default by itself. The rest was once put on the old device.
            # Only now, because moving to the default also makes a stream follow it from then on.
            # Asked again at each look: on a busy computer PipeWire can say yes and not do it.
            if look >= FOLLOW_LOOKS:
                moved |= set(left)
                for stream in left:
                    await self._pactl("move-sink-input", stream, name)
        if found and found[0]["default_sink_name"] == name:
            log.warning(
                "The sound device is now %s, but %d stream(s) did not move", label, len(left)
            )
            return "The sound device was changed, but some sound stayed on the one before."
        return await self._go_back(old, name, label, moved)

    async def _go_back(self, old: str, name: str, label: str, moved: set[str]) -> str:
        """Gives up a switch that did not last, or it could still take over later."""
        back, stayed = False, set[str]()
        await self._pactl("set-default-sink", old)
        for _ in range(LOOKS):
            await asyncio.sleep(LOOK_SECONDS)
            found = await self._look()
            back = found is not None and found[0]["default_sink_name"] == old
            if not found or not back:
                continue
            # What was moved follows the default, unless that had just changed at the move.
            stayed = moved & set(movable(found[1], name))
            if not stayed:
                log.warning("%s did not take over, so the device before was set back", label)
                return "The sound device could not be changed."
            for stream in stayed:
                await self._pactl("move-sink-input", stream, old)
        if back:
            log.warning("%s did not take over, but %d stream(s) stayed on it", label, len(stayed))
            return f"The sound device could not be changed, but some sound stayed on {label}."
        log.warning("%s did not take over, and the device before could not be set back", label)
        return "The switch failed, and so did going back. The list shows what is in use."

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
                env=self.env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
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

    async def has_smart_filters(self) -> bool | None:
        """Whether WirePlumber can put a filter before a device, as it does since version 0.5.
        None when PipeWire does not answer.
        """
        answer = await self._run("pw-metadata", "-n", "filters")
        return None if answer is None else "filters" in answer

    async def _pactl(self, *command: str) -> str | None:
        return await self._run("pactl", *command)

    async def _run(self, *command: str) -> str | None:
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                env=self.env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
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
            log.debug("%s: %s", " ".join(command), error.decode().strip())
            return None
        return output.decode(errors="replace")


def sort(info: dict[str, Any], everything: dict[str, Any], apps: Apps = APPS) -> Snapshot:
    """Gives every stream and device to one dial."""
    found: Snapshot = {number: [] for number in range(MIC, OTHERS + 1)}
    # Every microphone in use counts, so "muted" is never shown while another one is live.
    in_use = {
        output["source"]
        for output in everything["source_outputs"]
        if not is_own(output["properties"])
    }  # not a sung take: dial 9 must not mute, and so later open, the input that is only for that
    for source in everything["sources"]:
        wanted = source["name"] == info["default_source_name"] or source["index"] in in_use
        if wanted and not source["monitor_source"]:
            found[MIC].append(_target("source", source["name"], source))
    for sink in everything["sinks"]:
        if sink["name"] == info["default_sink_name"]:
            found[SPEAKERS].append(_target("sink", sink["name"], sink))
    for stream, properties in streams(everything):
        if properties.get("application.process.id") != str(os.getpid()):
            target = replace(
                _target("sink-input", str(stream["index"]), stream),
                names=frozenset(names_of(properties)),
                app=app_key(stream["properties"]),
            )
            found[dial_for(properties, apps)].append(target)
    return found


def outputs(info: dict[str, Any], everything: dict[str, Any]) -> Outputs:
    """Only real devices that have something plugged in, as far as the audio system can tell."""
    sinks = {s["name"]: s for s in everything["sinks"]}
    current = sinks.get(info["default_sink_name"])
    return Outputs(
        _target("sink", current["name"], current) if current else None,
        [_target("sink", name, sink) for name, sink in sinks.items() if _is_there(sink)],
    )


def speakers(info: dict[str, Any], everything: dict[str, Any]) -> tuple[str, list[str]] | None:
    """The default output, unless that is the equaliser itself, as when nothing else is left."""
    name = info["default_sink_name"]
    sink = next((s for s in everything["sinks"] if s["name"] == name != EQUALISER), None)
    return (name, sink.get("channel_map", "").split(",")) if sink else None


def equalised(everything: dict[str, Any]) -> str | None:
    """The output that the equaliser plays on now. None also when all the apps there go past it."""
    sinks = {s["index"]: s["name"] for s in everything["sinks"]}
    places = [s["sink"] for s in everything["sink_inputs"] if _is_equaliser(s["properties"])]
    device = next((sinks[place] for place in places if place in sinks), None)
    apps = {
        sinks.get(stream["sink"])
        for stream, properties in streams(everything)
        if properties.get("node.link-group") in (None, GROUP) and not _must_stay(properties)
    }
    return None if device in apps and EQUALISER not in apps else device


def _must_stay(properties: dict[str, str]) -> bool:
    return "true" in (properties.get(k) for k in ("node.dont-move", "node.dont-reconnect"))


def _is_equaliser(properties: dict[str, str]) -> bool:
    return properties.get("node.name") == f"{EQUALISER}-out"


def _is_there(sink: dict[str, Any]) -> bool:
    # Sound cards, USB and Bluetooth belong to a device. Virtual outputs, such as effects, do not.
    # The flag HARDWARE does not tell: PipeWire gives it to every output.
    ports = {port["name"]: port.get("availability") for port in sink.get("ports", [])}
    available = ports.get(sink.get("active_port")) != "not available"
    return "device.id" in sink.get("properties", {}) and available


def stay_open(sinks: list[dict[str, Any]]) -> bool:
    """Whether every sound card stays open while nothing plays. WirePlumber closes them after 5 s,
    unless told otherwise, and to open one again takes time.
    """
    cards = [sink["properties"] for sink in sinks if "device.id" in sink.get("properties", {})]
    return bool(cards) and all(c.get("session.suspend-timeout-seconds") == "0" for c in cards)


def movable(everything: dict[str, Any], device: str) -> list[str]:
    """What plays on this device, also Fifthwheel, except streams that must stay where they are."""
    # What goes through the equaliser plays on the device behind it.
    names = {device, EQUALISER} if equalised(everything) == device else {device}
    indexes = {s["index"] for s in everything["sinks"] if s["name"] in names}
    return [
        str(stream["index"])
        for stream, properties in streams(everything)
        if stream["sink"] in indexes and not _must_stay(properties)
    ]


def streams(everything: dict[str, Any]) -> Iterator[tuple[dict[str, Any], dict[str, str]]]:
    """Every app's sound that plays, with all that is known about the app. Not the equaliser's."""
    clients = {str(client["index"]): client["properties"] for client in everything["clients"]}
    for stream in everything["sink_inputs"]:
        if _is_equaliser(stream["properties"]):
            continue
        yield stream, {**clients.get(str(stream["client"]), {}), **stream["properties"]}


def _target(kind: str, id: str, item: dict[str, Any]) -> Target:
    level = max((side["value"] for side in item["volume"].values()), default=0) / FULL
    return Target(kind, id, level, item["mute"], item.get("description") or id)


def names_of(properties: dict[str, str]) -> list[str]:
    """How an app names itself: its Flatpak id, its program and its own name, in lower case."""
    keys = (FLATPAK, "application.process.binary", "application.name")
    return list(dict.fromkeys(properties[k].lower() for k in keys if properties.get(k)))


def app_key(properties: dict[str, str]) -> str:
    """What WirePlumber remembers the volume by: formKey in its state-stream.lua, same order."""
    keys = ("media.role", "application.id", "application.name", "media.name", "node.name")
    return next((f"{k}:{properties[k]}" for k in keys if k in properties), "")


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
