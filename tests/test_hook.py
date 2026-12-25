"""The hook script, the address it reports to, and the setup that installs it."""

import asyncio
import json
import os
import socket
import stat
import subprocess
import sys
import time

import aiohttp
import pytest

from fifthwheel import hook, setup_hooks
from fifthwheel.events import receiver
from fifthwheel.hook import HEADER, HEADER_VALUE, PATH
from fifthwheel.server import Display
from fifthwheel.sessions import Place, read_report

EVENT = {
    "hook_event_name": "PostToolUse", "session_id": "abc-1", "cwd": "/somewhere/shop",
    "tool_name": "Bash", "tool_input": {"command": "SECRET"}, "tool_response": "SECRET" * 100_000,
    "prompt": "SECRET", "transcript_path": "/SECRET",
}  # fmt: skip
GOOD = {"event": "Stop", "session": "a", "folder": "f", "agent": "", "tool": "", "kind": "",
        "place": None}  # fmt: skip


@pytest.fixture
async def door(unused_tcp_port, monkeypatch):
    """The app's own server with the address for hooks, and what came in."""
    heard = []
    display = Display(unused_tcp_port)
    app = display.app()
    app.router.add_post(PATH, receiver(heard.append))
    monkeypatch.setattr(display, "app", lambda: app)
    await display.start()
    yield unused_tcp_port, heard
    await display.stop()


async def run_hook(port, event, **env):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-S", hook.__file__, str(port),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={"PATH": os.environ["PATH"], **env},
    )  # fmt: skip
    output = await process.communicate(
        event if isinstance(event, bytes) else json.dumps(event).encode()
    )
    return process.returncode, *output


async def test_script_reports_without_prompts_or_code(door):
    port, heard = door
    env = {"CLAUDE_PROJECT_DIR": "/somewhere/else/", "CLAUDE_PID": str(os.getpid())}
    assert await run_hook(port, EVENT, **env) == (0, b"", b"")
    (report,) = heard
    assert (report.event, report.session, report.folder) == ("PostToolUse", "abc-1", "else")
    assert report.tool == "Bash"
    assert report.place == Place(os.getpid(), hook.process(os.getpid()).started)
    assert "SECRET" not in json.dumps(hook.report(EVENT, env))


async def test_script_finds_claude_without_being_told(door):
    port, heard = door
    await run_hook(port, EVENT)
    assert heard[0].place.pid == os.getpid()
    assert heard[0].folder == "shop"


IN_BOTH = {"STY": "5.desk", "WINDOW": "3", "TMUX": "/tmp/a, b,6,0", "TMUX_PANE": "%4"}
IN_SCREEN, IN_TMUX = Place(7, 70, "5.desk", 3), Place(7, 70, "", 4, "/tmp/a, b")


@pytest.mark.parametrize(
    ("parents", "in_front", "env", "place"),
    [
        ({7: 8, 8: 5, 5: 1}, True, {}, IN_SCREEN),  # process 7 is Claude, and 8 its shell
        ({7: 8, 8: 6, 6: 1}, True, {}, IN_TMUX),
        ({7: 6, 6: 5, 5: 1}, True, {}, IN_TMUX),  # the inner one gets the keys
        ({7: 5, 5: 6, 6: 1}, True, {}, IN_SCREEN),
        ({7: 8, 8: 6, 6: 1}, False, {}, Place(7, 70)),  # `claude -p` in a script
        ({7: 8, 8: 1}, True, {}, Place(7, 70)),  # started from a window, but elsewhere now
        ({7: 8}, True, {}, Place(7, 70)),  # its shell is gone
        ({7: 6, 6: 1}, True, {"TMUX": "relative,6,0"}, Place(7, 70)),
        ({7: 6, 6: 1}, True, {"TMUX": "/a\nb,6,0"}, Place(7, 70)),
        ({7: 6, 6: 1}, True, {"TMUX": ""}, Place(7, 70)),
        ({7: 6, 6: 1}, True, {"TMUX_PANE": "x"}, Place(7, 70)),
    ],
)
def test_reports_the_window_that_claudes_keys_come_from(monkeypatch, parents, in_front, env, place):
    def process(pid):
        return hook.Process(parents[pid], 70, "x", in_front) if pid in parents else None

    monkeypatch.setattr(hook, "process", process)
    found = hook.place({**IN_BOTH, "CLAUDE_PID": "7", **env})
    assert read_report({**GOOD, "place": found}).place == place


def test_a_process_that_ended_is_gone_before_its_parent_asks():
    """As a Claude that was killed, while tmux or a shell has not asked for its result yet."""
    ended = subprocess.Popen(["sleep", "60"])
    assert hook.process(ended.pid)
    ended.kill()
    os.waitid(os.P_PID, ended.pid, os.WEXITED | os.WNOWAIT)  # it ended, and is still listed
    try:
        assert hook.process(ended.pid) is None
    finally:
        ended.wait()


@pytest.mark.parametrize("event", [b"not json", b"", b"[]", b"{}"])
async def test_script_is_quiet_about_anything_wrong(door, event):
    port, heard = door
    assert await run_hook(port, event) == (0, b"", b"")
    assert heard == []


async def test_script_is_quiet_when_fifthwheel_is_not_running(unused_tcp_port):
    assert await run_hook(unused_tcp_port, EVENT) == (0, b"", b"")


async def test_script_gives_up_within_a_second():
    with socket.create_server(("127.0.0.1", 0)) as silent:  # takes the call and never answers
        start = time.monotonic()
        assert await run_hook(silent.getsockname()[1], EVENT) == (0, b"", b"")
        assert 0.5 < time.monotonic() - start < 2.5  # with the time to start Python


async def test_script_gives_up_when_claude_sends_nothing():
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-S", hook.__file__, "1", stdin=subprocess.PIPE
    )
    try:
        assert await asyncio.wait_for(process.wait(), 2.5) == 0
    finally:
        if process.returncode is None:
            process.kill()


async def post(port, data=GOOD, method="POST", **headers):
    headers = {HEADER: HEADER_VALUE, **{k.replace("_", "-"): v for k, v in headers.items()}}
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    async with (
        aiohttp.ClientSession() as session,
        session.request(
            method, f"http://127.0.0.1:{port}{PATH}", data=body,
            headers={k: v for k, v in headers.items() if v is not None},
        ) as answer,
    ):  # fmt: skip
        assert "Access-Control-Allow-Origin" not in answer.headers
        assert "Access-Control-Allow-Headers" not in answer.headers
        return answer.status


async def test_only_the_script_may_report(door):
    port, heard = door
    own = f"http://127.0.0.1:{port}"
    assert await post(port, X_Fifthwheel=None) == 403
    assert await post(port, X_Fifthwheel="other") == 403
    assert await post(port, Origin="https://example.com") == 403
    assert await post(port, Origin="null") == 403
    assert await post(port, Origin=own) == 403  # the page only displays
    assert await post(port, Host="example.com") == 403
    assert await post(port, method="GET") == 405
    # What a browser asks first when a foreign page wants to add the header.
    assert await post(port, method="OPTIONS", Origin="https://example.com") == 403
    assert heard == []
    assert await post(port) == 204
    assert len(heard) == 1


async def test_nonsense_is_refused(door):
    port, heard = door
    for data in (
        b"",
        b"{",
        b"\xff",
        [],
        {**GOOD, "session": "../x"},
        {**GOOD, "folder": "x" * 5000},
    ):
        assert await post(port, data) == 400
    assert heard == []


# Setup. HOME is a temporary folder in every test.


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    file = setup_hooks.settings_file()
    assert file == tmp_path / ".claude/settings.json"
    file.parent.mkdir()
    return file


def answer(monkeypatch, text):
    monkeypatch.setattr("builtins.input", lambda _: text)


OTHER = {"type": "command", "command": "beep"}
MINE = {"model": "é", "hooks": {"Stop": [{"hooks": [OTHER]}]}}


def test_setup_shows_the_change_and_keeps_a_backup(settings, monkeypatch, capsys):
    settings.write_text(json.dumps(MINE))
    settings.chmod(0o600)
    answer(monkeypatch, "y")
    setup_hooks.main()
    assert "hook.py" in capsys.readouterr().out
    new = json.loads(settings.read_text())
    assert new["model"] == "é"
    assert new["hooks"]["Stop"][0] == {"hooks": [OTHER]}
    assert set(new["hooks"]) == set(setup_hooks.EVENTS)
    handler = new["hooks"]["Stop"][1]["hooks"][0]
    assert handler["timeout"] == 1
    assert os.path.exists(handler["args"][2])
    assert stat.S_IMODE(settings.stat().st_mode) == 0o600
    (backup,) = settings.parent.glob("*.before-fifthwheel-*")
    assert json.loads(backup.read_text()) == MINE
    setup_hooks.main()  # again
    assert "already there" in capsys.readouterr().out
    assert json.loads(settings.read_text()) == new


async def test_the_command_that_setup_writes_works(settings, monkeypatch, door):
    port, heard = door
    monkeypatch.setattr(setup_hooks, "PORT", port)
    handler = setup_hooks.with_hooks({})["hooks"]["Stop"][0]["hooks"][0]
    process = await asyncio.create_subprocess_exec(
        handler["command"], *handler["args"], stdin=subprocess.PIPE
    )
    await process.communicate(json.dumps(EVENT).encode())
    assert len(heard) == 1


@pytest.mark.parametrize("text", ["", "n", "maybe"])
def test_setup_changes_nothing_without_a_yes(settings, monkeypatch, text):
    settings.write_text("{}")
    answer(monkeypatch, text)
    setup_hooks.main()
    assert [p.read_text() for p in settings.parent.iterdir()] == ["{}"]


def test_setup_makes_a_new_file(settings, monkeypatch):
    settings.parent.rmdir()
    answer(monkeypatch, "yes")
    setup_hooks.main()
    assert [p.name for p in settings.parent.iterdir()] == ["settings.json"]


@pytest.mark.parametrize("text", ["{", "[]", '{"hooks": []}', '{"hooks": {"Stop": 5}}'])
def test_setup_leaves_a_file_it_does_not_understand(settings, monkeypatch, text):
    settings.write_text(text)
    answer(monkeypatch, "y")
    with pytest.raises(SystemExit, match="was not changed"):
        setup_hooks.main()
    assert settings.read_text() == text


def test_setup_notices_a_change_while_it_asks(settings, monkeypatch):
    settings.write_text("{}")

    def edit(_):
        settings.write_text('{"model": "new"}')
        return "y"

    monkeypatch.setattr("builtins.input", edit)
    with pytest.raises(SystemExit, match="in the meantime"):
        setup_hooks.main()
    assert settings.read_text() == '{"model": "new"}'


def test_setup_replaces_hooks_from_another_folder(settings):
    old = {"type": "command", "command": "python", "args": ["/old/fifthwheel/hook.py", "1"]}
    before = {"hooks": {"Stop": [{"hooks": [OTHER, old]}], "Gone": [{"hooks": [old]}]}}
    hooks = setup_hooks.with_hooks(before)["hooks"]
    assert hooks["Stop"][0] == {"hooks": [OTHER]}
    assert "/old/" not in json.dumps(hooks)
    assert "Gone" not in hooks


def test_setup_follows_a_link(settings, monkeypatch, tmp_path):
    real = tmp_path / "dotfiles.json"
    real.write_text("{}")
    settings.symlink_to(real)
    answer(monkeypatch, "y")
    setup_hooks.main()
    assert settings.is_symlink()
    assert "hooks" in json.loads(real.read_text())
