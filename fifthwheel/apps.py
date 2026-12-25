"""The player's own file: which apps dials 11-14 control, and what a call does by itself."""

import logging
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

LONGEST_LABEL = 14  # what fits on a pad's card


@dataclass(frozen=True)
class App:
    """What one dial controls. An app matches when any of its names is listed here."""

    label: str
    names: frozenset[str] = frozenset()  # in lower case
    steam_games: bool = False  # every game started by Steam


class Mistake(Exception):
    """Something in the file that makes no sense."""


Apps = dict[int, App]  # by dial; where two would match, the first one gets the app

APPS: Apps = {
    11: App("Chrome", frozenset({"com.google.chrome", "chrome", "google-chrome", "google chrome"})),
    12: App("Spotify", frozenset({"com.spotify.client", "spotify"})),
    13: App("Games", steam_games=True),
    14: App("Slack", frozenset({"com.slack.slack", "slack"})),
}


def config_file() -> Path:
    folder = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(folder) / "fifthwheel/config.toml"


def load(path: Path) -> Apps:
    """The player's choice. A mistake in the file is logged, and the defaults are used."""
    try:
        with path.open("rb") as file:
            return choose(tomllib.load(file))
    except FileNotFoundError:
        return APPS
    except (OSError, ValueError, Mistake) as error:
        log.error("Using the default apps for dials 11-14, because of %s: %s", path, error)
        return APPS


def auto_call_mode(path: Path) -> bool:
    """Whether a call in Meet or Slack opens Call mode."""
    return _switch(path, "auto_call_mode", "A call opens Call mode")


def quiet_in_calls(path: Path) -> bool:
    """Whether music and games go down during a call in Meet or Slack."""
    return _switch(path, "quiet_in_calls", "A call turns music and games down")


def on_tablet(path: Path) -> bool:
    """Whether the network may see the music pages. Off, unless the file says true."""
    return _switch(path, "tablet", "The pages stay on this computer", usual=False)


def _switch(path: Path, name: str, on: str, usual: bool = True) -> bool:
    """As usual, unless the file says otherwise. A mistake elsewhere in the file does not change it."""
    try:
        with path.open("rb") as file:
            wanted = tomllib.load(file).get(name, usual)
    except (OSError, ValueError):
        return usual  # load() says what is wrong with the file
    if not isinstance(wanted, bool):
        log.error("%s: %s in %s can only be true or false", on, name, path)
        return usual
    return wanted


def choose(config: dict[str, Any]) -> Apps:
    """Raises Mistake, in words for the player, when something is wrong."""
    if unknown := set(config) - {"dials", "auto_call_mode", "quiet_in_calls", "calendar", "tablet"}:
        log.warning("Settings that Fifthwheel does not know: %s", ", ".join(sorted(unknown)))
    dials = config.get("dials", {})
    if not isinstance(dials, dict):
        raise Mistake("write each dial as a section, like [dials.11]")
    chosen: Apps = {}
    for key, section in dials.items():
        if key not in map(str, APPS):
            raise Mistake(f"there is no dial {key!r} to choose an app for, only 11 to 14")
        app = _app(key, section)
        for number, other in chosen.items():
            if _overlap(app, other):
                raise Mistake(f"dials {number} and {key} both ask for the same app")
        chosen[int(key)] = app
    # The player's choices come first. A default whose app has moved to another dial is dropped.
    rest = {
        number: App("Not used")
        if any(_overlap(default, app) for app in chosen.values())
        else default
        for number, default in APPS.items()
        if number not in chosen
    }
    return chosen | rest


def _app(key: str, section: Any) -> App:
    where = f"[dials.{key}]"
    if not isinstance(section, dict):
        raise Mistake(f"write dial {key} as a section, {where}")
    if unknown := set(section) - {"label", "apps", "steam_games"}:
        raise Mistake(f"{where} has an unknown setting: {', '.join(sorted(unknown))}")
    label, names = section.get("label"), section.get("apps", [])
    steam_games = section.get("steam_games", False)
    if not isinstance(label, str) or not 0 < len(label.strip()) <= LONGEST_LABEL:
        raise Mistake(f"{where} needs a label of 1 to {LONGEST_LABEL} letters, in quotes")
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        raise Mistake(f'{where} needs its apps as a list, like apps = ["firefox"]')
    if not isinstance(steam_games, bool):
        raise Mistake(f"{where}: steam_games can only be true or false")
    if not names and not steam_games:
        raise Mistake(f"{where} names no app")
    return App(label.strip(), frozenset(n.strip().lower() for n in names), steam_games)


def _overlap(one: App, other: App) -> bool:
    return bool(one.names & other.names) or (one.steam_games and other.steam_games)


def describe(playing: list[tuple[int, list[str]]] | None, apps: Apps) -> str:
    """What `fifthwheel --apps` prints: each app that plays, its dial and its names."""
    if playing is None:
        return "The audio system does not answer, so there is nothing to list."
    if not playing:
        return "No app is playing. Start some sound in the app, then try again."
    lines = ["Dial  Label           Names you can use"]
    for number, names in sorted(playing):
        label = apps[number].label if number in apps else "Others"
        lines.append(f"{number:<5} {label:<15} {', '.join(names) or '(it gives no name)'}")
    return "\n".join(lines)
