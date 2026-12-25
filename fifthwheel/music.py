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


def spell(pos: int) -> int:
    """The same note with a name people use: B for C flat, and never a double flat."""
    return pos + 12 if pos < -5 else pos


# What the ending of a chord name means, in half steps above the root.
KINDS = {
    "": (0, 4, 7), "m": (0, 3, 7), "5": (0, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10),
    "maj7": (0, 4, 7, 11), "9": (0, 4, 7, 10, 2),
}  # fmt: skip


@dataclass(frozen=True)
class Chord:
    root: int  # position on the line of fifths
    kind: str = ""

    @property
    def name(self) -> str:
        return name(self.root) + self.kind

    @property
    def minor(self) -> bool:
        return self.kind in ("m", "m7")

    def same_sound(self, other: "Chord | None") -> bool:
        """True for the same chord even when spelled differently, such as F sharp and G flat."""
        return (
            other is not None
            and self.kind == other.kind
            and pitch_class(self.root) == pitch_class(other.root)
        )

    def pitch_classes(self) -> list[int]:
        return [(pitch_class(self.root) + step) % 12 for step in KINDS[self.kind]]

    def notes(self, richness: int, home: int) -> list[int]:
        """Pitch classes for bare (0), full (1) or seventh (2) chords in the home key."""
        notes = self.pitch_classes()
        root = notes[0]
        if richness == 0:
            return [root, (root + 7) % 12]
        if richness == 2 and self.kind in ("", "m"):
            dominant = self.root == home + 1
            notes.append((root + (10 if self.minor or dominant else 11)) % 12)
        return notes


BASS_LOW = 36
UPPER_LOW, UPPER_HIGH = 52, 76
FIRST_CENTRE = 62


def voicing(pitch_classes: list[int], previous: list[int]) -> list[int]:
    """A bass root plus the inversion closest to the previous chord's upper notes."""
    bass = BASS_LOW + (pitch_classes[0] - BASS_LOW) % 12
    if len(pitch_classes) > 4:
        pitch_classes = pitch_classes[1:]  # the bass has the root already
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
    return [bass, *best]


OPEN_SHAPES = (1, 2, 3, 4, 5)  # C G D A E

# Low E string first; x is not played.
SHAPES = {
    "F": "133211", "C": "x32010", "G": "320003", "D": "xx0232", "A": "x02220", "E": "022100",
    "B": "x24442", "Dm": "xx0231", "Am": "x02210", "Em": "022000", "Bm": "x24432",
    "F♯m": "244222", "C♯m": "x46654", "G♯m": "466444",
    "C7": "x32310", "G7": "320001", "D7": "xx0212", "A7": "x02020", "E7": "020100", "B7": "x21202",
    "F♯7": "242322",
}  # fmt: skip

# Shapes that move along the neck, as frets above the root's fret. The root is on the low E
# string in the first and on the A string in the second.
MOVABLE = {
    "": ("022100", "x02220"), "m": ("022000", "x02210"), "5": ("022xxx", "x022xx"),
    "7": ("020100", "x02020"), "m7": ("020000", "x02010"), "maj7": ("0x110x", "x02120"),
    "9": ("020102", "x21222"),
}  # fmt: skip
LOW_E, LOW_A = 4, 9


def capo(home: int) -> tuple[int, int]:
    """The lowest capo fret and the open key shape (as a position) to play there."""
    return min(((pitch_class(home) - pitch_class(s)) % 12, s) for s in OPEN_SHAPES)


def guitar_shape(chord: Chord, home: int) -> str:
    """The name of the shape that sounds as this chord with the capo on."""
    _, open_key = capo(home)
    return Chord(open_key + chord.root - home, chord.kind).name


def movable_shape(chord: Chord) -> str:
    """The frets of the shape closest to the head of the guitar, without a capo."""
    root = pitch_class(chord.root)
    choices = []
    for shape, string, root_at in zip(MOVABLE[chord.kind], (LOW_E, LOW_A), (0, 1), strict=True):
        # In one shape the root is not the lowest fret.
        up = (root - string) % 12 - int(shape[root_at])
        if up >= 0:
            choices.append((up, "".join(f if f == "x" else str(int(f) + up) for f in shape)))
    return min(choices)[1]


def easy_shape(chord: Chord) -> str:
    """The frets of the open shape, or of one that can move, without a capo."""
    return SHAPES.get(chord.name) or movable_shape(chord)


def bass_shape(chord: Chord) -> tuple[str, list[str]]:
    """Frets for the root and fifth on a four-string bass, low E first, and their names."""
    root = pitch_class(chord.root)
    on_e, on_a = (root - LOW_E) % 12, (root - LOW_A) % 12
    frets = f"{on_e}{on_e + 2}xx" if on_e <= on_a else f"x{on_a}{on_a + 2}x"
    return frets, [name(chord.root), name(spell(chord.root + 1))]
