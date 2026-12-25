"""Opens the page in a window of its own. Only the icon in the tray or menu bar asks for this."""

import logging
import os
import shutil
import subprocess
from pathlib import Path

from . import system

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
MAC_CHROMES = ("Google Chrome.app", "Chromium.app")
MAC_APPS = (Path("/Applications"), Path.home() / "Applications")
# systemd starts the browser as a service of its own. As a part of Fifthwheel's service, stopping
# that would close the player's whole browser. ExitType leaves a browser alone that xdg-open left
# running. The service has the environment of the desktop session, plus what is passed on here.
SYSTEMD = ("systemd-run", "--user", "--collect", "--quiet", "--property=ExitType=cgroup")
PASS_ON = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_ACTIVATION_TOKEN")


def browser(address: str) -> list[str] | None:
    """The command for an app window in Chrome or Chromium, else for the default browser."""
    if system.MAC:
        # `open` asks macOS to start it, so the browser is no part of Fifthwheel and stays open
        # after it. -n is needed: a Chrome that already runs would not hear of the address.
        for app in (folder / name for name in MAC_CHROMES for folder in MAC_APPS):
            if app.exists():
                return ["open", "-n", "-a", str(app), "--args", f"--app={address}"]
        return ["open", address]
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
    if shutil.which(SYSTEMD[0]):
        command = [*SYSTEMD, *(f"--setenv={n}" for n in PASS_ON if n in env), "--", *command]
    try:
        # Not with asyncio, which would end the browser together with Fifthwheel.
        subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError as error:
        log.warning("Could not open a window: %s", error)
