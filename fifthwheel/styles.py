"""The styles of Jam: which chords, safe notes, beats and guitar shapes belong together."""

from dataclasses import dataclass

from .beats import BEATS
from .music import Chord, spell

# Notes of a scale, in steps on the line of fifths from the home note.
MAJOR_PENTATONIC = (0, 2, 4, 1, 3)
MINOR_PENTATONIC = (0, -3, -1, 1, -2)
BLUES_SCALE = (0, -3, -1, -6, 1, -2)
COUNTRY_SCALE = (0, 2, -3, 4, 1, 3)


@dataclass(frozen=True)
class Style:
    name: str
    scale_name: str
    scale: tuple[int, ...]
    pads: tuple[tuple[int, str], ...]  # pads 1-6: steps from the home note, and kind of chord
    beats: tuple[str, str, str, str]  # pads 9-12
    home_pad: int = 2
    capo: bool = False  # open shapes with a capo, or shapes that move along the neck
    flat_side: bool = True  # uses notes left of home on the wheel

    def tonic(self, home: int) -> int:
        """The home note, spelled so that the notes to its left stay readable."""
        return home + 12 if self.flat_side and home < -2 else home

    def chords(self, home: int) -> list[Chord]:
        return [Chord(spell(self.tonic(home) + step), kind) for step, kind in self.pads]

    def scale_notes(self, home: int) -> list[int]:
        return [spell(self.tonic(home) + step) for step in self.scale]

    def pattern(self, beat: int) -> int:
        """The number in BEATS of the beat on pad 9 + `beat`."""
        return [b.name for b in BEATS].index(self.beats[beat])


STYLES = (
    Style(
        "Folk", "major pentatonic", MAJOR_PENTATONIC,
        ((-1, ""), (0, ""), (1, ""), (2, "m"), (3, "m"), (4, "m")),
        ("Slow rock", "Pop", "Ballad", "Driving"), capo=True, flat_side=False,
    ),
    Style(
        "Rock", "minor pentatonic", MINOR_PENTATONIC,
        ((-1, "5"), (0, "5"), (1, "5"), (-2, "5"), (-3, "5"), (-4, "5")),
        ("Driving", "Slow rock", "Pop", "Shuffle"),
    ),
    # The first three are the twelve-bar blues. The others are for a minor blues.
    Style(
        "Blues", "blues scale", BLUES_SCALE,
        ((-1, "7"), (0, "7"), (1, "7"), (0, "m7"), (-1, "m7"), (-4, "7")),
        ("Shuffle", "Slow rock", "Swing", "Ballad"),
    ),
    # II7 leads to V7 and I7 leads to IV, as in "Hey, Good Lookin'".
    Style(
        "Country", "country scale", COUNTRY_SCALE,
        ((-1, ""), (0, ""), (1, "7"), (2, "7"), (3, "m"), (0, "7")),
        ("Train", "Pop", "Shuffle", "Ballad"), capo=True, flat_side=False,
    ),
    Style(
        "Funk", "minor pentatonic", MINOR_PENTATONIC,
        ((-1, "9"), (0, "m7"), (1, "m7"), (2, "m7"), (-3, "maj7"), (-2, "")),
        ("Funk", "Disco", "Slow rock", "Pop"),
    ),
    # ii, V and I side by side.
    Style(
        "Jazz", "major pentatonic", MAJOR_PENTATONIC,
        ((2, "m7"), (1, "7"), (0, "maj7"), (3, "m7"), (-1, "maj7"), (4, "m7")),
        ("Swing", "Ballad", "Shuffle", "Funk"), home_pad=3, flat_side=False,
    ),
)  # fmt: skip
