"""The next meeting, with made-up calendars from here or from a server on this computer."""

import asyncio
import contextlib
import http.server
import json
import logging
import ssl
import subprocess
import threading
import time
from datetime import UTC, datetime
from functools import partial
from types import SimpleNamespace

import aiohttp
import pytest
from test_app import open_page, running, until
from test_call import Desk

from fifthwheel import calendar_reader, next_meeting, sound
from fifthwheel.app import Fifthwheel, serve
from fifthwheel.calendar_reader import Failed, Meeting, fetch, kind, read
from fifthwheel.meet import ORIGIN
from fifthwheel.next_meeting import NextMeeting, address

MEET = "https://meet.google.com/abc-defg-hij"
ZOOM = "https://us02web.zoom.us/j/123?pwd=x"
SECRET = "private-0123abcd"
NOW = datetime(2026, 1, 14, 9, 0, tzinfo=UTC).timestamp()  # a Wednesday, 10:00 in Prague
OWN = "https://calendar.google.com/calendar/ical/me%40example.com/private-1/basic.ics"


@pytest.fixture(autouse=True)
def the_whole_log(caplog):
    caplog.set_level(logging.INFO)  # as the app does


def event(*lines, start="DTSTART:20260114T091000Z", uid="one"):
    return "\r\n".join(["BEGIN:VEVENT", f"UID:{uid}", start, *lines, "END:VEVENT", ""])


def calendar(*events, head=""):
    text = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{head}{''.join(events)}END:VCALENDAR\r\n"
    return text.encode()


def minutes(*events, head="", address=OWN):
    """When its meetings start, in minutes from now."""
    meetings, bad = read(calendar(*events, head=head), NOW, address)
    assert bad == 0
    return [(m.start - NOW) / 60 for m in meetings]


# Which link may be opened


@pytest.mark.parametrize(
    ("link", "name"),
    [
        (MEET, "Meet"),
        (MEET + "?authuser=0", "Meet"),
        ("https://MEET.google.com/abc-defg-hij", "Meet"),
        (ZOOM, "Zoom"),
        ("https://zoom.us/my/some.one", "Zoom"),
        (
            "https://teams.microsoft.com/l/meetup-join/19%3ameeting_a%40thread.v2/0?c=%7b%7d",
            "Teams",
        ),
        ("https://teams.live.com/meet/123?p=a", "Teams"),
        ("https://app.slack.com/huddle/T1/C1", "Slack"),
        ("", ""),
        ("http://meet.google.com/abc-defg-hij", ""),
        ("file:///etc/passwd", ""),
        ("javascript:alert(1)//meet.google.com/abc-defg-hij", ""),
        ("https://meet.google.com.evil.com/abc-defg-hij", ""),
        ("https://evilmeet.google.com/abc-defg-hij", ""),
        ("https://evilzoom.us/j/1", ""),
        ("https://.zoom.us/j/1", ""),
        ("https://google.com/abc-defg-hij", ""),
        ("https://evil.com/?https://zoom.us/j/1", ""),
        ("https://evil.com#https://zoom.us/j/1", ""),
        ("https://evil.com\\.zoom.us/j/1", ""),  # a browser reads the backslash as a slash
        ("https://evil.com%2f.zoom.us/j/1", ""),
        ("https://zoom.us@evil.com/j/1", ""),
        ("https://me@zoom.us/j/1", ""),
        ("https://me:pass@zoom.us/j/1", ""),
        ("https://zoom.us:8443/j/1", ""),
        ("https://zoom.us:/j/1", ""),
        ("https://zoom.us./j/1", ""),
        ("https://zооm.us/j/1", ""),  # Cyrillic letters
        ("https://zoom.us/j/1\n", ""),
        ("https://zoom.us/j/1 --help", ""),
        ("https://[zoom.us/j/1", ""),
        ("https://zoom.us/j/" + "1" * 2000, ""),
        ("https://meet.google.com/linkredirect?dest=https://evil.com", ""),
        ("https://meet.google.com/lookup/../linkredirect?dest=https://evil.com", ""),
        ("https://teams.microsoft.com/meet/%2E%2e/other", ""),
        ("https://zoom.us/download", ""),
    ],
)
def test_only_a_meeting_on_a_known_site_is_a_join_link(link, name):
    assert kind(link) == name


@pytest.mark.parametrize(
    ("lines", "link"),
    [
        ([f"X-GOOGLE-CONFERENCE:{MEET}", f"LOCATION:{ZOOM}", f"DESCRIPTION:{ZOOM}"], MEET),
        ([f"DESCRIPTION:{MEET}", f"CONFERENCE;VALUE=URI:{ZOOM}"], ZOOM),
        ([f"DESCRIPTION:{MEET}", f"LOCATION:Room 1\\, {ZOOM}"], ZOOM),
        (["X-GOOGLE-CONFERENCE:https://evil.com/", f"DESCRIPTION:Join ({MEET})."], MEET),
        ([f'DESCRIPTION:<a href="{ZOOM}&amp;b=1">https://zoom.us/download</a>'], f"{ZOOM}&b=1"),
        (["DESCRIPTION:https://evil.com/?u=https://zoom.us/j/1"], ""),
        ([], ""),
    ],
)
def test_the_calendars_own_field_comes_before_the_description(lines, link):
    [meeting], _ = read(calendar(event(*lines)), NOW)
    assert meeting.link == link


# Which events count


def test_all_day_cancelled_and_declined_events_are_left_out():
    declined = "ATTENDEE;CN=Me;PARTSTAT=DECLINED:mailto:Me@example.com"
    other = "ATTENDEE;PARTSTAT=DECLINED:mailto:you@example.com"
    accepted = "ATTENDEE;PARTSTAT=ACCEPTED:mailto:me@example.com"
    assert minutes(event(start="DTSTART;VALUE=DATE:20260114")) == []
    assert minutes(event("X-MICROSOFT-CDO-ALLDAYEVENT:TRUE")) == []
    assert minutes(event("STATUS:CANCELLED")) == []
    assert minutes(event(declined, accepted.replace("me@", "third@"))) == []
    assert minutes(event(declined), head="X-WR-CALNAME:me@example.com\r\n", address="") == []
    assert minutes(event(accepted, other)) == [10]
    assert minutes(event(declined), address="https://example.com/x") == [10]  # whose, unknown


def test_time_zones():
    prague = "DTSTART;TZID=Europe/Prague:20260114T101000"
    windows = "DTSTART;TZID=Central Europe Standard Time:20260114T101000"
    floating = "DTSTART:20260114T101000"
    assert minutes(event(start=prague)) == minutes(event(start=windows)) == [10]
    assert minutes(event(start=floating), head="X-WR-TIMEZONE:Europe/Prague\r\n") == [10]


def test_a_time_without_any_zone_is_the_computers(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    try:
        assert minutes(event(start="DTSTART:20260114T181000")) == [10]
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_zone_that_only_the_calendar_knows():
    zone = (
        "BEGIN:VTIMEZONE\r\nTZID:Desk\r\nBEGIN:STANDARD\r\nDTSTART:19700101T000000\r\n"
        "TZOFFSETFROM:+0300\r\nTZOFFSETTO:+0300\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n"
    )
    assert minutes(event(start="DTSTART;TZID=Desk:20260114T121000"), head=zone) == [10]


def test_repeated_events_with_exceptions():
    # Since the summer, so that the clocks have changed in between.
    start = "DTSTART;TZID=Europe/Prague:20250702T101000"
    weekly = event("RRULE:FREQ=WEEKLY", f"X-GOOGLE-CONFERENCE:{MEET}", start=start)
    this = "RECURRENCE-ID;TZID=Europe/Prague:20260114T101000"
    moved = event(this, start="DTSTART;TZID=Europe/Prague:20260114T103000")
    cancelled = event(this, "STATUS:CANCELLED", start=start.replace("20250702", "20260114"))
    left_out = "EXDATE;TZID=Europe/Prague:20260114T101000"
    assert minutes(weekly) == [10]
    assert read(calendar(weekly), NOW)[0][0].link == MEET
    assert minutes(weekly, moved) == minutes(moved, weekly) == [30]
    assert minutes(weekly, cancelled) == []
    assert minutes(event("RRULE:FREQ=WEEKLY", left_out, start=start)) == []
    assert minutes(event("RRULE:FREQ=WEEKLY;UNTIL=20260113T000000Z", start=start)) == []
    assert minutes(event("RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=TH", start=start)) == []


def test_only_the_coming_hours_are_kept():
    at = [f"DTSTART:20260114T{clock}00Z" for clock in ("0849", "0851", "2100", "2101")]
    events = [event("DTEND:20260114T230000Z", start=s, uid=s) for s in at]
    meetings, _ = read(calendar(*events), NOW)
    assert [(m.start - NOW) / 60 for m in meetings] == [-9, 720]
    assert meetings[0].end - NOW == 14 * 3600


@pytest.mark.parametrize(
    "bad",
    [
        event("RRULE:FREQ=SECONDLY", start="DTSTART:19700101T000000Z", uid="bad"),
        # The 30th of February, looked for until the year 9999.
        event(
            "RRULE:FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30", start="DTSTART:00010101T000000Z", uid="x"
        ),
        event(start="DTSTART:soon", uid="bad"),
    ],
)
def test_an_odd_invitation_does_not_take_the_others_along(bad, monkeypatch):
    monkeypatch.setattr(calendar_reader, "SERIES_SECONDS", 0.2)
    started = time.process_time()
    meetings, count = read(calendar(bad, event()), NOW)
    assert [m.start for m in meetings] == [NOW + 600]
    assert count == 1
    assert time.process_time() - started < 5


@pytest.mark.parametrize("text", [b"", b"<html>Private title</html>", calendar(event())[:-20]])
def test_a_damaged_calendar(text):
    with pytest.raises(Failed) as failed:
        read(text, NOW)
    assert str(failed.value) == "it is not a calendar, or it is damaged"


# Which meeting


def upcoming(*meetings):
    """With a clock that can be moved. Each meeting is minutes to the start, length and link."""
    clock = SimpleNamespace(now=NOW)
    meeting = NextMeeting("https://example.com", clock=lambda: clock.now)
    meeting.meetings = [Meeting(NOW + s * 60, NOW + (s + n) * 60, link) for s, n, link in meetings]
    meeting.looked = True
    return meeting, clock


def test_the_words():
    meeting, clock = upcoming((200, 30, MEET))
    assert (meeting.lines(), meeting.header()) == (["Next meeting in 3 h 20 min, on Meet"], "")
    said = {}
    for left in (120, 60, 11, 10, 0.1, 0, -0.9, -1, -9.9, -10):
        clock.now = NOW + (200 - left) * 60
        pad = meeting.pad()
        said[left] = (meeting.lines()[0], meeting.header(), pad and pad.role)
    assert said == {
        120: ("Next meeting in 2 h, on Meet", "", None),
        60: ("Next meeting in 1 h, on Meet", "", None),
        11: ("Next meeting in 11 min, on Meet", "", None),
        10: ("Next meeting in 10 min, on Meet", "Next meeting in 10 min", "In 10 min"),
        0.1: ("Next meeting in 1 min, on Meet", "Next meeting in 1 min", "In 1 min"),
        0: ("Meeting starts now, on Meet", "Meeting starts now", "Now"),
        -0.9: ("Meeting starts now, on Meet", "Meeting starts now", "Now"),
        -1: ("Meeting started 1 min ago, on Meet", "", "1 min ago"),
        -9.9: ("Meeting started 9 min ago, on Meet", "", "9 min ago"),
        -10: ("No meeting in the next 12 hours", "", None),
    }


def test_overlapping_meetings(opened):
    # One that runs for hours, one that has just started, and two that start together.
    meeting, clock = upcoming((-60, 300, ZOOM), (-2, 60, ZOOM), (8, 30, ""), (8, 60, MEET))
    assert meeting.lines() == ["Next meeting in 8 min, on Meet"]
    assert meeting.pad().label == "Join Meet"
    clock.now = NOW - 180  # the one with Zoom starts first
    assert meeting.pad().role == "In 1 min"
    meeting, _ = upcoming((-2, 60, ZOOM), (3, 30, ""), (90, 30, MEET))
    assert meeting.lines() == ["Next meeting in 3 min"]
    assert (meeting.pad().role, meeting.pad().label) == ("2 min ago", "Join Zoom")
    meeting.join(1.0)
    assert opened == [ZOOM]
    ended, _ = upcoming((-9, 5, MEET))
    assert ended.pad() is None


# Pad 4


@pytest.fixture
def desk(tmp_path):
    desk = Desk(tmp_path)
    desk.call.meeting, desk.clock = upcoming((12, 30, MEET))
    return desk


def pad_4(desk):
    pad = desk.call.pads()[4]
    return pad.colour, pad.role, pad.label


def test_pad_4_joins_shortly_before_the_meeting(desk, opened):
    assert pad_4(desk) == ("off", "No call", "Raise hand")
    desk.press(4)
    desk.clock.now += 180
    assert pad_4(desk) == ("blue", "In 9 min", "Join Meet")
    desk.settle(5)
    assert opened == []  # nothing opens by itself
    desk.press(4)
    desk.release(4)
    desk.settle(1)
    desk.press(4)
    assert opened == [MEET]  # a second press does not open a second page
    desk.settle(3)
    desk.press(4)
    assert opened == [MEET, MEET]
    desk.clock.now += 20 * 60
    assert pad_4(desk) == ("off", "No call", "Raise hand")


def test_a_press_meant_for_join_does_not_raise_the_hand(desk, opened):
    desk.clock.now += 180
    desk.settle()
    desk.meet.join()
    desk.press(4)  # before the app has looked at the call at all
    assert "press again" in desk.call.view()["warnings"][0]
    desk.settle(0.9)
    assert pad_4(desk) == ("blue", "Down", "Raise hand")
    desk.press(4)
    assert desk.meet.take() == []
    desk.settle(0.2)
    desk.press(4)
    assert desk.meet.take() == [("hand", True)]
    desk.meet.calls = 0
    desk.press(4)  # meant for the hand, just after the call has ended
    assert opened == []
    desk.settle(1.1)
    desk.press(4)
    assert opened == [MEET]


def test_calendar_news_never_changes_what_a_press_means(desk, opened):
    known, none = desk.call.meeting.meetings, []
    desk.clock.now += 180
    # News during a call leaves the pad alone.
    desk.meet.join()
    for desk.call.meeting.meetings in (none, known, none, known):
        desk.settle(2)
        assert pad_4(desk) == ("blue", "Down", "Raise hand")
    # A call ends with nothing to join, and the news comes just after it.
    desk.call.meeting.meetings = none
    desk.settle()
    desk.meet.calls = 0
    desk.settle(0.2)
    desk.call.meeting.meetings = known
    desk.press(4)  # meant for the hand
    assert opened == []
    # The meeting is taken away, and a call begins just after that.
    desk.settle(2)
    desk.call.meeting.meetings = none
    desk.settle(0.2)
    desk.meet.join()
    desk.press(4)  # meant for Join
    assert desk.meet.take() == []
    # The extension is lost, and comes back after the call.
    desk.call.meeting.meetings = known
    desk.meet.lose()
    desk.settle(2)
    desk.meet.lost = False
    desk.press(4)
    assert opened == []
    desk.settle(1.1)
    desk.press(4)
    assert opened == [MEET]


def test_the_page_says_that_it_asks_the_browser(desk):
    desk.clock.now += 180
    desk.press(4)
    asking = "Opening the meeting in your browser"
    assert desk.call.view()["next_meeting"] == [asking]
    desk.clock.now += 6
    assert desk.call.view()["next_meeting"] == ["Next meeting in 9 min, on Meet"]


def test_no_join_while_a_call_may_be_open(desk, opened):
    desk.clock.now += 180
    desk.meet.calls = 2
    desk.settle(2)
    desk.press(4)
    desk.meet.lose()
    desk.settle(2)
    assert pad_4(desk)[2] == "Raise hand"
    desk.press(4)
    assert opened == []


def test_without_a_browser_the_page_says_so(desk, monkeypatch, caplog):
    monkeypatch.setattr(next_meeting, "open_link", lambda _link: False)
    desk.clock.now += 180
    desk.press(4)
    assert "Opening" not in str(desk.call.view()["next_meeting"])
    assert desk.call.view()["warnings"] == ["Found no browser to open the meeting with."]
    assert MEET not in caplog.text


# The address in the player's file


@pytest.fixture
def config(tmp_path):
    def config(text, mode=0o600):
        path = tmp_path / "config.toml"
        path.write_text(text)
        path.chmod(mode)
        return path

    return config


def test_it_is_off_until_the_player_writes_an_address(config, tmp_path, caplog):
    assert address(tmp_path / "missing.toml") == ""
    assert address(config("auto_call_mode = true", 0o644)) == ""
    assert not caplog.records
    assert address(config(f'calendar = "https://example.com/{SECRET}"')) == (
        f"https://example.com/{SECRET}"
    )
    assert not caplog.records


def test_a_file_that_others_can_read_is_named_without_the_address(config, caplog):
    assert address(config(f'calendar = "https://example.com/{SECRET}"', 0o644))
    assert "chmod 600" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.parametrize(
    "value",
    [
        f'"http://example.com/{SECRET}"',
        f'"webcal://example.com/{SECRET}"',
        f'"{SECRET}"',
        f'"https:///{SECRET}"',
        f'"https://[{SECRET}"',
        f'"https://example.com/{SECRET}\\n"',
        f'["https://example.com/{SECRET}"]',
    ],
)
def test_a_wrong_address_is_not_repeated_in_the_log(value, config, caplog):
    assert address(config(f"calendar = {value}")) == ""
    assert "calendar = " in caplog.text
    assert SECRET not in caplog.text


# Reading it, from a server on this computer


@pytest.fixture
def server(tmp_path, monkeypatch):
    """`answer` is the body, or a status with a Location."""
    key, certificate = tmp_path / "key.pem", tmp_path / "certificate.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
         "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
         "-keyout", key, "-out", certificate],
        check=True, capture_output=True,
    )  # fmt: skip
    state = SimpleNamespace(answer=b"", asked=[])

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            state.asked.append(self.path)
            status, where = state.answer if isinstance(state.answer, tuple) else (200, "")
            self.send_response(status)
            if where:
                self.send_header("Location", where)
            self.end_headers()
            if status == 200:
                with contextlib.suppress(OSError):  # it hangs up when that is too much
                    self.wfile.write(state.answer)

        def log_message(self, *_args): ...

    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    web.socket = context.wrap_socket(web.socket, server_side=True)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    state.host = f"127.0.0.1:{web.server_port}"
    state.address = f"https://{state.host}/{SECRET}/basic.ics"
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate))
    yield state
    web.shutdown()
    web.server_close()


def failure(address):
    with pytest.raises(Failed) as failed:
        fetch(address)
    assert SECRET not in str(failed.value)
    assert failed.value.__cause__ is None
    return str(failed.value)


def test_only_https_even_after_a_redirect(server, monkeypatch):
    server.answer = b"text"
    assert fetch(server.address) == b"text"
    server.answer = (302, f"http://{server.host}/{SECRET}")
    assert "without https" in failure(server.address)
    server.answer = (302, f"file:///{SECRET}")
    assert "error 302" in failure(server.address)
    server.asked.clear()
    server.answer = (302, server.address)  # round and round
    assert "error 302" in failure(server.address)
    assert len(server.asked) <= 5
    assert "https://" in failure(f"http://{server.host}/{SECRET}")
    assert "https://" in failure(f"file:///{SECRET}")
    server.answer = (404, "")
    assert failure(server.address) == "the server answered with error 404"
    monkeypatch.delenv("SSL_CERT_FILE")  # nobody vouches for the server
    assert "no safe connection" in failure(server.address)


def test_a_calendar_that_is_too_large(server, monkeypatch):
    monkeypatch.setattr(calendar_reader, "MOST_BYTES", 1000)
    server.answer = b"x" * 1000
    assert len(fetch(server.address)) == 1000
    server.answer += b"x"
    assert "larger" in failure(server.address)


def soon(*lines):
    """A calendar with a meeting in five minutes."""
    start = datetime.fromtimestamp(time.time() + 290, UTC)
    return calendar(event("SUMMARY:Private title", *lines, start=f"DTSTART:{start:%Y%m%dT%H%M%SZ}"))


async def test_failures_wait_longer_and_known_meetings_stay(server, monkeypatch, caplog):
    waits, changes = [], []
    answers = [soon(), b"Private title", b"Private title", (404, ""), soon()]
    clock = SimpleNamespace(now=time.time())
    meeting = NextMeeting(server.address, clock=lambda: clock.now)
    said = []
    server.answer = answers.pop(0)

    async def wait(seconds):
        waits.append(seconds)
        said.append(meeting.lines())
        if not answers:
            raise asyncio.CancelledError
        server.answer = answers.pop(0)

    monkeypatch.setattr(meeting, "_wait", wait)
    with pytest.raises(asyncio.CancelledError):
        await meeting.follow(lambda: changes.append(1))
    assert waits == [300, 60, 120, 240, 300]
    assert len(changes) == 5
    good, bad = ["Next meeting in 5 min"], ["Next meeting in 5 min", "Calendar not available"]
    assert said == [good, bad, bad, bad, good]
    assert [r.levelname for r in caplog.records] == ["WARNING"] * 2  # one for each new reason
    assert SECRET not in caplog.text
    assert "Private" not in caplog.text


async def test_the_wait_ends_when_the_computer_wakes_up(monkeypatch):
    monkeypatch.setattr(next_meeting, "CLOCK_SECONDS", 0.01)
    for jump in (8 * 3600, -3600):  # a night asleep, and a clock that is set back
        meeting, clock = upcoming()
        waiting = asyncio.create_task(meeting._wait(300))
        await asyncio.sleep(0.05)
        clock.now += 200
        await asyncio.sleep(0.05)
        assert not waiting.done()
        clock.now += jump
        await asyncio.wait_for(waiting, 2)


async def test_the_program_reads_the_players_file(server, unused_tcp_port, monkeypatch, tmp_path):
    (tmp_path / "fifthwheel").mkdir()
    file = tmp_path / "fifthwheel/config.toml"
    file.write_text(f'calendar = "{server.address}"')
    file.chmod(0o600)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")
    # serve() by itself would play aloud, and look for the real MiniLab and tray.
    monkeypatch.setattr(sound, "Synth", partial(sound.Synth, driver=None))
    made_up = partial(Fifthwheel, device_name="No such MiniLab", data=tmp_path)
    monkeypatch.setattr("fifthwheel.app.Fifthwheel", made_up)
    monkeypatch.setattr("fifthwheel.app.watch_camera", lambda _call: asyncio.sleep(0))
    monkeypatch.setattr("fifthwheel.app.desktop_audio", lambda _apps: None)
    program = asyncio.create_task(serve(unused_tcp_port))
    try:
        await until(lambda: server.asked, 20)
    finally:
        program.cancel()
        await asyncio.gather(program, return_exceptions=True)
    assert server.asked == [f"/{SECRET}/basic.ics"]


async def test_a_reader_that_hangs_or_dies_is_ended(monkeypatch, tmp_path, caplog):
    (tmp_path / "slow_reader.py").write_text("import time; time.sleep(60)")
    (tmp_path / "dead_reader.py").write_text("raise SystemExit(1)")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setattr(next_meeting, "TOTAL_SECONDS", 0.5)
    started = []
    real = asyncio.create_subprocess_exec

    async def spy(*args, **options):
        started.append(await real(*args, **options))
        return started[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    meeting = NextMeeting(f"https://example.com/{SECRET}")
    monkeypatch.setattr(next_meeting, "READER", "slow_reader")
    assert await meeting._look() == "reading it took too long"
    task = asyncio.create_task(meeting._look())
    await until(lambda: len(started) == 2)
    task.cancel()  # Fifthwheel stops
    await asyncio.gather(task, return_exceptions=True)
    assert all(process.returncode is not None for process in started)
    monkeypatch.setattr(next_meeting, "TOTAL_SECONDS", 10)
    monkeypatch.setattr(next_meeting, "READER", "dead_reader")
    assert "too much" in await meeting._look()


async def test_a_mistake_in_reading_does_not_stop_the_app(monkeypatch, caplog):
    meeting = NextMeeting(f"https://example.com/{SECRET}")

    async def wrong():
        raise ValueError(f"https://example.com/{SECRET}")

    monkeypatch.setattr(meeting, "_look", wrong)
    task = asyncio.create_task(meeting.follow(lambda: None))
    await until(lambda: meeting.failed)
    assert not task.done()
    task.cancel()
    assert meeting.lines() == ["Calendar not available"]
    assert "ValueError" in caplog.text
    assert SECRET not in caplog.text


async def test_the_next_meeting_through_the_whole_app(
    server, unused_tcp_port, monkeypatch, opened, caplog, tmp_path
):
    monkeypatch.setattr("fifthwheel.app.watch_camera", lambda _call: asyncio.sleep(0))
    commands = []
    real = asyncio.create_subprocess_exec

    async def spy(*args, **options):
        commands.append(args)
        return await real(*args, **options)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    server.answer = soon("DESCRIPTION:Private words", f"X-GOOGLE-CONFERENCE:{MEET}")
    url = f"http://127.0.0.1:{unused_tcp_port}/extension"
    async with (
        running(unused_tcp_port, data=tmp_path, calendar=server.address) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        await until(lambda: app.meeting.looked, 20)
        state = await page.settle()
        assert (state["mode"], state["next_meeting"]) == ("Jam", "Next meeting in 5 min")
        app.modes.current = app.call
        app._refresh()
        state = await page.settle()
        assert state["view"]["next_meeting"] == ["Next meeting in 5 min, on Meet"]
        assert state["pads"][3]["label"] == "Join Meet"
        await until(lambda: fake.lights[4] == "blue")
        assert opened == []
        fake.pad(4)
        await until(lambda: opened)
        fake.pad(4, down=False)
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json({"calls": [{"mic": "off", "camera": "off", "hand": "off"}]})
        await until(lambda: app.link.calls == 1)
        fake.pad(4)
        await until(lambda: app.call.notice)
        assert "hand" not in app.link._waiting
        shown = json.dumps(await page.settle())
        assert opened == [MEET]
        await chrome.close()
    kept = "".join(path.read_text() for path in tmp_path.glob("*.json"))
    for text in (shown, kept, caplog.text, str(commands)):
        for secret in (SECRET, "Private", MEET):
            assert secret not in text
    assert commands


async def test_without_an_address_nothing_is_read(unused_tcp_port, monkeypatch):
    async def never(*_args, **_options):
        raise AssertionError("it started a program")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", never)
    async with running(unused_tcp_port) as (app, _fake):
        await asyncio.sleep(0.1)
        assert app.meeting.lines() == []
        assert app.view()["next_meeting"] == ""
