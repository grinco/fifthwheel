"""Starts Fifthwheel by itself after login on a Mac, as a launchd agent."""

import os
import plistlib
import subprocess
from pathlib import Path

from .service import program

LABEL = "io.github.grinco.fifthwheel"


def agent(program: Path) -> bytes:
    """launchd waits 10 s between two starts, so a crash after that is followed by a start at once.

    It also waits 20 s for a stop, which is enough: a page that no longer answers holds one up for 10.
    """
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [str(program)],
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},  # so that it stays off after Quit
            "ProcessType": "Interactive",  # or macOS may slow down the music
            "StandardErrorPath": str(Path.home() / "Library/Logs/fifthwheel.log"),
        }
    )


def agent_file() -> Path:
    return Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def install() -> str:
    """Returns what to tell the player. It does not start the agent: one may be running."""
    content = agent(program())
    path = agent_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    start = f'launchctl bootstrap gui/{os.getuid()} "{path}"'
    if _launchctl("print") == 0:  # with the old settings, until this
        start = f"launchctl bootout gui/{os.getuid()}/{LABEL}\nand then: {start}"
    return (
        f"Wrote {path}.\nFifthwheel starts by itself from your next login. To start it now, stop "
        f"any other Fifthwheel\nand run: {start}"
    )


def remove() -> str:
    path = agent_file()
    loaded = _launchctl("print") == 0
    if not path.exists() and not loaded:
        return f"Nothing to remove: there is no {path}."
    path.unlink(missing_ok=True)
    if loaded and _launchctl("bootout") != 0:
        return f"Removed {path}, but Fifthwheel may run until you log out."
    return f"Stopped Fifthwheel and removed {path}." if loaded else f"Removed {path}."


def _launchctl(order: str) -> int:
    command = ["launchctl", order, f"gui/{os.getuid()}/{LABEL}"]
    return subprocess.run(command, capture_output=True, check=False).returncode
