"""The real program on a real Mac, with a made-up MiniLab. conftest.py leaves it out elsewhere."""

import asyncio
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import aiohttp
from test_app import DIAL_9_DOWN, DIAL_9_UP, FakeMiniLab, cards, open_page, until

from fifthwheel import sound
from fifthwheel.service import unit_file

PROGRAM = Path(sys.executable).with_name("fifthwheel")


async def test_the_real_program(unused_tcp_port, tmp_path):
    """Started as the player does, but without HOMEBREW_PREFIX, which only some shells have."""
    env = {name: value for name, value in os.environ.items() if name != "HOMEBREW_PREFIX"}
    port = str(unused_tcp_port)
    log = tmp_path / "log"
    fake = FakeMiniLab("Arturia MiniLab mkII")
    with log.open("w") as output:
        program = await asyncio.create_subprocess_exec(
            PROGRAM, "--port", port, env=env, stderr=output
        )
    try:
        await until(lambda: len(fake.lights) == 16 or program.returncode is not None, 20)
        assert program.returncode is None, log.read_text()
        async with aiohttp.ClientSession() as session:
            page = await open_page(session, unused_tcp_port)
            state = await page.settle()
            assert state["connected"] and "On a Mac" in state["lacks"]
            assert state["call"]["mic"] == "unknown"

            for message in (DIAL_9_DOWN, DIAL_9_UP):  # a tap
                fake.keys.send_message(message)
            assert (await page.settle())["call"]["mic"] == "unknown"
            fake.keys.send_message(DIAL_9_DOWN)
            fake.pad(1)
            fake.pad(1, down=False)
            state = await page.settle()
            assert state["call"]["mic"] == "unknown"
            assert state["pads"][0]["role"] == "Unknown"
            assert state["pads"][1]["role"] == "Linux only"
            fake.keys.send_message(DIAL_9_UP)

            fake.pad(3)
            fake.pad(3, down=False)
            await until(lambda: fake.lights[3] == "white")
            assert cards(await page.settle()) == fake.lights

            fake.keys.send_message([0xB0, 113, 127])  # hold dial 1 for the menu
            await until(lambda: fake.lights[2] == "blue" and fake.lights[1] == "white")
            fake.pad(2)
            fake.pad(2, down=False)
            fake.keys.send_message([0xB0, 113, 0])
            assert (await page.settle())["mode"] == "Lessons"

        program.send_signal(signal.SIGINT)
        assert await asyncio.wait_for(program.wait(), 10) == 0
        await until(lambda: set(fake.lights.values()) == {"off"})
    finally:
        if program.returncode is None:
            program.kill()
            await program.wait()
        fake.unplug()
    said = log.read_text()
    assert "On a Mac" in said
    assert "Traceback" not in said and "WARNING" not in said and "ERROR" not in said, said


async def test_the_library_is_homebrews():
    assert re.fullmatch(r"(/opt/homebrew|/usr/local)/opt/.*\.dylib", sound.fluidsynth.lib)


async def test_coreaudio_asks_for_sound():
    """The clock moves only while CoreAudio takes sound. Nobody listens to what it plays."""
    synth = sound.Synth()
    try:
        assert synth._synth.audio_driver
        await until(lambda: synth._sequencer.get_tick() > 500)
    finally:
        synth.close()


def test_the_login_service_is_refused():
    for option in ("--install-service", "--remove-service", "--apps"):
        result = subprocess.run([PROGRAM, option], capture_output=True, text=True, check=False)
        assert result.returncode == 1
        assert "Linux only" in result.stderr
    assert not unit_file().exists()
