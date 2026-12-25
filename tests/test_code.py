import asyncio
import json
import random

import pytest
from helpers import FakeSound

from fifthwheel import code as code_module
from fifthwheel import system, terminal
from fifthwheel.code import ACTIONS, Code, work
from fifthwheel.device import LIGHT_VALUES, Click, DialAt, DialTurn, Key, Pad
from fifthwheel.jam import Jam
from fifthwheel.sessions import Place, Report, Sessions
from fifthwheel.terminal import SAFE_TEXT, Refused

PLACES = {name: Place(n, 1, "5.desk", n) for n, name in enumerate(("api", "web", "docs"), start=1)}


def hear(code, name, event, now=0.0, **more):
    code.hear(Report(event, name, name, place=PLACES.get(name), **more), now)


@pytest.fixture
def code():
    """Three sessions that are Done, on pads 1-3."""
    code = Code(Jam(FakeSound()), Sessions(lambda place: True))
    for name in PLACES:
        hear(code, name, "Stop")
    code.stop()  # as if the player had looked
    return code


def press(code, *pads, now=0.0):
    for pad in pads:
        code.handle(Pad(pad, True), now)
        code.handle(Pad(pad, False), now)


def asked(code):
    """The text that would be typed, and into which session."""
    return code.request and (code.request.text, code.request.session)


def test_pads_show_each_session(code):
    hear(code, "api", "UserPromptSubmit")
    hear(code, "docs", "PermissionRequest", tool="Bash")
    pads = code.pads()
    assert sorted(pads) == list(range(1, 17))
    shown = [(pads[n].colour, pads[n].role, pads[n].label, pads[n].blink) for n in range(1, 5)]
    assert shown == [
        ("blue", "Working, selected", "api", False),
        ("green", "Done", "web", False),
        ("yellow", "Needs you", "docs", True),
        ("off", "Empty", "No session", False),
    ]
    view = code.view()
    assert view["title"] == "docs needs you"
    hear(code, "docs", "StopFailure")
    assert (code.pads()[3].colour, code.pads()[3].blink) == ("red", True)


def test_strip_says_news_until_the_player_has_looked(code):
    assert code.strip() == {"news": "", "rest": ""}  # all Done, and seen
    hear(code, "web", "UserPromptSubmit")
    code.tick(200)
    assert code.strip() == {"news": "", "rest": "Claude: web is working, 3 min"}
    hear(code, "docs", "PermissionRequest", 200, tool="Bash")
    hear(code, "web", "Stop", 201)
    assert code.strip() == {"news": "Claude needs you: docs. Claude is done: web", "rest": ""}
    hear(code, "web", "Notification", 261, kind="idle_prompt")  # nothing new, and not yet seen
    assert "Claude is done: web" in code.strip()["news"]
    code.stop()  # the player was in Code and leaves it
    assert code.strip() == {"news": "", "rest": "Claude: docs needs you"}
    hear(code, "docs", "PostToolUse", 262, tool="Bash")
    hear(code, "docs", "PermissionRequest", 263, tool="Bash")  # a new question
    assert code.strip()["news"] == "Claude needs you: docs"
    hear(code, "docs", "UserPromptSubmit", 264)  # answered in the terminal
    assert code.strip() == {"news": "", "rest": "Claude: docs is working"}


@pytest.mark.parametrize("event", ["SessionStart", "Interrupt"])
def test_what_the_player_did_in_the_terminal_is_no_news(code, event):
    hear(code, "api", "UserPromptSubmit")
    hear(code, "api", event, 1)
    hear(code, "new", "SessionStart", 1, kind="startup")
    assert code.strip() == {"news": "", "rest": ""}


def test_strip_counts_sessions_and_never_names_a_tool(code):
    for name in PLACES:
        hear(code, name, "UserPromptSubmit")
    assert code.strip()["rest"] == "Claude: api is working, and 2 more"
    code.tick(600)
    assert code.strip()["rest"] == "Claude: api has said nothing for over 10 min, and 2 more"
    hear(code, "api", "StopFailure", 600)
    hear(code, "web", "PermissionRequest", 600, tool="Bash")
    hear(code, "docs", "PermissionRequest", 600, tool="Bash")
    news = "Claude needs you: web, and 1 more. Claude stopped on an error: api"
    assert code.strip() == {"news": news, "rest": ""}


def test_pad_selects_and_asks_for_the_window(code):
    press(code, 2)
    assert code.pads()[2].role == "Done, selected"
    assert asked(code) == ("", "web")
    press(code, 7)  # no session there
    assert code.selected == "web"


def test_an_action_is_sent_by_the_second_press(code):
    press(code, 10)
    text = ACTIONS["Daily"]["Run tests"]
    assert code.request is None
    assert code.pads()[10].blink
    armed = code.view()["armed"]
    assert (armed["text"], armed["to"], armed["window"]) == (text, "api", "GNU screen window 1")
    press(code, 10, now=2.9)
    assert asked(code) == (text, "api")
    assert code.armed is None


def test_time_disarms(code):
    press(code, 10)
    code.tick(2.9)
    assert code.armed
    code.tick(3.0)
    assert code.armed is None
    press(code, 10, now=4)
    press(code, 10, now=7.1)  # even if no tick came in between
    assert code.request is None
    assert code.armed.until == pytest.approx(10.1)


@pytest.mark.parametrize(
    "between",
    [
        lambda code: press(code, 11),
        lambda code: press(code, 2),
        lambda code: code.handle(DialTurn(1, 4), 1),
        lambda code: [code.handle(DialAt(5, at), 1) for at in (0, 127)],
        lambda code: hear(code, "api", "UserPromptSubmit", 1),
        lambda code: hear(code, "api", "PermissionRequest", 1),
        lambda code: hear(code, "api", "SessionEnd", 1),
        lambda code: code.stop(),
    ],
)
def test_anything_else_disarms(code, between):
    press(code, 10)
    between(code)
    code.request = None  # pad 2 asks for a window
    press(code, 10, now=1.5)
    assert code.request is None


def test_moving_to_another_claude_disarms(code):
    press(code, 10)
    code.hear(Report("Stop", "api", "api", place=Place(9, 9, "5.desk", 1)), 1)
    assert code.armed is None


@pytest.mark.parametrize("event", ["UserPromptSubmit", "StopFailure", "PermissionRequest"])
def test_only_a_session_that_is_done_gets_an_action(code, event):
    hear(code, "api", event)
    press(code, 9, 9)
    assert code.request is None
    assert "must be Done" in code.view()["message"]
    assert code.pads()[9].colour == "off"


def test_on_a_mac_it_says_that_the_mac_is_why(monkeypatch):
    monkeypatch.setattr(system, "MAC", True)
    code = Code(Jam(FakeSound()), Sessions(lambda place: True))
    code.hear(Report("Stop", "x", "x", place=Place(1, 1)), 0)
    for pads in ([1], [9, 9]):  # show its window, then send an action
        press(code, *pads)
        assert "on a Mac" in code.view()["message"]
    assert "on a Mac" in code.view()["ready"]


def test_no_session_or_no_screen_window(monkeypatch):
    monkeypatch.setattr("fifthwheel.system.MAC", False)  # also when this runs on a Mac
    code = Code(Jam(FakeSound()), Sessions(lambda place: True))
    press(code, 1, 9, 9)
    assert "No session" in code.view()["message"]
    code.hear(Report("Stop", "x", "x", place=Place(1, 1)), 0)
    press(code, 9, 9)
    assert "not in GNU screen or tmux" in code.view()["message"]
    press(code, 1)
    assert "not in GNU screen or tmux" in code.view()["message"]
    assert code.request is None


def test_dials_select_a_session_and_a_set(code):
    code.handle(DialTurn(1, 3), 0)
    assert code.selected == "api"
    code.handle(DialTurn(1, 1), 0)
    assert code.selected == "web"
    code.handle(DialTurn(1, 40), 0)
    assert code.selected == "docs"
    for position in (10, 127):
        code.handle(DialAt(5, position), 0)
    assert code.pads()[9].label == next(iter(ACTIONS["Checking"]))
    assert code.view()["set"] == "Checking"
    text = {d["number"]: d["text"] for d in code.view()["dials"]}
    assert text == {
        1: "docs",
        5: "2 of 2",
        2: "Off",
        3: "5 min",
        4: "70%",
        6: "80%",
        7: "100%",
        8: "Not used",
    }


def test_two_sessions_in_one_folder_show_their_windows(code):
    code.hear(Report("Stop", "z", "api", place=Place(9, 9, "5.desk", 6)), 0)
    assert [code.pads()[n].label for n in (1, 2, 4)] == ["api 1", "web", "api 6"]


def test_saved_prompts_are_safe_to_type_and_fit_the_pads():
    for actions in ACTIONS.values():
        assert len(actions) == 8
        assert all(SAFE_TEXT.fullmatch(text) for text in actions.values())


def test_views_are_always_drawable(code):
    rng = random.Random(3)
    events = ("Stop", "UserPromptSubmit", "PermissionRequest", "SessionEnd", "StopFailure")
    for now in range(3000):
        if rng.random() < 0.3:
            code.hear(Report(rng.choice(events), f"s{rng.randint(1, 11)}", "x"), now)
        code.handle(rng.choice([
            Pad(rng.randint(1, 16), rng.random() < 0.5), DialTurn(1, rng.choice([-5, 5])),
            DialAt(rng.randint(2, 8), rng.randint(0, 127)), Key(60, 90), Click(1, True),
        ]), now)  # fmt: skip
        assert all(p.colour in LIGHT_VALUES for p in code.pads().values())
        assert len(code.pads()) == 16
        view = json.loads(json.dumps(code.view()))
        assert all(0 <= d["value"] <= 1 for d in view["dials"])


# What `work` does with the terminal


@pytest.fixture
async def rig(code, monkeypatch):
    """Code with a made-up terminal that asks `check` twice, as the real one does."""
    typed = []
    pause = asyncio.Event()
    pause.set()

    async def send(place, text, check):
        check()
        typed.append(f"{text} -> {place.number}")
        await pause.wait()
        check()
        typed.append("Enter")

    async def show(place):
        raise Refused("Not open")

    monkeypatch.setattr(code_module.terminal, "send", send)
    monkeypatch.setattr(code_module.terminal, "show", show)
    task = asyncio.create_task(work(code, lambda: None))
    yield code, typed, pause
    task.cancel()


async def test_an_unexpected_error_stops_only_that_action(rig, monkeypatch):
    code, typed, _ = rig
    working = code_module.terminal.send

    async def broken(*_):
        raise ValueError("not expected")

    monkeypatch.setattr(code_module.terminal, "send", broken)
    press(code, 9, 9)
    await asyncio.sleep(0.01)
    assert code.view()["message"].startswith("Something went wrong")
    monkeypatch.setattr(code_module.terminal, "send", working)
    press(code, 9, 9)
    await asyncio.sleep(0.01)
    assert typed[-1] == "Enter"


async def test_sends_and_says_so(rig):
    code, typed, _ = rig
    press(code, 9, 9)
    await asyncio.sleep(0.01)
    assert typed == [f"{ACTIONS['Daily']['Continue']} -> 1", "Enter"]
    assert code.view()["message"].startswith("Sent to api")
    assert code.request is None


async def test_refusal_reaches_the_page(rig):
    code, _, _ = rig
    press(code, 2)
    await asyncio.sleep(0.01)
    assert code.view()["message"] == "Its window was not shown. Not open"


@pytest.mark.parametrize(
    "meanwhile",
    [lambda code: hear(code, "api", "UserPromptSubmit"), lambda code: code.stop()],
)
async def test_no_enter_after_a_change_while_typing(rig, meanwhile):
    code, typed, pause = rig
    pause.clear()
    press(code, 9, 9)
    await asyncio.sleep(0.01)
    meanwhile(code)
    pause.set()
    await asyncio.sleep(0.01)
    assert len(typed) == 1
    assert code.view()["message"].startswith("Not sent")


async def test_one_action_at_a_time(rig):
    code, typed, pause = rig
    pause.clear()
    press(code, 9, 9)
    await asyncio.sleep(0.01)
    press(code, 2, 10, 10)
    assert "Still sending" in code.view()["message"]
    pause.set()
    await asyncio.sleep(0.01)
    assert len(typed) == 2


def test_uses_the_real_terminal_by_default():
    assert Code(Jam(FakeSound())).sessions._alive is terminal.running


def test_stopping_what_plays_ends_the_keys_and_keeps_what_is_armed(code):
    code.handle(Key(67, 90), 0)
    press(code, 9)
    code.jam.sound.take()
    code.stop_playing()
    assert code.jam.sound.take() == [("key_off", 67), ("end_echo",)]
    assert code.armed and not code.jam.held
