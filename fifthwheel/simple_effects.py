"""Reverb, Echo, Even out and Warmth: a few dials and ready-made settings each. Pure logic."""

from collections.abc import Callable

from .device import DialAt, DialTurn, Event, Pad
from .dial import Dial
from .echo import MOST_TIMES
from .memory import Saved, is_number
from .pads import PadState

TICK = 0.02  # of a dial's way, for one tick of dial 1
YOURS = "Your own"  # settings that are on no pad
LENGTHS = {0: ("Half a beat", 0.5), 1: ("Three quarters", 0.75), 2: ("A whole beat", 1.0)}
TIMES = {1: "Once", 2: "Twice"}
VOICE = "The voice is one that you recorded. Without one, its dial changes nothing."
ONLY_VOICE = "It changes only a voice that you recorded. Without one, you hear no change."


def percent(dial: Dial) -> str:
    return f"{dial.number}%"


def size(dial: Dial) -> str:
    return ("Small", "Medium", "Large", "Huge")[min(3, int(dial.value * 4))]


def brightness(dial: Dial) -> str:
    return ("Dark", "Soft", "Bright")[min(2, int(dial.value * 3))]


def times(dial: Dial) -> str:
    return TIMES.get(dial.number, f"{dial.number} times")


def length(dial: Dial) -> str:
    return LENGTHS[dial.number][0]


class Simple:
    """An effect with a dial for each setting, and settings with a name on pads 9 and up."""

    def __init__(
        self, name: str, pad: int, about: str, path: str,
        dials: list[tuple[Dial, Callable[[Dial], str]]], ready: list[tuple[str, list[int]]],
    ) -> None:  # fmt: skip
        self.name, self.pad, self.about, self.path = name, pad, about, path
        self.on = False
        self.dials = [dial for dial, _ in dials]
        self._words = [words for _, words in dials]
        self.ready = dict(enumerate(ready, start=9))
        self._use(ready[0][1])

    @property
    def amounts(self) -> list[float]:
        return [dial.value for dial in self.dials]

    def handle(self, event: Event, _now: float) -> None:
        match event:
            case Pad(self.pad, True):
                self.on = not self.on
            case Pad(number, True) if number in self.ready:
                self._use(self.ready[number][1])
            case DialTurn(1, ticks):
                dial = self.dials[0]
                dial.value = min(1.0, max(0.0, dial.value + ticks * TICK))
            case DialAt(number, position) if number <= len(self.dials):
                dial = self.dials[number - 1]
                dial.value = dial.follow(position)

    def tick(self, _now: float) -> bool:
        return False

    def close(self) -> None:
        for dial in self.dials:
            dial.position = None  # it may be turned while nobody looks here

    def _use(self, numbers: list[int]) -> None:
        for dial, number in zip(self.dials, numbers, strict=True):
            dial.set(number)

    def settings(self) -> dict[str, object]:
        return {"on": self.on, "dials": {dial.label: dial.value for dial in self.dials}}

    def restore(self, saved: Saved) -> None:
        self.on = saved.get("on", lambda value: isinstance(value, bool), False)
        values = saved.part("dials")
        for dial in self.dials:
            dial.value = values.get(dial.label, lambda value: is_number(value, 0, 1), dial.value)

    @property
    def chosen(self) -> str:
        """The name of the settings, as on their pad."""
        now = [dial.number for dial in self.dials]
        return next((name for name, numbers in self.ready.values() if numbers == now), YOURS)

    def pads(self, all_on: bool = True) -> dict[int, PadState]:
        look = ("white", self.name, "On") if self.on else ("cyan", self.name, "Off")
        if self.on and not all_on:
            look = ("yellow", self.name, "On, but all are off")
        pads = {n: PadState("off", "", "") for n in range(9, 17)} | {self.pad: PadState(*look)}
        now = self.chosen
        for number, (name, _) in self.ready.items():
            pads[number] = PadState(*(("white", "Chosen") if name == now else ("blue", "")), name)
        return pads

    def dial_view(self) -> list[dict[str, object]]:
        view: list[dict[str, object]] = [
            {"number": n, "label": dial.label, "value": dial.value, "text": words(dial)}
            for n, (dial, words) in enumerate(zip(self.dials, self._words, strict=True), start=1)
        ]
        return view + [
            {"number": n, "label": "Not used", "value": 0, "text": ""}
            for n in range(len(view) + 1, 9)
        ]

    def view(self) -> dict[str, object]:
        return {
            "effect": self.name,
            "on": self.on,
            "pad": self.pad,
            "curve_name": self.chosen,
            "about": self.about,
            "path": self.path,
            "message": VOICE if self.path != ONLY_VOICE else "",
        }


def reverb() -> Simple:
    return Simple(
        "Reverb", 3, "The sound of a room around the music.",
        "It changes the keys, the chords and a voice. The drums get a little, and the bass nothing extra.",
        [(Dial("Music", 0), percent), (Dial("Voice", 0), percent), (Dial("Size", 0), size),
         (Dial("Tone", 0), brightness)],
        [("Small room", [50, 50, 0, 60]), ("Big room", [50, 50, 45, 50]),
         ("Big hall", [60, 60, 85, 50]), ("Church", [80, 80, 100, 30]),
         ("Bathroom", [90, 90, 10, 100]), ("Far away", [100, 100, 70, 10]),
         ("Just a touch", [25, 30, 40, 50]), ("Only the voice", [0, 60, 60, 50])],
    )  # fmt: skip


def echo() -> Simple:
    return Simple(
        "Echo", 4, "Each note comes again, softer each time, in time with the beat.",
        "It changes the keys and a voice. The chords, drums and bass stay as they are.",
        [(Dial("Keys", 0), percent), (Dial("Voice", 0), percent),
         (Dial("How often", 0, 1, MOST_TIMES), times), (Dial("Length", 0, 0, 2), length)],
        [("Just a touch", [50, 40, 1, 0]), ("One answer", [100, 80, 1, 2]),
         ("Galloping", [80, 50, 3, 1]), ("Canyon", [100, 80, 4, 2]),
         ("Busy", [80, 40, 4, 0]), ("Only the voice", [0, 60, 2, 1])],
    )  # fmt: skip


def even_out() -> Simple:
    return Simple(
        "Even out", 5, "Loud words get softer, and soft ones louder.", ONLY_VOICE,
        [(Dial("Amount", 0), percent)],
        [("Natural", [30]), ("Steady", [60]), ("Like the radio", [100])],
    )  # fmt: skip


def warmth() -> Simple:
    return Simple(
        "Warmth", 6, "A fuller, slightly rough sound, as from old equipment.", ONLY_VOICE,
        [(Dial("Amount", 0), percent)],
        [("Just a touch", [25]), ("Warm", [50]), ("Old tape", [75]), ("Rough", [100])],
    )  # fmt: skip
