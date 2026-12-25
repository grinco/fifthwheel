"""Chords that repeat by themselves: which round, and which pad on which beat. Pure logic.

Beats count from the first bar of the drums. A round holds pads and no chords, so that it follows
the key.
"""

import math
from dataclasses import dataclass, replace

from .beats import BAR

MOST_BARS = 16
LENGTHS = (1, 2, 4, 8, 12, 16)  # bars of a usual round
LONGEST_LAST = 4 * BAR  # beats the last chord may take after the round was asked for

# A round for each style, one pad a bar. The sources are in the design, section 4.
READY = {
    "Folk": (2, 3, 5, 1),
    "Rock": (2, 4, 1, 1),
    "Blues": (2, 2, 2, 2, 1, 1, 2, 2, 3, 1, 2, 3),
    "Country": (2, 1, 2, 3),
    "Funk": (2, 1),
    "Jazz": (1, 2, 3, 3),
}
# And for the chorus.
READY_CHORUS = {
    "Folk": (1, 2, 3, 5),
    "Rock": (6, 4, 2, 2),
    "Blues": (1, 1, 2, 2, 3, 1, 2, 3),
    "Country": (1, 2, 3, 2),
    "Funk": (5, 6, 2, 2),
    "Jazz": (3, 4, 1, 2),
}


@dataclass(frozen=True)
class Round:
    start: int  # the beat it began on, always the first of a bar
    beats: int
    pads: dict[int, int]  # the pad that starts on a beat of the round
    own: bool = True  # played by the player, not ready-made

    def starts(self, beat: int) -> int | None:
        return self.pads.get((beat - self.start) % self.beats)

    def sounding(self, beat: int) -> int:
        """The pad that sounds then. Before its first chord, a round still has its last."""
        return next(pad for back in range(self.beats) if (pad := self.starts(beat - back)))


def ready(pads: tuple[int, ...], start: int) -> Round:
    return Round(start, len(pads) * BAR, {i * BAR: pad for i, pad in enumerate(pads)}, own=False)


def played(chords: dict[int, int], place: float) -> Round:
    """The round in these pads, each on its beat, when it is asked for at `place`."""
    beats = sorted(chords)
    last = beats[-1]
    first = beats[0] // BAR * BAR

    def part(start: int, bars: int) -> dict[int, int]:
        return {b - start: chords[b] for b in beats if start <= b < start + bars * BAR}

    def cut(start: int, bars: int) -> Round:
        return Round(start, bars * BAR, part(start, bars))

    # The same twice. The last bars may still be to come, if the last chord rings through them.
    for bars in reversed(LENGTHS[:-1]):
        for end in range(last // BAR + 1, last // BAR + bars + 1):
            start = (end - bars) * BAR
            again = part(start, bars)
            # One chord alone is no round yet: the last chord often lasts for some bars.
            if (
                start - bars * BAR >= first
                and again == part(start - bars * BAR, bars)
                and len(set(again.values())) > 1
            ):
                return cut(start, bars)

    # It has begun again, but is not yet through for the second time.
    for bars in reversed(LENGTHS[:-1]):
        length = bars * BAR
        if last >= first + length:
            once = cut(first, bars)
            if once.pads and all(
                once.starts(b) == chords.get(b)
                # A sticky chord that still rings is not pressed again.
                or (b not in chords and once.starts(b) == chords[max(c for c in beats if c < b)])
                for b in range(first + length, last + 1)
            ):
                return once

    # Played once. The last chord lasts as long as the one before it, or until now if that makes
    # a usual length.
    gap = min(last - beats[-2], LONGEST_LAST) if len(beats) > 1 else 1
    least = max(last // BAR + 1, math.ceil((last + gap) / BAR)) - first // BAR
    most = max(least, math.floor(place / BAR) + 1 - first // BAR)
    bars = next((n for n in LENGTHS if least <= n <= most), least)
    if bars <= MOST_BARS:
        return cut(first, bars)
    start = first + (bars - MOST_BARS) * BAR
    whole = cut(start, MOST_BARS)
    before = chords[max(b for b in beats if b <= start)]  # it may ring on into the first bar
    return Round(start, whole.beats, {0: before} | whole.pads)


class Repeat:
    def __init__(self, rounds: dict[str, tuple[int, ...]] = READY) -> None:
        self.on = False
        self.rounds = rounds  # the ready-made ones
        self.round: Round | None = None  # kept after a stop, to go on with
        self._chords: dict[int, int] = {}  # beat and pad of what was played since
        self._waiting = False  # nothing of the round has sounded yet, so begin on the next beat
        self._heard = 0  # the last beat with a chord of the round

    def note(self, pad: int, place: float) -> None:
        """The player started a chord over the beat."""
        self._chords[max(0, math.floor(place + 0.5))] = pad

    def start(self, place: float, style: str, ringing: int | None) -> None:
        """`place` is below 0 when the drums are about to start, and `ringing` is a pad."""
        self.on = True
        # One chord after a round was maybe only a touch, so that round goes on.
        if self._chords and (not self.round or len(set(self._chords.values())) > 1):
            self.round = played(self._chords, place)
        self._chords.clear()
        if not self.round or not self.round.own:
            self.start_ready(place, style)
            return
        self._heard = math.floor(place)
        self._waiting = self.round.sounding(self._heard) != ringing

    def start_ready(self, place: float, style: str) -> None:
        """Begins the round of this style with the next bar."""
        self.round = ready(self.rounds[style], (math.floor(place / BAR) + 1) * BAR)
        self._waiting, self._heard = True, self.round.start - 1

    def begin(self, start: int, style: str) -> None:
        """The round begins with its first bar on this beat."""
        self._chords.clear()
        if self.round and self.round.own:
            self.round = replace(self.round, start=start)
            self._waiting, self._heard = True, start - 1
        else:
            self.start_ready(start - 1, style)

    def stop(self) -> None:
        self.on = False

    def forget(self, keep: bool = False) -> None:
        """For another beat: its bars are not those of the last one. `keep` is for the round."""
        self.on, self.round = False, self.round if keep else None
        self._chords.clear()

    def pad(self, beat: int) -> int | None:
        """The pad that starts on this beat."""
        if not self.round or (not self.round.own and beat < self.round.start):
            return None
        return self.round.sounding(beat) if self._waiting else self.round.starts(beat)

    def heard(self, beat: int) -> None:
        self._waiting, self._heard = False, beat

    def coming(self, end: int | None = None) -> int | None:
        """The next pad before this beat that differs from the one that sounds, if there is any."""
        assert self.round
        if self._waiting:
            return self.round.sounding(self._heard + 1)
        now = self.round.sounding(self._heard)
        last = self._heard + self.round.beats
        beats = range(self._heard + 1, last if end is None else min(last, end))
        pads = (self.round.sounding(beat) for beat in beats)
        return next((pad for pad in pads if pad != now), None)
