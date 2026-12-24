"""Chords, safe notes and guitar shapes. Pure logic.

Notes are positions on the line of fifths: F=0, C=1, G=2, D=3 and so on, with flats below
zero. Positions keep spelling right, for example G flat in D flat but F sharp in D.
"""

from dataclasses import dataclass

LETTERS = "FCGDAEB"
HOME_MIN, HOME_MAX = -4, 7  # D flat to F sharp


def name(pos: int) -> str:
    octave, letter = divmod(pos, 7)
    return LETTERS[letter] + ("♯" * octave if octave > 0 else "♭" * -octave)


def pitch_class(pos: int) -> int:
    return (pos - 1) * 7 % 12


def wrap(home: int) -> int:
    return (home - HOME_MIN) % 12 + HOME_MIN


@dataclass(frozen=True)
class Chord:
    root: int  # position on the line of fifths
    minor: bool

    @property
    def name(self) -> str:
        return name(self.root) + ("m" if self.minor else "")

    def same_sound(self, other: "Chord | None") -> bool:
        """True for the same chord even when spelled differently, such as F sharp and G flat."""
        return (
            other is not None
            and self.minor == other.minor
            and pitch_class(self.root) == pitch_class(other.root)
        )

    def triad(self) -> list[int]:
        root = pitch_class(self.root)
        return [root, (root + (3 if self.minor else 4)) % 12, (root + 7) % 12]

    def notes(self, richness: int, home: int) -> list[int]:
        """Pitch classes for bare (0), full (1) or seventh (2) chords in the home key."""
        root, third, fifth = self.triad()
        if richness == 0:
            return [root, fifth]
        if richness == 1:
            return [root, third, fifth]
        dominant = self.root == home + 1
        seventh = (root + (10 if self.minor or dominant else 11)) % 12
        return [root, third, fifth, seventh]


def chords(home: int) -> list[Chord]:
    """IV, I, V, ii, vi, iii: six neighbours on the wheel."""
    return [Chord(home - 1 + i, minor=i > 2) for i in range(6)]


def safe_notes(home: int) -> dict[int, str]:
    """The major pentatonic as pitch class to name."""
    return {pitch_class(home + i): name(home + i) for i in range(5)}


def scale_names(home: int) -> list[str]:
    return [name(home + i) for i in (0, 2, 4, 1, 3)]


BASS_LOW = 36
UPPER_LOW, UPPER_HIGH = 52, 76
FIRST_CENTRE = 62


def voicing(pitch_classes: list[int], previous: list[int]) -> list[int]:
    """A bass root plus the inversion closest to the previous chord's upper notes."""
    centre = sum(previous[1:]) / len(previous[1:]) if len(previous) > 1 else FIRST_CENTRE
    candidates = []
    for turn in range(len(pitch_classes)):
        order = pitch_classes[turn:] + pitch_classes[:turn]
        first = UPPER_LOW + (order[0] - UPPER_LOW) % 12
        for start in range(first, UPPER_HIGH + 1, 12):
            notes = [start]
            for pc in order[1:]:
                notes.append(notes[-1] + ((pc - notes[-1]) % 12 or 12))
            if notes[-1] <= UPPER_HIGH:
                candidates.append(notes)
    best = min(candidates, key=lambda n: (abs(sum(n) / len(n) - centre), n))
    return [BASS_LOW + (pitch_classes[0] - BASS_LOW) % 12, *best]


OPEN_SHAPES = (1, 2, 3, 4, 5)  # C G D A E

# Low E string first; x is not played.
SHAPES = {
    "F": "133211", "C": "x32010", "G": "320003", "D": "xx0232", "A": "x02220", "E": "022100",
    "B": "x24442", "Dm": "xx0231", "Am": "x02210", "Em": "022000", "Bm": "x24432",
    "F♯m": "244222", "C♯m": "x46654", "G♯m": "466444",
}  # fmt: skip


def capo(home: int) -> tuple[int, int]:
    """The lowest capo fret and the open key shape (as a position) to play there."""
    return min(((pitch_class(home) - pitch_class(s)) % 12, s) for s in OPEN_SHAPES)


def guitar_shape(chord: Chord, home: int) -> str:
    """The name of the shape that sounds as this chord with the capo on."""
    _, open_key = capo(home)
    return Chord(open_key + chord.root - home, chord.minor).name
