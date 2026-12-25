"""The effect Tuning: which input the voice comes from, and which notes it is pulled to. Pure logic."""

from collections.abc import Sequence

from . import music
from .device import DialAt, DialTurn, Event, Pad
from .dial import Dial
from .inputs import Input
from .memory import Saved, is_number
from .pads import PadState
from .styles import MAJOR_PENTATONIC, Style

KEY, CHORD, MELODY, ONE = "Key", "Chord", "Melody", "One note"
CHOICES = (KEY, CHORD, MELODY, ONE)
TICKS = 4  # of dial 1, for one step in the list of inputs
OFF = "Off"
# Name, notes and how much like a robot. By how they sound, for pads 9-14.
READY = {
    9: ("Natural", KEY, 0.0), 10: ("In tune", KEY, 0.3), 11: ("Robot", KEY, 1.0),
    12: ("With the chords", CHORD, 0.3), 13: ("My melody", MELODY, 0.3),
    14: ("One-note robot", ONE, 1.0),
}  # fmt: skip
# On the line of fifths from the home note. The safe notes of a style and the notes of its chords
# are these seven together. In Blues and Country they would be 11 and 10, and with so many no wrong
# note is far from one of them. Blues has the notes that Benward and Saker name for it, the major
# scale with the third and the seventh lower, as in the Dorian mode. Country has the major scale.
DORIAN = (0, 2, -3, -1, 1, 3, -2)
MAJOR = (*MAJOR_PENTATONIC, -1, 5)
SUNG = {"Blues": DORIAN, "Country": MAJOR}


def key_notes(style: Style, home: int) -> set[int]:
    """The seven pitch classes that a voice may have in this key."""
    tonic = style.tonic(home)
    if own := SUNG.get(style.name):
        return {music.pitch_class(tonic + step) for step in own}
    safe = {music.pitch_class(note) for note in style.scale_notes(home)}
    return safe.union(*(chord.pitch_classes() for chord in style.chords(home)))


class Tuning:
    name, pad = "Tuning", 2

    def __init__(self) -> None:
        self.on = False
        self.inputs: list[Input] = []  # as the desktop last said
        self.chosen = ""  # the name of one of them. Never remembered
        self.dials = {
            2: Dial("Notes", 0.0, 0, len(CHOICES) - 1),
            3: Dial("Robot", 0.3),
            4: Dial("Start", 0.5, -100, 100),
        }
        self.note: int | None = None  # the last key pressed while "One note" was chosen
        self.message = ""  # what became of the last take
        self._ticks = 0

    @property
    def input(self) -> Input | None:
        return next((one for one in self.inputs if one.name == self.chosen), None)

    @property
    def choice(self) -> str:
        return CHOICES[self.dials[2].number]

    @property
    def robot(self) -> float:
        return round(self.dials[3].value, 2)

    @property
    def later_ms(self) -> int:
        return self.dials[4].number

    def found(self, inputs: Sequence[Input]) -> None:
        """An input that went away is not chosen again when it comes back."""
        self.inputs = list(inputs)
        if not self.input:
            self.chosen = ""

    def handle(self, event: Event, now: float) -> None:
        match event:
            case Pad(self.pad, True):
                self.on = not self.on
            case Pad(number, True) if number in READY:
                _, choice, robot = READY[number]
                self.dials[2].set(CHOICES.index(choice))
                self.dials[3].value = robot
            case DialTurn(1, ticks):
                self._choose_input(ticks)
            case DialAt(number, position) if number in self.dials:
                dial = self.dials[number]
                dial.value = dial.follow(position)

    def _choose_input(self, ticks: int) -> None:
        if ticks * self._ticks < 0:
            self._ticks = 0
        self._ticks += ticks
        steps = int(self._ticks / TICKS)
        self._ticks -= steps * TICKS
        names = ["", *(one.name for one in self.inputs)]
        at = names.index(self.chosen) if self.chosen in names else 0
        before, self.chosen = self.chosen, names[max(0, min(len(names) - 1, at + steps))]
        if self.chosen and not before:
            self.on, self.message = True, ""  # who chooses an input wants to hear this effect

    def key(self, note: int) -> None:
        if self.choice == ONE:
            self.note = note

    def tick(self, now: float) -> bool:
        return False

    def close(self) -> None:
        self._ticks = 0
        for dial in self.dials.values():
            dial.position = None

    # Between two starts

    def settings(self) -> dict[str, object]:
        """Not the input, and not that it is on, which comes with the input."""
        return {"notes": self.choice, "robot": self.robot, "start": self.later_ms}

    def restore(self, saved: Saved) -> None:
        self.dials[2].set(CHOICES.index(saved.get("notes", CHOICES.__contains__, KEY)))
        self.dials[3].value = saved.get("robot", lambda value: is_number(value, 0, 1), 0.3)
        self.dials[4].set(saved.get("start", lambda value: is_number(value, -100, 100), 0))

    # State

    def pads(self, all_on: bool = True) -> dict[int, PadState]:
        look = ("white", self.name, "On") if self.on else ("cyan", self.name, "Off")
        if self.on and not all_on:
            look = ("yellow", self.name, "On, but all are off")
        pads = {n: PadState("off", "", "") for n in range(9, 17)} | {self.pad: PadState(*look)}
        for number, (name, choice, robot) in READY.items():
            chosen = (self.choice, self.robot) == (choice, robot)
            role, colour = ("Chosen", "white") if chosen else ("Ready-made", "blue")
            pads[number] = PadState(colour, role, name)
        return pads

    def dial_view(self) -> list[dict[str, object]]:
        names = ["", *(one.name for one in self.inputs)]
        place = names.index(self.chosen) / max(1, len(names) - 1) if self.chosen else 0.0
        # The whole name is in the list above, and has no room here.
        chosen = f"{names.index(self.chosen)} of {len(self.inputs)}" if self.chosen else OFF
        late = self.later_ms
        start = f"{abs(late)} ms {'later' if late > 0 else 'earlier'}" if late else "As sung"
        texts = {2: self.choice, 3: _robot_words(self.robot), 4: start}
        return [
            {"number": 1, "label": "Input", "value": place, "text": chosen},
            *(
                {"number": n, "label": dial.label, "value": dial.value, "text": texts[n]}
                for n, dial in self.dials.items()
            ),
            *(
                {"number": n, "label": "Free", "value": 0.0, "text": "Not used"}
                for n in range(5, 9)
            ),
        ]

    def view(self) -> dict[str, object]:
        about = {
            KEY: "Each note you sing goes to the nearest note of the key.",
            CHORD: "Each note you sing goes to the nearest note of the chord that plays.",
            MELODY: "The voice gets the notes of your loop. Where the loop is silent, those of the key.",
            ONE: "Everything you sing becomes one note: the last key you press.",
        }[self.choice]
        if self.chosen:
            next_step = "Use headphones, or the microphone also hears the music. Then open Tracks and press pad 13."
        elif self.inputs:
            next_step = "Turn dial 1 to choose the microphone or instrument to record."
        else:
            next_step = "No microphone was found. Plug one in."
        return {
            "effect": self.name,
            "on": self.on,
            "pad": self.pad,
            "curve_name": f"Notes: {self.choice}",
            "input": self.chosen or OFF,
            "inputs": [one.name for one in self.inputs],
            "about": about,
            "next": next_step,
            "message": self.message,
        }


def _robot_words(robot: float) -> str:
    kind = "Natural" if robot < 0.2 else "In tune" if robot < 0.7 else "Robot"
    return f"{kind} {round(100 * robot)}%"
