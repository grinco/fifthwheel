"""The MiniLab mkII: what it sends, and how its pads are lit.

The numbers were read from the real device. See section 8 of docs/hld.md.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass, field

try:
    import rtmidi
except ImportError:  # its system library is missing: setup.py explains that before a start
    rtmidi = None

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pad:
    number: int  # 1-16
    down: bool
    velocity: int = field(default=15, compare=False)  # how hard; only pads 1-8 can tell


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
class Click:
    """Dials 1 and 9 can also be pressed."""

    number: int
    down: bool


@dataclass(frozen=True)
class BankButton:
    """Pressed or released. The MiniLab does not say which bank is now active."""


@dataclass(frozen=True)
class Shift:
    """While it is down, the MiniLab uses its pads and keys itself. See section 8 of hld.md."""

    down: bool


Event = Pad | Key | DialTurn | DialAt | Click | BankButton | Shift

RELATIVE_DIALS = {112: 1, 114: 9}
CLICKS = {113: 1, 115: 9}
ABSOLUTE_DIALS = {
    74: 2, 71: 3, 76: 4, 77: 5, 93: 6, 73: 7, 75: 8,
    18: 10, 19: 11, 16: 12, 17: 13, 91: 14, 79: 15, 72: 16,
}  # fmt: skip
SYSEX = [0xF0, 0x00, 0x20, 0x6B, 0x7F, 0x42]
BANK_BUTTON = [*SYSEX, 0x02, 0x00, 0x00, 0x2F]
SHIFT = [*SYSEX, 0x02, 0x00, 0x00, 0x2E]
IDENTITY_REQUEST = [0xF0, 0x7E, 0x7F, 0x06, 0x01, 0xF7]

# Name to light value. The page has a colour for each name in static/style.css.
LIGHT_VALUES = {
    "off": 0x00, "red": 0x01, "green": 0x04, "yellow": 0x05,
    "blue": 0x10, "magenta": 0x11, "cyan": 0x14, "white": 0x7F,
}  # fmt: skip


def decode(message: list[int]) -> Event | None:
    if message[:-2] == BANK_BUTTON:
        return BankButton()
    if message[:-2] == SHIFT:
        return Shift(message[-2] > 0)
    if len(message) != 3:
        return None
    status, first, second = message
    kind, channel = status & 0xF0, status & 0x0F
    if kind in (0x80, 0x90):
        velocity = second if kind == 0x90 else 0
        if channel == 9:
            return Pad(first - 35, velocity > 0, velocity) if 36 <= first <= 43 else None
        return Key(first, velocity)
    if kind != 0xB0:
        return None
    if 22 <= first <= 29:
        return Pad(first - 13, second > 0)
    if first in RELATIVE_DIALS:
        # 64 means no movement and is sent between ticks.
        return DialTurn(RELATIVE_DIALS[first], second - 64) if second != 64 else None
    if first in CLICKS:
        return Click(CLICKS[first], second > 0)
    if first in ABSOLUTE_DIALS:
        return DialAt(ABSOLUTE_DIALS[first], second)
    return None


def light_message(pad: int, colour: str) -> list[int]:
    return [*SYSEX, 0x02, 0x00, 0x10, 0x70 + pad - 1, LIGHT_VALUES[colour], 0xF7]


class MiniLab:
    """Finds the MiniLab, and finds it again after it is unplugged."""

    def __init__(self, port_name: str = "MiniLab") -> None:
        self._port_name = port_name
        self._in: rtmidi.MidiIn | None = None
        self._out: rtmidi.MidiOut | None = None
        self._waiting = False  # for an answer from the MiniLab
        self._scan_in = rtmidi.MidiIn(name="Fifthwheel scan")

    @property
    def connected(self) -> bool:
        return self._in is not None

    def check(self) -> bool:
        """Connects or disconnects as needed. True when that changed. Call it every 2 s or so.

        A MiniLab that was unplugged and plugged in between two calls still looks present, but
        the old connection is dead. So each call also asks it a question, and hearing nothing at
        all by the next call counts as a disconnect.
        """
        try:
            present = any(self._port_name in p for p in self._scan_in.get_ports())
        except rtmidi.RtMidiError:
            return False  # another program closed a port just now; look again next time
        if self._out is not None and present and not self._waiting:
            self._waiting = True
            self._send(IDENTITY_REQUEST)
            return False
        if not present and not self.connected:
            return False
        if self.connected:
            self.disconnect()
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
        self._in, self._out = midi_in, midi_out
        self._waiting = False
        log.info("MiniLab connected")
        return True

    def read(self) -> Iterator[list[int]]:
        """The messages that came in since the last call.

        rtmidi could call us instead, but closing a port while it does freezes the program:
        each waits for the other.
        """
        while self._in is not None and (event := self._in.get_message()):
            self._waiting = False
            yield event[0]

    def _find(self, port: "rtmidi.MidiIn | rtmidi.MidiOut") -> int:
        return next(i for i, p in enumerate(port.get_ports()) if self._port_name in p)

    def light(self, pad: int, colour: str) -> None:
        self._send(light_message(pad, colour))

    def _send(self, message: list[int]) -> None:
        if self._out is None:
            return
        try:
            self._out.send_message(message)
        except rtmidi.RtMidiError as error:
            # Unplugged a moment ago. The next check() gets no answer and reconnects.
            log.warning("Could not reach the MiniLab: %s", error)

    def disconnect(self) -> None:
        for port in (self._in, self._out):
            if port is not None:
                port.delete()
        self._in = self._out = None

    def close(self) -> None:
        """For good. The system has few MIDI connections to give out."""
        self.disconnect()
        self._scan_in.delete()
