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

    def _hand_over(self, message: list[int]) -> None:
        self._loop.call_soon_threadsafe(self.on_message, message)

    def on_message(self, message: list[int]) -> None:
        event = decode(message)
        if event is None:
            return
        self.jam.handle(event, time.monotonic())
        self._light(force=isinstance(event, BankButton))
        if isinstance(event, Pad) and not event.down:
            # The MiniLab may change a pad's light itself when the pad is used.
            self.minilab.light({event.number: self.jam.pads()[event.number].colour}, force=True)
        self._changed.set()

    def _light(self, force: bool = False) -> None:
        self.minilab.light({n: p.colour for n, p in self.jam.pads().items()}, force)

    async def run(self) -> None:
        await self.display.start()
        log.info("Open http://127.0.0.1:%s", self.display.port)
        self._changed.set()
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._watch_device())
            tasks.create_task(self._pump())
            tasks.create_task(self._draw())

    async def _watch_device(self) -> None:
        while True:
            if self.minilab.check():
                if self.minilab.connected:
                    self._light(force=True)
                else:
                    self.jam.stop()
                self._changed.set()
            await asyncio.sleep(SCAN_SECONDS)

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
        self.minilab.light(dict.fromkeys(range(1, 17), "off"), force=True)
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
