"""The MiniLab mkII: what it sends, and how its pads are lit.

The numbers were read from the real device. See section 8 of docs/hld.md.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass

import rtmidi

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pad:
    number: int  # 1-16
    down: bool


@dataclass(frozen=True)
class Key:
    note: int
    velocity: int  # 0 is a release


@dataclass(frozen=True)
class DialTurn:
    """Dials 1 and 9, which report ticks."""

    number: int
    ticks: int


@dataclass(frozen=True)
class DialAt:
    """The other dials, which report a position from 0 to 127."""

    number: int
    position: int


@dataclass(frozen=True)
class Bend:
    value: int  # -8192 to 8191


@dataclass(frozen=True)
class Modulation:
    value: int


@dataclass(frozen=True)
class BankButton:
    pass


Event = Pad | Key | DialTurn | DialAt | Bend | Modulation | BankButton

RELATIVE_DIALS = {112: 1, 114: 9}
ABSOLUTE_DIALS = {
    74: 2, 71: 3, 76: 4, 77: 5, 93: 6, 73: 7, 75: 8,
    18: 10, 19: 11, 16: 12, 17: 13, 91: 14, 79: 15, 72: 16,
}  # fmt: skip
SYSEX = [0xF0, 0x00, 0x20, 0x6B, 0x7F, 0x42]
BANK_PRESS = [*SYSEX, 0x02, 0x00, 0x00, 0x2F, 0x7F, 0xF7]

# Name to light value. The page has a colour for each name in static/style.css.
LIGHT_VALUES = {
    "off": 0x00, "red": 0x01, "green": 0x04, "yellow": 0x05,
    "blue": 0x10, "magenta": 0x11, "cyan": 0x14, "white": 0x7F,
}  # fmt: skip


def decode(message: list[int]) -> Event | None:
    if message == BANK_PRESS:
        return BankButton()
    if len(message) != 3:
        return None
    status, first, second = message
    kind, channel = status & 0xF0, status & 0x0F
    if kind in (0x80, 0x90):
        velocity = second if kind == 0x90 else 0
        if channel == 9:
            return Pad(first - 35, velocity > 0) if 36 <= first <= 43 else None
        return Key(first, velocity)
    if kind == 0xE0:
        return Bend((second << 7 | first) - 8192)
    if kind != 0xB0:
        return None
    if 22 <= first <= 29:
        return Pad(first - 13, second > 0)
    if first in RELATIVE_DIALS:
        # 64 means no movement and is sent between ticks.
        return DialTurn(RELATIVE_DIALS[first], second - 64) if second != 64 else None
    if first in ABSOLUTE_DIALS:
        return DialAt(ABSOLUTE_DIALS[first], second)
    if first == 1:
        return Modulation(second)
    return None


def light_message(pad: int, colour: str) -> list[int]:
    return [*SYSEX, 0x02, 0x00, 0x10, 0x70 + pad - 1, LIGHT_VALUES[colour], 0xF7]


class MiniLab:
    """Finds the MiniLab, and finds it again after it is unplugged."""

    def __init__(self, on_message: Callable[[list[int]], None], port_name: str = "MiniLab"):
        self._on_message = on_message
        self._port_name = port_name
        self._in: rtmidi.MidiIn | None = None
        self._out: rtmidi.MidiOut | None = None
        self._sent: dict[int, str] = {}
        self._scan_in = rtmidi.MidiIn(name="Fifthwheel scan")

    @property
    def connected(self) -> bool:
        return self._in is not None

    def check(self) -> bool:
        """Connects or disconnects as needed. True when that changed."""
        present = any(self._port_name in p for p in self._scan_in.get_ports())
        if present == self.connected:
            return False
        if not present:
            self.close()
            log.info("MiniLab disconnected")
            return True
        midi_in, midi_out = rtmidi.MidiIn(name="Fifthwheel"), rtmidi.MidiOut(name="Fifthwheel")
        try:
            midi_in.open_port(self._find(midi_in))
            midi_out.open_port(self._find(midi_out))
        except (StopIteration, rtmidi.RtMidiError):
            log.warning("MiniLab is there but could not be opened; trying again")
            midi_in.delete()
            midi_out.delete()
            return False
        midi_in.ignore_types(sysex=False)
        midi_in.set_callback(lambda event, _data: self._on_message(event[0]))
        self._in, self._out = midi_in, midi_out
        self._sent.clear()
        log.info("MiniLab connected")
        return True

    def _find(self, port: rtmidi.MidiIn | rtmidi.MidiOut) -> int:
        return next(i for i, p in enumerate(port.get_ports()) if self._port_name in p)

    def light(self, colours: dict[int, str], force: bool = False) -> None:
        """Sends the pads whose colour changed, or all of them when forced."""
        if self._out is None:
            return
        for pad, colour in colours.items():
            if force or self._sent.get(pad) != colour:
                self._out.send_message(light_message(pad, colour))
                self._sent[pad] = colour

    def close(self) -> None:
        for port in (self._in, self._out):
            if port is not None:
                port.delete()
        self._in = self._out = None
        self._sent.clear()
