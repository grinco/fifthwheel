"""The player's own prompts for Code, from prompts.toml next to config.toml."""

import logging
import re
import tomllib
from pathlib import Path
from typing import Any

from .apps import LONGEST_LABEL, Mistake
from .terminal import SAFE_TEXT

log = logging.getLogger(__name__)

# The name and text of a prompt for each pad, 9 to 16. Both are empty on a pad without one.
Prompts = list[tuple[str, str]]
PROMPTS = 8  # one pad each
MOST_SETS = 6  # with the 2 built-in ones, dial 5 then has at least 10 of its 128 positions for each
LONGEST_TEXT = 60  # as in SAFE_TEXT
RULE = "Every set must start with [[set]], in double brackets."
EXAMPLE = '"Shorter" = "Make the last text shorter"'


def load(path: Path, taken: list[str]) -> tuple[dict[str, Prompts], list[str]]:
    """The good sets by name, and what is wrong with the rest in words for the player.

    `taken` are the names of the built-in sets.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")  # some editors begin a file with a mark
    except FileNotFoundError:
        return {}, []
    except (OSError, ValueError) as error:
        log.error("%s: %s", path, error)
        return {}, ["prompts.toml cannot be read. Is it a text file that you may open?"]
    sets, mistakes = read(text, taken)
    for mistake in mistakes:
        log.error("%s", mistake)
    return sets, mistakes


def read(text: str, taken: list[str]) -> tuple[dict[str, Prompts], list[str]]:
    # Each set is read by itself, so that a missing quote in one does not lose the others.
    before, *parts = re.split(r"(?m)^[ \t]*(\[.*)$", text)
    sets: dict[str, Prompts] = {}
    mistakes: list[str] = []
    if re.search(r"(?m)^\s*[^\s#]", before):
        mistakes.append(f"there are lines above the first set. {RULE}")
    line = before.count("\n")
    for number, (header, part) in enumerate(zip(parts[::2], parts[1::2], strict=True), start=1):
        try:
            if not re.fullmatch(r"\[\[[ \t]*set[ \t]*\]\][ \t]*(#.*)?", header):
                raise Mistake(f"line {line + 1} is {header.strip()}. {RULE}")
            table = _table(part, line, number)
            name = _name(table, number)
            if name.casefold() in [other.casefold() for other in (*taken, *sets)]:
                raise Mistake(f"there is a set '{name}' already. Choose another name.")
            if len(sets) == MOST_SETS:
                raise Mistake(f"'{name}' is one set too many. Only {MOST_SETS} fit on dial 5.")
            prompts = _prompts(table, name, mistakes)
            if any(label for label, _ in prompts):
                sets[name] = prompts
        except Mistake as mistake:
            mistakes.append(str(mistake))
        line += part.count("\n")
    return sets, [f"prompts.toml: {mistake}" for mistake in mistakes]


def _table(part: str, lines_before: int, number: int) -> dict[str, Any]:
    try:
        return tomllib.loads("\n" * lines_before + part)
    except tomllib.TOMLDecodeError as error:
        found = re.search(r"line \d+", str(error))
        raise Mistake(
            f"set number {number} has a mistake {f'in {found[0]}' if found else 'at its end'}. "
            f"Write each prompt once, on its own line and with all four quotes, like {EXAMPLE}."
        ) from None


def _name(table: dict[str, Any], number: int) -> str:
    """Takes the name of the set out of its table, which leaves the prompts."""
    name = table.pop("name", None)
    if not isinstance(name, str) or not name.strip():
        raise Mistake(f'set number {number} needs a name in quotes, like name = "Writing".')
    name = " ".join(name.split())
    if len(name) > LONGEST_LABEL:
        raise Mistake(f"the set name '{name}' is too long. Only {LONGEST_LABEL} letters fit.")
    return name


def _prompts(table: dict[str, Any], name: str, mistakes: list[str]) -> Prompts:
    """One for each pad. A mistake leaves its pad empty, so that the others keep their places."""
    if not table:
        raise Mistake(f"the set '{name}' has no prompts. Add a line like {EXAMPLE}.")
    prompts: Prompts = [("", "")] * PROMPTS
    for place, (key, text) in enumerate(table.items()):
        label = " ".join(key.split())
        try:
            if not label:
                raise Mistake(f"a prompt in '{name}' has no name. Write it like {EXAMPLE}.")
            if place >= PROMPTS:
                raise Mistake(
                    f"'{label}' in '{name}' is one prompt too many. A set has {PROMPTS} pads."
                )
            prompts[place] = label, _text(label, text, f"'{label}' in '{name}'")
        except Mistake as mistake:
            mistakes.append(str(mistake))
    return prompts


def _text(label: str, text: object, who: str) -> str:
    """The text as it will be typed. terminal.py checks it once more before typing."""
    if len(label) > LONGEST_LABEL:
        raise Mistake(f"the name {who} is too long. Only {LONGEST_LABEL} letters fit on a pad.")
    if not isinstance(text, str) or not text.strip():
        raise Mistake(f"{who} needs its text in quotes, like {EXAMPLE}.")
    text = text.strip()
    if SAFE_TEXT.fullmatch(text):
        return text
    if wrong := dict.fromkeys(re.sub(r"[A-Za-z ,.]", "", text)):
        shown = [c if c.isprintable() else "a line break or hidden character" for c in wrong]
        raise Mistake(
            f"{who} cannot be typed with {' '.join(dict.fromkeys(shown))} in it. "
            "Use only the letters A to Z, spaces, commas and full stops."
        )
    if len(text) > LONGEST_TEXT:
        raise Mistake(f"{who} has {len(text)} characters, but only {LONGEST_TEXT} are allowed.")
    raise Mistake(
        f"{who} must start with a capital letter, end with a letter or a full stop, "
        "and have at least 2 characters."
    )
