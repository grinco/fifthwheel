"""The meeting timer, with a made-up Meet and a clock that jumps."""

import pytest
from test_call import Desk

from fifthwheel.device import DialAt
from fifthwheel.meeting import GRACE_SECONDS, WARN
from fifthwheel.memory import Saved


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def wait(desk, minutes=0.0, seconds=0.0):
    """In one step, with the app having looked just before."""
    desk.call.tick(desk.now)
    desk.now += minutes * 60 + seconds
    desk.call.tick(desk.now)


def turn(desk, number, *positions):
    for position in positions:
        desk.call.handle(DialAt(number, position), desk.now)


def plan(desk, minutes):
    desk.call.timer.length.set(minutes // 5)
    desk.call.tick(desk.now)


def shown(desk):
    """The time at the top, and the warnings, which are the same in Call and in every other mode."""
    strip = desk.call.strip()
    assert set(strip["warnings"]) <= set(desk.call.view()["warnings"])
    return strip["timer"], [text for text in strip["warnings"] if "extension" not in text]


def dials(desk):
    return [dial["text"] for dial in desk.call.view()["meeting"]["dials"]]


def leave(desk):
    desk.meet.calls = 0


def test_how_long_the_call_has_lasted(desk):
    wait(desk, minutes=10)
    assert shown(desk) == ("", [])
    assert "Meet" in desk.call.view()["meeting"]["text"]
    desk.meet.join()
    wait(desk, seconds=59)
    assert shown(desk) == ("Call: 0 min", [])
    wait(desk, seconds=1)
    assert shown(desk) == ("Call: 1 min", [])
    desk.meet.calls = 2
    wait(desk, minutes=82)
    assert shown(desk)[0] == desk.call.view()["meeting"]["text"] == "Call: 83 min"


def test_the_warning_and_the_end(desk):
    desk.meet.join()
    plan(desk, 45)
    pads = desk.call.pads()
    wait(desk, minutes=39, seconds=59)
    assert shown(desk) == ("Call: 39 of 45 min", [])
    for seconds, text in (
        (1, "5 minutes left."),
        (59, "5 minutes left."),
        (1, "4 minutes left."),
        (180, "1 minute left."),
        (59, "1 minute left."),
        (1, "Time is up."),
        (59, "Time is up."),
        (1, "Time is up, 1 minute over."),
        (600, "Time is up, 11 minutes over."),
    ):
        wait(desk, seconds=seconds)
        assert shown(desk)[1] == [text]
        assert desk.call.pads() == pads  # no light says anything about time
    plan(desk, 0)
    assert shown(desk) == ("Call: 56 min", [])


def test_the_other_warnings_come_first(desk):
    desk.meet.join(camera="on")
    plan(desk, 5)
    desk.meet.lose()
    desk.call.tick(desk.now)
    warnings = desk.call.strip()["warnings"]
    assert len(warnings) == 3 and warnings[-1] == "5 minutes left."


def test_a_warning_longer_than_the_meeting_comes_at_once(desk):
    desk.meet.join()
    desk.call.timer.warn.set(15)
    plan(desk, 5)
    assert shown(desk)[1] == ["5 minutes left."]


@pytest.mark.parametrize("gone", ["lost", "left"])
def test_a_short_gap_goes_on_and_a_long_one_starts_again(desk, gone):
    """Lost is a stopped extension. Left is what a reload of Meet looks like."""

    def go():
        desk.meet.lose() if gone == "lost" else leave(desk)

    desk.meet.join(camera="off")
    plan(desk, 30)
    wait(desk, minutes=29)
    go()
    wait(desk, seconds=GRACE_SECONDS - 1)
    # Only a lost extension may still have its call, so only then the page goes on.
    assert shown(desk) == (
        ("Call: 29 of 30 min", ["1 minute left."]) if gone == "lost" else ("", [])
    )
    desk.meet.lost = False
    desk.meet.join(camera="off")
    wait(desk, seconds=1)
    assert shown(desk) == ("Call: 30 of 30 min", ["Time is up."])

    go()
    wait(desk, seconds=GRACE_SECONDS)
    assert shown(desk) == ("", [])
    wait(desk, minutes=300)  # Chrome was closed: lost for hours
    assert shown(desk) == ("", [])
    desk.meet.lost = False
    desk.meet.join(camera="off")
    wait(desk, minutes=2)
    assert shown(desk) == ("Call: 2 min", [])
    assert dials(desk) == ["Off", f"{WARN} min before"]


def test_the_dials(desk):
    desk.meet.join()
    turn(desk, 2, 0)
    seen = set()
    for position in range(1, 128):
        turn(desk, 2, position)
        seen.add(desk.call.timer.minutes)
    assert seen == set(range(0, 121, 5))
    assert dials(desk)[0] == "120 min"
    turn(desk, 3, 127, 0)
    assert dials(desk)[1] == "1 min before"
    turn(desk, 3, 127)
    assert dials(desk)[1] == "15 min before"


def test_no_jump_at_the_first_touch(desk):
    desk.meet.join()
    plan(desk, 60)
    before = dials(desk)
    for position in (120, 10):  # the second one after another mode, where the dials were turned
        turn(desk, 2, position)
        turn(desk, 3, position)
        assert dials(desk) == before
        desk.call.stop()
        desk.call.start()


def test_dial_2_without_a_call(desk):
    turn(desk, 2, 10, 60, 100)
    assert (desk.call.timer.minutes, dials(desk)[0]) == (0, "No call")
    desk.meet.join()
    desk.call.tick(desk.now)
    turn(desk, 2, 101)  # one tick, and not all the way from 10
    assert desk.call.timer.minutes <= 5


def test_only_the_warning_is_remembered(desk):
    timer = desk.call.timer
    desk.meet.join()
    plan(desk, 45)
    timer.warn.set(9)
    assert timer.settings() == {"warn": 9}
    desk.start()
    desk.call.timer.restore(Saved({"warn": 9}, []))
    assert dials(desk) == ["Off", "9 min before"]


@pytest.mark.parametrize("bad", [None, True, 0, 16, 5.5, "5", [], {}, float("nan")], ids=str)
def test_a_wrong_remembered_warning_is_left_out(desk, bad):
    wrong = []
    desk.call.timer.restore(Saved({"warn": bad}, wrong))
    assert (desk.call.timer.settings(), wrong) == ({"warn": WARN}, ["warn"])
