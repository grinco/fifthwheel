"""Typing into GNU screen and tmux, in sessions of the tests' own that run a made-up Claude."""

import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import pytest
from helpers import FakeSound

from fifthwheel import terminal
from fifthwheel.code import ACTIONS, Code, work
from fifthwheel.device import Pad
from fifthwheel.hook import process
from fifthwheel.jam import Jam
from fifthwheel.sessions import Place, Report
from fifthwheel.terminal import Refused, prompt_text

TEXT = "Run the tests"
FAKE = Path(__file__).parent / "fake_claude.py"


def read_place(file):
    """What the hook said in the window of a made-up Claude."""
    return Place(**Private.until(lambda: file.exists() and json.loads(file.read_text() or "0")))


class Private:
    """A session in a folder of its own. The user's are never touched."""

    def __init__(self, folder):
        self.folder = folder
        self.count = 0
        self.viewer = None
        self.start()

    @staticmethod
    def until(check):
        end = time.monotonic() + 15
        while not (found := check()):
            assert time.monotonic() < end, "timed out"
            time.sleep(0.02)
        return found

    def claude(self, how="plain", **more):
        """Starts a made-up Claude in a new window."""
        self.count += 1
        record, place = self.folder / f"sent{self.count}", self.folder / f"place{self.count}"
        record.touch()
        self.new([sys.executable, str(FAKE), str(place), str(record), how], **more)
        found = read_place(place)
        mark = "❯ 1" if how == "menu" else "❯ \n"
        self.until(lambda: mark in self.picture(found.number).replace("\u00a0", " "))
        return found, record

    def view(self, *command):
        """Shows the session in a terminal, as the user would."""
        look = "import pty, sys; pty.spawn(sys.argv[1:])"
        self.viewer = subprocess.Popen(
            [sys.executable, "-c", look, *command],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip

    def close(self):
        if self.viewer:
            self.viewer.kill()
            self.viewer.wait()
        self.end()
        self.until(lambda: process(self.pid) is None)


class PrivateScreen(Private):
    def start(self):
        folder = self.folder
        self.run("-dmS", "test", "sh")
        self.until(lambda: list((folder / "sockets").iterdir()))
        self.sty = next((folder / "sockets").iterdir()).name
        self.pid = int(self.sty.partition(".")[0])

    def run(self, *args):
        assert os.environ["SCREENDIR"] == str(self.folder / "sockets")
        command = ["screen", "-c", "/dev/null", *args]
        return subprocess.run(
            command, check=True, capture_output=True, text=True, timeout=15
        ).stdout

    def command(self, *args):
        return self.run("-S", self.sty, *args)

    def new(self, command):
        self.command("-X", "screen", "-t", f"title {self.count}", *command)

    def type(self, number, text):
        self.command("-p", str(number), "-X", "stuff", text)

    def picture(self, window):
        file = self.folder / "picture"
        self.command("-p", str(window), "-X", "hardcopy", str(file))
        self.command("-p", str(window), "-Q", "number")
        return file.read_text()

    def titles(self):
        return self.command("-Q", "windows", "%n %t|").strip("|").split("|")

    def open(self):
        self.view("screen", "-c", "/dev/null", "-r", self.sty)
        self.until(lambda: "(Attached)" in self.run("-ls"))

    def in_front(self):
        return int(self.command("-Q", "number").split()[0])

    def end(self):
        self.command("-X", "quit")


class PrivateTmux(Private):
    def start(self):
        self.socket = str(self.folder / "a, b")
        self.run("new-session", "-d", "-s", "test", "-x", "80", "-y", "24", "sh")
        self.pid = int(self.ask("pid"))

    def run(self, *args):
        command = ["tmux", "-u", "-S", self.socket, "-f", "/dev/null", *args]
        return subprocess.run(
            command, check=True, capture_output=True, text=True, timeout=15
        ).stdout

    def ask(self, name, target="test:"):
        return self.run("display-message", "-p", "-t", target, f"#{{{name}}}").strip()

    def new(self, command, into=("new-window", "-t", "test:")):
        self.run(*into, *command)

    def type(self, number, text):
        self.run("send-keys", "-t", f"%{number}", "-l", text)

    def picture(self, pane):
        return self.run("capture-pane", "-p", "-t", f"%{pane}")

    def open(self, session="test"):
        self.view("tmux", "-u", "-S", self.socket, "attach", "-t", session)
        self.until(lambda: self.run("list-clients"))

    def in_front(self):
        """The pane that the one client shows."""
        client = self.run("list-clients", "-F", "#{client_name}").strip()
        return int(self.run("display-message", "-p", "-c", client, "#{pane_id}").strip()[1:])

    def end(self):
        self.run("kill-server")


@pytest.fixture
def folder(monkeypatch):
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("LC_ALL", "C.UTF-8")
    # Not tmp_path: the name of a socket must be short.
    with tempfile.TemporaryDirectory(prefix="fw-") as folder:
        yield Path(folder)


@pytest.fixture
def screen(folder, monkeypatch):
    if not shutil.which("screen"):
        pytest.skip("GNU screen is not installed")
    version = subprocess.run(
        ["screen", "--version"], check=True, capture_output=True, text=True
    ).stdout
    if int(version.split()[2].partition(".")[0]) < 5:
        pytest.skip("GNU screen is older than version 5")
    (folder / "sockets").mkdir(mode=0o700)
    monkeypatch.setenv("SCREENDIR", f"{folder}/sockets")
    screen = PrivateScreen(folder)
    yield screen
    screen.close()


@pytest.fixture
def tmux(folder):
    if not shutil.which("tmux"):
        pytest.skip("tmux is not installed")
    tmux = PrivateTmux(folder)
    yield tmux
    tmux.close()


@pytest.fixture(params=["screen", "tmux"])
def either(request):
    """Tests with this run once in GNU screen and once in tmux."""
    return request.getfixturevalue(request.param)


def fine():
    pass


async def send(place, check=fine):
    await terminal.send(place, TEXT, check)


async def refused(place, words, check=fine):
    with pytest.raises(Refused, match=words):
        await send(place, check)


async def sent(record):
    await asyncio.sleep(0.2)
    return record.read_text().splitlines()


async def test_types_a_prompt_into_the_right_window(screen):
    one, first = screen.claude()
    two, second = screen.claude()
    titles = screen.titles()
    await send(two)
    assert (await sent(first), await sent(second)) == ([], [TEXT])
    assert screen.titles() == titles  # the made-up title is gone again
    await send(one)
    assert (await sent(first), await sent(second)) == ([TEXT], [TEXT])


async def test_finds_a_window_that_was_renumbered(screen):
    one, first = screen.claude()
    two, second = screen.claude()
    screen.command("-p", str(one.number), "-X", "number", str(two.number))  # they trade places
    await send(one)
    assert (await sent(first), await sent(second)) == ([TEXT], [])


async def test_works_without_the_environment_of_a_terminal(either, monkeypatch):
    place, record = either.claude()
    for name in ("TERM", "LC_ALL", "LANG"):
        monkeypatch.delenv(name, raising=False)
    await send(place)
    assert await sent(record) == [TEXT]


async def test_finds_homebrews_program_without_a_path(either, monkeypatch):
    place, record = either.claude()
    monkeypatch.setattr(
        terminal, "BREW", Path(shutil.which("tmux" if place.tmux else "screen")).parent
    )
    with monkeypatch.context() as service:
        service.setenv("PATH", "/nonexistent")
        await send(place)
    assert await sent(record) == [TEXT]


async def test_prompt_with_a_draft_is_left_alone(either):
    place, record = either.claude()
    os.kill(place.pid, signal.SIGUSR1)
    either.until(lambda: "a draft" in either.picture(place.number))
    await refused(place, "not empty")
    assert "a draft\n" in either.picture(place.number)
    assert await sent(record) == []


async def test_a_question_is_not_a_prompt(either):
    place, record = either.claude("menu")
    await refused(place, "could not be found")
    assert await sent(record) == []


async def test_no_enter_when_the_text_does_not_show(either, monkeypatch):
    monkeypatch.setattr(terminal, "LOOKS", 20)
    place, record = either.claude("deaf")
    await refused(place, "did not show up.*may still be there")
    assert await sent(record) == []


async def test_ended_or_replaced_claude(either):
    place, _ = either.claude()
    later = replace(place, started=place.started + 1)
    await refused(later, "no longer running")
    os.kill(place.pid, signal.SIGKILL)
    either.until(lambda: process(place.pid) is None)
    await refused(place, "no longer running")


async def test_claude_behind_another_program(either):
    """As after Ctrl+Z: the keys would go to the shell."""
    place, _ = either.claude()
    child = either.folder / "child"
    either.type(0, f"set -m; sleep 60 & jobs -p > {child}\n")
    pid = int(either.until(lambda: child.exists() and child.read_text()))
    await refused(replace(place, pid=pid, started=process(pid).started, number=0), "not in front")
    os.kill(pid, signal.SIGKILL)


async def test_window_of_another_screen_session(screen):
    place, record = screen.claude()
    await refused(
        Place(place.pid, place.started, f"{os.getpid()}.other", 0), "not in the GNU screen session"
    )
    await refused(Place(place.pid, place.started), "not in GNU screen or tmux")
    assert await sent(record) == []


async def test_check_is_asked_before_typing_and_again_before_enter(either):
    place, record = either.claude()

    def never():
        raise Refused("It is now Working")

    await refused(place, "now Working$", never)
    assert TEXT not in either.picture(place.number)

    answers = iter([fine, never])
    await refused(place, "now Working.*may still be there", lambda: next(answers)())
    assert TEXT in either.picture(place.number)
    assert await sent(record) == []


async def test_text_with_a_meaning_to_screen_or_claude_is_refused(either):
    place, record = either.claude()
    for text in ("Echo $STY", "Go^M", "Go\\012", "/clear", "!ls", "Run @file", "Go\n", "", "a"):
        with pytest.raises(Refused, match="not safe"):
            await terminal.send(place, text, fine)
    assert await sent(record) == []


async def test_show_brings_the_window_forward(either):
    one, _ = either.claude()
    two, _ = either.claude()
    with pytest.raises(Refused, match="not open in a terminal"):
        await terminal.show(one)
    either.open()
    for place in (one, two, one):
        await terminal.show(place)
        assert either.in_front() == place.number


async def test_types_while_the_user_looks_at_the_window(screen):
    one, first = screen.claude()
    two, second = screen.claude()
    screen.open()
    titles = screen.titles()
    await send(two)
    await send(one)
    assert (await sent(first), await sent(second)) == ([TEXT], [TEXT])
    await asyncio.sleep(1.2)
    assert screen.titles() == titles


async def test_two_presses_on_a_pad_type_the_saved_prompt(either):
    place, record = either.claude()
    code = Code(Jam(FakeSound()))
    code.hear(Report("Stop", "a", "shop", place=place), 0)
    working = asyncio.create_task(work(code, fine))
    for now in (0, 1):
        code.handle(Pad(10, True), now)
    while code.request:
        await asyncio.sleep(0.02)
    text = ACTIONS["Daily"]["Run tests"]
    assert code.view()["message"] == f"Sent to shop: {text}"
    assert await sent(record) == [text]
    working.cancel()


# Only in tmux


async def test_finds_a_pane_that_was_moved(tmux):
    one, first = tmux.claude()
    two, second = tmux.claude(into=["split-window", "-t", "test:"])
    tmux.run("swap-pane", "-d", "-s", f"%{one.number}", "-t", f"%{two.number}")
    await send(one)
    tmux.run("new-session", "-d", "-s", "other", "sh")
    tmux.run("break-pane", "-d", "-s", f"%{two.number}", "-t", "other:")
    await send(two)
    assert (await sent(first), await sent(second)) == ([TEXT], [TEXT])


async def test_nothing_reaches_the_other_panes(tmux):
    """tmux can copy what goes into one pane to all panes of the window."""
    one, first = tmux.claude()
    _, second = tmux.claude(into=["split-window", "-t", "test:"])
    tmux.run("set-option", "-w", "-t", "test:", "synchronize-panes", "on")
    await refused(one, "to all panes$")

    tmux.run("set-option", "-w", "-t", "test:", "synchronize-panes", "off")
    tmux.run("set-hook", "-g", "after-send-keys", "set-option -w synchronize-panes on")
    await refused(one, "to all panes.*may still be there")
    assert (await sent(first), await sent(second)) == ([], [])


async def test_a_pane_in_copy_mode_is_left_alone(tmux):
    place, record = tmux.claude()
    pane = f"%{place.number}"
    tmux.run("copy-mode", "-t", pane)
    await refused(place, "copy mode, or another mode of tmux$")
    assert tmux.ask("pane_in_mode", pane) == "1"
    tmux.run("send-keys", "-t", pane, "-X", "cancel")

    tmux.run("set-hook", "-g", "after-send-keys", f"copy-mode -t {pane}")
    await refused(place, "copy mode.*may still be there")
    assert await sent(record) == []


async def test_a_pane_that_is_too_narrow_gets_nothing(tmux):
    place, record = tmux.claude()
    tmux.run("split-window", "-h", "-t", f"%{place.number}", "-l", "65", "sh")
    await refused(place, "too narrow for the prompt$")
    assert await sent(record) == []


async def test_a_pane_that_is_gone_or_not_claudes(tmux):
    one, first = tmux.claude()
    two, second = tmux.claude()
    await refused(replace(one, number=99), "pane is gone")
    await refused(replace(one, number=two.number), "not in the tmux pane it reported")
    with pytest.raises(Refused, match="not in the tmux pane it reported"):
        await terminal.show(replace(one, number=two.number))
    assert (await sent(first), await sent(second)) == ([], [])


async def test_a_claude_in_a_terminal_of_its_own_inside_a_pane(tmux):
    """As with `script`: another program decides what the keys of the pane do."""
    tmux.new(
        [sys.executable, "-c", "import pty, sys; pty.spawn(sys.argv[1:])", sys.executable]
        + [str(FAKE), str(tmux.folder / "place"), str(tmux.folder / "sent"), "plain"]
    )
    place = read_place(tmux.folder / "place")
    assert place.tmux
    await refused(place, "not in the tmux pane it reported")


async def test_a_terminal_with_the_same_name_elsewhere_is_no_proof(tmux, monkeypatch):
    """A container has terminals of its own, numbered from 0 again."""
    one, _ = tmux.claude()
    two, second = tmux.claude()
    real = terminal.process
    name = real(two.pid).tty
    monkeypatch.setattr(
        terminal,
        "process",
        lambda pid: real(pid)._replace(tty=name) if pid == one.pid else real(pid),
    )
    await refused(replace(one, number=two.number), "not in the tmux pane it reported")
    assert await sent(second) == []


async def test_the_tmux_of_another_user_is_not_asked(tmux, monkeypatch):
    place, _ = tmux.claude()
    monkeypatch.setattr(os, "getuid", lambda: -1)
    await refused(place, "another user")


async def test_show_with_more_than_one_tmux_session_or_terminal(tmux):
    one, _ = tmux.claude()
    tmux.run("new-session", "-d", "-s", "other", "sh")
    tmux.open("other")
    await terminal.show(one)  # the one terminal moves over to Claude's session
    assert tmux.in_front() == one.number

    away = tmux.run("list-clients", "-F", "#{client_name}").strip()
    tmux.run("switch-client", "-c", away, "-t", "other")
    first = tmux.viewer
    tmux.open("other")
    tmux.until(lambda: len(tmux.run("list-clients").splitlines()) == 2)
    with pytest.raises(Refused, match="not open in a terminal"):  # which of the two is unclear
        await terminal.show(one)
    first.kill()
    first.wait()


# One inside the other: Claude's keys come from the inner one


async def test_tmux_inside_gnu_screen(screen, folder):
    socket, place, record = folder / "inner", folder / "place", folder / "sent"
    record.touch()
    fake = f"{sys.executable} {FAKE} {place} {record} plain"
    screen.type(0, f"tmux -S {socket} -f /dev/null new-session {fake}\n")
    claude = read_place(place)
    try:
        assert (claude.sty, claude.tmux) == ("", str(socket))
        await asyncio.sleep(0.3)
        await send(claude)
        assert await sent(record) == [TEXT]
    finally:
        os.kill(claude.pid, signal.SIGKILL)


async def test_gnu_screen_inside_tmux(screen, tmux, folder):
    place, record = folder / "place", folder / "sent"
    record.touch()
    fake = [sys.executable, str(FAKE), str(place), str(record), "plain"]
    tmux.new(["screen", "-c", "/dev/null", "-S", "inner", *fake])
    claude = read_place(place)
    try:
        assert (claude.sty.partition(".")[2], claude.tmux) == ("inner", "")
        await asyncio.sleep(0.3)
        await send(claude)
        assert await sent(record) == [TEXT]
    finally:
        os.kill(claude.pid, signal.SIGKILL)


@pytest.mark.parametrize(
    ("picture", "text"),
    [
        ("{line}\n❯ \n{line}\n  ? for shortcuts", ""),
        ("{line}\n❯\u00a0hello\n{line}", "hello"),
        ("❯ old\n{line} name ──\n❯\n{line}", ""),
        ("{line}\n❯ one\n  two\n{line}", None),  # more than one line
        ("{line}\n!\n{line}", None),  # would run in a shell
        ("❯", None),
        ("$ ", None),
        ("", None),
        ("{line}\n❯ \n{line}\n❯ 1. Yes\n  2. No", None),
    ],
)
def test_prompt_text(picture, text):
    assert prompt_text(picture.format(line="─" * 40)) == text
