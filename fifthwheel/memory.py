"""What the player set, kept in one small file for the next start."""

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
QUIET = 0.2  # a remembered volume starts at least here, so that nobody starts in silence


class Saved:
    """One part of the file. It gives only what is right, and names the rest in `wrong`."""

    def __init__(self, values: object, wrong: list[str], name: str = "file") -> None:
        self.wrong = wrong
        self._values = values if isinstance(values, dict) else {}
        if values is not None and not isinstance(values, dict):
            wrong.append(name)

    def get(self, name: str, is_right: Callable[[Any], bool], default: Any = None) -> Any:
        if name not in self._values:
            return default
        value = self._values[name]
        if is_right(value):
            return value
        self.wrong.append(name)
        return default

    def part(self, name: str) -> "Saved":
        return Saved(self._values.get(name), self.wrong, name)


def is_number(value: object, low: float, high: float) -> bool:
    return type(value) in (int, float) and low <= value <= high  # type: ignore[operator]


def load(file: Path) -> object:
    """What is in the file, still unchecked. None without a file, or when it cannot be read."""
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as error:
        log.warning("Starting without the remembered settings: cannot read %s (%s)", file, error)
        return None


def save(file: Path, text: str) -> None:
    """Writes a second file and renames it, so a crash leaves the old one or the new one."""
    new = file.with_suffix(".new")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with new.open("w", encoding="utf-8") as output:
            output.write(text)
            output.flush()
            os.fsync(output.fileno())
        new.replace(file)
    except OSError as error:
        log.warning("Could not remember the settings: %s", error)
