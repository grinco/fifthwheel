"""The icon in the menu bar, on a Mac: starts the program that shows it, and does what it says.

AppKit wants the main thread, which asyncio has. So the icon is a program of its own
(icon_mac_helper.py), joined by two pipes. Neither the page nor the network can reach them.
"""

import asyncio
import logging
import sys
from asyncio.subprocess import PIPE
from collections.abc import Callable

from .window import open_window

log = logging.getLogger(__name__)
# -P: a file in the player's folder is never taken for a part of the program.
HELPER = (sys.executable, "-P", "-m", "fifthwheel.icon_mac_helper")
LOOK_SECONDS = 2.0  # between two looks at whether the MiniLab is connected
END_SECONDS = 2.0  # for the helper to end by itself


async def show_icon(port: int, connected: Callable[[], bool], quit: Callable[[], object]) -> None:
    """Runs until it is cancelled. Without the icon Fifthwheel goes on."""
    try:
        # In a session of its own, or Ctrl+C in the terminal would reach the helper too.
        helper = await asyncio.create_subprocess_exec(
            *HELPER, stdin=PIPE, stdout=PIPE, start_new_session=True
        )
        assert helper.stdin and helper.stdout
        telling = asyncio.create_task(_tell(helper.stdin, connected))
        try:
            async for line in helper.stdout:
                if line == b"open\n":
                    open_window(f"http://127.0.0.1:{port}/")
                elif line == b"quit\n":
                    quit()
            raise ConnectionError("its program ended")
        finally:
            telling.cancel()
            helper.stdin.close()  # which ends it
            try:
                await asyncio.wait_for(helper.wait(), END_SECONDS)
            except TimeoutError:
                helper.kill()
    except Exception as error:  # noqa: BLE001 - whatever it is, the player plays on
        log.warning("No icon in the menu bar: %r", error)


async def _tell(pipe: asyncio.StreamWriter, connected: Callable[[], bool]) -> None:
    told = None
    while True:
        if (now := connected()) != told:
            told = now
            pipe.write(b"connected\n" if now else b"not connected\n")
        await asyncio.sleep(LOOK_SECONDS)
