"""The focus timer: alone with a made-up clock, and in the whole app with the fake MiniLab."""

import json

import aiohttp
import pytest
from test_app import DIAL_1_DOWN, DIAL_1_UP, open_page, running, until

from fifthwheel import focus as focus_module
from fifthwheel.device import DialAt
from fifthwheel.focus import BREAK, FOCUS, REST_SECONDS, Focus
from fifthwheel.meet import ORIGIN
from fifthwheel.memory import Saved

FOCUS_DIAL, BREAK_DIAL = 74, 71  # their controllers on the MiniLab


def chosen(minutes, rest=5):
    """As after a start that remembers these lengths."""
    focus = Focus()
    focus.restore(Saved({"focus": minutes, "break": rest}, []))
    return focus


def counting(minutes, rest=5):
    """It has just begun, at the time 2."""
    focus = chosen(minutes, rest)
    focus.turn(2, 64, 0)
    focus.tick(REST_SECONDS)
    assert focus.running == FOCUS
    return focus


def see(focus, now, mode="Jam", in_call=False):
    return focus.view(now, mode, in_call)


def turn_to(focus, minutes, now):
    """Dial 2, one place at a time from where it is."""
    dial = focus.focus
    if dial.position is None:
        focus.turn(2, 64, now)
    while focus.minutes != minutes:
        focus.turn(2, dial.position + (1 if focus.minutes < minutes else -1), now)


def test_dial_2_reaches_every_length_and_off():
    focus = Focus()
    seen = []
    for position in [*range(128), *range(126, -1, -1)]:
        focus.turn(2, position, 0)
        if focus.minutes not in seen[-1:]:
            seen.append(focus.minutes)
    assert seen == [*range(0, 61, 5), *range(55, -1, -5)]
    seen = []
    for position in range(128):
        focus.turn(3, position, 0)
        if focus.break_minutes not in seen[-1:]:
            seen.append(focus.break_minutes)
    assert seen == [5, 10, 15, 20, 25, 30]


@pytest.mark.parametrize("position", [0, 20, 127])
def test_the_first_touch_of_a_dial_does_not_jump(position):
    focus = chosen(25, 10)
    for _ in range(2):
        focus.turn(2, position, 0)
        focus.turn(3, position, 0)
        assert (focus.minutes, focus.break_minutes) == (25, 10)
        focus.leave()  # turned elsewhere meanwhile, as dial 2 is the tempo in Jam


def test_it_starts_when_the_dial_has_rested():
    focus = Focus()
    turn_to(focus, 10, 0)
    turn_to(focus, 25, 1.5)
    assert "25 min of focus start" in see(focus, 1.5)["say"]
    assert not focus.tick(3.4) and not focus.running
    focus.tick(3.5)
    assert see(focus, 3.5)["short"] == "Focus 25:00"
    assert see(focus, 63.7)["short"] == "Focus 24:00"
    assert see(focus, 3.5 + 1499.5)["left"] == "0:01"


def test_focus_then_break_then_it_waits():
    focus = counting(25)
    assert focus.tick(1501.9) == ""  # hours of ticks or one: only the clock counts
    assert focus.tick(1502) == FOCUS
    assert see(focus, 1502)["short"] == "Break 5:00"
    assert focus.tick(1502) == "" == focus.tick(1801.9)
    assert focus.tick(1802) == BREAK
    assert focus.tick(99999) == ""
    seen = see(focus, 99999)
    assert (focus.running, seen["short"], seen["left"]) == ("", "Break over", "")
    assert "turn dial 2" in seen["hint"] and "turn dial 2 a little" in seen["say"]
    focus.leave()
    focus.turn(2, 9, 100000)  # one touch is enough, wherever the dial is
    focus.tick(100002)
    assert see(focus, 100002)["short"] == "Focus 25:00"


def test_turning_to_0_stops_at_once():
    for now in (10, 400):  # in the focus, and in the break
        focus = counting(5)
        focus.tick(now)
        assert focus.running
        focus.turn(2, 0, now)
        assert (focus.running, see(focus, now)["short"]) == ("", "")
        assert focus.tick(now + 9999) == ""


def test_a_brush_of_the_dial_changes_nothing_and_another_length_starts_afresh():
    focus = counting(25)
    focus.turn(2, 65, 600)
    focus.tick(700)
    assert focus.minutes == 25 and see(focus, 700)["left"] == "13:22"
    turn_to(focus, 30, 700)
    turn_to(focus, 25, 701)  # and back
    focus.tick(703)
    assert see(focus, 703)["left"] == "13:19"
    turn_to(focus, 30, 703)
    focus.tick(705)
    assert see(focus, 705)["left"] == "30:00"


def test_nothing_ends_while_a_dial_turns():
    focus = counting(5)
    turn_to(focus, 10, 301)
    assert focus.tick(302.5) == ""
    assert focus.tick(303) == ""
    assert see(focus, 303)["short"] == "Focus 10:00"


def test_dial_3_changes_the_break_that_runs_and_never_starts_one():
    focus = chosen(25)
    focus.turn(3, 0, 0)
    focus.turn(3, 127, 1)
    focus.tick(10)
    assert not focus.running and focus.break_minutes == 30
    focus = counting(5, rest=20)
    focus.tick(302)
    focus.turn(3, 100, 902)
    focus.turn(3, 0, 902)  # 5 min, and 10 have passed
    assert focus.tick(903) == ""
    assert focus.tick(904) == BREAK


def test_only_the_lengths_are_remembered():
    focus = counting(25, 10)
    settings = json.loads(json.dumps(focus.settings()))
    assert settings == {"focus": 25, "break": 10}
    again = Focus()
    again.restore(Saved(settings, []))
    assert again.settings() == settings
    assert again.tick(99999) == "" and not again.running
    assert see(again, 0)["short"] == ""


@pytest.mark.parametrize("bad", [None, True, 7, 2.5, -5, 65, 10**400, "25", [], {}])
def test_a_wrong_length_is_left_out(bad):
    wrong = []
    focus = Focus()
    focus.restore(Saved({"focus": bad, "break": bad}, wrong))
    assert focus.settings() == {"focus": 0, "break": 5}
    assert wrong == ["focus", "break"]


def test_the_break_suggests_practice_where_it_helps():
    focus = counting(5)
    focus.tick(302)
    play = "hold dial 1, then press pad 1 for Jam or pad 2 for Lessons"
    assert play in see(focus, 302, "Code")["say"]
    assert play in see(focus, 302, "Call")["hint"]
    assert see(focus, 302, "Jam")["hint"] == ""  # the player is there already
    assert play not in str(see(focus, 302, "Call", in_call=True))
    assert play not in str(see(focus, 302, "Code", in_call=True))


# The whole app


@pytest.fixture
async def rig(unused_tcp_port, tmp_path, monkeypatch):
    """Quick to start, and with a list of the chimes, which nobody hears."""

    async def quiet(_call): ...

    monkeypatch.setattr("fifthwheel.app.watch_camera", quiet)
    monkeypatch.setattr(focus_module, "REST_SECONDS", 0.2)
    async with running(unused_tcp_port, data=tmp_path) as (app, fake):
        app.chimes = []
        monkeypatch.setattr(app.synth, "chime", lambda rising: app.chimes.append(rising))
        yield app, fake


async def choose(app, fake, pad):
    """The way to another mode, with the menu."""
    fake.keys.send_message(DIAL_1_DOWN)
    await until(lambda: app.modes.open)
    fake.keys.send_message(DIAL_1_UP)
    fake.pad(pad)
    fake.pad(pad, down=False)
    await until(lambda: app.modes.current is app.modes.modes[pad - 1])


def pass_minutes(app, minutes):
    """The time that counts goes on, without waiting for it."""
    app.code.focus._since -= minutes * 60


async def test_the_timer_in_the_running_app(rig, tmp_path):
    app, fake = rig
    focus = app.code.focus
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)

        async def shown(what, text):
            """The page is drawn up to 0.25 s later."""
            for _ in range(20):
                if text in (await page.settle())["focus"][what]:
                    return
            raise AssertionError(page.state["focus"])

        fake.keys.send_message([0xB0, FOCUS_DIAL, 30])  # in Jam this is the tempo
        await shown("say", "choose the minutes")
        await choose(app, fake, 4)
        for position in range(61):
            fake.keys.send_message([0xB0, BREAK_DIAL, position])
        for position in range(54):
            fake.keys.send_message([0xB0, FOCUS_DIAL, position])
        await until(lambda: focus.running == FOCUS)
        await shown("short", "Focus 24:5")
        assert page.state["dials"][1]["text"] == "25 min"
        assert page.state["dials"][2]["text"] == "15 min"

        await choose(app, fake, 2)  # it goes on in Lessons
        pass_minutes(app, 5)
        await shown("short", "Focus 19:")
        assert not app.chimes
        pass_minutes(app, 20)
        await until(lambda: focus.running == BREAK)
        await shown("short", "Break 14:5")
        assert app.modes.current is app.lessons  # never changes mode by itself
        pass_minutes(app, 15)
        await until(lambda: focus.over)
        assert app.chimes == [False, True]
        await shown("short", "Break over")
    assert json.loads(app._settings())["focus"] == {"focus": 25, "break": 15}


async def end_a_focus(app):
    """As if one began long ago. Gives the chimes at its end."""
    focus = app.code.focus
    app.chimes.clear()
    focus.focus.set(1)
    focus.running, focus._length, focus._since = FOCUS, 5, -1e9
    await until(lambda: focus.running == BREAK)
    return app.chimes


async def test_when_the_sound_is_left_out(rig):
    app, fake = rig
    assert await end_a_focus(app) == [False]
    for pad, playing in ((14, lambda: app.jam.playing), (2, lambda: app.jam.ringing)):
        fake.pad(pad)
        fake.pad(pad, down=False)
        await until(playing)
        assert await end_a_focus(app) == []
        assert playing()  # and it plays on
        fake.pad(pad)
        fake.pad(pad, down=False)
        await until(lambda playing=playing: not playing())
    fake.keys.send_message([0x90, 67, 90])
    await until(lambda: app.jam.held)
    assert await end_a_focus(app) == []
    fake.keys.send_message([0x90, 67, 0])
    await until(lambda: not app.jam.held)
    assert await end_a_focus(app) == [False]

    app.jam.toggle_mute()
    assert await end_a_focus(app) == []
    app.jam.toggle_mute()

    await choose(app, fake, 2)
    fake.pad(13)  # Listen
    await until(lambda: app.lessons.listening)
    assert await end_a_focus(app) == []
    fake.pad(13, down=False)
    await choose(app, fake, 4)
    assert await end_a_focus(app) == [False]

    url = f"http://127.0.0.1:{app.display.port}/extension"
    async with aiohttp.ClientSession() as session:
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json({"calls": [{"mic": "off", "camera": "off", "hand": "off"}]})
        await until(lambda: app.link.calls == 1)
        assert await end_a_focus(app) == []
        await chrome.close()
        await until(lambda: app.link.lost)  # the call may still go on
        assert await end_a_focus(app) == []


async def test_a_new_start_knows_the_lengths_and_counts_nothing(rig, unused_tcp_port_factory):
    app, fake = rig
    await choose(app, fake, 4)
    app.code.handle(DialAt(2, 0), 0)
    app.code.focus.restore(Saved({"focus": 45, "break": 15}, []))
    await end_a_focus(app)
    app.code.focus.focus.set(9)
    app.call.timer.warn.set(9)  # beside the settings of the meeting timer
    await app._write(app._settings())
    async with running(unused_tcp_port_factory(), data=app.data) as (again, _fake):
        focus = again.code.focus
        assert (focus.minutes, focus.break_minutes) == (45, 15)
        assert not (focus.running or focus.over)
        assert again.call.timer.warn.number == 9
