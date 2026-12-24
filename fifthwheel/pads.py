"""What a pad shows."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PadState:
    """The one source for both a pad's light and its card on the page."""

    colour: str
    role: str
    label: str
    blink: bool = False
