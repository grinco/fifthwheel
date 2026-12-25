"""The modes, and the menu on dial 1 that switches between them. Pure logic."""

from collections.abc import Sequence
from typing import Protocol

from .device import Click, DialTurn, Event, Key, Pad
from .dial import Press
from .jam import Jam
from .pads import PadState

HOLD_SECONDS = Press.TAP_SECONDS  # a shorter press is a tap, which belongs to the mode
MENU_SECONDS = 2.0
IGNORE_SECONDS = 0.5  # pads, after a change that the player did not make


class Mode(Protocol):
    @property
    def name(self) -> str: ...
    def handle(self, event: Event, now: float) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def pads(self) -> dict[int, PadState]: ...
    def view(self) -> dict[str, object]: ...


def control(event: Event) -> tuple[tuple[str, int], bool] | None:
    """Which pad, key or dial was pressed (True) or let go (False)."""
    match event:
        case Pad(number, down):
            return ("pad", number), down
        case Key(note, velocity):
            return ("key", note), velocity > 0
        case Click(number, down):
            return ("dial", number), down
    return None


class Modes:
    def __init__(self, modes: Sequence[Mode]) -> None:
        self.modes = modes  # in the order of the pads, and none on a pad that Jam adds
        self.current = modes[0]
        self._pressed: float | None = None  # when dial 1 went down, if that may open the menu
        self._closes: float | None = None  # when the open menu closes by itself
        # What the current mode saw go down. It gets no release without its press.
        self._held: set[tuple[str, int]] = set()
        self._in_call = False
        self._back: Mode | None = None  # where to go after the call, until the player switches
        self.ignore_until = 0.0  # pad presses, which were meant for the mode before

    @property
    def open(self) -> bool:
        return self._closes is not None

    def tick(self, now: float) -> bool:
        """Call it often: time alone opens and closes the menu. True when it did."""
        if self._closes is not None and now >= self._closes:
            self._closes = None
            return True
        if self._pressed is not None and now - self._pressed >= HOLD_SECONDS:
            self._pressed, self._closes = None, now + MENU_SECONDS
            # The pads are the menu's now, so the mode sees them let go. This ends push-to-talk.
            for kind, number in sorted(self._held):
                if kind == "pad":
                    self._pass_on(Pad(number, False), now)
            return True
        return False

    def handle(self, event: Event, now: float) -> None:
        self.tick(now)
        match event:
            case Pad(_, True) if now < self.ignore_until:
                return
            case Pad(number, True) if self.open:
                place = (number - 1) % 8
                if place < len(self.modes):
                    self.change(self.modes[place])
                elif isinstance(self.current, Jam) and place + 1 in self.current.menu_pads():
                    self.close_menu()
                    self.current.press_menu(place + 1)
                return
            case Click(1, True) | DialTurn(1, _) if self.open:
                return
            case Click(1, True):
                self._pressed = now
            case Click(1, False) | DialTurn(1, _):
                self._pressed = None
        self._pass_on(event, now)

    def _pass_on(self, event: Event, now: float) -> None:
        match control(event):
            case (what, True):
                self._held.add(what)
            case (what, False):
                if what not in self._held:
                    return
                self._held.remove(what)
        self.current.handle(event, now)

    def close_menu(self) -> None:
        """Also forgets a press of dial 1 that was about to open it."""
        self._pressed = self._closes = None

    def change(self, mode: Mode) -> None:
        """Goes to this mode and closes the menu. Choosing the current one leaves it playing."""
        self.close_menu()
        if mode is not self.current:
            self.stop()
            self.current = mode
            mode.start()
            self._back = None

    def follow_call(self, in_call: bool, mode: Mode, now: float) -> bool:
        """Opens this mode when a call starts, and goes back after it. True when it did."""
        if in_call == self._in_call:
            return False
        self._in_call = in_call
        old, new = self.current, mode if in_call else self._back
        if new is None or new is old:
            return False
        self.change(new)
        self._back = old if in_call else None
        self.ignore_until = now + IGNORE_SECONDS
        return True

    def stop(self) -> None:
        """For a mode change, a lost device or shutdown."""
        self.current.stop()
        self.close_menu()
        self._held.clear()

    def pads(self) -> dict[int, PadState]:
        if not self.open:
            return self.current.pads()
        pads = {number: PadState("off", "", "") for number in range(1, 17)}
        for number, pad in self._menu_pads().items():
            pads[number] = pads[number + 8] = pad
        return pads

    def _menu_pads(self) -> dict[int, PadState]:
        pads = dict(self.current.menu_pads()) if isinstance(self.current, Jam) else {}
        for number, mode in enumerate(self.modes, start=1):
            here = mode is self.current
            pads[number] = PadState(
                "white" if here else "blue", "Now" if here else "Mode", mode.name
            )
        return dict(sorted(pads.items()))

    def menu(self) -> list[dict[str, object]] | None:
        """The pads to choose from while the menu is open."""
        if not self.open:
            return None
        return [{"number": n, **vars(pad)} for n, pad in self._menu_pads().items()]
