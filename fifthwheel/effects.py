"""The view Effects, which lies over any mode: one effect at a time. Pure logic."""

from typing import Protocol

from .device import Click, DialAt, DialTurn, Event, Pad
from .equaliser import Equaliser
from .memory import Saved
from .modes import Mode
from .pads import PadState
from .tuning import Tuning

PAD_ALL = 7  # not 8, which a second press on the menu's pad would hit


class Effect(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def on(self) -> bool: ...
    def handle(self, event: Event, now: float) -> None: ...  # its own switch is pad 1 here
    def tick(self, now: float) -> bool: ...
    def close(self) -> None: ...
    def pads(self) -> dict[int, PadState]: ...  # only 9 to 16 are used
    def dial_view(self) -> list[dict[str, object]]: ...
    def view(self) -> dict[str, object]: ...


class Effects:
    name = "Effects"
    menu_pad = 8

    def __init__(self) -> None:
        self.all_on = True  # the master switch. Off keeps every setting
        self.equaliser = Equaliser()
        self.tuning = Tuning()
        self._effects: list[Effect] = [self.equaliser, self.tuning]  # from pad 1 on
        self.chosen: Effect = self.equaliser

    def active(self, name: str) -> bool:
        """Whether this effect may change the sound now. Every effect asks this, and nothing else."""
        return self.all_on and any(e.on for e in self._effects if e.name == name)

    def words(self) -> str:
        """For the top of the page, in every mode."""
        names = [e.name for e in self._effects if self.active(e.name)]
        return f"{', '.join(names)} on" if names else ""

    def fits(self, _mode: Mode) -> bool:
        return True

    def handle(self, event: Event, now: float) -> bool:
        match event:
            case Pad(number, down) if number == PAD_ALL:
                self.all_on ^= down
                return True
            case Pad(number, True) if number <= len(self._effects):
                effect = self._effects[number - 1]
                if effect is self.chosen:
                    effect.handle(Pad(1, True, event.velocity), now)
                else:
                    self.chosen.close()
                    self.chosen = effect
                return True
            case Pad(number) if number < 9:
                return True
            case Pad() | Click(1) | DialTurn(1):
                pass  # also a tap on dial 1, which must not change the mode below
            case DialAt(number) if number <= 8:
                pass
            case _:
                return False
        self.chosen.handle(event, now)
        return True

    def tick(self, now: float) -> bool:
        return self.chosen.tick(now)

    def close(self) -> None:
        self.chosen.close()

    def settings(self) -> dict[str, object]:
        return {
            "all": self.all_on,
            "equaliser": self.equaliser.settings(),
            "tuning": self.tuning.settings(),
        }

    def restore(self, saved: Saved) -> None:
        self.all_on = saved.get("all", lambda value: isinstance(value, bool), True)
        self.equaliser.restore(saved.part("equaliser"))
        self.tuning.restore(saved.part("tuning"))

    def pads(self) -> dict[int, PadState]:
        dark = {number: PadState("off", "", "") for number in range(2, 9)}
        every = ("white", "All effects", "On") if self.all_on else ("cyan", "All effects", "Off")
        dark |= {number: PadState("off", "", "") for number in range(9, 17)}
        choose = {n: self._card(effect) for n, effect in enumerate(self._effects, start=1)}
        return dark | self.chosen.pads() | choose | {PAD_ALL: PadState(*every)}

    def _card(self, effect: Effect) -> PadState:
        if effect is not self.chosen:
            return PadState("blue", "On" if effect.on else "Off", effect.name)
        if effect.on and not self.all_on:
            return PadState("yellow", effect.name, "On, but all are off")
        return PadState(
            *("white", effect.name, "On") if effect.on else ("cyan", effect.name, "Off")
        )

    def view(self) -> dict[str, object]:
        effect = self.chosen
        about = {"effect": effect.name, "on": effect.on, "all_on": self.all_on}
        number = self._effects.index(effect) + 1
        return {**about, "pad": number, **effect.view(), "dials": effect.dial_view()}
