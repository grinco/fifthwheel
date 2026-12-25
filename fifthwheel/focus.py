"""The focus timer: dials 2 and 3 in Code, and a countdown in every mode. Pure logic."""

import math

from .dial import Dial
from .memory import Saved

STEP = 5  # minutes
FOCUS_LONGEST, BREAK_LONGEST = 60, 30
REST_SECONDS = 2.0  # a dial that has not moved for this long has reached what the player wants
FOCUS, BREAK = "Focus", "Break"


class Focus:
    def __init__(self) -> None:
        self.focus = Dial("Focus", 0, 0, FOCUS_LONGEST // STEP)  # in steps; 0 is off
        self.rest = Dial("Break", 0, 1, BREAK_LONGEST // STEP)
        self.running = ""  # FOCUS or BREAK
        self.over = False  # the break has ended, and the timer waits for the player
        self._since = 0.0  # when the running part began
        self._length = 0  # minutes of the focus that began last
        self._settles: float | None = None  # when the dial that is turning counts as resting
        self._start_wanted = False  # by a turn of dial 2, once it rests

    @property
    def minutes(self) -> int:
        return self.focus.number * STEP

    @property
    def break_minutes(self) -> int:
        return self.rest.number * STEP

    def turn(self, number: int, position: int, now: float) -> None:
        """Dial 2 or 3 has moved."""
        dial = self.focus if number == 2 else self.rest
        dial.value = dial.follow(position)
        if number == 2:
            if self.minutes == 0:
                self.running, self.over = "", False
                self._settles, self._start_wanted = None, False
                return
            self._start_wanted = True
        if self._start_wanted or self.running:
            self._settles = now + REST_SECONDS

    def leave(self) -> None:
        """Code closes. The dials may be turned while the timer does not see them."""
        self.focus.position = self.rest.position = None

    def tick(self, now: float) -> str:
        """Call it often. Gives FOCUS or BREAK when that has just ended."""
        if self._settles is not None:
            if now < self._settles:
                return ""  # nothing ends while its length is still being chosen
            if self._will_start:
                self.running, self.over = FOCUS, False
                self._since, self._length = now, self.minutes
            self._settles, self._start_wanted = None, False
        if not self.running or self._left(now) > 0:
            return ""
        ended = self.running
        self.running, self.over = (BREAK, False) if ended == FOCUS else ("", True)
        self._since = now
        return ended

    @property
    def _will_start(self) -> bool:
        """Once dial 2 rests. Turned back to the length that counts, it changes nothing."""
        return self._start_wanted and not (self.running and self.minutes == self._length)

    def _left(self, now: float) -> float:
        """Seconds. The break follows its dial also while it runs."""
        minutes = self._length if self.running == FOCUS else self.break_minutes
        return max(0.0, self._since + minutes * 60 - now)

    # Between two starts

    def settings(self) -> dict[str, object]:
        """The lengths. Never that it counts."""
        return {"focus": self.minutes, "break": self.break_minutes}

    def restore(self, saved: Saved) -> None:
        for name, dial in (("focus", self.focus), ("break", self.rest)):
            right = [n * STEP for n in range(dial.low, dial.high + 1)]
            minutes = saved.get(name, right.__contains__)
            if minutes is not None:
                dial.set(minutes // STEP)

    # State

    def view(self, now: float, mode: str, in_call: bool) -> dict[str, str]:
        """`short` and `hint` are for the header, `left` and `say` for the page of Code."""
        clock = short = hint = ""
        if self.running:
            left = math.ceil(self._left(now))
            clock = f"{left // 60}:{left % 60:02}"
            short = f"{self.running} {clock}"
        play = "Time to play: hold dial 1, then press pad 1 for Jam or pad 2 for Lessons"
        if self._will_start:
            say = f"{self.minutes} min of focus start when dial 2 rests for {REST_SECONDS:.0f} s"
        elif self.running == FOCUS:
            say = f"Focus. Then a break of {self.break_minutes} min"
        elif self.running == BREAK:
            say = "Break" if in_call else f"Break. {play}"
            hint = play if mode == "Call" else ""  # in Jam and Lessons the player is there already
        elif self.over:
            short = "Break over"
            hint = "To focus again, turn dial 2 in Code"
            say = f"The break is over. To focus for {self.minutes} min again, turn dial 2 a little"
        elif self.minutes:
            say = f"To focus for {self.minutes} min, turn dial 2 a little"
        else:
            say = "Focus timer: turn dial 2 to choose the minutes"
        if mode == "Code" or in_call:
            hint = ""
        return {"short": short, "hint": hint, "left": clock, "say": say}

    def dial_view(self) -> dict[int, tuple[str, float, str]]:
        """For Code: label, value and text of each dial."""
        focus = f"{self.minutes} min" if self.minutes else "Off"
        return {
            2: (self.focus.label, self.focus.value, focus),
            3: (self.rest.label, self.rest.value, f"{self.break_minutes} min"),
        }
