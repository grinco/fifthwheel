"""The time to the next meeting, and its link for pad 4 in Call mode. Section 6.6 of docs/hld.md.

The calendar's address is a secret. Nothing here may log it, or an exception that could hold it.
"""

import asyncio
import json
import logging
import math
import stat
import sys
import time
import tomllib
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

from .calendar_reader import LATE_SECONDS, TOTAL_SECONDS, Meeting, kind
from .pads import PadState
from .window import open_link

log = logging.getLogger(__name__)

SOON_SECONDS = 600.0  # before the start: the pad is Join, and every mode says the minutes
LOOK_SECONDS = 300.0
FIRST_RETRY_SECONDS = 60.0  # doubled after each failure
LAST_RETRY_SECONDS = 1800.0
CLOCK_SECONDS = 10.0  # between two looks at the clock while it waits
AGAIN_SECONDS = 3.0  # before a second press opens another page
OPENING_SECONDS = 5.0  # the page says that it asked the browser
READER = "fifthwheel.calendar_reader"


def address(path: Path) -> str:
    """The calendar's address in config.toml. "" leaves the calendar off."""
    try:
        with path.open("rb") as file:
            wanted = tomllib.load(file).get("calendar", "")
            mode = path.stat().st_mode
    except (OSError, ValueError):
        return ""  # apps.load() says what is wrong with the file
    if wanted == "":
        return ""
    if mode & (stat.S_IRGRP | stat.S_IROTH):
        log.warning("Other users may read your calendar's address. Run: chmod 600 %s", path)
    try:
        if isinstance(wanted, str) and wanted.isascii() and wanted.isprintable():
            parts = urlsplit(wanted.strip())
            if parts.scheme == "https" and parts.hostname:
                return wanted.strip()
    except ValueError:
        pass
    log.error('No calendar: in %s, write calendar = "https://..." with its whole address', path)
    return ""


class NextMeeting:
    def __init__(self, address: str = "", clock: Callable[[], float] = time.time) -> None:
        self._address = address
        self._clock = clock
        self.meetings: list[Meeting] = []
        self.looked = False  # at least once with success
        self.failed = ""  # why not, the last time
        self._bad = 0
        self._opened_at = -math.inf
        self._opening_until = -math.inf  # by the clock on the wall, as the page has no other

    @property
    def on(self) -> bool:
        return bool(self._address)

    # Which one

    def _choose(self, linked: bool = False) -> Meeting | None:
        """The next to start if that is soon, else one that just started, else the next."""
        now = self._clock()
        meetings = [m for m in self.meetings if m.link or not linked]
        coming = [m for m in meetings if m.start > now]
        first = min(coming, key=lambda m: (m.start, not m.link, m.end), default=None)
        if first and first.start - now <= SOON_SECONDS:
            return first
        started = [
            m
            for m in meetings
            if m.start <= now < m.start + LATE_SECONDS and (now < m.end or m.end <= m.start)
        ]
        return max(started, key=lambda m: (m.start, bool(m.link), -m.end), default=first)

    def _minutes(self, meeting: Meeting) -> int:
        """Until the start, rounded up. 0 or less once it has started."""
        return math.ceil((meeting.start - self._clock()) / 60)

    def _to_join(self) -> Meeting | None:
        meeting = self._choose(linked=True)
        return meeting if meeting and self._minutes(meeting) <= SOON_SECONDS / 60 else None

    # The page

    def _words(self, meeting: Meeting) -> str:
        minutes = self._minutes(meeting)
        if minutes == 0:
            return "Meeting starts now"
        if minutes < 0:
            return f"Meeting started {-minutes} min ago"
        hours, rest = divmod(minutes, 60)
        time_left = " ".join([f"{hours} h"] * (hours > 0) + [f"{rest} min"] * (rest > 0))
        return f"Next meeting in {time_left}"

    def header(self) -> str:
        """For every mode, in the last minutes before a meeting."""
        meeting = self._choose()
        if meeting and 0 <= self._minutes(meeting) <= SOON_SECONDS / 60:
            return self._words(meeting)
        return ""

    def lines(self) -> list[str]:
        """For Call mode. Never a title or a link, because the screen may be shared."""
        lines = []
        if self._clock() < self._opening_until:  # nobody tells whether it really opened
            lines.append("Opening the meeting in your browser")
        elif meeting := self._choose():
            name = kind(meeting.link)
            lines.append(self._words(meeting) + (f", on {name}" if name else ""))
        elif self.looked and not self.failed:
            lines.append("No meeting in the next 12 hours")
        if self.failed:
            lines.append("Calendar not available")
        return lines

    # Pad 4

    def pad(self) -> PadState | None:
        """None while there is nothing to join."""
        meeting = self._to_join()
        if not meeting:
            return None
        minutes = self._minutes(meeting)
        role = "Now" if minutes == 0 else f"In {minutes} min"
        if minutes < 0:
            role = f"{-minutes} min ago"
        return PadState("blue", role, f"Join {kind(meeting.link)}")

    def join(self, now: float) -> str:
        """Opens the page of the meeting. What went wrong, in words, or ""."""
        meeting = self._to_join()
        if not meeting or now - self._opened_at < AGAIN_SECONDS or not kind(meeting.link):
            return ""
        if not open_link(meeting.link):
            return "Found no browser to open the meeting with."
        self._opened_at = now
        self._opening_until = self._clock() + OPENING_SECONDS
        return ""

    # The calendar

    async def follow(self, changed: Callable[[], None]) -> None:
        """Runs for as long as the app. Nothing in a calendar may end it."""
        retry = FIRST_RETRY_SECONDS
        while self._address:
            try:
                failed = await self._look()
            except Exception as error:  # noqa: BLE001 - its text may hold the address
                failed = type(error).__name__
            if failed and failed != self.failed:  # one line, not one for each try
                log.warning("The calendar is not available: %s", failed)
            self.failed = failed
            changed()
            await self._wait(retry if failed else LOOK_SECONDS)
            retry = min(2 * retry, LAST_RETRY_SECONDS) if failed else FIRST_RETRY_SECONDS

    async def _wait(self, seconds: float) -> None:
        """By the clock on the wall. asyncio's own stands still while the computer sleeps, and the
        page would say for minutes that there is no meeting. Also ends if the clock is set back."""
        end = self._clock() + seconds
        while 0 < (left := end - self._clock()) <= seconds:
            await asyncio.sleep(min(left, CLOCK_SECONDS))

    async def _look(self) -> str:
        """Why it failed, or ""."""
        reader = await asyncio.create_subprocess_exec(
            sys.executable, "-P", "-m", READER,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,  # an error could quote the calendar
        )  # fmt: skip
        try:
            async with asyncio.timeout(TOTAL_SECONDS):
                output, _ = await reader.communicate(self._address.encode())
        except TimeoutError:
            return "reading it took too long"
        finally:
            if reader.returncode is None:
                with suppress(ProcessLookupError):
                    reader.kill()
                await reader.wait()
        if not output:
            return "reading it took too much time or memory"
        answer = json.loads(output)
        if "failed" in answer:
            return str(answer["failed"])
        self.meetings = [Meeting(*meeting) for meeting in answer["meetings"]]
        self.looked = True
        if answer["bad"] and answer["bad"] != self._bad:
            log.warning("Left out %s calendar entries that could not be read", answer["bad"])
        self._bad = answer["bad"]
        return ""
