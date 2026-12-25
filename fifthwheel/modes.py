"""The modes, the views over them, and the menu on Shift and dial 1 that opens both. Pure logic."""

from collections.abc import Sequence
from typing import Protocol

from .device import Click, DialTurn, Event, Key, Pad, Shift
from .dial import Press
from .jam import Jam
from .pads import PadState

HOLD_SECONDS = Press.TAP_SECONDS  # a shorter press is a tap, which belongs to the mode
MENU_SECONDS = 2.0  # after dial 1
SHIFT_MENU_SECONDS = 5.0  # longer, because the hand moves from Shift to the pads
IGNORE_SECONDS = 0.5  # pads, after a change that the player did not make


class Mode(Protocol):
    @property
    def name(self) -> str: ...
    def handle(self, event: Event, now: float) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def stop_playing(self) -> None: ...  # all that sounds, but no recording. For Shift twice
    def forget_dials(self) -> None: ...  # so that none jumps after it was turned elsewhere
    def pads(self) -> dict[int, PadState]: ...
    def view(self) -> dict[str, object]: ...


class View(Protocol):
    """Lies over a mode, which goes on, and takes some of its controls. See section 3.1 of hld.md."""

    @property
    def name(self) -> str: ...
    @property
    def menu_pad(self) -> int: ...  # 5 to 8, or the pad of the mode it fits
    def fits(self, mode: Mode) -> bool: ...  # whether it can lie over this mode
    def handle(self, event: Event, now: float) -> bool: ...  # False leaves it to the mode
    def tick(self, now: float) -> bool: ...  # True when time alone changed what it shows
    def close(self) -> None: ...  # drops what is half done, and where the dials were
    def pads(self) -> dict[int, PadState]: ...  # only its own
    def view(self) -> dict[str, object]: ...  # its own dials are in "dials"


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
    def __init__(self, modes: Sequence[Mode], views: Sequence[View] = ()) -> None:
        self.modes = modes  # in the order of the pads, and none on a pad from 5 on that is taken
        self.current = modes[0]
        self.views = views
        self.over: View | None = None  # the view that lies over the current mode
        self.no_views = False  # during a call, so that its pads are always where they belong
        self._pressed: float | None = None  # when dial 1 went down, if that may open the menu
        self._shifted = False  # Shift went down, and may open the menu when it is let go
        self._closes: float | None = None  # when the open menu closes by itself
        # Who saw each control go down. That one also gets the release, and nobody else.
        self._held: dict[tuple[str, int], Mode | View] = {}
        self._in_call = False
        self._back: Mode | None = None  # where to go after the call, until the player switches
        self.ignore_until = 0.0  # pad presses, which were meant for the mode before

    @property
    def open(self) -> bool:
        return self._closes is not None

    def tick(self, now: float) -> bool:
        """Call it often: time alone opens and closes the menu. True when something changed."""
        changed = self.over is not None and self.over.tick(now)
        return self._tick_menu(now) or changed

    def _tick_menu(self, now: float) -> bool:
        if self._closes is not None and now >= self._closes:
            self._closes = None
            return True
        if self._pressed is not None and now - self._pressed >= HOLD_SECONDS:
            self._pressed, self._closes = None, now + MENU_SECONDS
            self._let_go_of_pads(now)
            return True
        return False

    def _let_go_of_pads(self, now: float) -> None:
        """They are the menu's now, or the MiniLab's own while Shift is down, so whoever has them
        sees them let go. This ends push-to-talk."""
        for kind, number in sorted(self._held):
            if kind == "pad":
                self._pass_on(Pad(number, False), now)

    def _shift(self, down: bool, now: float) -> None:
        if down and self.open:
            self.close_menu()
            self.current.stop_playing()
            return
        self._let_go_of_pads(now)  # at the press, because their real release may never come
        if not down and self._shifted:
            self.close_menu()
            self._closes = now + SHIFT_MENU_SECONDS
        self._shifted = down

    def handle(self, event: Event, now: float) -> None:
        self._tick_menu(now)
        match event:
            case Shift(down):
                self._shift(down, now)
                return
            case Pad(_, True) if now < self.ignore_until:
                return
            case Pad(number, True) if self.open:
                self._choose((number - 1) % 8 + 1)
                return
            case Click(1, True) | DialTurn(1, _) if self.open:
                return
            case Click(1, True):
                self._pressed = now
            case Click(1, False) | DialTurn(1, _):
                self._pressed = None
        self._pass_on(event, now)

    def _choose(self, pad: int) -> None:
        """A pad of the menu, from 1 to 8."""
        view = self._view_on(pad)
        if pad <= len(self.modes) and not view:
            self.change(self.modes[pad - 1])
        elif view and not self.no_views:
            self._show(None if view is self.over else view)
        elif not view and isinstance(self.current, Jam) and pad in self.current.menu_pads():
            self.close_menu()
            self.current.press_menu(pad)

    def _pass_on(self, event: Event, now: float) -> None:
        pressed = control(event)
        if pressed and not pressed[1]:
            if owner := self._held.pop(pressed[0], None):
                owner.handle(event, now)
            return
        owner = self.over if self.over and self.over.handle(event, now) else self.current
        if owner is self.current:
            self.current.handle(event, now)
        if pressed:
            self._held[pressed[0]] = owner

    def close_menu(self) -> None:
        """Also forgets a press of dial 1 or Shift that was about to open it."""
        self._pressed = self._closes = None
        self._shifted = False

    def change(self, mode: Mode) -> None:
        """Goes to this mode, without a view. Choosing the current one leaves it playing."""
        self._show(None)
        if mode is not self.current:
            self.stop()
            self.current = mode
            mode.start()
            self._back = None

    def _view_on(self, pad: int) -> View | None:
        """The view that has this pad of the menu now.

        On the pad of a mode, that is only while no view is open. After that, the pad goes back.
        """
        if pad <= len(self.modes) and self.over:
            return None
        return next((v for v in self.views if v.menu_pad == pad and v.fits(self.current)), None)

    def _show(self, view: View | None) -> None:
        """Lays this view over the mode, or none. The mode goes on, and the menu closes."""
        self.close_menu()
        if view is self.over:
            return
        if self.over:
            self.over.close()
        self.over = view
        self.current.forget_dials()

    def block_views(self, blocked: bool, now: float) -> bool:
        """For as long as a call is open. True when that closed a view."""
        self.no_views = blocked
        if not blocked or not self.over:
            return False
        self._show(None)
        self.ignore_until = now + IGNORE_SECONDS
        return True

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
        self._show(None)
        self.current.stop()
        self._held.clear()

    def pads(self) -> dict[int, PadState]:
        if not self.open:
            return self.current.pads() | (self.over.pads() if self.over else {})
        pads = {number: PadState("off", "", "") for number in range(1, 17)}
        for number, pad in self._menu_pads().items():
            pads[number] = pads[number + 8] = pad
        return pads

    def _menu_pads(self) -> dict[int, PadState]:
        pads = dict(self.current.menu_pads()) if isinstance(self.current, Jam) else {}
        for number, mode in enumerate(self.modes, start=1):
            here = mode is self.current
            role = "Mode" if not here else "Go back" if self.over else "Now"
            pads[number] = PadState("white" if here else "blue", role, mode.name)
        for number in range(1, 9):
            if view := self._view_on(number):
                pads[number] = self._view_pad(view)
        return dict(sorted(pads.items()))

    def _view_pad(self, view: View) -> PadState:
        if self.no_views:
            return PadState("off", "Not during a call", view.name)
        if view is self.over:
            return PadState("white", "Close", f"Back to {self.current.name}")
        return PadState("cyan", "View", view.name)

    def menu(self) -> list[dict[str, object]] | None:
        """The pads to choose from while the menu is open."""
        if not self.open:
            return None
        return [{"number": n, **vars(pad)} for n, pad in self._menu_pads().items()]
