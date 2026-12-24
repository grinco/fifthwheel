"""Puts the parts together. One asyncio loop owns all state."""

import argparse
import asyncio
import logging
import signal
import time

from .device import BankButton, MiniLab, Pad, decode
from .jam import Jam
from .server import Display
from .sound import Synth

log = logging.getLogger(__name__)
PORT = 8765
PUMP_SECONDS = 0.025
SCAN_SECONDS = 2.0
LIGHT_SECONDS = 0.01  # between two light messages, as tested on the MiniLab
SETTLE_SECONDS = 0.05  # for the MiniLab to finish changing a pad's light itself
PAGE_SECONDS = 0.03  # the page is redrawn at most this often


class Fifthwheel:
    def __init__(self, synth: Synth, port: int = PORT, device_name: str = "MiniLab") -> None:
        self.synth = synth
        self.jam = Jam(synth)
        self.display = Display(port)
        self._loop = asyncio.get_running_loop()
        # rtmidi calls from its own thread; everything is handed to the loop.
        self.minilab = MiniLab(self._hand_over, device_name)
        self._changed = asyncio.Event()
        self._lit: dict[int, str] = {}  # what each pad was last sent
        self._light_changed = asyncio.Event()

    def _hand_over(self, message: list[int]) -> None:
        self._loop.call_soon_threadsafe(self.on_message, message)

    def on_message(self, message: list[int]) -> None:
        event = decode(message)
        if event is None:
            return
        self.jam.handle(event, time.monotonic())
        self._light_changed.set()
        self._changed.set()
        # The MiniLab may change lights itself when a pad or the bank button is used.
        if isinstance(event, BankButton):
            self._relight(*range(1, 17))
        elif isinstance(event, Pad) and not event.down:
            self._relight(event.number)
            self._loop.call_later(SETTLE_SECONDS, self._relight, event.number)

    def _relight(self, *pads: int) -> None:
        """Sends these pads again even if their colour has not changed."""
        for pad in pads:
            self._lit.pop(pad, None)
        self._light_changed.set()

    async def run(self) -> None:
        await self.display.start()
        log.info("Open http://127.0.0.1:%s", self.display.port)
        self._changed.set()
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._watch_device())
            tasks.create_task(self._pump())
            tasks.create_task(self._light())
            tasks.create_task(self._draw())

    async def _watch_device(self) -> None:
        while True:
            if self.minilab.check():
                if not self.minilab.connected:
                    self.jam.stop()
                self._relight(*range(1, 17))
                self._changed.set()
            await asyncio.sleep(SCAN_SECONDS)

    async def _light(self) -> None:
        while True:
            await self._light_changed.wait()
            self._light_changed.clear()
            while stale := [
                (n, p.colour) for n, p in self.jam.pads().items() if self._lit.get(n) != p.colour
            ]:
                pad, colour = stale[0]
                self.minilab.light(pad, colour)
                self._lit[pad] = colour
                await asyncio.sleep(LIGHT_SECONDS)

    async def _pump(self) -> None:
        while True:
            self.synth.pump()
            await asyncio.sleep(PUMP_SECONDS)

    async def _draw(self) -> None:
        while True:
            await self._changed.wait()
            self._changed.clear()
            await self.display.show({**self.jam.view(), "connected": self.minilab.connected})
            await asyncio.sleep(PAGE_SECONDS)

    async def close(self) -> None:
        self.jam.stop()
        for pad in range(1, 17):
            self.minilab.light(pad, "off")
            await asyncio.sleep(LIGHT_SECONDS)
        self.minilab.close()
        await self.display.stop()
        self.synth.close()


async def serve(port: int) -> None:
    app = Fifthwheel(Synth(), port)
    running = asyncio.create_task(app.run())
    for number in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(number, running.cancel)
    try:
        await running
    except asyncio.CancelledError:
        log.info("Stopping")
    finally:
        await app.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="fifthwheel", description=__doc__)
    parser.add_argument("--port", type=int, default=PORT, help="for the page (default %(default)s)")
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    asyncio.run(serve(options.port))
