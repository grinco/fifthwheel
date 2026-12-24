"""Typing into GNU screen, in sessions of the tests' own that run a made-up Claude."""

import asyncio
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from fifthwheel import terminal
from fifthwheel.code import ACTIONS, Code, work
from fifthwheel.device import Pad
from fifthwheel.hook import process
from fifthwheel.sessions import Place, Report
from fifthwheel.terminal import Refused, prompt_text

TEXT = "Run the tests"
FAKE = Path(__file__).parent / "fake_claude.py"


class PrivateScreen:
    """A GNU screen session with its own socket folder. The user's are never touched."""

    def __init__(self, folder):
        self.folder = folder
        self.run("-dmS", "test", "sh")
        self.until(lambda: list((folder / "sockets").iterdir()))
        self.sty = next((folder / "sockets").iterdir()).name
        self.pid = int(self.sty.partition(".")[0])
        self.count = 0
        self.viewer = None

    def run(self, *args):
        assert os.environ["SCREENDIR"] == str(self.folder / "sockets")
        command = ["screen", "-c", "/dev/null", *args]
        return subprocess.run(command, check=True, capture_output=True, text=True, timeout=5).stdout

    def command(self, *args):
        return self.run("-S", self.sty, *args)

    @staticmethod
    def until(check):
        end = time.monotonic() + 5
        while not (found := check()):
            assert time.monotonic() < end, "timed out"
            time.sleep(0.02)
        return found

    def claude(self, how="plain"):
        """Starts a made-up Claude in a new window."""
        self.count += 1
        record, pid = self.folder / f"sent{self.count}", self.folder / f"pid{self.count}"
        record.touch()
        fake = (sys.executable, str(FAKE), str(pid), str(record), how)
        self.command("-X", "screen", "-t", f"title {self.count}", *fake)
        number, window = self.until(lambda: pid.exists() and pid.read_text().split())
        mark = "❯ 1" if how == "menu" else "❯ \n"
        self.until(lambda: mark in self.picture(window).replace("\u00a0", " "))
        return Place(int(number), process(int(number)).started, self.sty, int(window)), record

    def picture(self, window):
        file = self.folder / "picture"
        self.command("-p", str(window), "-X", "hardcopy", str(file))
        self.command("-p", str(window), "-Q", "number")
        return file.read_text()

    def titles(self):
        return self.command("-Q", "windows", "%n %t|").strip("|").split("|")

    def open(self):
        """Shows the session in a terminal, as the user would."""
        look = f"import pty; pty.spawn(['screen', '-c', '/dev/null', '-r', '{self.sty}'])"
        self.viewer = subprocess.Popen(
            [sys.executable, "-c", look],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        self.until(lambda: "(Attached)" in self.run("-ls"))

    def close(self):
        if self.viewer:
            self.viewer.kill()
            self.viewer.wait()
        self.command("-X", "quit")
        self.until(lambda: process(self.pid) is None)


@pytest.fixture
def screen(monkeypatch):
    if not shutil.which("screen"):
        pytest.skip("GNU screen is not installed")
    version = subprocess.run(
        ["screen", "--version"], check=True, capture_output=True, text=True
    ).stdout
    if int(version.split()[2].partition(".")[0]) < 5:
        pytest.skip("GNU screen is older than version 5")
    # Not tmp_path: the name of a socket must be short.
    with tempfile.TemporaryDirectory(prefix="fw-") as folder:
        (Path(folder) / "sockets").mkdir(mode=0o700)
        monkeypatch.setenv("SCREENDIR", f"{folder}/sockets")
        monkeypatch.setenv("TERM", "xterm")
        monkeypatch.setenv("LC_ALL", "C.UTF-8")
        screen = PrivateScreen(Path(folder))
        yield screen
        screen.close()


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


async def test_works_without_the_environment_of_a_terminal(screen, monkeypatch):
    place, record = screen.claude()
    for name in ("TERM", "LC_ALL", "LANG"):
        monkeypatch.delenv(name, raising=False)
    await send(place)
    assert await sent(record) == [TEXT]


async def test_finds_homebrews_screen_without_a_path(screen, monkeypatch):
    place, record = screen.claude()
    monkeypatch.setattr(terminal, "BREW", Path(shutil.which("screen")).parent)
    with monkeypatch.context() as service:
        service.setenv("PATH", "/nonexistent")
        await send(place)
    assert await sent(record) == [TEXT]


async def test_prompt_with_a_draft_is_left_alone(screen):
    place, record = screen.claude()
    os.kill(place.pid, signal.SIGUSR1)
    screen.until(lambda: "a draft" in screen.picture(place.number))
    await refused(place, "not empty")
    assert "a draft\n" in screen.picture(place.number)
    assert await sent(record) == []


async def test_a_question_is_not_a_prompt(screen):
    place, record = screen.claude("menu")
    await refused(place, "could not be found")
    assert await sent(record) == []


async def test_no_enter_when_the_text_does_not_show(screen, monkeypatch):
    monkeypatch.setattr(terminal, "LOOKS", 20)
    place, record = screen.claude("deaf")
    await refused(place, "did not show up.*may still be there")
    assert await sent(record) == []


async def test_ended_or_replaced_claude(screen):
    place, _ = screen.claude()
    later = Place(place.pid, place.started + 1, place.sty, place.number)
    await refused(later, "no longer running")
    os.kill(place.pid, signal.SIGKILL)
    screen.until(lambda: process(place.pid) is None)
    await refused(place, "no longer running")


async def test_claude_behind_another_program(screen):
    """As after Ctrl+Z: the keys would go to the shell."""
    child = screen.folder / "child"
    screen.command("-p", "0", "-X", "stuff", f"set -m; sleep 60 & echo \\$! > {child}\n")
    pid = int(screen.until(lambda: child.exists() and child.read_text()))
    await refused(Place(pid, process(pid).started, screen.sty, 0), "not in front")
    os.kill(pid, signal.SIGKILL)


async def test_window_of_another_screen_session(screen):
    place, record = screen.claude()
    await refused(
        Place(place.pid, place.started, f"{os.getpid()}.other", 0), "not in the GNU screen session"
    )
    await refused(Place(place.pid, place.started), "not in a GNU screen window")
    assert await sent(record) == []


async def test_check_is_asked_before_typing_and_again_before_enter(screen):
    place, record = screen.claude()

    def never():
        raise Refused("It is now Working")

    await refused(place, "now Working$", never)
    assert TEXT not in screen.picture(place.number)

    answers = iter([fine, never])
    await refused(place, "now Working.*may still be there", lambda: next(answers)())
    assert TEXT in screen.picture(place.number)
    assert await sent(record) == []


async def test_text_with_a_meaning_to_screen_or_claude_is_refused(screen):
    place, record = screen.claude()
    for text in ("Echo $STY", "Go^M", "Go\\012", "/clear", "!ls", "Run @file", "Go\n", "", "a"):
        with pytest.raises(Refused, match="not safe"):
            await terminal.send(place, text, fine)
    assert await sent(record) == []


async def test_show_brings_the_window_forward(screen):
    one, _ = screen.claude()
    two, _ = screen.claude()
    with pytest.raises(Refused, match="not open in a terminal"):
        await terminal.show(one)
    screen.open()
    for place in (one, two, one):
        await terminal.show(place)
        assert screen.command("-Q", "number").startswith(f"{place.number} ")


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


async def test_two_presses_on_a_pad_type_the_saved_prompt(screen):
    place, record = screen.claude()
    code = Code()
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
