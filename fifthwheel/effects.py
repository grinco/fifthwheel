"""The view Effects, which lies over any mode: one effect at a time. Pure logic."""

from .device import Click, DialAt, DialTurn, Event, Pad
from .equaliser import Equaliser
from .memory import Saved
from .modes import Mode
from .pads import PadState


class Effects:
    name = "Effects"
    menu_pad = 8

    def __init__(self) -> None:
        self.equaliser = Equaliser()

    def fits(self, _mode: Mode) -> bool:
        return True

    def handle(self, event: Event, now: float) -> bool:
        match event:
            case Pad() | Click(1) | DialTurn(1):
                pass  # also a tap on dial 1, which must not change the mode below
            case DialAt(number) if number <= 8:
                pass
            case _:
                return False
        self.equaliser.handle(event, now)
        return True

    def tick(self, now: float) -> bool:
        return self.equaliser.tick(now)

    def close(self) -> None:
        self.equaliser.close()

    def settings(self) -> dict[str, object]:
        return {"equaliser": self.equaliser.settings()}

    def restore(self, saved: Saved) -> None:
        self.equaliser.restore(saved.part("equaliser"))

    def pads(self) -> dict[int, PadState]:
        dark = {number: PadState("off", "", "") for number in range(2, 9)}
        return dark | self.equaliser.pads()

    def view(self) -> dict[str, object]:
        return {**self.equaliser.view(), "dials": self.equaliser.dial_view()}
