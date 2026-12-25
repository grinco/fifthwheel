"""The view Effects, which lies over any mode: one effect at a time. Pure logic."""

from .device import Click, DialAt, DialTurn, Event, Pad
from .equaliser import Equaliser
from .memory import Saved
from .modes import Mode
from .pads import PadState

PAD_ALL = 7  # not 8, which a second press on the menu's pad would hit


def _word(effect: Equaliser) -> str:
    if effect.failed:
        return "does not work"
    return "starts" if effect.state == "Starting" else "on"


class Effects:
    name = "Effects"
    menu_pad = 8

    def __init__(self) -> None:
        self.all_on = True  # the master switch. Off keeps every setting
        self.equaliser = Equaliser()
        self._effects = [self.equaliser]

    def active(self, name: str) -> bool:
        """Whether this effect may change the sound now. Every effect asks this, and nothing else."""
        return self.all_on and any(e.on for e in self._effects if e.name == name)

    def words(self) -> str:
        """For the top of the page, in every mode."""
        return ", ".join(f"{e.name} {_word(e)}" for e in self._effects if self.active(e.name))

    def fits(self, _mode: Mode) -> bool:
        return True

    def handle(self, event: Event, now: float) -> bool:
        match event:
            case Pad(number, down) if number == PAD_ALL:
                self.all_on ^= down
                return True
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
        return {"all": self.all_on, "equaliser": self.equaliser.settings()}

    def restore(self, saved: Saved) -> None:
        self.all_on = saved.get("all", lambda value: isinstance(value, bool), True)
        self.equaliser.restore(saved.part("equaliser"))

    def pads(self) -> dict[int, PadState]:
        dark = {number: PadState("off", "", "") for number in range(2, 9)}
        every = ("white", "All effects", "On") if self.all_on else ("cyan", "All effects", "Off")
        return dark | {PAD_ALL: PadState(*every)} | self.equaliser.pads(self.all_on)

    def view(self) -> dict[str, object]:
        return {"all_on": self.all_on, **self.equaliser.view(), "dials": self.equaliser.dial_view()}
