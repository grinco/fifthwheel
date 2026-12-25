"""Finds a Claude in GNU screen or tmux, brings its window forward and types into it.

This is the only code that types into a terminal. When anything cannot be confirmed, it refuses.
"""

import asyncio
import ctypes
import os
import re
import secrets
import shutil
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from . import system
from .hook import Process, process
from .sessions import Place

# A service does not have Homebrew's programs on its PATH.
USUAL_BREW = "/home/linuxbrew/.linuxbrew"
if system.MAC:  # Apple's own chips, or Intel
    USUAL_BREW = "/opt/homebrew" if Path("/opt/homebrew/bin").exists() else "/usr/local"
BREW = Path(os.environ.get("HOMEBREW_PREFIX", USUAL_BREW)) / "bin"
APPLES_SCREEN = Path("/usr/bin/screen")  # version 4.00.03, from 2006
COMMAND_SECONDS = 2.0
LOOKS, LOOK_SECONDS = 100, 0.02  # how often to look for something that should appear
BETWEEN = "/|/"  # two titles; a line end would not always come through
FIND_SECONDS = (0.1, 0.3, 0.6)  # to wait before each look for the made-up title
RULE = "─" * 10  # the prompt is between two lines like this, only longer
MARK = "❯"
BESIDE = 4  # columns the prompt needs next to its text: the mark, a space, the cursor, one spare
# GNU screen gives $, ^ and \ a meaning of their own, and Claude gives one to /, !, @ and #.
SAFE_TEXT = re.compile(r"[A-Z][A-Za-z ,.]{0,58}[A-Za-z.]")


class Refused(Exception):
    """Says why, in words for the page."""


def running(place: Place) -> bool:
    found = process(place.pid)
    return found is not None and found.started == place.started


def _claude(place: Place) -> Process:
    """The same Claude, as long as keys typed in its terminal go to it."""
    found = process(place.pid)
    if found is None or found.started != place.started:
        raise Refused("That Claude is no longer running")
    if not found.in_front:
        raise Refused("Claude is not in front in its window")
    return found


def _is_below(number: int, above: int) -> bool:
    """Whether `above` is this process, or started it, directly or not."""
    while number != above:
        found = process(number)
        if found is None or number <= 1:
            return False
        number = found.parent
    return True


def _program(name: str) -> Path:
    return Path(shutil.which(name) or BREW / name)


def _program_of(server: int) -> Path:
    """The GNU screen program that runs this session.

    A Mac can have two, Apple's and Homebrew's, and neither finds the sessions of the other.
    """
    if not system.MAC:
        return _program("screen")
    answer = ctypes.create_string_buffer(4096)  # PROC_PIDPATHINFO_MAXSIZE
    ctypes.CDLL(None).proc_pidpath(ctypes.c_int(server), answer, ctypes.c_uint32(len(answer)))
    program = Path(os.fsdecode(answer.value))
    if answer.value and not program.name.startswith("screen"):
        raise Refused("It is not in the GNU screen session it reported")
    # Homebrew removes the old version when it installs a new one. Apple's is always there.
    return program if program.is_file() else BREW / "screen"


async def _run(name: str, program: Path, *command: str, codes: tuple[int, ...] = (0,)) -> str:
    """What GNU screen or tmux answers."""
    running = await asyncio.create_subprocess_exec(
        program, *command,
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )  # fmt: skip
    try:
        output, _ = await asyncio.wait_for(running.communicate(), COMMAND_SECONDS)
    except TimeoutError:
        raise Refused(f"{name} did not answer") from None
    finally:
        if running.returncode is None:
            running.kill()
    if running.returncode not in codes:
        raise Refused(f"{name} could not find the window")
    return output.decode(errors="replace")


class Screen:
    """Claude's window in GNU screen."""

    def __init__(self, place: Place) -> None:
        self.place = place
        self.number = str(place.number)
        self.server = int(place.sty.partition(".")[0])

    async def find(self) -> None:
        """Finds the number of Claude's window now.

        The number Claude started with is no proof, because windows can be renumbered. So Claude's
        own terminal gets a made-up title for a moment, and GNU screen says which window has it.
        """
        tty = self._tty()
        if system.MAC and _program_of(self.server) == APPLES_SCREEN:
            # It cannot list its windows, and copies only half of each character of the prompt.
            raise Refused("It is in Apple's old GNU screen. Prompts need the one from Homebrew")
        before = await self._titles()
        mark = f"fifthwheel-{secrets.token_hex(4)}"
        _set_title(tty, mark)
        try:
            for seconds in FIND_SECONDS:
                await asyncio.sleep(seconds)
                for window, title in (await self._titles()).items():
                    if title == mark:
                        self.number = window
                        return
        finally:
            _set_title(tty, before.get(self.number, ""))
        raise Refused("Its GNU screen window could not be confirmed")

    async def confirm(self) -> None:
        self._tty()

    async def picture(self) -> str:
        return await self._copy("-p", self.number)

    async def type(self, text: str) -> None:
        await self._do("-p", self.number, "-X", "stuff", text)

    async def enter(self) -> None:
        await self._do("-p", self.number, "-X", "stuff", "^M")

    async def show(self) -> None:
        """Trusts the number Claude started with, because finding it takes over a second."""
        self._tty()
        # Version 4 ends with 1 even when it lists sessions. What counts is the list.
        listed = (await self._do("-ls", codes=(0, 1))).splitlines()
        sty = self.place.sty
        if not any(sty in line.split() and "attached)" in line.lower() for line in listed):
            raise Refused("Its GNU screen session is not open in a terminal")
        await self._do("-X", "select", str(self.place.number))

    def _tty(self) -> str:
        found = _claude(self.place)
        if not _is_below(found.parent, self.server):
            raise Refused("It is not in the GNU screen session it reported")
        return found.tty

    async def _do(self, *command: str, codes: tuple[int, ...] = (0,)) -> str:
        program = _program_of(self.server)
        return await _run("GNU screen", program, "-S", self.place.sty, *command, codes=codes)

    async def _copy(self, *window: str) -> str:
        """The text in a window, or in the current one."""
        with TemporaryDirectory(prefix="fifthwheel-") as folder:  # only this user can read it
            picture, second = Path(folder) / "one", Path(folder) / "two"
            await self._do(*window, "-X", "hardcopy", str(picture))
            await self._do(*window, "-X", "hardcopy", str(second))
            for _ in range(LOOKS):
                if second.exists():  # so the first one is complete
                    return picture.read_text(errors="replace")
                await asyncio.sleep(LOOK_SECONDS)
        raise Refused("GNU screen did not say what is in the window")

    async def _titles(self) -> dict[str, str]:
        """The title of each window, by number."""
        listed = await self._do("-Q", "windows", f"%n %t{BETWEEN}")
        # Where the session is open in a terminal, the answer also shows on its message line, and
        # nothing is read from the window there for 5 s. Drawing it again ends that after 1 s, and
        # the picture is only there to tell when it has.
        await self._do("-X", "redisplay")
        await self._copy()
        return dict(line.split(" ", 1) for line in listed.split(BETWEEN) if " " in line)


def _set_title(tty: str, title: str) -> None:
    """Does what a program in the window does to name it."""
    title = "".join(c for c in title if c.isprintable())
    terminal = os.open(tty, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        os.write(terminal, f"\033k{title}\033\\".encode())
    finally:
        os.close(terminal)


class Tmux:
    """Claude's pane in tmux. Its number stays the same wherever the user moves it."""

    def __init__(self, place: Place) -> None:
        self.place = place
        self.pane = f"%{place.number}"

    async def find(self) -> None:
        await self.confirm()

    async def confirm(self) -> None:
        mode, synchronized = await self._ask("pane_in_mode", "pane_synchronized")
        if mode != "0":
            raise Refused("Its tmux pane is in copy mode, or another mode of tmux")
        if synchronized != "0":  # what is typed into one pane goes to all of them
            raise Refused("Its tmux window sends what is typed to all panes")

    async def picture(self) -> str:
        return await self._do("capture-pane", "-p", "-t", self.pane)

    async def type(self, text: str) -> None:
        await self._do("send-keys", "-t", self.pane, "-l", text)

    async def enter(self) -> None:
        await self._do("send-keys", "-t", self.pane, "Enter")

    async def show(self) -> None:
        (attached,) = await self._ask("session_attached")
        if attached == "0":  # but another session may be open, and can make way for this one
            clients = (await self._do("list-clients", "-F", "#{client_name}")).splitlines()
            if len(clients) != 1:
                raise Refused("Its tmux session is not open in a terminal")
            await self._do("switch-client", "-c", clients[0], "-t", self.pane)
        await self._do("select-window", "-t", self.pane, ";", "select-pane", "-t", self.pane)

    async def _ask(self, *names: str) -> list[str]:
        """What tmux says about the pane, once it is certain that Claude is in it."""
        _claude(self.place)  # first, because it knows best why the pane may be gone
        if os.stat(self.place.tmux).st_uid != os.getuid():
            raise Refused("Its tmux belongs to another user")
        names = ("pane_pid", "pane_tty", *names)
        wanted = " ".join(f"#{{{name}}}" for name in names)
        answer = (await self._do("display-message", "-p", "-t", self.pane, wanted)).split()
        if len(answer) != len(names):  # tmux reports no error for a pane that is gone
            raise Refused("Its tmux pane is gone")
        claude = _claude(self.place)
        # A container can have a terminal with the same name, so the name alone is no proof.
        if answer[1] != claude.tty or not _is_below(self.place.pid, int(answer[0])):
            raise Refused("It is not in the tmux pane it reported")
        return answer[2:]

    async def _do(self, *command: str) -> str:
        # -u: the prompt is not plain ASCII, and a service may have no language set.
        return await _run("tmux", _program("tmux"), "-u", "-S", self.place.tmux, *command)


def _window(place: Place) -> Screen | Tmux:
    if place.tmux:
        return Tmux(place)
    if place.sty:
        return Screen(place)
    raise Refused("It is not in GNU screen or tmux")


def prompt_text(picture: str) -> str | None:
    """What is typed at Claude's prompt, or None when no plain, one-line prompt is there."""
    lines = [line.strip() for line in picture.splitlines()]
    marked = [i for i, line in enumerate(lines) if line.startswith(MARK)]
    if not marked or not 0 < marked[-1] < len(lines) - 1:
        return None
    here = marked[-1]
    if not lines[here - 1].startswith(RULE) or not lines[here + 1].startswith(RULE):
        return None
    return lines[here].removeprefix(MARK).strip()


def _columns(tty: str) -> int:
    terminal = os.open(tty, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        return os.get_terminal_size(terminal).columns
    finally:
        os.close(terminal)


async def show(place: Place) -> None:
    """Brings the window forward where its GNU screen or tmux session is open."""
    await _window(place).show()


async def send(place: Place, text: str, check: Callable[[], None]) -> None:
    """Types a saved prompt and presses Enter. `check` raises Refused when it no longer may."""
    if not SAFE_TEXT.fullmatch(text):
        raise Refused("The saved prompt has characters that are not safe to type")
    window = _window(place)
    await window.find()
    if _columns(_claude(place).tty) < len(text) + BESIDE:
        raise Refused("Its window is too narrow for the prompt")
    before = prompt_text(await window.picture())
    if before is None:
        raise Refused("Its prompt could not be found on the screen")
    if before:
        raise Refused("Its prompt is not empty. A grey suggestion counts too")
    await window.confirm()
    check()
    await window.type(text)
    try:
        for _ in range(LOOKS):
            await asyncio.sleep(LOOK_SECONDS)
            if prompt_text(await window.picture()) == text:
                break
        else:
            raise Refused("The text did not show up at its prompt")
        await window.confirm()
        check()
    except Refused as why:
        raise Refused(f"{why}. Enter was not pressed, but the text may still be there") from None
    await window.enter()
