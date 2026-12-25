"""Records Jam to a sound file.

A second synth, without a sound card, plays what the first one is told to play (tape.py), and a
thread writes that down. So the music is not touched, and nothing else can get into the file.
"""

import contextlib
import errno
import logging
import os
import re
import shutil
import struct
import sys
from array import array
from collections.abc import Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from io import FileIO
from pathlib import Path
from queue import SimpleQueue

from .tape import Call, Item, Tape

log = logging.getLogger(__name__)
LIMIT_MINUTES = 60  # about 690 MB
SPARE_BYTES = 1_000_000_000  # what a recording leaves free on the disk
LEAD_MS = 2000  # a chord that already rings is struck this long before the file begins
TAIL_MS = 3000  # for the last notes to fade
PIECE_MS = 50
HOLD_UP = 0.0005  # seconds until Python asks this thread to let the keys go first, usually 0.005
LOUDEST = 0.95  # of what fits in the file
RISE = 10 ** (1 / 20 * PIECE_MS / 1000)  # after a loud place: 1 dB a second
SHOW_SECONDS = 60  # how long the other modes name the file
DISK_FULL = "the disk is almost full"

Result = tuple[Path | None, str]  # the file, if there is one, and what went wrong


def music_folder() -> Path:
    """`Fifthwheel` in the player's music folder, which has another name in other languages."""
    home = Path.home()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    music = home / "Music"
    with contextlib.suppress(OSError, UnicodeDecodeError):
        text = (config / "user-dirs.dirs").read_text(encoding="utf-8")
        if found := re.search(r'^\s*XDG_MUSIC_DIR="(.+)"', text, re.MULTILINE):
            name = re.sub(r"\\(.)", r"\1", found[1])
            chosen = Path(re.sub(r"^\$HOME(?=/|$)", lambda _: str(home), name))
            if chosen.is_absolute() and chosen != home:  # the home folder means that there is none
                music = chosen
    return music / "Fifthwheel"


class Recorder:
    def __init__(self, tape: Tape, soundfont: Path, folder: Path) -> None:
        self.on = False
        self._tape, self._soundfont, self._folder = tape, soundfont, folder
        self._began = 0
        self._why = ""  # it ended by itself
        self._ended = 0.0
        self._writer = ThreadPoolExecutor(1)
        self._file: Future[Result] | None = None
        self._voices: list[Path] = []  # the untouched takes that played in this recording

    def toggle(self, now: float) -> None:
        if self.on:
            self.stop(now)
            return
        name = f"Fifthwheel {datetime.now():%Y-%m-%d %H.%M.%S}"
        self._began, calls, reader = self._tape.start()
        self.on, self._why, self._voices = True, "", []
        self._file = self._writer.submit(
            record,
            self._folder,
            name,
            self._soundfont,
            self._began,
            calls,
            reader,
            self._voices,
        )

    def add_voice(self, file: Path) -> None:
        """A sung take plays. It goes next to the recording, as it was sung."""
        if self.on and file not in self._voices:
            self._voices.append(file)

    @property
    def busy(self) -> bool:
        return self._file is not None and not self._file.done()

    def stop(self, now: float, why: str = "") -> None:
        if self.on:
            self._tape.stop()
            self.on, self._why, self._ended = False, why, now

    def tick(self, now: float) -> None:
        """Ends a recording that is too long or cannot be written."""
        if self.on and self._file and self._file.done():
            self.stop(now)
        elif self.on and self._seconds() >= LIMIT_MINUTES * 60:
            self.stop(now, f"it reached {LIMIT_MINUTES} minutes")

    def _seconds(self) -> int:
        return (self._tape.clock() - self._began) // 1000

    def words(self, in_jam: bool, muted: bool, now: float) -> str:
        if self.on:
            minutes, seconds = divmod(self._seconds(), 60)
            text = f"Recording {minutes}:{seconds:02}. To stop: hold dial 1, then press pad 7."
            return text + (" You hear nothing, but the file is not muted." if muted else "")
        if not self._file or not (in_jam or now < self._ended + SHOW_SECONDS):
            return ""
        if not self._file.done():
            return "Saving the recording"
        file, problem = self._file.result()
        why = problem or self._why
        if not file:
            return f"Nothing was recorded, because {why}."
        folder = file.parent
        if folder.is_relative_to(Path.home()):
            folder = folder.relative_to(Path.home())
        if why:
            return f"The recording ended, because {why}. Saved in {folder}: {file.name}"
        voices = f", with {len(self._voices)} of your voice" if self._voices else ""
        return f"Recording saved in {folder}: {file.name}{voices}"

    def close(self) -> None:
        """Waits until the file is complete."""
        self.stop(0)
        self._writer.shutdown()


def record(
    folder: Path,
    name: str,
    soundfont: Path,
    start: int,
    calls: Iterable[Call],
    reader: "SimpleQueue[Item]",
    voices: Iterable[Path] = (),
) -> Result:
    """Runs in a thread, some milliseconds behind the music, until the tape ends."""
    from .sound import RATE, Copy  # needs FluidSynth, which may be missing until after --setup

    try:
        folder.mkdir(parents=True, exist_ok=True)
        check_space(folder)
        file, output = create(folder, name)
    except OSError as error:
        return None, reason(error)
    done = 0
    usual = sys.getswitchinterval()
    sys.setswitchinterval(HOLD_UP)
    try:
        with output, contextlib.closing(Copy(soundfont)) as copy:
            for call in calls:
                copy.play(call)
            copy.render(LEAD_MS * RATE // 1000)
            now, level = start, Level()
            sound = array("f")
            size = 2 * PIECE_MS * RATE // 1000
            for item in iter(reader.get, None):
                at, what = item
                if at > now:
                    sound += copy.render((at - now) * RATE // 1000)
                    now = at
                if what:
                    copy.play(what)
                while len(sound) >= size:
                    done = add(output, done, level.fit(sound[:size]))
                    del sound[:size]
                    check_space(folder)
            copy.let_go()
            sound += copy.render(TAIL_MS * RATE // 1000)
            for i in range(0, len(sound), size):
                done = add(output, done, level.fit(sound[i : i + size]))
            done = add(output, done, level.fit(array("f")))
        for number, voice in enumerate(voices, start=1):  # known only now
            check_space(folder)
            with (
                create(folder, f"{file.stem} voice {number}")[1] as copy_of,
                voice.open("rb") as take,
            ):
                shutil.copyfileobj(take, copy_of)
    except OSError as error:
        return keep(file, done), reason(error)
    except Exception:
        log.exception("The recording failed")
        return keep(file, done), "something went wrong, which the log explains"
    finally:
        sys.setswitchinterval(usual)
    return file, ""


class Level:
    """Turns loud places down so that nothing clips. It looks one piece ahead to be in time."""

    def __init__(self) -> None:
        self._gain = self._most = 1.0
        self._piece = array("f")

    def fit(self, piece: array[float]) -> bytes:
        """Takes the next piece, and gives the one before it as 16 bits."""
        most = LOUDEST / max(LOUDEST, max(map(abs, piece), default=0))
        # Between two values that both fit this piece, so all of it fits.
        gain = min(self._gain * RISE, self._most, most)
        first, step = 32767 * self._gain, 32767 * (gain - self._gain) / max(1, len(self._piece))
        fitted = array("h", [int(x * (first + i * step)) for i, x in enumerate(self._piece)])
        self._gain, self._most, self._piece = gain, most, piece
        return fitted.tobytes()


def create(folder: Path, name: str) -> tuple[Path, FileIO]:
    """A new file. One that is there already is never touched."""
    number = 1
    while True:
        file = folder / (f"{name} ({number}).wav" if number > 1 else f"{name}.wav")
        try:
            output = file.open("xb", buffering=0)
        except FileExistsError:
            number += 1
            continue
        return file, output


def keep(file: Path, done: int) -> Path | None:
    """After an error: only what the header knows of, and no file without sound."""
    with contextlib.suppress(OSError):
        if not done:
            file.unlink()
            return None
        os.truncate(file, 44 + done)
    return file


def add(output: FileIO, done: int, piece: bytes) -> int:
    """Writes the sound first and then how long it is, so the file can be played at any time."""
    from .sound import RATE

    output.seek(44 + done)
    left = memoryview(piece)
    while left:
        left = left[output.write(left) :]
    done += len(piece)
    output.seek(0)
    output.write(struct.pack(
        "<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + done, b"WAVE",
        b"fmt ", 16, 1, 2, RATE, 4 * RATE, 4, 16, b"data", done,
    ))  # fmt: skip
    return done


def check_space(folder: Path) -> None:
    if shutil.disk_usage(folder).free < SPARE_BYTES:
        raise OSError(errno.ENOSPC, "less than 1 GB is free")


def reason(error: OSError) -> str:
    log.warning("The recording ended: %s", error)
    if error.errno in (errno.ENOSPC, errno.EDQUOT):
        return DISK_FULL
    return f"the file could not be written ({error.strerror})"
