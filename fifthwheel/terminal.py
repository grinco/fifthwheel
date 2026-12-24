"""Finds a Claude in GNU screen, brings its window forward and types into it.

This is the only code that types into a terminal. When anything cannot be confirmed, it refuses.
"""

import asyncio
import os
import re
import secrets
import shutil
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from .hook import process
from .sessions import Place

# A systemd service does not have Homebrew's programs on its PATH.
BREW = Path(os.environ.get("HOMEBREW_PREFIX", "/home/linuxbrew/.linuxbrew")) / "bin"
COMMAND_SECONDS = 2.0
LOOKS, LOOK_SECONDS = 100, 0.02  # how often to look for something that should appear
BETWEEN = "/|/"  # two titles; a line end would not always come through
FIND_SECONDS = (0.1, 0.3, 0.6)  # to wait before each look for the made-up title
RULE = "─" * 10  # the prompt is between two lines like this, only longer
MARK = "❯"
# GNU screen gives $, ^ and \ a meaning of their own, and Claude gives one to /, !, @ and #.
SAFE_TEXT = re.compile(r"[A-Z][A-Za-z ,.]{0,58}[A-Za-z.]")


class Refused(Exception):
    """Says why, in words for the page."""


def running(place: Place) -> bool:
    found = process(place.pid)
    return found is not None and found.started == place.started


def _tty(place: Place) -> str:
    """The terminal of the same Claude, as long as keys typed there go to it."""
    if not place.sty:
        raise Refused("It is not in a GNU screen window")
    found = process(place.pid)
    if found is None or found.started != place.started:
        raise Refused("That Claude is no longer running")
    if not found.in_front:
        raise Refused("Claude is not in front in its window")
    parent, server = found.parent, int(place.sty.partition(".")[0])
    while parent != server:
        above = process(parent)
        if above is None or parent <= 1:
            raise Refused("It is not in the GNU screen session it reported")
        parent = above.parent
    return found.tty


async def _screen(place: Place, *command: str) -> str:
    running = await asyncio.create_subprocess_exec(
        shutil.which("screen") or BREW / "screen", "-S", place.sty, *command,
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )  # fmt: skip
    try:
        output, _ = await asyncio.wait_for(running.communicate(), COMMAND_SECONDS)
    except TimeoutError:
        raise Refused("GNU screen did not answer") from None
    finally:
        if running.returncode is None:
            running.kill()
    if running.returncode:
        raise Refused("GNU screen could not find the window")
    return output.decode(errors="replace")


def _set_title(tty: str, title: str) -> None:
    """Does what a program in the window does to name it."""
    title = "".join(c for c in title if c.isprintable())
    terminal = os.open(tty, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        os.write(terminal, f"\033k{title}\033\\".encode())
    finally:
        os.close(terminal)


async def _picture(place: Place, *window: str) -> str:
    """The text in a window, or in the current one."""
    with TemporaryDirectory(prefix="fifthwheel-") as folder:  # only this user can read it
        picture, second = Path(folder) / "one", Path(folder) / "two"
        await _screen(place, *window, "-X", "hardcopy", str(picture))
        await _screen(place, *window, "-X", "hardcopy", str(second))
        for _ in range(LOOKS):
            if second.exists():  # so the first one is complete
                return picture.read_text(errors="replace")
            await asyncio.sleep(LOOK_SECONDS)
    raise Refused("GNU screen did not say what is in the window")


async def _titles(place: Place) -> dict[str, str]:
    """The title of each window, by number."""
    listed = await _screen(place, "-Q", "windows", f"%n %t{BETWEEN}")
    # Where the session is open in a terminal, the answer also shows on its message line, and
    # nothing is read from the window there for 5 s. Drawing it again ends that after 1 s, and
    # the picture is only there to tell when it has.
    await _screen(place, "-X", "redisplay")
    await _picture(place)
    return dict(line.split(" ", 1) for line in listed.split(BETWEEN) if " " in line)


async def _find(place: Place) -> str:
    """The number of Claude's window now.

    The number Claude started with is no proof, because windows can be renumbered. So Claude's
    own terminal gets a made-up title for a moment, and GNU screen says which window has it.
    """
    tty = _tty(place)
    before = await _titles(place)
    mark = f"fifthwheel-{secrets.token_hex(4)}"
    number = str(place.number)
    _set_title(tty, mark)
    try:
        for seconds in FIND_SECONDS:
            await asyncio.sleep(seconds)
            for window, title in (await _titles(place)).items():
                if title == mark:
                    number = window
                    return number
    finally:
        _set_title(tty, before.get(number, ""))
    raise Refused("Its GNU screen window could not be confirmed")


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


async def show(place: Place) -> None:
    """Brings the window forward where its GNU screen session is open.

    It trusts the number Claude started with, because finding the window takes over a second.
    """
    _tty(place)
    listed = (await _screen(place, "-ls")).splitlines()
    if not any(place.sty in line.split() and "attached)" in line.lower() for line in listed):
        raise Refused("Its GNU screen session is not open in a terminal")
    await _screen(place, "-X", "select", str(place.number))


async def send(place: Place, text: str, check: Callable[[], None]) -> None:
    """Types a saved prompt and presses Enter. `check` raises Refused when it no longer may."""
    if not SAFE_TEXT.fullmatch(text):
        raise Refused("The saved prompt has characters that are not safe to type")
    number = await _find(place)
    before = prompt_text(await _picture(place, "-p", number))
    if before is None:
        raise Refused("Its prompt could not be found on the screen")
    if before:
        raise Refused("Its prompt is not empty. A grey suggestion counts too")
    _tty(place)
    check()
    await _screen(place, "-p", number, "-X", "stuff", text)
    try:
        for _ in range(LOOKS):
            await asyncio.sleep(LOOK_SECONDS)
            if prompt_text(await _picture(place, "-p", number)) == text:
                break
        else:
            raise Refused("The text did not show up at its prompt")
        _tty(place)
        check()
    except Refused as why:
        raise Refused(f"{why}. Enter was not pressed, but the text may still be there") from None
    await _screen(place, "-p", number, "-X", "stuff", "^M")
