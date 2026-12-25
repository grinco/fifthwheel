"""The loop of Jam: notes from the keys that come round again, in layers. Pure logic, no sound.

It works like a guitarist's loop pedal. Beats count from the first bar of the drums, and are below 0
while it counts in. The states and their order are in the design, section 4.3.
"""

import math
from collections.abc import Collection
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple

from .beats import BAR

LENGTHS = (1, 2, 4, 8, 16)  # bars
MOST_BARS, MOST_LAYERS = 16, 8
EARLY = 0.25  # of a beat: a key pressed this little before the bar was meant for it
TIDY = 0.5  # how far a note moves to the nearest step of the beat, from 0 to 1
LATE = 1  # beats: a press this soon after the end of a bar was meant for that end
SHORTEST = 0.05  # beats
EXACT = 1024  # parts of a beat, a power of 2, so that adding up beats never needs rounding


class State(Enum):
    EMPTY = "empty"
    WAITING = "waiting"
    RECORDING = "recording"
    CLOSING = "finishing"
    PLAYING = "playing"
    LAYER_WAITING = "waiting for a layer"
    LAYER = "layer"


@dataclass
class Note:
    """As it was played. What is heard is worked out from it each time."""

    played: float  # the beat
    at: float  # the same, tidied. It sounds again one whole loop after this, and so on
    key: int
    velocity: int
    instrument: int
    home: int  # pitch class of the key of the song then
    beats: float | None = None  # how long. None while the key is down


class Heard(NamedTuple):
    """A note for the sequencer."""

    when: float  # in this half beat, from 0 to 1
    instrument: int
    key: int
    velocity: int
    beats: float


class Kept(NamedTuple):
    layers: list[list[Note]]
    bars: int
    start: int


def fitted(key: int, by: int, safe: Collection[int]) -> int:
    """The key moved by this many semitones, then to the nearest safe one, or the lower of two."""
    key += by
    key += 12 if key < 6 else -12 if key > 121 else 0
    steps = (step for size in range(7) for step in (-size, size))
    return key + next((step for step in steps if (key + step) % 12 in safe), 0)


def tidied(beat: float, steps: int) -> float:
    """Part of the way to the nearest step of a beat that has this many."""
    if steps == 2:  # or a sixteenth would be pulled off its place, towards an eighth
        steps = 4
    nearest = math.floor(beat * steps + 0.5) / steps
    return round((beat + (nearest - beat) * TIDY) * EXACT) / EXACT


class Loop:
    def __init__(self) -> None:
        self.state = State.EMPTY
        self.layers: list[list[Note]] = []
        self.bars = 0  # 0 until the first layer has its length
        self.start = 0  # the beat of its first bar
        self._begins = 0  # the bar that a layer waits for
        self._ends = 0.0  # while closing: a key pressed from here on is not in the loop
        self._full_at: float | None = None  # when it was closed by itself, until the next press
        self._new: list[Note] = []  # the layer being played
        self._held: dict[int, Note] = {}  # by key
        self._back: Kept | None = None  # what pad 16 brings back

    # What the player does

    def press(self, place: float) -> None:
        """Pad 12, while the beat plays or counts in."""
        self.tick(place)
        full_at, self._full_at = self._full_at, None
        if full_at is not None and place < full_at + LATE:
            return  # it was meant to close the loop, which 16 bars did already
        match self.state:
            case State.EMPTY:
                self._wait(place, State.WAITING)
            case State.PLAYING if not self.full:
                self._wait(place, State.LAYER_WAITING)
            case State.RECORDING if self._new:
                bar = math.floor(place / BAR) * BAR
                if place < bar + LATE:
                    self._cut(bar)
                self.bars = self._length()
                self.state = State.CLOSING
                # What is still played in this bar belongs to it, if the bar counts.
                counts = any(note.played >= bar for note in self._new)
                self._ends = bar + BAR if counts else place
                self.tick(place)
            case State.RECORDING | State.WAITING | State.LAYER_WAITING | State.LAYER:
                self._finish(place)

    def undo(self, place: float) -> None:
        """Pad 16: the last layer goes, or what went last comes back."""
        self.tick(place)
        waits = self.waits
        only_leaves = self.state is State.LAYER and not self._new
        self._finish(place)
        if self._back:
            self.layers, self.bars, self.start = self._back
            self._back = None
        elif self.layers and not only_leaves:
            self._remove(self.layers[:-1])
        self.state = State.PLAYING if self.layers else State.EMPTY
        if waits and not self.full:  # still for the same bar
            self.state = State.LAYER_WAITING if self.layers else State.WAITING

    def clear(self, place: float) -> None:
        """Pad 16, held. Undo brings it all back."""
        self.tick(place)
        self._finish(place)
        if self.layers:
            self._remove([])
        self.state = State.EMPTY

    def key_on(
        self, key: int, velocity: int, place: float, instrument: int, home: int, steps: int
    ) -> None:
        """A key was pressed. `steps` is how many a beat of the drums has, for the timing."""
        self.tick(place)
        early = self.waits and place >= self._begins - EARLY
        closing = self.state is State.CLOSING and place < self._ends
        if not (early or closing or self.state in (State.RECORDING, State.LAYER)):
            return
        self.key_off(key, place)
        at = max(self._begins, tidied(place, steps))
        note = Note(max(self._begins, place), at, key, velocity, instrument, home)
        self._new.append(note)
        self._held[key] = note
        self._back = None

    def key_off(self, key: int, place: float) -> None:
        if note := self._held.pop(key, None):
            note.beats = max(SHORTEST, place - note.played)

    # Time

    def tick(self, place: float) -> bool:
        """Follows the drums. True when the state changed."""
        before = self.state
        if self.state is State.WAITING and place >= self._begins:
            self.state, self.start = State.RECORDING, self._begins
        if self.state is State.LAYER_WAITING and place >= self._begins:
            self.state = State.LAYER
        bars = {State.RECORDING: MOST_BARS, State.CLOSING: self.bars}.get(self.state)
        if bars and place >= (end := self.start + bars * BAR):
            full = self.state is State.RECORDING
            self._finish(end)
            self._full_at = end if full and self.layers else None
        return self.state is not before

    def beat_ends(self, place: float) -> None:
        """What was played until now is kept."""
        self.tick(place)
        self._finish(place)

    def beat_starts(self, beat: int = 0, late: int = 0) -> None:
        """The loop begins with its first bar, on this beat: the first of the drums, or of a part.

        Or so many beats later. Until then its end is heard, as if it had gone round before.
        """
        # What can come back has all the layers that are left, and maybe more.
        layers, bars, start = self._back or Kept(self.layers, self.bars, self.start)
        if bars and (late := late % (bars * BAR)):
            beat += late - bars * BAR
        for note in [note for layer in layers for note in layer]:
            note.at = (note.at - start) % (bars * BAR) - bars * BAR + beat
        self.start = beat
        self._full_at = None
        if self._back:
            self._back = self._back._replace(start=beat)

    def hand_over(self, other: "Loop", beat: int) -> None:
        """Another part begins on this beat. What was played is kept here, but a loop that still
        waits for this very bar is recorded in the other part."""
        if self.waits and not other.full:
            other.state = State.LAYER_WAITING if other.layers else State.WAITING
            other._begins = beat
            other._new, other._held = self._new, self._held  # a first key may be early
            if other._new:
                other._back = None
        if self.waits:
            self._finish(beat)
        else:
            if self._new:
                other._full_at = beat  # a press just after it was meant to end this one
            self.beat_ends(beat)

    # What is heard

    def notes(self, half: int, home: int, safe: Collection[int]) -> list[Heard]:
        """The notes that begin in this half beat, in this key and with these safe notes."""
        # Its length is not known before the press, or before 16 bars are full.
        open_end = self.state is State.RECORDING and half < 2 * (self.start + MOST_BARS * BAR)
        length = 0 if open_end else self._length() * BAR
        found = []
        for note in [note for layer in (*self.layers, self._new) for note in layer]:
            if not length:
                break
            again = math.ceil(((half + 1) / 2 - note.at) / length) - 1  # the last time before then
            when = (note.at + again * length) * 2 - half
            if again < 1 or when < 0:  # the player just played it, or it is not in this half beat
                continue
            beats = note.beats
            if beats is None:  # the key is still down
                beats = length if self.layers else self.start + length - note.played
            by = (home - note.home + 6) % 12 - 6
            key = fitted(note.key, by, safe)
            beats = max(SHORTEST, min(beats, length))
            found.append(Heard(when, note.instrument, key, note.velocity, beats))
        return found

    # For the cards and the page

    @property
    def full(self) -> bool:
        return len(self.layers) >= MOST_LAYERS

    @property
    def waits(self) -> bool:
        return self.state in (State.WAITING, State.LAYER_WAITING)

    @property
    def can_undo(self) -> bool:
        return bool(self.layers or self._new)

    @property
    def can_bring_back(self) -> bool:
        return self._back is not None

    @property
    def words(self) -> str:
        """What it does now, short enough for a card."""
        layer = f"Layer {len(self.layers) + 1}: "
        if self.state is State.LAYER_WAITING:
            return layer + "waiting"
        return layer + "recording" if self.state is State.LAYER else f"Loop: {self.state.value}"

    @property
    def shown_bars(self) -> int:
        return self.bars or self._length()

    def drawing(self) -> list[dict[str, float]]:
        """The notes for the page: where in the loop and how long, from 0 to 1, and which key."""
        length = self.shown_bars * BAR
        return [
            {
                "at": (note.at - self.start) % length / length,
                "length": min(note.beats or SHORTEST, length) / length,
                "key": note.key,
            }
            for layer in (*self.layers, self._new) for note in layer if length
        ]  # fmt: skip

    def bar(self, place: float) -> int:
        """Which bar of the loop, or of its first recording, this is, from 1."""
        bar = max(0, math.floor((place - self.start) / BAR))
        return (bar % self.bars if self.bars else bar) + 1

    # Inside

    def _wait(self, place: float, state: State) -> None:
        self.state = state
        self._begins = (math.floor(place / BAR) + 1) * BAR

    def _cut(self, end: int) -> None:
        """Leaves out what was played since this end of a bar, if there is anything before it."""
        if self._new[0].played >= end:
            return
        self._new = [note for note in self._new if note.played < end]
        for key, note in list(self._held.items()):
            if note.played < end:
                self.key_off(key, end)
        self._held = {}

    def _remove(self, left: list[list[Note]]) -> None:
        self._back = Kept(self.layers, self.bars, self.start)
        self.layers = left
        if not left:
            self.bars = 0

    def _length(self) -> int:
        """In bars: of the loop, or of what is played as its first layer. 0 for neither."""
        if self.bars or not self._new or self.state is not State.RECORDING:
            return self.bars
        last = max(note.played for note in self._new)
        bars = math.floor((last - self.start) / BAR) + 1
        return next(length for length in LENGTHS if length >= bars)

    def _finish(self, place: float) -> None:
        """Ends the layer that is played or waited for. It is kept, unless nothing is in it."""
        if self._new and not self.waits:
            for key in list(self._held):
                self.key_off(key, place)
            self.bars = self._length()
            self.layers = [*self.layers, self._new]
        self._new, self._held = [], {}
        self.state = State.PLAYING if self.layers else State.EMPTY
