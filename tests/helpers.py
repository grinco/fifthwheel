import os
from pathlib import Path

from fifthwheel.pads import PadState

FIXTURES = Path(__file__).parent / "fixtures"
# Only for Chrome from flatpak, which does not start without the user's session bus. conftest.py
# imports this before it takes the address away from everything else.
SESSION_BUS = os.environ.get("DBUS_SESSION_BUS_ADDRESS")


class FakeSound:
    """Records what Jam asks for."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.place: float | None = None  # where the drums are, if they can be heard

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args: self.calls.append((name, *args))

    def beat_place(self) -> float | None:
        return self.place

    def take(self) -> list[tuple]:
        calls, self.calls = self.calls, []
        return calls


class FakeMode:
    """A made-up mode that records its events. Pad 2 blinks."""

    def __init__(self, name: str = "Other") -> None:
        self.name = name
        self.events: list = []
        self.stops = self.silenced = 0

    def handle(self, event, _now: float) -> None:
        self.events.append(event)

    def start(self) -> None: ...

    def stop(self) -> None:
        self.stops += 1

    def stop_playing(self) -> None:
        self.silenced += 1

    def forget_dials(self) -> None: ...

    def pads(self) -> dict[int, PadState]:
        pads = {n: PadState("off", "", "") for n in range(1, 17)}
        return {**pads, 2: PadState("red", "Armed", "Leave", blink=True)}

    def view(self) -> dict[str, object]:
        return {"dials": [{"number": 1, "label": "Made up", "value": 0.5, "text": "Half"}]}


def recording(name: str) -> list[list[int]]:
    """MIDI messages captured from the real MiniLab."""
    messages = []
    for line in (FIXTURES / name).read_text().splitlines():
        _, text = line.split(maxsplit=1)
        if not text.startswith("#"):
            messages.append([int(b, 16) for b in text.split()])
    return messages
