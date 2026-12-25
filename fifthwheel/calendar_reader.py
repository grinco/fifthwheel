"""Reads the player's calendar in a process of its own, so that a large or odd one cannot hold up
the music: `python -m fifthwheel.calendar_reader`, with the secret address on standard input.

It prints only the start, end and join link of the coming hours. Exceptions here can quote the address
or the calendar, so none of them may leave this file.
"""

import json
import os
import re
import resource
import signal
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from types import FrameType
from typing import IO, Any, NamedTuple
from urllib.parse import unquote, urlsplit

LATE_SECONDS = 600.0  # after its start, a meeting still counts this long
AHEAD_SECONDS = 12 * 3600.0
MOST_BYTES = 20_000_000
MOST_MEETINGS = 100
MOST_REDIRECTS = 3
MOST_MEMORY = 2**30
ANSWER_SECONDS = 20.0  # without a word from the server
SERIES_SECONDS = 1.0  # of computing, for one event with all its repeats
TOTAL_SECONDS = 60.0
# A link to a meeting on each host. The same hosts also have help pages, settings and redirects.
MEETINGS = {
    "meet.google.com": ("Meet", r"/([a-z]{3,4}-[a-z]{4}-[a-z]{3,4}|lookup/[\w-]+)/?"),
    "zoom.us": ("Zoom", r"/(j|w|my|wc/join)/[\w.-]+/?"),
    "teams.microsoft.com": ("Teams", r"/(l/meetup-join|meet)/.+"),
    "teams.live.com": ("Teams", r"/(l/meetup-join|meet)/.+"),
    "app.slack.com": ("Slack", r"/huddle/.+"),
}
# The calendar's own fields first. A description often has other links too.
LINK_FIELDS = (
    "X-GOOGLE-CONFERENCE",
    "CONFERENCE",
    "X-MICROSOFT-SKYPETEAMSMEETINGURL",
    "URL",
    "LOCATION",
    "DESCRIPTION",
)


class Meeting(NamedTuple):
    start: float  # both in seconds since 1970, UTC
    end: float
    link: str  # "" without one that is allowed


class Failed(Exception):
    """Why the calendar could not be read, in words that are safe to log."""


class TooSlow(BaseException):
    """Not an Exception, so that no library catches it."""


def kind(link: str) -> str:
    """Meet, Zoom, Teams or Slack. "" for a link that must not be opened."""
    if len(link) > 2000 or not re.fullmatch(r"[!-~]+", link) or re.search(r"[\\<>\"'`]", link):
        return ""
    try:
        parts = urlsplit(link)
    except ValueError:
        return ""
    if parts.scheme != "https" or re.search(r"/(\.|%2e)", parts.path, re.IGNORECASE):
        return ""
    for host, (name, path) in MEETINGS.items():
        # The whole netloc, so a user name or a port does not fit.
        exact = rf"([a-z0-9-]+\.)*{re.escape(host)}"
        if re.fullmatch(exact, parts.netloc.lower()) and re.fullmatch(path, parts.path):
            return name
    return ""


def _values(event: Any, field: str) -> list[Any]:
    value = event.get(field, [])
    return value if isinstance(value, list) else [value]


def join_link(event: Any) -> str:
    for field in LINK_FIELDS:
        for value in _values(event, field):
            text = str(value).replace("&amp;", "&")
            for found in re.findall(r"https://[^\s<>\"'\\]+", text, re.IGNORECASE):
                link: str = found.rstrip(".,;:!?)]}")
                if kind(link):
                    return link
    return ""


def _declined(event: Any, owners: set[str]) -> bool:
    return any(
        str(person).lower().removeprefix("mailto:") in owners
        and str(person.params.get("PARTSTAT", "")).upper() == "DECLINED"
        for person in _values(event, "ATTENDEE")
        if hasattr(person, "params")
    )


def _skipped(event: Any, owners: set[str]) -> bool:
    return (
        not isinstance(event["DTSTART"].dt, datetime)  # an all-day event has only a date
        or str(event.get("X-MICROSOFT-CDO-ALLDAYEVENT", "")).upper() == "TRUE"
        or str(event.get("STATUS", "")).upper() == "CANCELLED"
        or _declined(event, owners)
    )


def _stop_series(_number: int, _frame: FrameType | None) -> None:
    raise TooSlow


def _far_away(series: list[Any], first: datetime, last: datetime) -> bool:
    """One event that does not repeat, on another day. Most of a calendar, so this saves time."""
    event = series[0]
    if len(series) > 1 or "RRULE" in event or "RDATE" in event or "DTSTART" not in event:
        return False
    start = event["DTSTART"].dt
    day = start.date() if isinstance(start, datetime) else start
    return isinstance(day, date) and not first.date() <= day <= last.date()


def _occurrences(calendar: Any, series: list[Any], first: datetime, last: datetime) -> list[Any]:
    from icalendar import Calendar
    from recurring_ical_events import of

    alone = Calendar()
    if zone := calendar.get("X-WR-TIMEZONE"):
        alone["X-WR-TIMEZONE"] = zone
    alone.subcomponents = series
    return list(of(alone).between(first, last))


def read(text: bytes, now: float, address: str = "") -> tuple[list[Meeting], int]:
    """The meetings of the coming hours, and how many series could not be read."""
    import recurring_ical_events  # noqa: F401 - here, or the first series would pay for its loading
    from icalendar import Calendar

    try:
        calendar: Any = Calendar.from_ical(text)
        events = calendar.walk("VEVENT")
    except Exception:  # noqa: BLE001
        raise Failed("it is not a calendar, or it is damaged") from None
    series: dict[str, list[Any]] = {}
    for number, event in enumerate(events):
        series.setdefault(str(event.get("UID", number)), []).append(event)
    # Google's address and a calendar's name have the player's email address in them.
    known = f"{unquote(urlsplit(address).path)} {calendar.get('X-WR-CALNAME', '')}".lower()
    owners = set(re.findall(r"[^\s/<>@:]+@[^\s/<>@:]+", known))
    # Two days more on both sides, so that a time without a zone is never missed.
    first = datetime.fromtimestamp(now, UTC) - timedelta(days=2)
    last = first + timedelta(days=4, seconds=AHEAD_SECONDS)
    found: list[Meeting] = []
    bad = 0
    signal.signal(signal.SIGVTALRM, _stop_series)
    for one in series.values():
        try:
            signal.setitimer(signal.ITIMER_VIRTUAL, SERIES_SECONDS)
            if not _far_away(one, first, last):
                found += _meetings(_occurrences(calendar, one, first, last), now, owners)
        except (Exception, TooSlow):  # noqa: BLE001
            bad += 1
        finally:
            signal.setitimer(signal.ITIMER_VIRTUAL, 0)
    return sorted(found)[:MOST_MEETINGS], bad


def _meetings(events: list[Any], now: float, owners: set[str]) -> Iterator[Meeting]:
    for event in events:
        if _skipped(event, owners):
            continue
        # A time that still has no zone is in the computer's own.
        start = event["DTSTART"].dt.timestamp()
        end = event["DTEND"].dt.timestamp() if "DTEND" in event else start
        if now - LATE_SECONDS < start <= now + AHEAD_SECONDS:
            yield Meeting(start, end, join_link(event))


class OnlyHttps(urllib.request.HTTPRedirectHandler):
    max_redirections = MOST_REDIRECTS

    def redirect_request(
        self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str, headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:  # fmt: skip
        if urlsplit(newurl).scheme != "https":
            raise Failed("it led to an address without https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(address: str) -> bytes:
    try:
        if urlsplit(address).scheme != "https":
            raise Failed("its address does not begin with https://")
        request = urllib.request.Request(address, headers={"User-Agent": "Fifthwheel"})
        with urllib.request.build_opener(OnlyHttps).open(request, timeout=ANSWER_SECONDS) as answer:
            text: bytes = answer.read(MOST_BYTES + 1)
    except Failed:
        raise
    except urllib.error.HTTPError as error:
        raise Failed(f"the server answered with error {error.code}") from None
    except Exception:  # noqa: BLE001
        raise Failed("no answer, or no safe connection") from None
    if len(text) > MOST_BYTES:
        raise Failed(f"it is larger than {MOST_BYTES // 1_000_000} MB")
    return text


def main() -> None:
    os.nice(10)
    # If Fifthwheel is gone, this still ends. macOS may refuse a limit on memory.
    for what, most in (
        (resource.RLIMIT_CPU, int(TOTAL_SECONDS)),
        (resource.RLIMIT_AS, MOST_MEMORY),
    ):
        with suppress(ValueError, OSError):
            resource.setrlimit(what, (most, most))
    try:
        address = sys.stdin.read()
        meetings, bad = read(fetch(address), time.time(), address)
        print(json.dumps({"meetings": meetings, "bad": bad}))
    except Failed as problem:
        print(json.dumps({"failed": str(problem)}))
    except (Exception, TooSlow):  # noqa: BLE001
        print(json.dumps({"failed": "something unexpected in it"}))


if __name__ == "__main__":
    main()
