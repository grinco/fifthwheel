"""Lets the sound card rest while Fifthwheel is silent, and wakes it for the next note.

PipeWire changes the rate of a card only while nothing runs on it. So Fifthwheel's stream is
"passive": it runs along with other sound, but alone it needs this second node, without any sound,
to say so. Closing the stream instead would delay the next key, by up to 0.09 s after a song.
"""

import contextlib
import ctypes
import os
import re
import subprocess
from collections.abc import Iterator

GROUP = f"fifthwheel-{os.getpid()}"  # nodes of one link group run together
AWAKE = {
    b"node.always-process": b"true",
    b"node.lock-rate": b"true",
    b"node.latency": b"4096/48000",
}
# PipeWire looks at the first two only when the third changes too. The smallest latency counts,
# and that is the stream's own, so these two values do nothing else.
ASLEEP = {
    b"node.always-process": b"false", b"node.lock-rate": b"false", b"node.latency": b"8192/48000",
}  # fmt: skip


def works() -> bool:
    """Whether this PipeWire is new enough. With 1.0.5, Fifthwheel sometimes started without any
    sound. Versions between that and 1.6 were not tried.
    """
    try:
        answer = subprocess.run(
            ["pactl", "info"], capture_output=True, text=True, timeout=2, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    found = re.search(r"on PipeWire (\d+)\.(\d+)", answer.stdout)
    return found is not None and (int(found[1]), int(found[2])) >= (1, 6)


def passive(buffer: int) -> str:
    """Settings of the stream. No "node.rate": the card keeps the rate it has, and PipeWire converts.

    PipeWire rounds the buffer down to a power of two at the rate of the card. Counted at 48000 it
    would be half as long on a card at 44100, and the sound then broke up on a busy computer.
    """
    return (
        f"{{ node.passive = true node.link-group = {GROUP} node.rate = null "
        f"node.latency = {buffer}/44100 }}"
    )


class Item(ctypes.Structure):
    _fields_ = (("key", ctypes.c_char_p), ("value", ctypes.c_char_p))


class Dict(ctypes.Structure):
    _fields_ = (
        ("flags", ctypes.c_uint32), ("size", ctypes.c_uint32), ("items", ctypes.POINTER(Item)),
    )  # fmt: skip


def _library() -> ctypes.CDLL:
    pw = ctypes.CDLL("libpipewire-0.3.so.0")
    pointer, text, number = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    for name, result, arguments in (
        ("pw_thread_loop_new", pointer, (text, pointer)),
        ("pw_thread_loop_get_loop", pointer, (pointer,)),
        ("pw_thread_loop_start", number, (pointer,)),
        ("pw_thread_loop_lock", None, (pointer,)),
        ("pw_thread_loop_unlock", None, (pointer,)),
        ("pw_thread_loop_stop", None, (pointer,)),
        ("pw_thread_loop_destroy", None, (pointer,)),
        ("pw_properties_new_dict", pointer, (pointer,)),
        ("pw_filter_new_simple", pointer, (pointer, text, pointer, pointer, pointer)),
        ("pw_filter_connect", number, (pointer, number, pointer, ctypes.c_uint32)),
        ("pw_filter_update_properties", number, (pointer, pointer, pointer)),
        ("pw_filter_destroy", None, (pointer,)),
    ):
        function = getattr(pw, name)
        function.restype, function.argtypes = result, arguments
    return pw


def _dict(values: dict[bytes, bytes]) -> Dict:
    items = (Item * len(values))(*(Item(*pair) for pair in values.items()))
    return Dict(0, len(values), items)


class Waker:
    """Call `pw_init` before. It begins awake. Raises OSError when PipeWire does not answer."""

    def __init__(self) -> None:
        self._pw = _library()
        self._filter: int | None = None
        self._events = (ctypes.c_void_p * 16)()  # no callbacks. PipeWire keeps this address
        self._loop = self._pw.pw_thread_loop_new(b"fifthwheel", None)
        self._awake = True
        names = {b"node.name": b"fifthwheel-waker", b"node.link-group": GROUP.encode()}
        self._filter = self._pw.pw_filter_new_simple(
            self._pw.pw_thread_loop_get_loop(self._loop), b"Fifthwheel waker",
            self._pw.pw_properties_new_dict(ctypes.byref(_dict(names | AWAKE))),
            self._events, None,
        )  # fmt: skip
        if not self._filter or self._pw.pw_filter_connect(self._filter, 0, None, 0) < 0:
            self.close()
            raise OSError("PipeWire does not answer")
        self._pw.pw_thread_loop_start(self._loop)

    def set(self, awake: bool) -> None:
        if awake != self._awake:
            self._awake = awake
            with self._locked():
                values = ctypes.byref(_dict(AWAKE if awake else ASLEEP))
                self._pw.pw_filter_update_properties(self._filter, None, values)

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        self._pw.pw_thread_loop_lock(self._loop)
        try:
            yield
        finally:
            self._pw.pw_thread_loop_unlock(self._loop)

    def close(self) -> None:
        self._pw.pw_thread_loop_stop(self._loop)
        if self._filter:
            self._pw.pw_filter_destroy(self._filter)
        self._pw.pw_thread_loop_destroy(self._loop)
