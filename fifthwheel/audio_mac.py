"""The microphone and the speakers on a Mac, with the same methods as `Audio` on Linux."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from typing import Protocol

from .apps import APPS, Apps
from .audio import DEFAULT_MIC, MIC, OTHERS, SPEAKERS, Snapshot, Target

log = logging.getLogger(__name__)
INPUT, OUTPUT = "inpt", "outp"  # as in coreaudio.py
SIDES = {"source": INPUT, "sink": OUTPUT}
LOOK_SECONDS = 0.3  # between two looks at whether something changed


class Devices(Protocol):
    """What coreaudio.CoreAudio does."""

    def devices(self) -> list[int]: ...
    def default(self, side: str) -> int | None: ...
    def uid(self, device: int) -> str: ...
    def name(self, device: int) -> str: ...
    def in_use(self, device: int) -> bool: ...
    def channels(self, device: int, side: str) -> int: ...
    def muted(self, device: int, side: str) -> bool | None: ...
    def set_muted(self, device: int, side: str, muted: bool) -> None: ...
    def level(self, device: int, side: str) -> float | None: ...
    def set_level(self, device: int, side: str, level: float) -> None: ...


class MacAudio:
    def __init__(self, core: Devices, apps: Apps = APPS) -> None:
        self.apps = apps
        self._core = core
        self._loud: dict[str, float] = {}  # the volume of speakers that are muted with volume 0

    async def read(self) -> Snapshot | None:
        return await self._try(self._read)

    async def set_level(self, target: Target, level: float) -> None:
        await self._try(lambda: self._set_level(target, level))

    async def set_muted(self, target: Target, muted: bool) -> None:
        await self._try(lambda: self._set_muted(target, muted))

    async def mute_microphones(self) -> set[str] | None:
        """Mutes all that can be muted, used or not. Their names once those are confirmed muted."""
        return await self._try(self._mute_microphones)

    async def changes(self) -> AsyncIterator[None]:
        before = await self.read()
        while before is not None:
            await asyncio.sleep(LOOK_SECONDS)
            now = await self.read()
            if now != before:
                yield
            before = now

    async def _try[T](self, work: Callable[[], T]) -> T | None:
        """In a thread, because a Bluetooth device can take long to answer."""
        try:
            return await asyncio.to_thread(work)
        except OSError as error:
            log.warning("%s", error)
            return None

    def _microphones(self) -> list[int]:
        """The default one and each other one in use, so "muted" never hides a live one."""
        core = self._core
        default = core.default(INPUT)
        return [
            d
            for d in core.devices()
            if core.channels(d, INPUT) and (d == default or core.in_use(d))
        ]

    def _read(self) -> Snapshot:
        found: Snapshot = {number: [] for number in range(MIC, OTHERS + 1)}
        microphones = [self._microphone(device) for device in self._microphones()]
        # One that cannot be muted makes the whole answer unknown.
        if None not in microphones:
            found[MIC] = [target for target in microphones if target]
        speakers = self._core.default(OUTPUT)
        if speakers and (target := self._speakers(speakers)):
            found[SPEAKERS] = [target]
        return found

    def _microphone(self, device: int) -> Target | None:
        """Volume 0 is no mute here: on many microphones that is only the lowest gain."""
        core = self._core
        muted = core.muted(device, INPUT)
        if muted is None:
            return None
        level = core.level(device, INPUT)
        return Target("source", core.uid(device), level or 0.0, muted, core.name(device))

    def _speakers(self, device: int) -> Target | None:
        core = self._core
        uid, level, muted = core.uid(device), core.level(device, OUTPUT), core.muted(device, OUTPUT)
        if level is None:
            return None  # such as a screen, which has its own buttons
        if muted is None:
            if level:
                self._loud.pop(uid, None)  # turned up elsewhere
            muted = uid in self._loud
            level = self._loud.get(uid, level)
        return Target("sink", uid, level, muted, core.name(device))

    def _set_level(self, target: Target, level: float) -> None:
        side = SIDES[target.kind]
        for device in self._called(target.id):
            if side == OUTPUT and target.muted and self._core.muted(device, side) is None:
                self._loud[target.id] = level  # it stays muted
            else:
                self._core.set_level(device, side, level)

    def _set_muted(self, target: Target, muted: bool) -> None:
        side, core = SIDES[target.kind], self._core
        devices = self._microphones() if target.id == DEFAULT_MIC else self._called(target.id)
        for device in devices:
            if core.muted(device, side) is not None:
                core.set_muted(device, side, muted)
            elif side == OUTPUT:
                level = 0.0 if muted else self._loud.pop(target.id, target.level)
                if muted:
                    self._loud[target.id] = target.level
                core.set_level(device, side, level)

    def _called(self, uid: str) -> list[int]:
        return [device for device in self._core.devices() if self._core.uid(device) == uid]

    def _mute_microphones(self) -> set[str] | None:
        core = self._core
        able = [d for d in core.devices() if core.channels(d, INPUT)]
        able = [d for d in able if core.muted(d, INPUT) is not None]
        for device in able:
            if not core.muted(device, INPUT):
                core.set_muted(device, INPUT, True)
        return {core.uid(d) for d in able} if all(core.muted(d, INPUT) for d in able) else None
