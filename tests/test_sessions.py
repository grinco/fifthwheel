import random

import pytest

from fifthwheel.sessions import (
    DONE,
    ERROR,
    NEEDS_YOU,
    UNKNOWN,
    WORKING,
    Place,
    Report,
    Sessions,
    read_report,
)

RAW = {
    "event": "Stop", "session": "a", "folder": "shop", "agent": "", "tool": "", "kind": "",
    "place": {"pid": 7, "started": 70, "sty": "5.pts-0.desk", "number": 2},
}  # fmt: skip


@pytest.fixture
def sessions():
    return Sessions(lambda place: True)


def hear(sessions, *events, now=0.0, session="a", **more):
    for event in events:
        name, _, detail = event.partition(":")
        what = "kind" if name in ("Notification", "SessionStart", "SessionEnd") else "tool"
        sessions.hear(Report(name, session, "shop", **{what: detail, **more}), now)
    found = sessions.find(session)
    return found and found.state(now)


@pytest.mark.parametrize(
    ("events", "state"),
    [
        (["SessionStart:startup"], DONE),
        (["UserPromptSubmit"], WORKING),
        (["PostToolUse:Bash"], WORKING),  # Fifthwheel started later than the session
        (["UserPromptSubmit", "Stop"], DONE),
        (["UserPromptSubmit", "Interrupt"], DONE),
        (["UserPromptSubmit", "StopFailure"], ERROR),
        (["StopFailure", "Notification:idle_prompt"], ERROR),
        (["StopFailure", "UserPromptSubmit"], WORKING),
        (["UserPromptSubmit", "PermissionRequest:Bash"], NEEDS_YOU),
        (["UserPromptSubmit", "PreToolUse:AskUserQuestion"], NEEDS_YOU),
        (["UserPromptSubmit", "PreToolUse:Bash"], WORKING),
        (["UserPromptSubmit", "Notification:permission_prompt"], NEEDS_YOU),
        (["UserPromptSubmit", "Notification:permission_prompt", "PostToolUse:Bash"], WORKING),
        (["UserPromptSubmit", "Elicitation", "ElicitationResult"], WORKING),
        (["PermissionRequest:Bash", "PostToolUse:Bash"], WORKING),
        (["PermissionRequest:Bash", "PostToolUse:Read"], NEEDS_YOU),  # another one finished
        (["PermissionRequest:Bash", "PostToolBatch"], WORKING),  # it was refused
        (["PermissionRequest:Bash", "Interrupt"], DONE),
        (["UserPromptSubmit", "Stop", "Notification:idle_prompt"], DONE),
        (["UserPromptSubmit", "SessionStart:compact"], WORKING),
        (["UserPromptSubmit", "Stop", "SessionStart:compact"], DONE),
        (["UserPromptSubmit", "SessionEnd:other"], None),
        (["Notification:auth_success"], None),
        (["SomethingNew", "UserPromptSubmit"], WORKING),
    ],
)
def test_states(sessions, events, state):
    assert hear(sessions, *events) == state


def test_a_late_tool_does_not_undo_done(sessions):
    hear(sessions, "UserPromptSubmit", "Stop", now=10)
    assert hear(sessions, "PostToolUse:Bash", now=10.5) == DONE
    # Later it is real: something made Claude go on without a new prompt.
    assert hear(sessions, "PostToolUse:Bash", now=12) == WORKING


def test_unknown_after_ten_quiet_minutes_of_work(sessions):
    hear(sessions, "UserPromptSubmit")
    hear(sessions, "Stop", session="b")
    assert sessions.find("a").state(599) == WORKING
    assert sessions.find("a").state(600) == UNKNOWN
    assert sessions.find("b").state(9999) == DONE
    assert hear(sessions, "PostToolUse:Bash", now=700) == WORKING


def test_a_subagent_can_ask_after_done_but_never_sets_done(sessions):
    hear(sessions, "UserPromptSubmit")
    for event in ("Stop", "SubagentStop", "PostToolUse:Bash"):
        assert hear(sessions, event, agent="x") == WORKING
    hear(sessions, "Stop")
    assert hear(sessions, "PermissionRequest:Bash", agent="x", now=5) == NEEDS_YOU
    assert hear(sessions, "Stop", now=6) == NEEDS_YOU
    assert hear(sessions, "PostToolUse:Bash", agent="y", now=7) == NEEDS_YOU
    assert hear(sessions, "PostToolUse:Bash", agent="x", now=8) == DONE


@pytest.mark.parametrize("event", ["Interrupt", "Notification:idle_prompt"])
def test_a_subagents_question_does_not_stay_forever(sessions, event):
    hear(sessions, "UserPromptSubmit")
    assert hear(sessions, "PermissionRequest:Bash", agent="x") == NEEDS_YOU
    assert hear(sessions, event) == DONE


def test_two_questions_at_once_need_two_answers(sessions):
    hear(sessions, "PermissionRequest:Bash", "PermissionRequest:Bash")
    assert hear(sessions, "PostToolUse:Bash") == NEEDS_YOU
    assert hear(sessions, "PostToolUse:Bash") == WORKING
    # The same question, reported by two events.
    hear(sessions, "PreToolUse:AskUserQuestion", "PermissionRequest:AskUserQuestion")
    assert hear(sessions, "PostToolUse:AskUserQuestion") == WORKING


def test_helpers_of_claude_code_make_no_session(sessions):
    assert hear(sessions, "SubagentStop") is None


def test_pads_are_kept_and_filled_again(sessions):
    for i in range(10):
        hear(sessions, "Stop", session=f"s{i}")
    assert [sessions.pads[n].id for n in (1, 8, 9, 10)] == ["s0", "s7", "s8", "s9"]
    hear(sessions, "SessionEnd:other", session="s2")
    assert [sessions.pads[n].id for n in (2, 3, 4)] == ["s1", "s8", "s3"]
    hear(sessions, "SessionEnd:other", session="s9")
    hear(sessions, "SessionEnd:other", session="s0")
    hear(sessions, "Stop", session="new")
    assert sessions.pads[1].id == "new"
    assert max(sessions.pads) == 8


def test_clear_keeps_the_pad(sessions):
    place = Place(7, 70, "5.x", 2)
    hear(sessions, "Stop", session="first")
    hear(sessions, "Stop", place=place)
    hear(sessions, "Stop", session="third")
    hear(sessions, "SessionEnd:clear", place=place)
    assert hear(sessions, "SessionStart:clear", session="b", place=place) == DONE
    assert [s.id for s in sessions.pads.values()] == ["first", "b", "third"]


def test_a_claude_that_was_killed_is_forgotten():
    alive = {7}
    sessions = Sessions(lambda place: place.pid in alive)
    hear(sessions, "Stop", place=Place(7, 70))
    hear(sessions, "Stop", session="elsewhere")
    sessions.tick(1)
    assert len(sessions.pads) == 2
    alive.clear()
    sessions.tick(2)
    assert [s.id for s in sessions.pads.values()] == ["elsewhere"]


def test_reads_a_report():
    report = read_report(RAW)
    assert report == Report("Stop", "a", "shop", place=Place(7, 70, "5.pts-0.desk", 2))
    assert read_report({**RAW, "place": None}).place is None
    assert read_report({**RAW, "place": {"pid": 7, "started": 70}}).place == Place(7, 70)
    tmux = {"pid": 7, "started": 70, "tmux": "/tmp/tmux-1000/a, b", "number": 2}
    assert read_report({**RAW, "place": tmux}).place == Place(7, 70, "", 2, "/tmp/tmux-1000/a, b")
    assert not hasattr(read_report({**RAW, "prompt": "secret"}), "prompt")


@pytest.mark.parametrize(
    "wrong",
    [
        {"session": ""}, {"session": "a b"}, {"session": 5}, {"event": "Stop\n"}, {"tool": "x" * 101},
        {"folder": "a\nb"}, {"place": 5}, {"place": {}}, {"place": {**RAW["place"], "pid": "7"}},
        {"place": {**RAW["place"], "sty": "5.x -X quit"}}, {"place": {**RAW["place"], "sty": "-X"}},
        *({"place": {"pid": 7, "started": 70, "tmux": bad}}
          for bad in ("relative", "-L", "/a\nb", "/a\x1b", "/a\0", "/" + "x" * 107, 5, None)),
        {"place": {**RAW["place"], "tmux": "/both"}},
        {"place": {**RAW["place"], "number": -1}}, {"place": {**RAW["place"], "pid": 0}},
    ],
)  # fmt: skip
def test_refuses_a_report_that_looks_wrong(wrong):
    assert read_report({**RAW, **wrong}) is None


def test_refuses_what_is_not_a_report():
    for data in (None, [], "x", {}, {"event": "Stop"}):
        assert read_report(data) is None


def test_any_order_of_events_is_fine():
    rng = random.Random(5)
    events = ("SessionStart", "UserPromptSubmit", "PermissionRequest", "PostToolUse", "Stop",
              "PostToolBatch", "StopFailure", "SubagentStop", "SessionEnd", "Interrupt")  # fmt: skip
    sessions = Sessions(lambda place: rng.random() < 0.95)
    for now in range(5000):
        place = Place(rng.randint(1, 5), 1) if rng.random() < 0.3 else None
        sessions.hear(
            Report(rng.choice(events), f"s{rng.randint(1, 12)}", "x", rng.choice(["", "", "b"]),
                   rng.choice(["Bash", "Read"]), rng.choice(["clear", "other"]), place), now
        )  # fmt: skip
        sessions.tick(now)
        ids = [s.id for s in sessions.pads.values()]
        assert len(ids) == len(set(ids))
        # Nobody waits for a pad while one is free.
        assert max(sessions.pads, default=0) <= 8 or all(n in sessions.pads for n in range(1, 9))
