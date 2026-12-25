"""Asks take.py, which runs as a process of its own, to make the sounds of a take."""

import asyncio
import json
import logging
import os
import sys
from collections.abc import Sequence
from typing import NotRequired, TypedDict

log = logging.getLogger(__name__)
SPARE_MS = 100  # kept before the first bar and after the last one, for the dial that moves a take
MOST_SECONDS = 60.0  # it usually takes one


class Cut(TypedDict):
    """Where the take is in what the microphone gave: 32-bit numbers, one for each channel."""

    channels: int
    first: int  # frame. Below 0, silence is added
    frames: int


class Wishes(TypedDict):
    original: str  # the file with the untouched take, made now if there is something to cut
    cut: NotRequired[Cut]
    sung: str  # the sound font to make from the take as it was sung,
    finished: str  # and the one with all effects
    by: int  # semitones, for both: the song is in another key now
    spans: NotRequired[
        Sequence[tuple[float, Sequence[int]]]
    ]  # the notes, see tune.py. None: as sung
    robot: NotRequired[float]
    polish: NotRequired[dict[str, float]]  # for voice_effects.py


class Made(TypedDict):
    heard: bool  # False when there was only silence, and then nothing was made
    places: list[tuple[float, float]]  # from when to when somebody sings, in seconds


class Tuner:
    """One job at a time. A new one takes the place of the one before."""

    def __init__(self) -> None:
        self._job: asyncio.Task[Made | None] | None = None
        self._ending: set[asyncio.Task[Made | None]] = set()  # stopped, but not gone yet

    def start(self, wishes: Wishes, heard: Sequence[bytes] = ()) -> None:
        self.stop()
        self._job = asyncio.create_task(run(wishes, heard))

    @property
    def busy(self) -> bool:
        return self._job is not None

    def result(self) -> tuple[bool, Made | None]:
        """Whether a job has ended since the last time, and what it made. None if it failed."""
        if not self._job or not self._job.done():
            return False, None
        job, self._job = self._job, None
        return True, job.result()

    def stop(self) -> None:
        if self._job:
            self._ending.add(self._job)
            self._job.add_done_callback(self._ending.discard)
            self._job.cancel()
            self._job = None

    async def close(self) -> None:
        """Ends the job, and waits until its process is gone."""
        jobs = [job for job in (self._job, *self._ending) if job]
        self.stop()
        await asyncio.gather(*jobs, return_exceptions=True)


async def run(wishes: Wishes, heard: Sequence[bytes] = ()) -> Made | None:
    process = None
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "fifthwheel.tied", str(os.getpid()),
            sys.executable, "-m", "fifthwheel.take",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=os.environ | {"OPENBLAS_NUM_THREADS": "1"},  # as fast, and leaves the others alone
        )  # fmt: skip
        assert process.stdin
        async with asyncio.timeout(MOST_SECONDS):
            process.stdin.write(json.dumps(wishes).encode() + b"\n")
            for piece in heard:  # one by one, or a long take would hold up the keys
                process.stdin.write(piece)
                await process.stdin.drain()
            output, error = await process.communicate()
        if not process.returncode:
            made: Made = json.loads(output)
            return made
        log.warning("The take could not be tuned: %s", error.decode(errors="replace")[-500:])
    except (OSError, ValueError, TimeoutError) as problem:
        log.warning("The take could not be tuned: %r", problem)
    finally:
        if process and process.returncode is None:
            process.kill()
            await asyncio.shield(process.wait())
    return None
