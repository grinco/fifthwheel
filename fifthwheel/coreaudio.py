"""The microphones and speakers of a Mac, asked and changed through CoreAudio."""

import ctypes
from ctypes import byref, c_float, c_int32, c_uint32, c_void_p, sizeof
from typing import Any

FRAMEWORKS = "/System/Library/Frameworks"
UTF8 = 0x08000100
SYSTEM = 1  # the object that knows all others
INPUT, OUTPUT = "inpt", "outp"


class Address(ctypes.Structure):
    _fields_ = (("what", c_uint32), ("side", c_uint32), ("channel", c_uint32))

    def __init__(self, what: str, side: str = "glob", channel: int = 0) -> None:
        super().__init__(_code(what), _code(side), channel)


def _code(letters: str) -> int:
    return int.from_bytes(letters.encode(), "big")


class CoreAudio:
    """Each device is a number, which changes when it is plugged in again. Its uid does not."""

    def __init__(self) -> None:
        self._audio = ctypes.CDLL(f"{FRAMEWORKS}/CoreAudio.framework/CoreAudio")
        self._text = ctypes.CDLL(f"{FRAMEWORKS}/CoreFoundation.framework/CoreFoundation")
        self._text.CFStringGetCString.argtypes = (
            c_void_p, ctypes.c_char_p, ctypes.c_long, c_uint32,
        )  # fmt: skip
        self._text.CFRelease.argtypes = (c_void_p,)

    def devices(self) -> list[int]:
        address = Address("dev#")
        count = self._size(SYSTEM, address) // sizeof(c_uint32)
        found = self._get(SYSTEM, address, (c_uint32 * count)())
        return list(found) if found is not None else []

    def default(self, side: str) -> int | None:
        what = "dIn " if side == INPUT else "dOut"
        found: int | None = self._number(SYSTEM, Address(what), c_uint32())
        return found

    def uid(self, device: int) -> str:
        return self._string(device, "uid ")

    def name(self, device: int) -> str:
        return self._string(device, "lnam")

    def in_use(self, device: int) -> bool:
        """By any app, for either side of the device: CoreAudio does not say which."""
        found: int | None = self._number(device, Address("gone"), c_uint32())
        return found != 0  # also when it is not known

    def channels(self, device: int, side: str) -> int:
        """How many the device has on this side.

        One when it does not say, so that a microphone is never left out: it is unknown then.
        """
        address = Address("slay", side)
        size = self._size(device, address)
        found = self._get(device, address, (c_uint32 * (size // 4))()) if size >= 8 else None
        if found is None:
            return 1
        # The answer is a list of buffers. A count and a gap, then for each buffer its channels, its size and a 64-bit address.
        return sum(found[2 + 4 * i] for i in range(found[0]))

    def muted(self, device: int, side: str) -> bool | None:
        """None when it has no mute that can be changed."""
        places = self._places(device, "mute", side)
        states = [self._number(device, place, c_uint32()) for place in places]
        return all(states) if states and None not in states else None

    def set_muted(self, device: int, side: str, muted: bool) -> None:
        for place in self._places(device, "mute", side):
            self._set(device, place, c_uint32(muted))

    def level(self, device: int, side: str) -> float | None:
        """From 0 to 1, or None when it has no volume that can be changed."""
        levels = [self._number(device, p, c_float()) for p in self._places(device, "volm", side)]
        known = [level for level in levels if level is not None]
        return max(known) if known else None

    def set_level(self, device: int, side: str, level: float) -> None:
        for place in self._places(device, "volm", side):
            self._set(device, place, c_float(level))

    def _places(self, device: int, what: str, side: str) -> list[Address]:
        """The one for the whole device, or else one for every channel. Never only some of them."""
        whole = Address(what, side)
        if self._can_set(device, whole):
            return [whole]
        each = [Address(what, side, n + 1) for n in range(self.channels(device, side))]
        return each if all(self._can_set(device, place) for place in each) else []

    def _can_set(self, device: int, address: Address) -> bool:
        if not self._audio.AudioObjectHasProperty(c_uint32(device), byref(address)):
            return False
        answer = ctypes.c_ubyte()
        failed = self._audio.AudioObjectIsPropertySettable(
            c_uint32(device), byref(address), byref(answer)
        )
        return not failed and bool(answer.value)

    def _size(self, device: int, address: Address) -> int:
        size = c_uint32()
        failed = self._audio.AudioObjectGetPropertyDataSize(
            c_uint32(device), byref(address), c_uint32(0), None, byref(size)
        )
        return 0 if failed else size.value

    def _get(self, device: int, address: Address, answer: Any) -> Any:
        size = c_uint32(sizeof(answer))
        failed = self._audio.AudioObjectGetPropertyData(
            c_uint32(device), byref(address), c_uint32(0), None, byref(size), byref(answer)
        )
        return None if failed else answer

    def _number(self, device: int, address: Address, answer: Any) -> Any:
        found = self._get(device, address, answer)
        return None if found is None else found.value

    def _string(self, device: int, what: str) -> str:
        text = self._number(device, Address(what), c_void_p())
        if not text:
            return ""
        buffer = ctypes.create_string_buffer(1024)
        self._text.CFStringGetCString(text, buffer, len(buffer), c_uint32(UTF8))
        self._text.CFRelease(text)
        return buffer.value.decode(errors="replace")

    def _set(self, device: int, address: Address, value: Any) -> None:
        failed: int = c_int32(
            self._audio.AudioObjectSetPropertyData(
                c_uint32(device), byref(address), c_uint32(0), None, c_uint32(sizeof(value)),
                byref(value),
            )
        ).value  # fmt: skip
        if failed:  # what is read next says how it is now
            raise OSError(f"CoreAudio did not do it ({failed})")
