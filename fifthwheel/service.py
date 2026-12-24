"""Starts Fifthwheel by itself after login, as a systemd user service."""

import os
import subprocess
import sys
from pathlib import Path

NAME = "fifthwheel.service"

# It stops trying after 5 starts within 60 s. KillMode=mixed lets a pactl that is just muting
# finish. A page that no longer answers can hold up a stop for 10 s, so TimeoutStopSec is longer.
UNIT = """\
# Written by `fifthwheel --install-service`, which replaces this file each time.
[Unit]
Description=Fifthwheel, for the Arturia MiniLab
PartOf=graphical-session.target
After=graphical-session.target pipewire.service pipewire-pulse.service wireplumber.service
Wants=pipewire.service pipewire-pulse.service
StartLimitIntervalSec=60
StartLimitBurst=5

[Service]
ExecStart={program}
Restart=on-failure
RestartSec=3
KillMode=mixed
TimeoutStopSec=20
# Push-to-talk's safety step (issue 10) goes here: an ExecStopPost= that mutes the microphone
# if the marker file exists. It runs after every stop, also after a crash.

[Install]
WantedBy=graphical-session.target
"""


def unit(program: Path) -> str:
    """Spaces and % are allowed in the path. systemd itself refuses quotes and backslashes."""
    return UNIT.format(program=f'"{str(program).replace("%", "%%")}"')


def unit_file() -> Path:
    folder = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(folder) / "systemd/user" / NAME


def install() -> str:
    """Returns what to tell the player. It does not start the service: one may be running."""
    program = Path(sys.executable).with_name("fifthwheel")
    if not program.exists():
        sys.exit(f"There is no {program} to start. Run this with `uv run fifthwheel`.")
    path = unit_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit(program))
    _systemctl("daemon-reload")
    _systemctl("enable", NAME)
    return (
        f"Wrote {path}.\nFifthwheel starts by itself from your next login. To start it now, stop "
        "any other Fifthwheel\nand run: systemctl --user start fifthwheel"
    )


def remove() -> str:
    path = unit_file()
    link = path.parent / "graphical-session.target.wants" / NAME  # what `enable` made
    if not path.exists() and not link.is_symlink():
        return f"Nothing to remove: there is no {path}."
    if path.exists():
        _systemctl("disable", "--now", NAME)
    path.unlink(missing_ok=True)
    link.unlink(missing_ok=True)
    _systemctl("daemon-reload")
    return f"Stopped the service and removed {path}."


def _systemctl(*command: str) -> None:
    try:
        subprocess.run(["systemctl", "--user", *command], check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"systemd did not do it: {error}")
