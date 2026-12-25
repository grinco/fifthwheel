"""Code's own dials 4, 6 and 7, and the sound when a session needs the player."""

import json
import re

import aiohttp
import pytest
from helpers import FakeSound
from test_app import open_page, running, until
from test_focus import choose

from fifthwheel import code as code_module
from fifthwheel import hook, sessions
from fifthwheel.code import DARKEST, SAMPLE_SECONDS, Code
from fifthwheel.device import DialAt, Key
from fifthwheel.focus import BREAK, FOCUS
from fifthwheel.jam import Jam
from fifthwheel.meet import ORIGIN
from fifthwheel.memory import Saved
from fifthwheel.server import STATIC
from fifthwheel.sessions import CALL_SECONDS, Report, Sessions

ALERT, KEYS, LIGHT = 76, 93, 73  # the controllers of dials 4, 6 and 7 on the MiniLab
SOON = CALL_SECONDS - 0.1


@pytest.fixture
def code():
    return Code(Jam(FakeSound()), Sessions(lambda place: True))


def hear(code, name, event, now, **more):
    code.hear(Report(event, name, name, **more), now)


def asks(code, name, now, **more):
    hear(code, name, "PermissionRequest", now, **{"tool": "Bash", **more})


def calls(code, start, end):
    """When the sound is due, looking every 0.1 s."""
    times = [start + n / 10 for n in range(round((end - start) * 10) + 1)]
    return [now for now in times if code.sound_due(now)]


def test_one_sound_for_each_need(code):
    hear(code, "api", "UserPromptSubmit", 0)
    assert not calls(code, 0, 10)
    asks(code, "api", 10)
    hear(code, "api", "Notification", 16, kind="permission_prompt")  # a reminder of the same
    assert calls(code, 10, 100) == [10 + CALL_SECONDS]
    hear(code, "api", "PostToolUse", 100, tool="Bash")
    asks(code, "api", 101)
    assert calls(code, 100, 200) == [101 + CALL_SECONDS]


def test_a_question_that_reports_itself_twice_is_one(code):
    hear(code, "api", "PreToolUse", 0, tool="AskUserQuestion")
    assert calls(code, 0, 7) == [CALL_SECONDS]
    hear(code, "api", "PermissionRequest", 7, tool="AskUserQuestion")
    assert not calls(code, 7, 100)


@pytest.mark.parametrize("answer", ["PostToolUse", "UserPromptSubmit", "Interrupt", "SessionEnd"])
def test_a_quick_answer_makes_no_sound(code, answer):
    asks(code, "api", 0)
    assert not calls(code, 0, SOON)
    hear(code, "api", answer, SOON, tool="Bash")
    assert not calls(code, SOON, 100)


def test_another_question_sounds_while_an_approved_command_still_runs(code):
    asks(code, "api", 0)
    assert calls(code, 0, 60) == [CALL_SECONDS]
    asks(code, "api", 60, agent="helper")
    assert calls(code, 60, 100) == [60 + CALL_SECONDS]


def test_many_sessions_make_no_burst(code):
    for n in range(12):  # also those without a pad
        asks(code, f"s{n}", n / 4)
    assert calls(code, 0, 100) == [CALL_SECONDS]
    times = []
    for n in range(12):  # one each second
        asks(code, f"s{n}", 100 + n, agent="helper")
        times += calls(code, 100 + n, 100.9 + n)
    assert times == [105, 111]  # 100-105, then 106-111


def test_done_and_errors_make_no_sound(code):
    for event in ("Stop", "StopFailure", "SessionStart"):
        hear(code, "api", event, 0)
        assert not calls(code, 0, 20)


def test_a_focus_lets_it_through_and_a_break_does_not(code):
    code.focus.running = FOCUS
    asks(code, "api", 0)
    assert calls(code, 0, 10) == [CALL_SECONDS]
    code.focus.running = BREAK
    asks(code, "web", 10)
    assert not calls(code, 10, 20)
    code.focus.running = ""
    assert not calls(code, 20, 30)  # nor late


def turn(code, dial, *positions, now=0.0):
    for position in positions:
        code.handle(DialAt(dial, position), now)


def shown(code, dial):
    return code.dial_view()[dial - 1]["text"]


def test_dial_4_lets_the_player_hear_the_volume_once(code):
    turn(code, 4, 60)  # only says where the dial is
    assert not calls(code, 0, 2)
    for n in range(20):
        turn(code, 4, 61 + n, now=2 + n / 10)
        assert not code.sound_due(2 + n / 10)
    assert calls(code, 4, 10) == [pytest.approx(3.9 + SAMPLE_SECONDS, abs=0.11)]


def test_dial_4_goes_down_to_off(code):
    turn(code, 4, 60, 0)
    assert shown(code, 4) == "Off"
    asks(code, "api", 0)
    assert not calls(code, 0, 20)
    turn(code, 4, 40, now=20)
    assert shown(code, 4) != "Off"
    assert len(calls(code, 20, 40)) == 1  # to hear the volume, and not for the old question


def test_leaving_code_takes_back_the_sample(code):
    turn(code, 4, 60, 50)
    code.stop()
    assert not calls(code, 0, 10)


def test_dial_7_never_makes_the_page_too_dark(code):
    assert shown(code, 7) == "100%"
    turn(code, 7, 50, 0)
    assert shown(code, 7) == f"{DARKEST}%"
    turn(code, 7, 127)
    assert shown(code, 7) == "100%"


def test_dials_4_and_7_do_not_jump_when_code_opens_again(code):
    turn(code, 4, 60, 40)
    turn(code, 7, 60, 30)
    before = code.settings()
    code.stop()
    code.start()
    turn(code, 4, 127)
    turn(code, 7, 0)
    assert code.settings() == before


def test_the_volume_of_the_keys_is_the_one_of_jam(code):
    jam = code.jam
    jam.handle(DialAt(5, 10), 0)
    code.start()
    turn(code, 6, 100)
    assert shown(code, 6) == "80%"  # dial 5 stood elsewhere, and this one does not jump
    turn(code, 6, 0)
    assert (shown(code, 6), jam.dials[5].number) == ("0%", 0)
    assert jam.sound.take()[-1] == ("level", "keys", 0)
    turn(code, 6, 64)
    volume = jam.dials[5].value
    code.stop()
    jam.handle(DialAt(5, 10), 0)
    assert jam.dials[5].value == volume
    code.start()
    turn(code, 6, 90)
    assert jam.dials[5].value == volume


def test_keys_play_the_safe_notes_of_jam_and_end_with_code(code):
    sound = code.jam.sound
    sound.take()
    code.handle(Key(67, 90), 0)  # G, and then G sharp, which is not in the key of G
    code.handle(Key(68, 90), 0)
    code.handle(Key(67, 0), 0)
    code.handle(Key(71, 90), 0)
    assert sound.take() == [("key_on", 67, 90), ("key_off", 67), ("key_on", 71, 90)]
    code.stop()
    assert sound.take() == [("key_off", 71), ("end_echo",)]
    assert not code.jam.held


def restored(saved):
    code, wrong = Code(Jam(FakeSound())), []
    code.restore(Saved(saved, wrong))
    return code, wrong


def test_the_dials_are_remembered_and_off_stays_off(code):
    turn(code, 4, 60, 0)
    turn(code, 7, 60, 0)
    again, wrong = restored(json.loads(json.dumps(code.settings())))
    assert (shown(again, 4), shown(again, 7), wrong) == ("Off", f"{DARKEST}%", [])
    assert not calls(again, 0, 10)


@pytest.mark.parametrize(("value", "text"), [(0, "Off"), (0.05, "20%"), (0.5, "50%")])
def test_a_sound_that_is_on_starts_loud_enough_to_hear(value, text):
    assert shown(restored({"alert": value})[0], 4) == text


@pytest.mark.parametrize("bad", [None, True, -0.1, 1.1, 10**400, "1", [], {}])
def test_a_wrong_value_is_left_out(code, bad):
    again, wrong = restored({"alert": bad, "brightness": bad})
    assert again.settings() == code.settings()
    assert wrong == ["alert", "brightness"]


# Contrast at the lowest brightness


def contrast(one, other):
    """As in WCAG 2, after the page has multiplied both colours by the lowest brightness."""
    light = []
    for colour in (one, other):
        parts = [int(colour[i : i + 2], 16) / 255 * DARKEST / 100 for i in (1, 3, 5)]
        parts = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        light.append(sum(p * w for p, w in zip(parts, (0.2126, 0.7152, 0.0722), strict=True)))
    return (max(light) + 0.05) / (min(light) + 0.05)


def test_text_is_readable_at_the_lowest_brightness():
    colours = dict(re.findall(r"--(\w+): (#[0-9a-f]{6})\b", (STATIC / "style.css").read_text()))
    cards = ("red", "green", "yellow", "blue", "magenta", "cyan", "text")
    pairs = [("ink", card) for card in cards]
    pairs += [(text, back) for text in ("text", "soft") for back in ("bg", "panel", "deep", "off")]
    assert min(contrast(colours[a], colours[b]) for a, b in pairs) >= 4.5  # WCAG AA, small text


# The whole app


@pytest.fixture
async def rig(unused_tcp_port, tmp_path, monkeypatch):
    """Quick to call, and with a list of the sounds, which nobody hears."""

    async def quiet(_call): ...

    monkeypatch.setattr("fifthwheel.app.watch_camera", quiet)
    monkeypatch.setattr("fifthwheel.app.REMEMBER_SECONDS", 0.1)
    monkeypatch.setattr(sessions, "CALL_SECONDS", 0.3)
    monkeypatch.setattr(code_module, "SAMPLE_SECONDS", 0.2)
    async with running(unused_tcp_port, data=tmp_path) as (app, fake):
        app.alerts = []
        monkeypatch.setattr(app.synth, "alert", app.alerts.append)
        async with aiohttp.ClientSession() as session:
            app.session = session
            yield app, fake


async def report(app, name, event, tool="Bash"):
    """As the hook script sends it. Without a place, because no such Claude runs."""
    data = {"event": event, "session": name, "folder": name, "agent": "", "tool": tool,
            "kind": "", "place": None}  # fmt: skip
    url = f"http://127.0.0.1:{app.display.port}{hook.PATH}"
    async with app.session.post(url, json=data, headers={hook.HEADER: hook.HEADER_VALUE}) as answer:
        assert answer.status < 300
    await until(lambda: app.code.sessions.find(name))


async def need(app):
    """A new question. Gives the sounds for it."""
    app.alerts.clear()
    await report(app, "api", "UserPromptSubmit")
    await report(app, "api", "PermissionRequest")
    questions = app.code.sessions.find("api").waiting
    await until(lambda: questions[0].called)
    return app.alerts


async def test_the_sound_in_every_mode_and_when_it_is_left_out(rig):
    app, fake = rig
    assert await need(app) == [0.7]
    for pad, playing in ((14, lambda: app.jam.playing), (2, lambda: app.jam.ringing)):
        fake.pad(pad)
        fake.pad(pad, down=False)
        await until(playing)
        assert await need(app) == []
        assert playing()  # and it plays on
        fake.pad(pad)
        fake.pad(pad, down=False)
        await until(lambda playing=playing: not playing())
    app.jam.toggle_mute()
    assert await need(app) == []
    app.jam.toggle_mute()

    await choose(app, fake, 2)
    assert await need(app) == [0.7]
    fake.pad(13)  # Listen
    await until(lambda: app.lessons.listening)
    assert await need(app) == []
    fake.pad(13, down=False)
    for mode in (3, 4):
        await choose(app, fake, mode)
        assert await need(app) == [0.7]
    fake.keys.send_message([0x90, 67, 90])
    await until(lambda: app.jam.held)
    assert await need(app) == []  # the keys play in Code, too
    fake.keys.send_message([0x90, 67, 0])
    await until(lambda: not app.jam.held)

    app.auto_call = False
    url = f"http://127.0.0.1:{app.display.port}/extension"
    chrome = await app.session.ws_connect(url, origin=ORIGIN)
    await chrome.send_json({"calls": [{"mic": "off", "camera": "off", "hand": "off"}]})
    await until(lambda: app.link.calls == 1)
    assert await need(app) == []
    for position in (60, 50):  # nor to hear the volume
        fake.keys.send_message([0xB0, ALERT, position])
    await until(lambda: app.code._sample_at)
    await until(lambda: not app.code._sample_at)
    assert not app.alerts
    await chrome.close()
    await until(lambda: app.link.lost)  # the call may still go on
    assert await need(app) == []


async def test_the_dials_from_the_minilab_to_the_page_and_the_next_start(
    rig, unused_tcp_port_factory
):
    app, fake = rig

    async def turned(controller, *positions):
        for position in positions:
            fake.keys.send_message([0xB0, controller, position])
        return await page.settle()

    page = await open_page(app.session, app.display.port)
    assert (await page.settle())["brightness"] == 1
    await choose(app, fake, 4)
    state = await turned(LIGHT, 60, 0)
    assert [(d["number"], d["label"]) for d in state["dials"][3:7]] == [
        (4, "Needs you"), (5, "Action set"), (6, "Keys"), (7, "Page light"),
    ]  # fmt: skip
    assert state["brightness"] == DARKEST / 100
    await turned(ALERT, *range(60, 90))
    await until(lambda: app.alerts)
    assert app.alerts == [app.code.alert.value]
    assert (await turned(ALERT, 0))["dials"][3]["text"] == "Off"
    assert (await turned(KEYS, 60, 30))["dials"][5]["text"] == "40%"
    assert await need(app) == []
    await choose(app, fake, 1)
    state = await page.settle()
    assert state["brightness"] == DARKEST / 100
    assert state["dials"][4]["text"] == "40%"

    await app._write(app._settings())
    async with running(unused_tcp_port_factory(), data=app.data) as (again, _fake):
        assert again.code.settings() == {"alert": 0, "brightness": 0}
        assert again.jam.dials[5].number == 40
