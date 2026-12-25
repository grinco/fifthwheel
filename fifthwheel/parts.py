"""The verse and the chorus of Jam: what each part has, which one plays on which beat, and the
song made of both. Pure logic, no sound.

Beats count from the first bar of the drums. The sound is planned a little ahead, so it asks what
plays on a beat, and `now` changes only when that beat is heard.
"""

import math
from typing import NamedTuple, Protocol

from .beats import BAR
from .loop import Loop
from .repeat import READY, READY_CHORUS, Repeat, ready

SONG = ("Verse", "Verse", "Chorus", "Verse", "Verse", "Chorus", "Chorus")
LEAST_BARS = 4  # of a part in the song: a round of one or two bars comes more than once
NOTICE = 0.5  # beats. A change is planned at least this long before, as the drums are
LOUDER = 10 ** (2 / 40)  # what to multiply a hit with, for 2 dB more


def louder(hit: int) -> int:
    return min(127, round(hit * LOUDER))


class Section(NamedTuple):
    """What the drums and the bass need to know about a beat."""

    pattern: int
    start: int  # the beat on which this part began, for beats of two bars and for the fourth bar
    chorus: bool
    fill: bool  # the last bar before another part
    last: bool  # the song is over: one crash, one chord and no more
    ends: float  # the beat on which this part ends, if that is known


class Sung(Protocol):
    start: int  # a beat on which this take of the voice begins


class Part:
    def __init__(self, name: str, rounds: dict[str, tuple[int, ...]], busier: bool) -> None:
        self.name = name
        self.loop = Loop()
        self.repeat = Repeat(rounds)
        self.first_busier = busier  # the version of a beat that was just chosen
        self.busier = busier
        # Set by voice.py: the takes that were sung in this part, and after how many bars the one
        # that is heard comes again.
        self.sung: list[Sung] = []
        self.sung_bars = 0

    def begin(self, beat: int, style: str) -> None:
        """The round begins with its first bar on this beat. The loop and the voice come along, so
        that each of their notes is over the same chord as when it was played."""
        round = self.repeat.round
        late = (self.loop.start - round.start) % round.beats if round else 0
        for sung in self.sung:
            if self.loop.layers:  # and over the same notes of the loop
                sung.start += beat + late - self.loop.start
            else:
                sung.start = beat + ((sung.start - round.start) % round.beats if round else 0)
        self.loop.beat_starts(beat, late)
        self.repeat.begin(beat, style)

    def restart(self) -> None:
        """The beat begins again, and nobody uses parts. So the chords do not count."""
        for sung in self.sung:
            sung.start = sung.start - self.loop.start if self.loop.layers else 0
        self.loop.beat_starts()

    def pads(self, style: str) -> list[int]:
        """The chords of its round, for the page."""
        round = self.repeat.round
        if not round or not round.own:
            round = ready(self.repeat.rounds[style], 0)
        return [pad for _, pad in sorted(round.pads.items())]


class Parts:
    def __init__(self) -> None:
        self.verse = Part("Verse", READY, busier=False)
        self.chorus = Part("Chorus", READY_CHORUS, busier=True)
        self.both = self.verse, self.chorus
        self.now = self.verse  # the part that is heard
        self.used = False  # before the first press of pad 15, Jam is as it was without parts
        self.change: int | None = None  # the beat on which `next` begins
        self.next: Part | None = None  # None then means that the song is over
        self.place: int | None = None  # in SONG, or -1 while the song waits for its first part
        self._since = 0  # the beat on which `now` began, and what was before
        self._before = self.now

    @property
    def other(self) -> Part:
        return self.chorus if self.now is self.verse else self.verse

    # What plays when

    def at(self, beat: float) -> Part | None:
        """The part on this beat, or None after the last one of the song."""
        if self.change is not None and beat >= self.change:
            return self.next
        return self.now if beat >= self._since else self._before

    def section(self, beat: float, pattern: int) -> Section:
        part, start, ends = self.at(beat), self._since, math.inf
        if beat < self._since:
            ends = self._since
        elif self.change is not None and self.next is not self.now:
            if beat < self.change:
                ends = self.change
            else:
                start = self.change
        fill = ends - BAR <= beat < ends
        return Section(pattern, start, part is not self.verse, fill, part is None, ends)

    def coming(self, home: int) -> int | None:
        """The next pad that will sound, maybe of the next part."""
        pad = self.now.repeat.coming(self.change)
        if pad is None and self.change is not None:
            round = self.next.repeat.round if self.next else None
            return round.sounding(self.change) if round else home
        return pad

    # What the player does. The chords of `now` must repeat, because its round says when it ends

    def turn(self, place: float, style: str) -> None:
        """To the other part when the round is over. Once more: stay here."""
        if self.change is not None:
            self.leave()
            return
        self.change, self.next = self._round_ends(place), self.other
        self._prepare(style)

    def play(self, place: float, style: str) -> None:
        """The whole song. A verse that plays already is its first part."""
        self.leave()
        ends = self._round_ends(place)
        if self.now is self.verse:
            assert self.now.repeat.round
            self.place = 0
            self._plan(ends - self.now.repeat.round.beats, style)
        else:
            self.place, self.change, self.next = -1, ends, self.verse
            self._prepare(style)

    def leave(self) -> None:
        """Stays in this part."""
        self.place = self.change = self.next = None

    def choose(self, part: Part) -> None:
        """At once, while nothing plays."""
        self.leave()
        self.now, self._since = part, 0

    # Time

    def follow(self, place: float, style: str) -> bool:
        """Goes on to the part that is heard now. True when it changed."""
        changed = False
        while self.change is not None and place >= self.change:
            beat = self.change
            if self.next is None:  # the last chord rings, and nothing is recorded any more
                self.now.loop.beat_ends(beat)
                break
            changed = True
            old, self.now = self.now, self.next
            self.change = self.next = None
            if self.now is not old:
                old.loop.hand_over(self.now.loop, beat)
                old.repeat.stop()
                self.now.repeat.on = True
                self._before, self._since = old, beat
            if self.place is not None:
                self.place += 1
                self._plan(beat, style)
        return changed

    def ending(self, place: float) -> bool:
        """Whether the song has reached its last chord."""
        return self.change is not None and self.next is None and place >= self.change

    def over(self, place: float) -> bool:
        """Whether the last chord of the song has had its bar."""
        return self.ending(place - BAR)

    def beat_starts(self, style: str) -> None:
        self._since = 0
        self.now.begin(0, style)

    def new_style(self, place: float, style: str) -> None:
        """After `now` has its new round: a ready-made one began again, maybe with another length."""
        if self.change is None or place >= self.change:
            return
        round = self.now.repeat.round
        if round and not round.own:
            if self.place is not None and self.place >= 0:
                self._plan(round.start, style)
                return
            self.change = self._round_ends(place)
        self._prepare(style)

    # Inside

    def _round_ends(self, place: float) -> int:
        round = self.now.repeat.round
        assert round
        times = max(1, math.floor((place + NOTICE - round.start) / round.beats) + 1)
        return round.start + times * round.beats

    def _plan(self, start: int, style: str) -> None:
        """What follows on the part of the song that begins on this beat."""
        assert self.place is not None and self.now.repeat.round
        once = self.now.repeat.round.beats
        times = math.ceil(max(LEAST_BARS, self.now.loop.bars, self.now.sung_bars) * BAR / once)
        self.change, self.next = start + times * once, None
        if self.place + 1 < len(SONG):
            name = SONG[self.place + 1]
            self.next = next(part for part in self.both if part.name == name)
        self._prepare(style)

    def _prepare(self, style: str) -> None:
        if self.next and self.next is not self.now and self.change is not None:
            self.next.begin(self.change, style)
