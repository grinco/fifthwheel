"""Dial 1 in Call: the device that sound comes out of. Pure logic, except `follow_choice`."""

import asyncio
import logging
import time
from collections.abc import Callable

from . import system
from .audio import Audio, Outputs, Target

log = logging.getLogger(__name__)
TURN_TICKS = 4  # for the next device, as for the next session in Code
REST_SECONDS = 0.5  # so that passing over a device does not switch to it
LOOK_SECONDS = 0.05  # between two looks at whether the dial rests


class OutputChoice:
    """Goes by the names of the devices, because their places change when one comes or goes."""

    def __init__(self) -> None:
        self.outputs: Outputs | None = None
        self.choice: str | None = None  # picked with the dial, which still has to rest
        self.switching: str | None = None  # until `finish`
        self.message = ""
        self._ticks = 0
        self._turned_at = 0.0

    def update(self, outputs: Outputs | None) -> None:
        """What is there now."""
        old, self.outputs = self._devices(), outputs
        # No answer at all may last only a moment. The switch itself looks again.
        if outputs and self.choice and self.choice not in [d.id for d in outputs.devices]:
            gone = next((d.name for d in old if d.id == self.choice), "That device")
            self.message = f"{gone} is gone. The sound did not move to it."
            log.warning("%s went away before the sound moved to it", gone)
            self.choice = None

    def turn(self, ticks: int, now: float) -> None:
        self._turned_at, self.message = now, ""
        if ticks * self._ticks < 0:
            self._ticks = 0
        self._ticks += ticks
        steps = int(self._ticks / TURN_TICKS)
        self._ticks -= steps * TURN_TICKS
        ids = [d.id for d in self._devices()]
        if not steps or not ids:
            return
        here = self.choice or self.switching or self._current()
        # From a device that is not in the list, the first step goes to its nearest end.
        place = ids.index(here) if here in ids else -1 if steps > 0 else len(ids)
        self.choice = ids[min(len(ids) - 1, max(0, place + steps))]

    def due(self, now: float) -> str | None:
        """The device to switch to now. `finish` must follow."""
        if not self.choice or self.switching or now - self._turned_at < REST_SECONDS:
            return None
        chosen, self.choice = self.choice, None
        if chosen != self._current():
            self.switching = chosen
        return self.switching

    def finish(self, problem: str) -> None:
        self.switching, self.message = None, problem

    def stop(self) -> None:
        """The player leaves Call. A switch that has begun is finished."""
        self.choice, self.message, self._ticks = None, "", 0

    def _devices(self) -> list[Target]:
        return self.outputs.devices if self.outputs else []

    def _current(self) -> str | None:
        return self.outputs.current.id if self.outputs and self.outputs.current else None

    def view(self) -> dict[str, object]:
        text = ""
        if system.MAC:
            text = "Choosing the sound device is not available on a Mac."
        elif not self.outputs:
            text = "Not known now. The sound system does not answer."
        elif not self.outputs.devices:
            text = "No sound device to choose."
        elif self._current() not in [d.id for d in self.outputs.devices]:
            now = self.outputs.current
            text = f"In use now: {now.name}, volume {_volume(now)}" if now else "None in use now."
        return {
            "text": text,
            "message": self.message,
            "devices": [
                {"name": d.name, "volume": _volume(d), "state": self._state(d.id)}
                for d in self._devices()
            ],
        }

    def _state(self, device: str) -> str:
        if device == self.switching:
            return "Switching"
        if device == self._current():
            return "In use"
        return "Next" if device == self.choice else ""


def _volume(device: Target) -> str:
    return f"{round(device.level * 100)}%{', muted' * device.muted}"


async def follow_choice(output: OutputChoice, audio: Audio, changed: Callable[[], None]) -> None:
    """Switches to what the player chose. Runs for as long as the app, apart from the task that
    mutes the microphone, which must never wait for this.
    """
    while True:
        await asyncio.sleep(LOOK_SECONDS)
        if audio.outputs != output.outputs:
            output.update(audio.outputs)
            changed()
        if name := output.due(time.monotonic()):
            changed()
            try:
                problem = await audio.use_output(name)
            except Exception:  # one failed switch must not stop the whole app
                log.exception("Could not change the sound device")
                problem = "The sound device could not be changed."
            output.update(audio.outputs)
            output.finish(problem)
            changed()
