"""Opens the page in a window of its own, on Linux, when the tray icon asks for it. Also opens a
meeting's link in the default browser, for pad 4 in Call mode."""

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

# The first one found is used. The long names are the programs that flatpak makes for its apps.
CHROMES = (
    "google-chrome",
    "google-chrome-stable",
    "com.google.Chrome",
    "chromium",
    "chromium-browser",
    "org.chromium.Chromium",
)
FLATPAKS = (
    Path("/var/lib/flatpak/exports/bin"),
    Path.home() / ".local/share/flatpak/exports/bin",
)
# systemd starts the browser as a service of its own. As a part of Fifthwheel's service, stopping
# that would close the player's whole browser. ExitType leaves a browser alone that xdg-open left
# running. The service has the environment of the desktop session, plus what is passed on here.
SYSTEMD = ("systemd-run", "--user", "--collect", "--quiet", "--property=ExitType=cgroup")
PASS_ON = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_ACTIVATION_TOKEN")


def browser(address: str) -> list[str] | None:
    """The command for an app window in Chrome or Chromium, else for the default browser."""
    folders = os.pathsep.join([os.environ.get("PATH", os.defpath), *map(str, FLATPAKS)])
    for name in CHROMES:
        if path := shutil.which(name, path=folders):
            return [path, f"--app={address}"]
    path = shutil.which("xdg-open")
    return [path, address] if path else None


def open_window(address: str, token: str = "") -> None:
    """Does not wait for the browser. `token` is the desktop's permission to take the focus."""
    command = browser(address)
    if not command:
        log.warning("Found no browser to open %s with", address)
        return
    env = {**os.environ, "XDG_ACTIVATION_TOKEN": token} if token else dict(os.environ)
    _start(command, env)


def open_link(address: str) -> bool:
    """In the default browser. The address stays out of every log. False without a browser."""
    path = shutil.which("open" if sys.platform == "darwin" else "xdg-open")
    # systemd logs the description, which would be the command. xdg-open prints the address when it
    # fails.
    quiet = ("--description=Fifthwheel opens a meeting",
             "--property=StandardOutput=null", "--property=StandardError=null")  # fmt: skip
    return bool(path) and _start([str(path), address], dict(os.environ), quiet)


def _start(command: list[str], env: dict[str, str], quiet: tuple[str, ...] = ()) -> bool:
    if shutil.which(SYSTEMD[0]):
        passed = (f"--setenv={n}" for n in PASS_ON if n in env)
        command = [*SYSTEMD, *quiet, *passed, "--", *command]
    output = subprocess.DEVNULL if quiet else None
    try:
        # Not with asyncio, which would end the browser together with Fifthwheel.
        subprocess.Popen(
            command, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=output,
            start_new_session=True,
        )  # fmt: skip
    except OSError as error:
        log.warning("Could not open a window: %s", error)
        return False
    return True
