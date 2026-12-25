"""Plays the loop of Jam through the synth's sequencer, planned in the same steps as the drums."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .instruments import INSTRUMENTS
from .loop import Heard

if TYPE_CHECKING:
    from .sound import Player, Sequencer

# Each instrument has its own channel, so that no layer cuts off another one. 18 is for the voice,
# 19 and 20 for the echo of the keys.
LOOP_CHANNELS = (16, 17, 21, 22, 23, 24)  # in the order of INSTRUMENTS
SAME_MS = 10  # the same note twice within this time is one note

# Says which notes of the loop begin in a half beat, counted from the first bar.
Ask = Callable[[int], list[Heard]]


@dataclass
class Step:
    """A half beat that is planned."""

    half: int
    at: int
    ms: float


@dataclass
class Sound:
    """A note that sounds, or is planned."""

    channel: int
    key: int
    half: int  # the half beat in which it starts, and the time
    starts: int
    velocity: int
    ends: float  # the beat, so that it follows the tempo
    off: int | None = None  # its time, once that half beat is planned


class LoopPlayer:
    def __init__(self, synth: Player, sequencer: Sequencer, to_synth: int) -> None:
        self._synth, self._sequencer, self._to_synth = synth, sequencer, to_synth
        self._source = sequencer.register_client("loop", lambda *_: None)
        self._ask: Ask | None = None
        self._steps: list[Step] = []
        self._sounds: list[Sound] = []

    def follow(self, ask: Ask | None, removed: bool) -> None:
        """Asks again for what is planned already, after any change. Notes that sound go on.

        With `removed`, those that are not in the loop any more end now.
        """
        self._ask = ask
        self._again()
        for sound in list(self._sounds) if removed else []:
            left = [
                (LOOP_CHANNELS[heard.instrument], heard.key) for heard in ask(sound.half)
            ] if ask else []  # fmt: skip
            if (sound.channel, sound.key) not in left:
                self._synth.noteoff(sound.channel, sound.key)
                self._sounds.remove(sound)

    def step(self, half: int, at: int, ms: float) -> None:
        """Plans one more half beat, after all the others."""
        now = self._sequencer.get_tick()
        self._steps = [step for step in self._steps if step.at + step.ms > now]
        step, before = Step(half, at, ms), self._steps[-1:]
        self._steps.append(step)
        if before and before[0].at + before[0].ms > at + 1:  # the tempo went up
            before[0].ms = max(0, at - before[0].at)
            self._again()
        else:
            self._plan(step, now - 1)

    def stop(self) -> None:
        self._sequencer.cancel(self._source, self._to_synth)
        self._steps.clear()
        self._sounds.clear()
        for channel in LOOP_CHANNELS:
            self._synth.all_notes_off(channel)

    def _again(self) -> None:
        self._sequencer.cancel(self._source, self._to_synth)
        now = self._sequencer.get_tick()  # the sound goes on while this runs
        self._sounds = [
            sound for sound in self._sounds
            if sound.starts <= now and (sound.off is None or sound.off > now)
        ]  # fmt: skip
        for sound in self._sounds:
            sound.off = None
        for step in self._steps:
            if step.at + step.ms > now:
                self._plan(step, now)

    def _plan(self, step: Step, after: int) -> None:
        """Plans the notes that start later than `after`, and every end in this half beat."""
        self._sounds = [s for s in self._sounds if s.off is None or s.off > after]
        sent = [sound for sound in self._sounds if sound.off is not None]
        new = []
        for heard in sorted(self._ask(step.half) if self._ask else []):
            at = step.at + round(heard.when * step.ms)
            if at <= after:
                continue
            instrument = INSTRUMENTS[heard.instrument]
            velocity = max(1, round(heard.velocity * instrument.balance))
            ends = (step.half + heard.when) / 2 + heard.beats
            channel = LOOP_CHANNELS[heard.instrument]
            sound = Sound(channel, heard.key, step.half, at, velocity, ends)
            for same in self._sounds:
                if (same.channel, same.key) != (channel, heard.key) or same in sent:
                    continue
                if at - same.starts < SAME_MS:
                    same.ends, same.off = max(same.ends, ends), None
                    break
                self._ends(same, step)
                if same.off is None or same.off >= at:
                    same.off = at - 1  # before, because the new note is the same
            else:
                self._sounds.append(sound)
                new.append(sound)
        for sound in self._sounds:
            if sound in sent:
                continue
            self._ends(sound, step)
            if sound.off is not None:
                self._sequencer.note_off(
                    sound.off, sound.channel, sound.key, source=self._source, dest=self._to_synth
                )
        for sound in new:
            self._sequencer.note_on(
                sound.starts, sound.channel, sound.key, sound.velocity,
                source=self._source, dest=self._to_synth,
            )  # fmt: skip

    def _ends(self, sound: Sound, step: Step) -> None:
        """Works out when it ends, if that is in this half beat."""
        if sound.off is None and sound.ends * 2 < step.half + 1:
            at = step.at + max(0, round((sound.ends * 2 - step.half) * step.ms))
            sound.off = max(at, sound.starts + SAME_MS)
