"""The view Effects, which lies over any mode: one effect at a time.

It makes no sound itself, but tells the synth what the player chose.
"""

from typing import Protocol

from . import simple_effects as simple
from . import system
from .device import Click, DialAt, DialTurn, Event, Pad
from .equaliser import Equaliser
from .memory import Saved
from .modes import Mode
from .pads import PadState
from .tuning import Tuning

PAD_ALL = 7  # not 8, which a second press on the menu's pad would hit


Effect = Equaliser | Tuning | simple.Simple


def _word(effect: Effect) -> str:
    if isinstance(effect, Equaliser) and effect.failed:
        return "does not work"
    starts = isinstance(effect, Equaliser) and effect.state == "Starting"
    return "starts" if starts else "on"


class Music(Protocol):
    """What makes Fifthwheel's own sound."""

    def reverb(self, music: float, voice: float, size: float, brightness: float) -> None: ...
    def reverb_off(self) -> None: ...
    def echo(self, amount: float, times: int = 3, beats: float = 0.5) -> None: ...


class Effects:
    name = "Effects"
    menu_pad = 8

    def __init__(self, sound: Music | None = None) -> None:
        self.all_on = True  # the master switch. Off keeps every setting
        self.equaliser, self.tuning = Equaliser(), Tuning()
        self.reverb, self.echo = simple.reverb(), simple.echo()
        self.even_out, self.warmth = simple.even_out(), simple.warmth()
        # By the pad that chooses it. A Mac has no equaliser and no voice.
        self._effects: dict[int, Effect] = {3: self.reverb, 4: self.echo}
        if not system.MAC:
            self._effects |= {1: self.equaliser, 2: self.tuning, 5: self.even_out, 6: self.warmth}
        self._chosen = min(self._effects)
        self._sound = sound
        self._room: list[float] | None = None  # as the synth has it. None is off
        self._repeats = 0.0, *self._repeating()

    def active(self, name: str) -> bool:
        """Whether this effect may change the sound now. Every effect asks this, and nothing else."""
        return self.all_on and any(e.on for e in self._effects.values() if e.name == name)

    def words(self) -> str:
        """For the top of the page, in every mode."""
        effects = [effect for _, effect in sorted(self._effects.items())]
        return ", ".join(f"{e.name} {_word(e)}" for e in effects if self.active(e.name))

    def fits(self, _mode: Mode) -> bool:
        return True

    def handle(self, event: Event, now: float) -> bool:
        match event:
            case Pad(number, down) if number == PAD_ALL:
                self.all_on ^= down
                self._apply()
                return True
            case Pad(number, True) if number in self._effects and number != self._chosen:
                self._effects[self._chosen].close()
                self._chosen = number
                return True
            case Pad() | Click(1) | DialTurn(1):
                pass  # also a tap on dial 1, which must not change the mode below
            case DialAt(number) if number <= 8:
                pass
            case _:
                return False
        self._effects[self._chosen].handle(event, now)
        self._apply()
        return True

    def _apply(self) -> None:
        """Tells the synth what changed. While an effect is off, it is as if there were none."""
        if not self._sound:
            return
        room = self.reverb.amounts if self.active("Reverb") else None
        if room != self._room:
            self._room = room
            if room:
                self._sound.reverb(*room)
            else:
                self._sound.reverb_off()
        amount = self.echo.amounts[0] if self.active("Echo") else 0.0
        repeats = amount, *self._repeating()
        if repeats != self._repeats:
            self._repeats = repeats
            self._sound.echo(*repeats)

    def _repeating(self) -> tuple[int, float]:
        """How often, and after how many beats."""
        return self.echo.dials[2].number, simple.LENGTHS[self.echo.dials[3].number][1]

    def for_voice(self, bpm: int) -> dict[str, float]:
        """For `voice_effects.polish`. Also while all effects are off, when the take is heard as it
        was sung: so the other sound of it is ready when they are turned on again."""
        amounts = {
            "even": self.even_out.on * self.even_out.amounts[0],
            "warm": self.warmth.on * self.warmth.amounts[0],
            "repeat": self.echo.on * self.echo.amounts[1],
        }
        times, beats = self._repeating()
        return amounts | {"times": times, "delay": beats * 60 / bpm}

    def tick(self, now: float) -> bool:
        return self._effects[self._chosen].tick(now)

    def close(self) -> None:
        self._effects[self._chosen].close()

    def settings(self) -> dict[str, object]:
        own = {key: effect.settings() for key, effect in self._by_key().items()}
        return {"all": self.all_on, **own}

    def _by_key(self) -> dict[str, Effect]:
        """All of them, also those that this computer cannot do, so that no setting is lost."""
        every = (self.equaliser, self.tuning, self.reverb, self.echo, self.even_out, self.warmth)
        return {effect.name.lower(): effect for effect in every}

    def restore(self, saved: Saved) -> None:
        self.all_on = saved.get("all", lambda value: isinstance(value, bool), True)
        for key, effect in self._by_key().items():
            effect.restore(saved.part(key))
        self._apply()

    def pads(self) -> dict[int, PadState]:
        dark = {number: PadState("off", "", "") for number in range(1, 9)}
        every = ("white", "All effects", "On") if self.all_on else ("cyan", "All effects", "Off")
        others = {}
        for number, effect in self._effects.items():
            look = "blue", "Is off"
            if effect.on:
                works = _word(effect) != "does not work"
                word = ("Is on" if works else "Does not work") if self.all_on else "All are off"
                look = "yellow", word
            others[number] = PadState(*look, effect.name)
        chosen = self._effects[self._chosen].pads(self.all_on)
        return dark | others | {PAD_ALL: PadState(*every)} | chosen

    def view(self) -> dict[str, object]:
        chosen = self._effects[self._chosen]
        return {"all_on": self.all_on, **chosen.view(), "dials": chosen.dial_view()}
