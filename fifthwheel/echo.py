"""The echo of the keys: which softer notes follow a key, and when. No sound here."""

from dataclasses import dataclass, field

FIRST = 0.55  # how hard the first repeat is struck at most, compared with the key
NEXT = 0.75  # each one after it, compared with the one before
MOST_TIMES = 4
MOST_COMING = 80  # repeats still to come. Above that, a key gets none, or voices run out
SOFTEST = 4  # nobody hears a repeat that is struck more softly
LOUDER_DB = 0.8  # what a full echo adds, so the keys are turned down by it

Note = tuple[int, int, int]  # when, which repeat (from 0), and how hard it is struck


@dataclass
class Echo:
    """The keys that are held keep the repeats they got, also when a dial or the tempo turns."""

    amount: float = 0.0
    times: int = 3
    beats: float = 0.5
    _coming: list[int] = field(default_factory=list)  # when each repeat is due
    _held: dict[int, tuple[int, list[int]]] = field(default_factory=dict)

    def press(self, key: int, at: int, velocity: int, bpm: int) -> list[Note]:
        delay = self.beats * 60000 / bpm
        repeats = [
            (at + round((i + 1) * delay), i, round(velocity * self.amount * FIRST * NEXT**i))
            for i in range(self.times)
        ]
        repeats = [repeat for repeat in repeats if repeat[2] >= SOFTEST]
        self._coming = [when for when in self._coming if when > at]
        if len(self._coming) + len(repeats) > MOST_COMING:
            return []
        self._coming += [when for when, _, _ in repeats]
        if repeats:
            self._held[key] = at, [when - at for when, _, _ in repeats]
        return repeats

    def let_go(self, key: int, at: int) -> list[tuple[int, int]]:
        """When each repeat of this key ends. Never at its start, or it would sound for ever."""
        struck, delays = self._held.pop(key, (0, []))
        return [(max(at - 1, struck + 1) + delay, i) for i, delay in enumerate(delays)]

    def forget(self) -> None:
        self._held.clear()
        self._coming.clear()
