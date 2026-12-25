"""Opens one input for a sung take, with `pw-record`, and knows when each sample was heard."""

import asyncio
import contextlib
import json
import logging
import os
from collections.abc import Callable
from statistics import median
from typing import Any

from .inputs import OWN_NAME, Input, delay_ms

log = logging.getLogger(__name__)
RATE = 48000  # of a take. PipeWire converts it if the card runs at another rate
QUANTUM = 256  # samples that PipeWire is asked to hand over at once
SETTLED_MS = 1000  # how long it looks at when the sound arrives, to know when it was heard
LOST_MS = 15  # so much later than at the start: samples are missing. Two clocks differ by less
QUANTA = 2  # from the ears back to here, measured with a synth that hears itself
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
        self._arrived: list[tuple[int, int, int]] = []  # when, all frames by then, and new ones
        self._begins: float | None = None  # when the first sample arrived, by the synth's clock
        self._late = 0.0  # what both devices say they add, ms

    @property
    def is_open(self) -> bool:
        return self.input is not None

    def open(self, input: Input) -> None:
        self.close()
        self.input, self.heard, self.wrong = input, [], ""
        self._opened, self._frames, self._arrived = self._clock(), 0, []
        self._begins, self._late = None, 0.0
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
        self.heard = []

    def frame_at(self, ms: float) -> int | None:
        """The sample that was sung to what the synth played at this time of its clock."""
        if not self._arrived:
            return None
        begins = self._earliest(self._arrived[0][0]) if self._begins is None else self._begins
        return round((ms + self.late_ms - begins) * RATE / 1000)

    @property
    def late_ms(self) -> float:
        """How long it takes from the synth, by way of the singer, to here."""
        return self._late + QUANTA * self._quantum_ms

    @property
    def _quantum_ms(self) -> float:
        pieces = [new for _, _, new in self._arrived[:200]]
        return 1000 * median(pieces) / RATE if pieces else 0.0

    def _earliest(self, since: int) -> float:
        """What arrived with the least delay tells when the first sample came."""
        return min(at - 1000 * n / RATE for at, n, _ in self._arrived if at >= since)

    async def _listen(self, input: Input) -> None:
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                "pw-record", *await self._raw(), "--format", "f32", "--rate", str(RATE),
                "--channels", str(len(input.channels)), "--channel-map", ",".join(input.channels),
                "--latency", str(QUANTUM), "--target", input.source, "-P", PROPERTIES, "-",
                env=self._env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
            assert process.stdout
            size = 4 * len(input.channels)
            left = b""
            while piece := await process.stdout.read(1 << 18):
                if not self._arrived:
                    self._tasks.append(asyncio.create_task(self._ask_delays(input)))
                self.heard.append(piece)
                left_over = len(left) + len(piece)
                new = left_over // size
                left = bytes(left_over % size)  # only its length counts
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
        self._arrived.append((now, self._frames, new))
        first = self._arrived[0][0]
        if now - first < SETTLED_MS:
            return
        if self._begins is None:
            self._begins = self._earliest(first)
        elif now // SETTLED_MS != self._arrived[-2][0] // SETTLED_MS:  # once a second
            if self._earliest(now - SETTLED_MS) - self._begins > LOST_MS:
                self.wrong = "the computer was too busy"
            keep = [piece for piece in self._arrived if piece[0] >= now - SETTLED_MS]
            self._arrived = (
                self._arrived[:200] + keep if len(self._arrived) > 1000 else self._arrived
            )

    async def _raw(self) -> list[str]:
        """Newer versions of pw-record write a header unless asked not to. Older do not know that."""
        about = await self._ask("pw-record", "--help")
        return ["--raw"] if b"--raw" in about else []

    async def _ask_delays(self, input: Input) -> None:
        """What the two devices say. It takes a moment, so it is asked while the player waits."""
        try:
            nodes = json.loads(await self._ask("pw-dump"))
            speakers = next(iter(speakers_of(nodes)), "")
            rate = RATE
            self._late = delay_ms(nodes, input.source, "Output", self._quantum_ms, rate)
            self._late += delay_ms(nodes, speakers, "Input", self._quantum_ms, rate)
        except (OSError, ValueError, KeyError) as error:
            log.warning("The delay of the microphone is not known: %r", error)

    async def _ask(self, *command: str) -> bytes:
        process = await asyncio.create_subprocess_exec(
            *command, env=self._env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
        try:
            return (await process.communicate())[0]
        finally:
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()


def speakers_of(nodes: list[dict[str, Any]]) -> list[str]:
    """The devices that the synth's sound goes to, by the links between them."""
    names, ends = {}, []
    for node in nodes:
        info = node.get("info") or {}
        names[node["id"]] = (info.get("props") or {}).get("node.name", "")
        if node["type"] == "PipeWire:Interface:Link":
            ends.append((info["output-node-id"], info["input-node-id"]))
    return [names.get(to, "") for out, to in ends if names.get(out) == "fluidsynth"]
