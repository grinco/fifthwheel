"""The meeting timer in Call mode: how long a call has lasted, and a warning before its planned
end. Pure logic, and only for the page: a sound could be heard by the others in the call.
"""

import math

from .dial import Dial
from .memory import Saved

# Reloading the page and joining again takes some seconds, and looks the same as the end of the call.
# So does a call that is joined right after another one, which is why this is not longer.
GRACE_SECONDS = 60.0
STEP = 5  # minutes, for the planned length
LONGEST = 120
WARN = 5  # minutes before the end, until the player chooses


class Timer:
    def __init__(self) -> None:
        self.length = Dial("Length", 0, 0, LONGEST // STEP)  # in steps
        self.warn = Dial("Warning", 0, 1, 15)
        self.warn.set(WARN)
        self.now = 0.0
        self.running = False  # a call is known, or was a moment ago and only the extension is gone
        self._since: float | None = None  # when the call was first reported
        self._seen = 0.0  # when it was last reported

    def tick(self, calls: int, lost: bool, now: float) -> None:
        self.now = now
        if calls:
            if self._since is None:
                self._since = now
            self._seen = now
        elif self._since is not None and now - self._seen >= GRACE_SECONDS:
            self._since = None
            self.length.set(0)  # the next call has its own length
        self.running = self._since is not None and (calls > 0 or lost)

    def turn(self, number: int, position: int) -> None:
        """Dial 2 or 3. Without a call dial 2 changes nothing, but it is still followed."""
        if number == 2:
            value = self.length.follow(position)
            if self.running:
                self.length.value = value
        elif number == 3:
            self.warn.value = self.warn.follow(position)

    def let_go(self) -> None:
        """The dials may be turned while Call does not see it."""
        self.length.position = self.warn.position = None

    # What is remembered

    def settings(self) -> dict[str, object]:
        return {"warn": self.warn.number}

    def restore(self, saved: Saved) -> None:
        right = range(self.warn.low, self.warn.high + 1)
        self.warn.set(saved.get("warn", lambda v: type(v) is int and v in right, WARN))

    # State

    @property
    def minutes(self) -> int:
        """The planned length. 0 is off."""
        return self.length.number * STEP

    @property
    def _elapsed(self) -> float:
        return self.now - self._since if self._since is not None else 0.0

    def text(self) -> str:
        """For the top of every mode's page."""
        if not self.running:
            return ""
        planned = f" of {self.minutes}" if self.minutes else ""
        return f"Call: {int(self._elapsed / 60)}{planned} min"

    def warning(self) -> str:
        if not self.running or not self.minutes:
            return ""
        left = self.minutes * 60 - self._elapsed
        if left > self.warn.number * 60:
            return ""
        if left > 0:
            return f"{_minutes(math.ceil(left / 60))} left."
        over = int(-left / 60)
        return f"Time is up, {_minutes(over)} over." if over else "Time is up."

    def view(self) -> dict[str, object]:
        """For Call mode's own part of the page."""
        length = f"{self.minutes} min" if self.minutes else "Off"
        return {
            "text": self.text() or "The timer works in Meet and Slack, with the Chrome extension.",
            "dials": [
                {
                    "number": 2,
                    "label": self.length.label,
                    "value": self.length.value,
                    "text": length if self.running else "No call",
                },
                {
                    "number": 3,
                    "label": self.warn.label,
                    "value": self.warn.value,
                    "text": f"{self.warn.number} min before",
                },
            ],
        }


def _minutes(number: int) -> str:
    return f"{number} minute{'s' * (number != 1)}"
