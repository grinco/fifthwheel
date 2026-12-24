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
    key: str
    bpm: int
    line: str  # one round: each name is one press, and lasts `beats`
    beats: int = 4

    @property
    def round(self) -> list[Chord]:
        return [chord(name) for name in self.line.split()]

    @property
    def chords(self) -> list[Chord]:
        """Each chord once, in the order they come up. These are on pads 1-6."""
        return list(dict.fromkeys(self.round))


def chord(name: str) -> Chord:
    """For names without sharps and flats, such as G or Am."""
    return Chord(LETTERS.index(name[0]), name[1:])


# Easiest first: fewer chords, then slower changes.
SONGS = (
    Song("Riptide", "Vance Joy", "Am", 80, "Am G C C Am G C C"),
    Song(
        "When the Saints", "Traditional", "G", 90,
        "G G G G G G D D G G C C G D G G",
    ),
    Song("Knockin' on Heaven's Door", "Bob Dylan", "G", 68, "G D Am Am G D C C"),
    Song("Stand by Me", "Ben E. King", "G", 90, "G G Em Em C D G G"),
    Song("Brown Eyed Girl", "Van Morrison", "G", 90, "G C G D G C G D"),
    Song("With or Without You", "U2", "D", 90, "D A Bm G D A Bm G"),
    Song("Sweet Home Alabama", "Lynyrd Skynyrd", "G", 70, "D C G G D C G G", beats=2),
    Song("Let It Be", "The Beatles", "C", 60, "C G Am F C G F C", beats=2),
)  # fmt: skip
