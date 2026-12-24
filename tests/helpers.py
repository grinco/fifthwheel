import os
from pathlib import Path
from typing import NoReturn

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def missing(reason: str, **where: bool) -> NoReturn:
    """Skips on a computer that lacks something, but fails in CI, where nothing may be lacking."""
    if os.environ.get("CI"):
        pytest.fail(reason)
    pytest.skip(reason, **where)


class FakeSound:
    """Records what Jam asks for."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args: self.calls.append((name, *args))

    def take(self) -> list[tuple]:
        calls, self.calls = self.calls, []
        return calls


def recording(name: str) -> list[list[int]]:
    """MIDI messages captured from the real MiniLab."""
    messages = []
    for line in (FIXTURES / name).read_text().splitlines():
        _, text = line.split(maxsplit=1)
        if not text.startswith("#"):
            messages.append([int(b, 16) for b in text.split()])
    return messages
