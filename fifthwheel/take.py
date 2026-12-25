"""Turns what the microphone heard into sounds for the synth, in a process of its own.

    python -m fifthwheel.take

It reads one line with the wishes, `Wishes` of tuner.py as JSON, and then what the microphone heard,
and answers with one line, `Made`. Not in a thread of the app: this takes about a second, and a thread
would hold up the keys, because Python runs one at a time. The process ends with the app.
"""

import ctypes
import json
import os
import signal
import struct
import sys
import wave
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from . import voice_effects
from .tune import RATE, Sound, tune
from .tuner import SPARE_MS, Made, Wishes

HEARD_DB = -50  # a take of which nothing is louder is empty
PAUSE_DB = 30  # what is this much softer than the loudest place is not singing
LOUD_DB, PEAK, MOST_GAIN = -20, 0.5, 30  # how loud the loud places of every take become
BLOCK = RATE // 20
SPARE = SPARE_MS * RATE // 1000


def main() -> None:
    if sys.platform == "linux":
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG: also when the app is killed
        if os.getppid() == 1:
            return
    os.nice(5)
    wishes: Wishes = json.loads(sys.stdin.buffer.readline())
    print(json.dumps(make(wishes, sys.stdin.buffer.read())))


def make(wishes: Wishes, heard: bytes = b"") -> Made:
    original = Path(wishes["original"])
    if cut := wishes.get("cut"):
        channels = cut["channels"]
        whole = len(heard) // (4 * channels) * channels
        every = np.frombuffer(heard, "<f4", whole).reshape(-1, channels)
        first, last = max(0, cut["first"]), max(0, cut["first"] + cut["frames"])
        every = every[first:last].astype(float)
        if not len(every):
            return {"heard": False, "places": []}
        loudest = every[:, int((every**2).sum(axis=0).argmax())]
        if (levels(loudest) < HEARD_DB).all():
            return {"heard": False, "places": []}
        take = np.zeros(cut["frames"])
        begins = first - cut["first"]
        take[begins : begins + len(loudest)] = loudest
        write_wav(original, take)
    else:
        take = read_wav(original)
    level = levels(take)
    loud_db = float(np.percentile(level[level >= level.max() - PAUSE_DB], 90))
    # The same for both sounds, so that tuning on or off is not also louder or softer.
    gain = 10 ** (min(MOST_GAIN, LOUD_DB - loud_db) / 20)
    gain = min(gain, PEAK / float(np.abs(take).max(initial=1e-9)))
    by = wishes["by"]
    write_font(Path(wishes["sung"]), (tune(take, [], 0, by) if by else take) * gain)
    finished = take
    if by or "spans" in wishes:
        finished = tune(take, wishes.get("spans", []), wishes.get("robot", 0), by)
    if polish := wishes.get("polish"):
        if polish["repeat"]:  # after the last bar there is only the echo
            finished = finished.copy()
            finished[-SPARE:] = 0
        finished = voice_effects.polish(finished, RATE, **polish)  # type: ignore[arg-type]
    finished = finished * min(gain, PEAK / float(np.abs(finished).max(initial=1e-9)))
    write_font(Path(wishes["finished"]), finished)
    return {"heard": True, "places": voice_effects.singing(take, RATE)}


def levels(take: Sound) -> Sound:
    """In dB, for each 50 ms."""
    blocks = np.pad(take, (0, -len(take) % BLOCK)).reshape(-1, BLOCK)
    found: Sound = 10 * np.log10((blocks**2).mean(axis=1) + 1e-20)
    return found


def in_24_bits(sound: Sound) -> NDArray[np.int32]:
    whole: NDArray[np.int32] = np.round(np.clip(sound, -1, 1) * (2**23 - 1)).astype("<i4")
    return whole


def write_wav(file: Path, take: Sound) -> None:
    data = in_24_bits(take).view("u1").reshape(-1, 4)[:, :3].tobytes()
    with file.open("xb") as output, wave.open(output, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(3)
        sound.setframerate(RATE)
        sound.writeframes(data)


def read_wav(file: Path) -> Sound:
    with wave.open(str(file)) as sound:
        parts = np.frombuffer(sound.readframes(sound.getnframes()), "u1").reshape(-1, 3)
    padded = np.zeros((len(parts), 4), "u1")
    padded[:, 1:] = parts
    sound_of: Sound = padded.view("<i4")[:, 0] / 2**31
    return sound_of


def write_font(file: Path, take: Sound) -> None:
    """The smallest SoundFont there can be: one sample, which every key plays once as it is.

    24 bits: the lowest 8 are in a list of their own (SoundFont 2.04, chapter 6.2).
    """
    samples = np.concatenate([in_24_bits(take), np.zeros(46, "<i4")])
    name = b"take".ljust(20, b"\0")
    last = b"end".ljust(20, b"\0")
    # Generator 38 is the fade at the end, 17 ms. 56 is how far apart the keys are: not at all.
    # 53 is the sample, which must be the last.
    generators = struct.pack("<HhHHHH", 38, -7000, 56, 0, 53, 0)
    pdta = _list(
        b"pdta",
        _chunk(b"phdr", name + struct.pack("<HHHIII", 0, 0, 0, 0, 0, 0)
               + last + struct.pack("<HHHIII", 0, 0, 1, 0, 0, 0)),
        _chunk(b"pbag", struct.pack("<HHHH", 0, 0, 1, 0)),
        _chunk(b"pmod", bytes(10)),
        _chunk(b"pgen", struct.pack("<HH", 41, 0) + bytes(4)),
        _chunk(b"inst", name + struct.pack("<H", 0) + last + struct.pack("<H", 1)),
        _chunk(b"ibag", struct.pack("<HHHH", 0, 0, len(generators) // 4, 0)),
        _chunk(b"imod", bytes(10)),
        _chunk(b"igen", generators + bytes(4)),
        _chunk(b"shdr", name + struct.pack("<IIIIIBbHH", 0, len(take), 0, 0, RATE, 60, 0, 0, 1)
               + last + bytes(26)),
    )  # fmt: skip
    info = _list(
        b"INFO", _chunk(b"ifil", struct.pack("<HH", 2, 4)), _chunk(b"isng", b"EMU8000\0"),
        _chunk(b"INAM", b"take\0\0"),
    )  # fmt: skip
    sdta = _list(
        b"sdta", _chunk(b"smpl", (samples >> 8).astype("<i2").tobytes()),
        _chunk(b"sm24", (samples & 255).astype("u1").tobytes()),
    )  # fmt: skip
    whole = b"sfbk" + info + sdta + pdta
    with file.open("xb") as output:
        output.write(b"RIFF" + struct.pack("<I", len(whole)) + whole)


def _chunk(name: bytes, data: bytes) -> bytes:
    return name + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)


def _list(name: bytes, *chunks: bytes) -> bytes:
    return _chunk(b"LIST", name + b"".join(chunks))


if __name__ == "__main__":
    main()
