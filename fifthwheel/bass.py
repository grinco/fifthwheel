"""The bass lines of Jam, written as grids: one for each version of each beat. Pure logic.

One group for each beat, as in `beats.py`: 2 letters are eighths, 3 triplets and 4 sixteenths. `|`
stands between two bars. 1 is the root, 3, 5, 6 and 7 are those notes of the chord, 8 is the root
an octave up and f the fifth below the root. `-` holds the note and a dot is a rest.
"""

from dataclasses import dataclass

from .beats import STYLE_BEATS

BASSES = ACOUSTIC, FINGERED = 32, 33  # General MIDI programs, counted from 0
LOWEST = 28  # the low E of a bass. Its highest note is 51, just below the rest of the chord
PAUSES = HOLD, REST = "-", "."


def tones(chord: list[int]) -> dict[str, int]:
    """The note for each letter, from the notes of a chord with its root first."""
    root = LOWEST + (chord[0] - LOWEST) % 12
    steps = {(note - chord[0]) % 12 for note in chord}
    third = 3 if 3 in steps else 4 if 4 in steps else 7  # bare and power chords have none
    seventh = 10 if 10 in steps else 11 if 11 in steps else 12
    # A major sixth would clash in a minor chord, which takes its minor seventh instead.
    sixth = {3: 10, 4: 9, 7: 12}[third]
    low_fifth = root - 5 if root - 5 >= LOWEST else root + 7
    above = {"1": 0, "3": third, "5": 7, "6": sixth, "7": seventh, "8": 12}
    return {letter: root + step for letter, step in above.items()} | {"f": low_fifth}


STRINGS = {"G": 43, "D": 38, "A": 33, "E": 28}  # of a bass, as a tab shows them


def tab(number: int, chord: list[int], first: int, halves: int) -> list[dict[str, object]]:
    """What the line of this beat plays under a chord, as frets on each string for each half beat.

    `first` is the half beat where the chord begins. Only for lines without notes in between.
    """
    line = LINES[number]
    assert line
    rows = {string: [""] * halves for string in STRINGS}
    for half in range(halves):
        for when, letter in line.half(first + half):
            if letter not in PAUSES:
                assert when == 0, "a tab has no place for this note"
                note = tones(chord)[letter]
                string = next(name for name, lowest in STRINGS.items() if note >= lowest)
                rows[string][half] = str(note - STRINGS[string])
    return [{"string": string, "frets": frets} for string, frets in rows.items()]


@dataclass(frozen=True)
class Line:
    program: int
    steps: int  # in one beat
    letters: str

    def half(self, half: int) -> list[tuple[float, str]]:
        """The letters of this half beat, counted from the first bar: when in it, and which."""
        half %= 2 * len(self.letters) // self.steps
        first, end = -(-half * self.steps // 2), -(-(half + 1) * self.steps // 2)
        return [(step * 2 / self.steps - half, self.letters[step]) for step in range(first, end)]


def line(program: int, text: str) -> Line:
    groups = text.replace("|", " ").split()
    return Line(program, len(groups[0]), "".join(groups))


# The simple and the busier version of each beat, in the order of `beats.py`.
STYLE_LINES = {
    "Folk": (ACOUSTIC, (
        ("1--- --.. f--- --..", "1--- --.1 f-f- --.."),  # Brushes
        ("1--- --.. f--- --..", "1--- --1- f-f- --.."),  # Shaker
        ("1--. 1--. f--. f--.", "1--. 1--. f--. f-1-"),  # Stomp
        ("1--- ---- ---- ----", "1--- --1- --f- ----"),  # Ballad
    )),
    "Rock": (FINGERED, (
        ("1- 1- 1- 1-", "1- 1- 1- 1- | 1- 1- 1- 8-"),  # Rock
        ("1.1. 1.1. 1.1. 1.1.", "1.1. 8.1. 1.1. 8.1."),  # Driving
        ("1--- --1- ---- --..", "1--1 --1- ---- --5-"),  # Half-time
        ("1-1- ..1- 1-1- ..1-", "1-1- 5-1- 1-1- 8-5-"),  # Toms
    )),
    "Blues": (FINGERED, (
        ("1-- 3-- 5-- 6-- | 8-- 6-- 5-- 3--", "1-1 3-3 5-5 6-6 | 8-8 6-6 5-5 3-3"),  # Shuffle
        ("1-- --. 5-- --.", "1-- --1 3-- 5--"),  # Slow 12/8
        ("1-. 1-. 5-. 6-.", "1-1 1-1 5-5 6-5"),  # Texas
        ("1- -3 5- --", "1- -3 5- 65"),  # Rumba
    )),
    "Country": (FINGERED, (
        ("1--. .... f--. ....", "1--. 1--. f--. f-1-"),  # Train
        ("1--- --.. f--- --..", "1--- --1- f--- --f-"),  # Two-step
        ("1-- --. f-- --.", "1-- --1 f-- --f"),  # Shuffle
        ("1--- ---- ---- --5-", "1--1 --5- ---- --5-"),  # Ballad
    )),
    "Funk": (FINGERED, (
        ("1.1. .... ..7. 8...", "1.1. ...8 ..71 ..5."),  # Funk
        ("1-1. .... 1--. 5.7.", "1--. ..1. ..7. 8... | 1.1. ...7 8--. ...."),  # Late snare
        ("1.8. 1.8. 1.8. 1.8.", "1.88 1.88 1.88 1.88"),  # Disco
        ("1-- ..1 --. ...", "1-- ..1 ..7 8.5"),  # Half shuffle
    )),
    "Jazz": (ACOUSTIC, (
        ("1-- 3-- 5-- 3--", "1-- 3-- 5-5 7-- | 8-- 7-- 5-- 3-5"),  # Swing
        ("1-- --- 5-- ---", "1-- --1 5-- 3--"),  # Ballad
        ("1- -f f- -1", "1--1 --f- f--f --1-"),  # Bossa
        ("1-- --- f-- ---", "1-- --- f-- --f"),  # Two-feel
    )),
}  # fmt: skip

# By the number of the drum pattern. The beat of Lessons, which comes first, has none.
LINES: tuple[Line | None, ...] = (
    None,
    *(
        line(program, text)
        for program, beats in (STYLE_LINES[style] for style in STYLE_BEATS)
        for versions in beats
        for text in versions
    ),
)
