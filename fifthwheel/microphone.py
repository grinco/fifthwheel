"""Opens one input for a sung take, with `pw-record`, and knows when each sample was heard."""

import asyncio
import contextlib
import json
import logging
import os
import sys
from collections.abc import Callable

from .inputs import OWN_NAME, Input, delay_ms

log = logging.getLogger(__name__)
RATE = 48000  # of a take. PipeWire converts it if the card runs at another rate
QUANTUM = 256  # samples that PipeWire is asked to hand over at once
SETTLE_MS = 1000
LOST_MS = 15  # so much later than at the start: samples are missing. Two clocks differ by less
TOP_SECONDS = 5.0  # for pw-top, which takes one or two
PROPERTIES = json.dumps(
    {
        "node.name": OWN_NAME,
        # When the input goes away, end. Otherwise PipeWire goes on with another one, or with what
        # the speakers play, and that may be a call.
        "node.dont-reconnect": True,
        "node.dont-fallback": True,
        "node.dont-move": True,
        "stream.dont-remix": True,  # every channel as it is
        "node.rate": "",  # the card keeps its rate: pw-record would ask for that of the file
    }
)


class Microphone:
    def __init__(self, clock: Callable[[], int], env: dict[str, str] | None = None) -> None:
        self._clock, self._env = clock, {**(env or os.environ), "LC_ALL": "C.UTF-8"}
        self.input: Input | None = None  # which is open
        self.heard: list[bytes] = []
        self.wrong = ""  # why it ended by itself
        self._tasks: list[asyncio.Task[None]] = []
        self._opened = 0
        self._frames = 0
        self._sizes: list[int] = []  # how many samples are in each piece
        # When each piece came, when the first sample did if this one was not late, and its size.
        self._arrived: list[tuple[int, float, int]] = []
        self._least: float | None = None  # the earliest of those times so far,
        self._usual: float | None = None  # that of the first second,
        self._begins: float | None = None  # and the one that the take goes by
        self._checked = 0
        self._late = 0.0  # what both devices say they add, ms
        self._asking: asyncio.Task[None] | None = None  # them. It may end after the microphone
        self.channels = 0  # also after it has closed

    @property
    def is_open(self) -> bool:
        return self.input is not None

    @property
    def input_index(self) -> int | None:
        return self.input.index if self.input else None

    @property
    def knows_delay(self) -> bool:
        """Or gave up asking, after TOP_SECONDS at most."""
        return self._asking is not None and self._asking.done()

    @property
    def frames(self) -> int:
        return self._frames

    def open(self, input: Input) -> None:
        self.forget()
        self.input, self.heard, self.wrong = input, [], ""
        self.channels = len(input.channels)
        self._opened, self._frames, self._arrived = self._clock(), 0, []
        self._sizes = []
        self._begins = self._least = self._usual = None
        self._checked, self._late = self._opened, 2000 * QUANTUM / RATE
        self._tasks = [asyncio.create_task(self._listen(input))]
        log.info("The microphone is open for a sung take")

    def close(self) -> None:
        """At once: the program that records is killed."""
        if self.input:
            log.info("The microphone is closed after %.1f s", (self._clock() - self._opened) / 1000)
        self.input = None
        for task in self._tasks:
            task.cancel()
        self._tasks = []

    def forget(self) -> None:
        """What was sung is not kept."""
        self.close()
        if self._asking:
            self._asking.cancel()
            self._asking = None
        self.heard, self._sizes = [], []

    def start_at(self, ms: float) -> None:
        """The take begins at this time of the synth's clock. Now it is settled when the first
        sample was heard: the piece that arrived with the least delay tells it. On a busy computer
        many are late, so it looks at all of them until a second into the take.
        """
        in_time = [begins for at, begins, _ in self._arrived if at < ms + SETTLE_MS]
        self._begins = min(in_time, default=None)

    def frame_at(self, ms: float) -> int | None:
        """The sample that was sung to what the synth played at this time of its clock."""
        begins = self._least if self._begins is None else self._begins
        if begins is None:
            return None
        return round((ms + self._late - begins) * RATE / 1000)

    def between(self, first: int, last: int) -> tuple[list[bytes], int]:
        """The pieces with these samples, and which sample of them is the first. All else is
        forgotten here."""
        at, begins = 0, first
        kept: list[bytes] = []
        for piece, new in zip(self.heard, self._sizes, strict=True):
            if at + new > first and at < last:
                begins = first - at if not kept else begins
                kept.append(piece)
            at += new
        self.heard, self._sizes = [], []
        return kept, begins

    async def _listen(self, input: Input) -> None:
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "fifthwheel.tied", str(os.getpid()),
                "pw-record", *await self._raw(), "--format", "f32", "--rate", str(RATE),
                "--channels", str(len(input.channels)), "--channel-map", ",".join(input.channels),
                "--latency", str(QUANTUM), "--target", input.source, "-P", PROPERTIES, "-",
                env=self._env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                limit=1 << 22,  # or sound is lost while something else holds up this loop
            )  # fmt: skip
            assert process.stdout
            size = 4 * len(input.channels)
            left = b""  # the beginning of a sample, of which the rest is still to come
            while piece := left + await process.stdout.read(1 << 18):
                if len(piece) == len(left):
                    break
                new = len(piece) // size
                piece, left = piece[: new * size], piece[new * size :]
                if not self._arrived:
                    self._asking = asyncio.create_task(self._ask_delays(input))
                self.heard.append(piece)
                self._sizes.append(new)
                self._frames += new
                self._arrives(self._clock(), new)
            self.wrong = "the input went away"
        except OSError as error:
            log.warning("The microphone could not be opened: %s", error)
            self.wrong = "the input did not open"
        finally:
            if process and process.returncode is None:
                process.kill()
                await asyncio.shield(process.wait())

    def _arrives(self, now: int, new: int) -> None:
        """Notes when the first sample came, if this piece was not late."""
        begins = now - 1000 * self._frames / RATE
        self._least = begins if self._least is None else min(self._least, begins)
        self._arrived.append((now, begins, new))
        if now < self._checked + SETTLE_MS:
            return
        # Once a second. Sound that is missing moves this later, and a synth that stood still
        # moves it earlier.
        least = min(begins for at, begins, _ in self._arrived if at >= self._checked)
        self._checked = now
        if self._usual is None:
            self._usual = least
        elif abs(least - self._usual) > LOST_MS:
            self.wrong = "the computer was too busy"

    async def _raw(self) -> list[str]:
        """Newer versions of pw-record write a header unless asked not to. Older do not know that."""
        about = await self._ask("pw-record", "--help")
        return ["--raw"] if b"--raw" in about else []

    async def _ask_delays(self, input: Input) -> None:
        """It takes a second or two, so it is asked while the player waits for the bar and sings.

        On both ways the sound waits for one round of the device's clock. That was measured with a
        synth that hears itself. What the devices add on top, they say.
        """
        try:
            top, dump = await asyncio.gather(
                self._ask("pw-top", "-b", "-n", "2"), self._ask("pw-dump")
            )
            # Older versions add another list when something changes meanwhile.
            nodes, late = json.JSONDecoder().raw_decode(dump.decode())[0], 0.0
            for stream, direction in (("fluidsynth", "Input"), (OWN_NAME, "Output")):
                clock = clock_of(top.decode(), stream)
                if not clock:
                    log.warning("The clock of %s is not known. The take may start late", stream)
                device, quantum, rate = clock or ("", QUANTUM, RATE)
                quantum_ms = 1000 * quantum / rate
                name = device if direction == "Input" else input.source
                late += quantum_ms + delay_ms(nodes, name, direction, quantum_ms, rate)
            self._late = late
        except (OSError, ValueError, KeyError, TimeoutError) as error:
            log.warning("The delay of the microphone is not known: %r", error)

    async def _ask(self, *command: str) -> bytes:
        process = await asyncio.create_subprocess_exec(
            *command, env=self._env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
        try:
            async with asyncio.timeout(TOP_SECONDS):
                return (await process.communicate())[0]
        finally:
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()


def clock_of(top: str, stream: str) -> tuple[str, int, int] | None:
    """From pw-top: the device whose clock this stream follows, its samples a round, and its rate."""
    found = device = None
    # FluidSynth 2.3 writes its name with capitals.
    for line in top.splitlines():
        words = line.split()
        if len(words) < 10 or not words[1].isdigit():
            continue
        if "+" not in words[9:] and "=" not in words[9:]:
            device = words[-1], int(words[2]), int(words[3])
        elif words[-1].lower() == stream and device and device[1] and device[2]:
            found = device  # the last one, because the first look has no numbers yet
    return found
