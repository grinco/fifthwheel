"""Code mode: a pad for each Claude Code session, and quick actions. Pure logic, except `work`."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from . import own_prompts, system, terminal
from .device import DialAt, DialTurn, Event, Key, Pad
from .dial import Dial
from .focus import BREAK, Focus
from .jam import Jam
from .memory import QUIET, Saved, is_number
from .pads import PadState
from .sessions import (
    DONE,
    ERROR,
    NEEDS_YOU,
    PADS,
    UNKNOWN,
    WORKING,
    Place,
    Report,
    Session,
    Sessions,
)
from .terminal import Refused

log = logging.getLogger(__name__)
ARMED_SECONDS = 3.0
SAMPLE_SECONDS = 0.4  # dial 4 has rested this long when its volume is heard
DARKEST = 80  # percent. Any darker, and small text on a red card is hard to read
JAM_KEYS = 5  # the dial for the volume of the keys in Jam, which is dial 6 here
TURN_TICKS = 4  # dial 1 ticks for the next session, as for the wheel in Jam
LOOKS = {
    WORKING: ("blue", False),
    NEEDS_YOU: ("yellow", True),
    DONE: ("green", False),
    ERROR: ("red", True),
    UNKNOWN: ("white", False),
}
# Harmless if they land anywhere else. terminal.SAFE_TEXT says which characters are allowed.
ACTIONS: dict[str, dict[str, str]] = {
    "Daily": {
        "Continue": "Continue with the next step",
        "Run tests": "Run the tests and tell me the result",
        "Review diff": "Review the current diff and list any problems",
        "Summarise": "Summarise what you did and what is left",
        "Commit": "Commit the changes with a clear message",
        "Explain": "Explain the last change in simple words",
        "Plan first": "Make a short plan and wait for my answer",
        "Update docs": "Update the docs to match the changes",
    },
    "Checking": {
        "Find bugs": "Look for bugs in the last change",
        "Add tests": "Add tests for the last change",
        "Edge cases": "List edge cases the last change does not handle",
        "Simplify": "Simplify the last change without changing what it does",
        "Security": "Check the last change for security problems",
        "Lint": "Run the linters and fix what they find",
        "Try it": "Run the program and check that the last change works",
        "What next": "Suggest what to do next and wait for my answer",
    },
}
NOT_ON_A_MAC = "Fifthwheel cannot do that on a Mac"
NEWS = {NEEDS_YOU: "needs you", ERROR: "stopped on an error", DONE: "is done"}  # most urgent first


@dataclass(frozen=True)
class Request:
    """Something to do in a terminal: type `text`, or without one only show the window."""

    session: str
    folder: str
    place: Place
    text: str = ""


@dataclass(frozen=True)
class Armed:
    pad: int
    label: str
    request: Request
    until: float


class Code:
    name = "Code"

    def __init__(self, jam: Jam, sessions: Sessions | None = None, own: Path | None = None) -> None:
        """Jam plays the keys. `own` is the file with the player's own prompts."""
        self.jam = jam
        self.sessions = sessions or Sessions(terminal.running)
        self.selected: str | None = None
        self.armed: Armed | None = None
        self.message = ""
        self.request: Request | None = None  # for `work`, until it is finished or cancelled
        self.wanted = asyncio.Event()
        self.own = own
        self.sets, self.mistakes = self._read_sets()
        self.set = Dial("Action set", 0, 0, len(self.sets) - 1)
        self.ticks = 0
        self.now = 0.0
        self.focus = Focus()
        self.alert = Dial("Needs you", 0.7)  # its volume
        self._sample_at: float | None = None  # when to let the player hear that volume
        self.brightness = Dial("Page light", 1.0, DARKEST, 100)

    # Events

    def hear(self, report: Report, now: float) -> None:
        session = self.sessions.find(report.session)
        before = session and session.state(now)
        self.sessions.hear(report, now)
        session = self.sessions.find(report.session)
        if session and (state := session.state(now)) != before:
            # The player starts and interrupts a session, so neither is news.
            own = report.event in ("SessionStart", "Interrupt")
            session.unseen = state in NEWS and not own
        self._tidy(now)

    def tick(self, now: float) -> None:
        """Time alone disarms, makes a session Unknown and finds the ones that ended."""
        self.sessions.tick(now)
        self._tidy(now)

    def handle(self, event: Event, now: float) -> None:
        self._tidy(now)
        match event:
            case Pad(number, True) if number <= PADS:
                if session := self.sessions.pads.get(number):
                    self._select(session)
                    self._show(session)
            case Pad(number, True):
                self._press_action(number, now)
            case DialTurn(1, ticks):
                self._turn(ticks)
            case DialAt(2 | 3 as number, position):
                self.focus.turn(number, position, now)
            case DialAt(4, position):
                heard = self.alert.number
                self.alert.value = self.alert.follow(position)
                if self.alert.number != heard:
                    self._sample_at = now + SAMPLE_SECONDS
            case DialAt(6, position):
                self.jam.handle(DialAt(JAM_KEYS, position), now)
            case DialAt(7, position):
                self.brightness.value = self.brightness.follow(position)
            case Key():
                self.jam.handle(event, now)
            case DialAt(5, position):
                old = self.set.number
                self.set.value = self.set.follow(position)
                if self.set.number != old:
                    self.armed = None

    def sound_due(self, now: float) -> bool:
        """Call it often. True when the "Needs you" sound is due."""
        # A break has its own sound at its end, and until then the page says who waits.
        due = self.sessions.sound_due(now) and self.focus.running != BREAK
        if self._sample_at is not None and now >= self._sample_at:
            self._sample_at, due = None, True
        return due and self.alert.number > 0

    def start(self) -> None:
        """Reads the player's prompts again. stop() has disarmed, so none changes under a press."""
        self.jam.dials[JAM_KEYS].position = None  # another dial moves it in Jam and Lessons
        chosen = self._set_name.casefold()
        self.sets, self.mistakes = self._read_sets()
        names = [name.casefold() for name in self.sets]
        self.set.high = len(names) - 1
        self.set.set(names.index(chosen) if chosen in names else 0)

    def _read_sets(self) -> tuple[dict[str, own_prompts.Prompts], list[str]]:
        """The built-in sets and then the player's own, and the mistakes in those."""
        own, mistakes = own_prompts.load(self.own, list(ACTIONS)) if self.own else ({}, [])
        return {name: list(prompts.items()) for name, prompts in ACTIONS.items()} | own, mistakes

    def stop(self) -> None:
        """Disarms, and holds back the Enter of anything being typed."""
        self.armed = self.request = None
        self.message, self.ticks = "", 0
        self.forget_dials()
        self._sample_at = None
        self.stop_playing()
        for session in self.sessions.pads.values():
            session.unseen = False  # the player leaves Code, and saw it there

    def stop_playing(self) -> None:
        """Ends the keys. What is armed or being typed goes on."""
        for note in list(self.jam.held):
            self.jam.handle(Key(note, 0), self.now)
        self.jam.sound.end_echo()

    def forget_dials(self) -> None:
        """They may be turned while Code does not see it."""
        for dial in (self.set, self.alert, self.brightness, self.jam.dials[JAM_KEYS]):
            dial.position = None
        self.focus.leave()

    def _tidy(self, now: float) -> None:
        self.now = now
        visible = [self.sessions.pads[n].id for n in sorted(self.sessions.pads) if n <= PADS]
        if self.selected not in visible:
            self.selected = visible[0] if visible else None
            self.armed = None
        if self.armed and (now >= self.armed.until or self._refusal(self.armed.request)):
            self.armed = None

    def _select(self, session: Session) -> None:
        self.selected, self.armed, self.message = session.id, None, ""

    def _turn(self, ticks: int) -> None:
        if ticks * self.ticks < 0:
            self.ticks = 0
        self.ticks += ticks
        steps = int(self.ticks / TURN_TICKS)
        self.ticks -= steps * TURN_TICKS
        pads = [n for n in sorted(self.sessions.pads) if n <= PADS]
        if steps and pads:
            here = next(i for i, n in enumerate(pads) if self._chosen(self.sessions.pads[n]))
            there = min(len(pads) - 1, max(0, here + steps))
            if there != here:
                self._select(self.sessions.pads[pads[there]])

    def _chosen(self, session: Session) -> bool:
        return session.id == self.selected

    def _show(self, session: Session) -> None:
        if self.request and self.request.text:
            self.message = "Selected. Still sending the last action"
        elif not session.place or not session.place.window:
            self.message = f"Its window cannot be shown: {_no_window()}"
        else:
            self._ask(Request(session.id, session.folder, session.place))

    def _press_action(self, pad: int, now: float) -> None:
        armed, self.armed = self.armed, None
        self.message = ""
        if self.request and self.request.text:
            self.message = "Not sent. Still sending the last action"
        elif armed and armed.pad == pad:
            self.message = f"Sending to {armed.request.folder}"
            self._ask(armed.request)
        elif not (prompt := self.sets[self._set_name][pad - PADS - 1])[0]:
            self.message = f"Pad {pad} has no prompt in this set"
        else:
            label, text = prompt
            session = self.sessions.find(self.selected or "")
            if session is None:
                self.message = "Not sent. No session is selected"
            elif not session.place or not session.place.window:
                self.message = f"Not sent: {_no_window()}"
            else:
                request = Request(session.id, session.folder, session.place, text)
                if why := self._refusal(request):
                    self.message = f"Not sent. {why}"
                else:
                    self.armed = Armed(pad, label, request, now + ARMED_SECONDS)

    def _refusal(self, request: Request) -> str:
        """Why this action may not be sent now, or nothing."""
        session = self.sessions.find(request.session)
        if session is None:
            return "The session ended"
        state = session.state(self.now)
        if state != DONE:
            return f"The session must be Done, and it is: {state}"
        if session.place != request.place:
            return "The session moved to another window"
        return ""

    def _ask(self, request: Request) -> None:
        self.request = request
        self.wanted.set()

    # Between two starts

    def settings(self) -> dict[str, object]:
        return {"alert": self.alert.value, "brightness": self.brightness.value}

    def restore(self, saved: Saved) -> None:
        """Unlike the volumes of Jam, a sound that the player turned off stays off."""
        for name, dial in (("alert", self.alert), ("brightness", self.brightness)):
            dial.value = saved.get(name, lambda value: is_number(value, 0, 1), dial.value)
        if self.alert.number:
            self.alert.value = max(QUIET, self.alert.value)

    # For `work`

    def check(self, request: Request) -> None:
        if self.request is not request:
            raise Refused("It was cancelled")
        if why := self._refusal(request):
            raise Refused(why)

    def finish(self, request: Request, message: str) -> None:
        if self.request is request:
            self.request = None
        if self.request is None:
            self.message = message  # also after stop(), as the text may still be at a prompt

    # State

    @property
    def _set_name(self) -> str:
        return list(self.sets)[self.set.number]

    def _name(self, session: Session) -> str:
        """The folder, with the window's number when two sessions share the folder."""
        same = [s for s in self.sessions.pads.values() if s.folder == session.folder]
        folder = session.folder or "No name"
        if len(same) > 1 and session.place and session.place.window:
            return f"{folder} {session.place.number}"
        return folder

    def pads(self) -> dict[int, PadState]:
        pads = {}
        for number in range(1, PADS + 1):
            session = self.sessions.pads.get(number)
            if session is None:
                pads[number] = PadState("off", "Empty", "No session")
                continue
            state = session.state(self.now)
            colour, blink = LOOKS[state]
            role = f"{state}, selected" if self._chosen(session) else state
            pads[number] = PadState(colour, role, self._name(session), blink)
        ready = self._ready()
        for number, (label, _) in enumerate(self.sets[self._set_name], start=PADS + 1):
            if not label:
                pads[number] = PadState("off", "Empty", "No prompt")
            elif self.armed and self.armed.pad == number:
                pads[number] = PadState("yellow", "Armed", f"{label}? Again", True)
            else:
                role = "Action" if ready else "Not now"
                pads[number] = PadState("cyan" if ready else "off", role, label)
        return pads

    def _ready(self) -> bool:
        """Whether the selected session can get a prompt now."""
        chosen = self.sessions.find(self.selected or "")
        if chosen is None or chosen.place is None or not chosen.place.window:
            return False
        return chosen.state(self.now) == DONE

    def view(self) -> dict[str, object]:
        """Everything the page shows. The page works nothing out for itself."""
        chosen = self.sessions.find(self.selected or "")
        extra = sum(n > PADS for n in self.sessions.pads)
        armed = self.armed
        return {
            "title": self._title(),
            "extra": f"{extra} more without a pad" if extra else "",
            "selected": {
                "name": self._name(chosen), "detail": self._detail(chosen),
            } if chosen else None,
            "mistakes": self.mistakes,
            "set": self._set_name,
            "own": self._set_name not in ACTIONS,
            "ready": "Ready to send" if self._ready() else _not_ready(),
            "actions": [
                {"pad": n, "label": label, "text": text, "armed": bool(armed and armed.pad == n)}
                for n, (label, text) in enumerate(self.sets[self._set_name], start=PADS + 1)
                if label
            ],
            "armed": {
                "label": armed.label, "text": armed.request.text, "to": armed.request.folder,
                "window": armed.request.place.window,
            } if armed else None,
            "message": self.message,
            "dials": self.dial_view(),
        }  # fmt: skip

    def _title(self) -> str:
        sessions = [self.sessions.pads[n] for n in sorted(self.sessions.pads)]
        for state in (NEEDS_YOU, ERROR):
            names = [self._name(s) for s in sessions if s.state(self.now) == state]
            if names:
                return f"{names[0]} {NEWS[state]}{_more(names)}"
        return "Nothing needs you" if sessions else "No sessions yet"

    def strip(self) -> dict[str, str]:
        """For the line above Jam and Lessons: what the player has not seen yet, and the rest."""
        news, rest = [], []
        sessions = [self.sessions.pads[n] for n in sorted(self.sessions.pads)]
        for state, words in NEWS.items():
            here = [s for s in sessions if s.state(self.now) == state]
            if names := [self._name(s) for s in here if s.unseen]:
                news.append(f"Claude {words}: {names[0]}{_more(names)}")
            names = [self._name(s) for s in here if not s.unseen]
            if names and state != DONE:
                rest.append(f"{names[0]} {words}{_more(names)}")
        if busy := [s for s in sessions if s.state(self.now) == WORKING]:
            minutes = int((self.now - busy[0].since) / 60)
            names = [self._name(s) for s in busy]
            rest.append(f"{names[0]} is working{f', {minutes} min' * (minutes > 0)}{_more(names)}")
        if names := [self._name(s) for s in sessions if s.state(self.now) == UNKNOWN]:
            rest.append(f"{names[0]} has said nothing for over 10 min{_more(names)}")
        return {"news": ". ".join(news), "rest": f"Claude: {'. '.join(rest)}" if rest else ""}

    def _detail(self, session: Session) -> str:
        state = session.state(self.now)
        minutes = int((self.now - session.since) / 60)
        ago = "just now" if minutes < 1 else f"{minutes} min ago"
        if state == NEEDS_YOU:
            return f"Needs you: {session.tool}" if session.tool else "Needs you"
        if state == UNKNOWN:
            return "Unknown. It was working, but said nothing for 10 minutes"
        if state == WORKING:
            return f"Working for {minutes} min" if minutes else "Working"
        return f"{state}, {ago}"

    def dial_view(self) -> list[dict[str, object]]:
        shown = [self.sessions.pads[n] for n in sorted(self.sessions.pads) if n <= PADS]
        here = next((i for i, s in enumerate(shown) if self._chosen(s)), 0)
        alert, keys, light = self.alert, self.jam.dials[JAM_KEYS], self.brightness
        used: dict[int, tuple[str, float, str]] = {
            1: (
                "Session",
                here / max(1, len(shown) - 1),
                self._name(shown[here]) if shown else "None",
            ),
            **self.focus.dial_view(),
            4: (alert.label, alert.value, f"{alert.number}%" if alert.number else "Off"),
            5: (self.set.label, self.set.value, f"{self.set.number + 1} of {len(self.sets)}"),
            6: (keys.label, keys.value, f"{keys.number}%"),
            7: (light.label, light.value, f"{light.number}%"),
        }
        view: list[dict[str, object]] = []
        for number in range(1, 9):
            label, value, text = used.get(number, ("Free", 0.0, "Not used"))
            view.append({"number": number, "label": label, "value": value, "text": text})
        return view


def _no_window() -> str:
    return NOT_ON_A_MAC if system.MAC else "it is not in GNU screen or tmux"


def _not_ready() -> str:
    return f"Not now: {NOT_ON_A_MAC if system.MAC else 'the session must be Done'}"


def _more(names: list[str]) -> str:
    return f", and {len(names) - 1} more" if len(names) > 1 else ""


async def work(code: Code, changed: Callable[[], None]) -> None:
    """Does what Code asks for in the terminal. Runs for as long as the app."""
    while True:
        await code.wanted.wait()
        code.wanted.clear()
        request = code.request
        if request is None:
            continue
        try:
            if request.text:
                await terminal.send(request.place, request.text, partial(code.check, request))
                message = f"Sent to {request.folder}: {request.text}"
            else:
                await terminal.show(request.place)
                message = ""
        except Refused as why:
            message = f"{'Not sent' if request.text else 'Its window was not shown'}. {why}"
        except OSError:
            message = "The terminal could not be reached"
        except Exception:  # one failed action must not stop the whole app
            log.exception("A quick action failed")
            message = "Something went wrong. Look at the window before trying again"
        code.finish(request, message)
        changed()
