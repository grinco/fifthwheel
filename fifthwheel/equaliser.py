"""The equaliser: eight bands, their curve and the ready-made ones. Pure logic."""

import cmath
import math

from .device import DialAt, DialTurn, Event, Pad
from .dial import Dial
from .memory import Saved, is_number
from .pads import PadState

# What a beginner hears in each band, and its middle in Hz.
BANDS = [
    ("Deep bass", 60), ("Bass", 130), ("Warmth", 280), ("Body", 600),
    ("Middle", 1300), ("Clarity", 2800), ("Bite", 6000), ("Air", 13000),
]  # fmt: skip
Q = 1.4  # how narrow a band is: one octave, as on most graphic equalisers
MOST = 12.0  # dB, louder or softer
STEP = 0.5  # dB
CATCH = 0.06  # of a dial's way, on both sides of its middle: no change
TICK = 0.02  # of its way, for one tick of dial 1
HOLD_SECONDS = 0.5  # to save a curve. A tap uses it
CURVES: dict[int, tuple[str, list[float]]] = {
    9: ("Flat", [0] * 8),
    10: ("More bass", [6, 5, 2, 0, 0, 0, 0, 0]),
    11: ("Less bass", [-9, -6, -3, 0, 0, 0, 0, 0]),
    12: ("Clear voices", [-6, -4, -2, 0, 3, 4, 2, 0]),
    13: ("Softer highs", [0, 0, 0, 0, 0, -2, -5, -7]),
    14: ("Brighter", [0, 0, 0, 0, 0, 2, 4, 5]),
}
YOURS = "Your own"  # the name of a curve that is on no pad
OWN = {15: "My curve 1", 16: "My curve 2"}
SPOTS = [20 * 1000 ** (i / 120) for i in range(121)]  # Hz, evenly spread over what one hears

ENDS = (44100, 10**7)  # sample rates: the lowest for music, and one that no sound card has


def gain_at(place: float) -> float:
    """dB for a place of the dial from 0 to 1."""
    away = abs(place - 0.5) - CATCH
    if away <= 0:
        return 0.0
    gain = round(away / (0.5 - CATCH) * MOST / STEP) * STEP
    return math.copysign(gain, place - 0.5) if gain else 0.0


def place_of(gain: float) -> float:
    if not gain:
        return 0.5
    return 0.5 + math.copysign(CATCH + abs(gain) / MOST * (0.5 - CATCH), gain)


def response(gains: list[float], hertz: float, rate: int = 48000) -> float:
    """dB that all bands together give at this frequency. The same sums as PipeWire's bq_peaking."""
    total = 0.0
    z = cmath.exp(-2j * math.pi * hertz / rate)
    for (_, middle), gain in zip(BANDS, gains, strict=True):
        a = 10 ** (gain / 40)
        turn = 2 * math.pi * middle / rate
        alpha, twice = math.sin(turn) / (2 * Q), 2 * math.cos(turn)
        above = 1 + alpha * a - twice * z + (1 - alpha * a) * z * z
        below = 1 + alpha / a - twice * z + (1 - alpha / a) * z * z
        total += 20 * math.log10(abs(above / below))
    return total


def lowered(gains: list[float]) -> float:
    """dB that everything goes down by, so that no tone comes out louder than it went in.

    Bands next to each other add up, so this can be more than the highest band. The high bands are
    wider at a higher sample rate, so it counts with both ends: 44.1 kHz and no limit at all.
    """
    points = SPOTS + [middle for _, middle in BANDS]
    return max(0.0, *(response(gains, hertz, rate) for hertz in points for rate in ENDS))


class Equaliser:
    name = "Equaliser"

    def __init__(self) -> None:
        self.on = False
        self.state = ""  # "Starting", "On", or in words what went wrong. chain.py keeps it
        self.dials = [Dial(name, 0.5) for name, _ in BANDS]
        self.own: dict[int, list[float]] = {}  # the saved curves, by pad
        self.message = ""
        self._held: tuple[int, float] | None = None  # the pad of an own curve, and since when

    @property
    def gains(self) -> list[float]:
        return [gain_at(dial.value) for dial in self.dials]

    @property
    def failed(self) -> bool:
        return self.state not in ("", "Starting", "On")

    # Events

    def handle(self, event: Event, now: float) -> None:
        self.tick(now)
        match event:
            case Pad(1, True):
                self.on, self.message = not self.on, ""
            case Pad(number, True) if number in CURVES:
                self._use(CURVES[number][1])
            case Pad(number, True) if number in OWN:
                self._held = number, now
            case Pad(number, False) if self._held and self._held[0] == number:
                self._held = None
                if number in self.own:
                    self._use(self.own[number])
                else:
                    self.message = f"Nothing is in {OWN[number]} yet. Hold its pad to save."
            case DialTurn(1, ticks):
                dial = self.dials[0]
                dial.value, self.message = min(1.0, max(0.0, dial.value + ticks * TICK)), ""
            case DialAt(number, position) if number <= len(self.dials):
                dial = self.dials[number - 1]
                dial.value, self.message = dial.follow(position), ""

    def tick(self, now: float) -> bool:
        """Time alone saves a curve, while its pad is held. True when it did."""
        if not self._held or now - self._held[1] < HOLD_SECONDS:
            return False
        number, self._held = self._held[0], None
        self.own[number] = self.gains
        self.message = f"Saved as {OWN[number]}."
        return True

    def close(self) -> None:
        self._held, self.message = None, ""
        for dial in self.dials:
            dial.position = None  # it may be turned while nobody looks here

    def _use(self, gains: list[float]) -> None:
        self.message = ""
        for dial, gain in zip(self.dials, gains, strict=True):
            dial.value = place_of(gain)

    # Between two starts

    def settings(self) -> dict[str, object]:
        own = {OWN[number]: gains for number, gains in sorted(self.own.items())}
        return {"on": self.on, "bands": self.gains, "own": own}

    def restore(self, saved: Saved) -> None:
        def is_curve(value: object) -> bool:
            right = isinstance(value, list) and len(value) == len(BANDS)
            return right and all(is_number(gain, -MOST, MOST) for gain in value)  # type: ignore[attr-defined]

        self.on = saved.get("on", lambda value: isinstance(value, bool), False)
        self._use(saved.get("bands", is_curve, self.gains))
        own = saved.part("own")
        for number, name in OWN.items():
            if curve := own.get(name, is_curve):
                self.own[number] = curve

    # State

    @property
    def curve(self) -> str:
        """The name of the curve, as on its pad."""
        gains = self.gains
        ready = {name: curve for name, curve in CURVES.values()}
        own = {OWN[number]: curve for number, curve in self.own.items()}
        return next((name for name, curve in (ready | own).items() if curve == gains), YOURS)

    def pads(self, all_on: bool = True) -> dict[int, PadState]:
        look = ("white", self.name, "On") if self.on else ("cyan", self.name, "Off")
        if self.on and not all_on:
            look = ("yellow", self.name, "On, but all are off")
        elif self.on and self.failed:
            look = ("yellow", self.name, "Does not work")
        pads = {1: PadState(*look)}
        now = self.curve
        for number, name in ({n: name for n, (name, _) in CURVES.items()} | OWN).items():
            role, colour = "Curve", "blue"
            if number in OWN:
                role = "Hold: save"
                colour = "blue" if number in self.own else "off"
            if name == now:
                role, colour = "Chosen", "white"
            pads[number] = PadState(colour, role, name)
        return pads

    def dial_view(self) -> list[dict[str, object]]:
        return [
            {"number": n, "label": dial.label, "value": dial.value, "text": words(gain)}
            for n, (dial, gain) in enumerate(zip(self.dials, self.gains, strict=True), start=1)
        ]

    def view(self) -> dict[str, object]:
        gains = self.gains
        down = lowered(gains)
        hints = [f"With it, everything is {down:.0f} dB softer, so that nothing gets louder."] * (
            down >= STEP
        )
        if not any(gains):
            hints.append("A dial in its middle changes nothing.")
        elif self.curve == YOURS:
            hints.append("Hold pad 15 or 16 to keep this curve. Pad 9 makes it flat.")
        return {
            "effect": self.name,
            "on": self.on,
            "curve_name": self.curve,
            "state": self.state,
            "failed": self.failed,
            "message": self.message or " ".join(hints),
            "bands": [
                {"name": name, "hertz": hertz_words(hertz), "at": place(hertz), "gain": gain}
                for (name, hertz), gain in zip(BANDS, gains, strict=True)
            ],
            "curve": [[place(hertz), round(response(gains, hertz), 2)] for hertz in SPOTS],
        }


def words(gain: float) -> str:
    return f"{gain:+g}" if gain else "Flat"


def hertz_words(hertz: int) -> str:
    return f"{hertz} Hz" if hertz < 1000 else f"{hertz / 1000:g} kHz"


def place(hertz: float) -> float:
    """From left, 0, to right, 1."""
    return round(math.log(hertz / 20) / math.log(1000), 4)
