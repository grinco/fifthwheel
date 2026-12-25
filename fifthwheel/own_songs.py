"""The player's own songs for Lessons, from songs.toml next to config.toml."""

import logging
import re
import tomllib
from pathlib import Path
from typing import Any

from .apps import Mistake
from .songs import SONGS, Song, chord

log = logging.getLogger(__name__)

KINDS = ("", "m", "5", "7", "m7", "maj7")  # of chords that can be learned on pads and keys
BEATS = (1, 2, 4, 8)  # what goes evenly with the drums, which have 4 to a bar
SLOWEST, FASTEST = 40, 160  # what dial 2 can do
MOST_CHORDS = 6  # one pad each
LONGEST_ROUND = 16  # what fits on the page
LONGEST_NAME = 30  # of a title or artist, on the page and on pads 7 and 8


def load(path: Path) -> tuple[list[Song], list[str]]:
    """The good songs, and what is wrong with the others in words for the player."""
    try:
        text = path.read_text(encoding="utf-8-sig")  # some editors begin a file with a mark
    except FileNotFoundError:
        return [], []
    except (OSError, ValueError) as error:
        log.error("%s: %s", path, error)
        return [], ["songs.toml cannot be read. Is it a text file that you may open?"]
    songs, mistakes = read(text)
    for mistake in mistakes:
        log.error("%s", mistake)
    return songs, mistakes


def read(text: str) -> tuple[list[Song], list[str]]:
    # Each song is read by itself, so that a missing quote in one does not lose the others.
    before, *parts = re.split(r"(?m)^[ \t]*(\[.*)$", text)
    rule = "Every song must start with [[song]], in double brackets."
    songs: list[Song] = []
    mistakes = []
    if re.search(r"(?m)^\s*[^\s#]", before):
        mistakes.append(f"songs.toml: there are settings above the first song. {rule}")
    line = before.count("\n")
    for number, (header, part) in enumerate(zip(parts[::2], parts[1::2], strict=True), start=1):
        try:
            if not re.fullmatch(r"\[\[[ \t]*song[ \t]*\]\][ \t]*(#.*)?", header):
                raise Mistake(f"line {line + 1} is {header.strip()}. {rule}")
            song = _song(_table(part, line, number), number)
            if any(_same(song, other) for other in (*SONGS, *songs)):
                raise Mistake(f"'{song.title}' is there already. Change its title a little.")
            songs.append(song)
        except Mistake as mistake:
            mistakes.append(f"songs.toml: {mistake}")
        line += part.count("\n")
    return songs, mistakes


def _same(one: Song, other: Song) -> bool:
    """A title and artist name one song, also for what Lessons remembers."""
    return (one.title.casefold(), one.artist.casefold()) == (
        other.title.casefold(),
        other.artist.casefold(),
    )


def _table(part: str, lines_before: int, number: int) -> dict[str, Any]:
    try:
        return tomllib.loads("\n" * lines_before + part)
    except tomllib.TOMLDecodeError as error:
        found = re.search(r"line \d+", str(error))
        raise Mistake(
            f"song number {number} has a mistake {f'in {found[0]}' if found else 'at its end'}. "
            'Write each setting on its own line, once, and text in quotes, like key = "G".'
        ) from None


def _song(table: dict[str, Any], number: int) -> Song:
    title = _text(table, "title", f"song number {number}")
    who = f"'{title}'"
    if unknown := set(table) - {"title", "artist", "key", "bpm", "chords", "beats"}:
        raise Mistake(
            f"{who} has an unknown setting: {', '.join(sorted(unknown))}. "
            "Use title, artist, key, bpm, chords and beats."
        )
    artist = _text(table, "artist", who) if "artist" in table else ""
    key = _text(table, "key", who)
    if _kind(key) not in ("", "m"):
        raise Mistake(f"{who} has the key {key}. Write it like G, or Em for a minor key.")
    bpm = table.get("bpm")
    if type(bpm) is not int or not SLOWEST <= bpm <= FASTEST:
        raise Mistake(
            f"{who} needs a bpm, its tempo: a whole number from {SLOWEST} to {FASTEST}, no quotes."
        )
    beats = table.get("beats", 4)
    if type(beats) is not int or beats not in BEATS:
        raise Mistake(
            f"{who} has beats = {beats!r}. It can be 1, 2, 4 or 8, because the drums count to 4."
        )
    line = _text(table, "chords", who, longest=None)
    for name in line.split():
        if _kind(name) not in KINDS:
            root = "G" if _kind(name) is None else name.removesuffix(chord(name).kind)
            allowed = [root + kind for kind in KINDS]
            raise Mistake(
                f"{who} uses the chord {name}. "
                f"Only these kinds work: {', '.join(allowed[:-1])} and {allowed[-1]}."
            )
    song = Song(title, artist, chord(key).name, bpm, line, beats)
    if len(song.chords) > MOST_CHORDS:
        raise Mistake(
            f"{who} uses {len(song.chords)} different chords, "
            f"but there are only {MOST_CHORDS} pads."
        )
    if len(song.round) > LONGEST_ROUND:
        raise Mistake(
            f"{who} has {len(song.round)} chords in its line, "
            f"but only {LONGEST_ROUND} fit on the page. Write one part of the song."
        )
    return song


def _kind(name: str) -> str | None:
    """What follows the root in a chord name. None when it does not start with a note."""
    try:
        return chord(name).kind
    except ValueError:
        return None


def _text(table: dict[str, Any], name: str, who: str, longest: int | None = LONGEST_NAME) -> str:
    text = table.get(name)
    if text is None:
        raise Mistake(f"{who} has no {name}.")
    if not isinstance(text, str) or not text.strip():
        example = {"key": "G", "chords": "G D G D"}.get(name, "My Song")
        raise Mistake(f'{who} needs its {name} in quotes, like {name} = "{example}".')
    text = " ".join(text.split())
    if longest and len(text) > longest:
        raise Mistake(f"{who} has {name} with {len(text)} letters, but only {longest} fit.")
    return text
