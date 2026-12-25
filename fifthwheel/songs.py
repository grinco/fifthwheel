"""The songs of Lessons: titles, artists and chords. No words or tunes.

Section "Lessons" of docs/hld.md says where the chords come from. The keys and tempos are chosen to be easy,
so they are not always those of the record.
"""

from dataclasses import dataclass

from .music import LETTERS, Chord


@dataclass(frozen=True)
class Song:
    title: str
    artist: str
    key: str  # written as a chord, such as G or Em
    bpm: int
    line: str  # one round: each name is one press, and lasts `beats`
    beats: int = 4

    @property
    def name(self) -> tuple[str, str]:
        """Title and artist tell songs apart, in any capitals."""
        return self.title.casefold(), self.artist.casefold()

    @property
    def home(self) -> int:
        """The root of the key. Its chord is home, also as a power chord."""
        return chord(self.key).root

    @property
    def round(self) -> list[Chord]:
        return [chord(name) for name in self.line.split()]

    @property
    def chords(self) -> list[Chord]:
        """Each chord once, in the order they come up. These are on pads 1-6."""
        return list(dict.fromkeys(self.round))


def chord(name: str) -> Chord:
    """For names such as G, Am, F#5 and Bb5, also with the signs ♯ and ♭ as on the page."""
    sharps = {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(name[1:2], 0)
    return Chord(LETTERS.index(name[0]) + 7 * sharps, name[2 if sharps else 1 :])


# Easiest first: fewer chords, then slower changes, then power chords on black keys.
SONGS = (
    Song("A Horse with No Name", "America", "Em", 100, "Em D Em D Em D Em D"),
    Song("Riptide", "Vance Joy", "Am", 80, "Am G C C Am G C C"),
    Song(
        "When the Saints", "Traditional", "G", 90,
        "G G G G G G D D G G C C G D G G",
    ),
    Song("Three Little Birds", "Bob Marley", "A", 74, "A E A D A E D A"),
    Song("Knockin' on Heaven's Door", "Bob Dylan", "G", 68, "G D Am Am G D C C"),
    Song("Stand by Me", "Ben E. King", "G", 90, "G G Em Em C D G G"),
    Song("Zombie", "The Cranberries", "Em", 80, "Em C G D Em C G D"),
    Song("Brown Eyed Girl", "Van Morrison", "G", 90, "G C G D G C G D"),
    Song("Take Me Home, Country Roads", "John Denver", "G", 80, "G D Em C G D C G"),
    Song("With or Without You", "U2", "D", 90, "D A Bm G D A Bm G"),
    Song("Wish You Were Here", "Pink Floyd", "G", 60, "C D Am G D C Am G"),
    Song("Creep", "Radiohead", "G", 90, "G G B B C C Cm Cm"),
    Song("Sweet Home Alabama", "Lynyrd Skynyrd", "G", 70, "D C G G D C G G", beats=2),
    Song("Let It Be", "The Beatles", "C", 60, "C G Am F C G F C", beats=2),
    Song("No Woman, No Cry", "Bob Marley", "C", 70, "C G Am F C F C G", beats=2),
    Song("Boulevard of Broken Dreams", "Green Day", "Em", 80, "Em G D A Em G D A", beats=2),
    Song(
        "Enter Sandman", "Metallica", "Em", 100,
        "F#5 B5 F#5 B5 F#5 B5 E5 E5 F#5 B5 E5 E5 E5 E5 E5 E5", beats=2,
    ),
    Song(
        "Smells Like Teen Spirit", "Nirvana", "Fm", 90,
        "F5 Bb5 Ab5 Db5 F5 Bb5 Ab5 Db5", beats=2,
    ),
)  # fmt: skip
