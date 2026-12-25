"""The real program on a real Mac, with a made-up MiniLab. conftest.py leaves it out elsewhere."""

import asyncio
import contextlib
import os
import re
import signal
import socket
import subprocess
import sys
from pathlib import Path

import aiohttp
import pytest
from test_app import DIAL_9_DOWN, DIAL_9_UP, FakeMiniLab, cards, open_page, until

from fifthwheel import sound
from fifthwheel.audio import MIC, SPEAKERS
from fifthwheel.audio_mac import INPUT, OUTPUT, MacAudio
from fifthwheel.coreaudio import CoreAudio
from fifthwheel.service_mac import LABEL, agent_file

PROGRAM = Path(sys.executable).with_name("fifthwheel")


changes_this_mac = pytest.mark.skipif(
    not os.environ.get("CI"), reason="it changes the real microphone, speakers or login items"
)


@changes_this_mac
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
            microphones = (await MacAudio(CoreAudio()).read())[MIC]
            now = {True: "muted", False: "live"}[all(m.muted for m in microphones)]
            assert state["call"]["mic"] == (now if microphones else "unknown")
            if microphones:
                for wanted in ("muted", "live") if now == "live" else ("live", "muted"):
                    for message in (DIAL_9_DOWN, DIAL_9_UP):  # a tap
                        fake.keys.send_message(message)
                    for _ in range(20):  # 3 s
                        if (state := await page.settle())["call"]["mic"] == wanted:
                            break
                    assert state["call"]["mic"] == wanted
            fake.keys.send_message(DIAL_9_DOWN)
            state = await page.settle()
            assert state["pads"][2]["role"] == "Not on a Mac"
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


def test_apps_is_refused():
    result = subprocess.run([PROGRAM, "--apps"], capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "Linux only" in result.stderr


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, check=False)


@changes_this_mac
async def test_launchd_starts_it_again_after_a_crash_but_not_after_quit():
    def number():
        """Of the running process, or None."""
        found = re.search(r"^\tpid = (\d+)", run("launchctl", "print", agent).stdout, re.MULTILINE)
        return int(found[1]) if found else None

    def answers():
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", 8765), 1):
            return True

    agent = f"gui/{os.getuid()}/{LABEL}"
    assert run(PROGRAM, "--install-service").returncode == 0
    try:
        started = run("launchctl", "bootstrap", f"gui/{os.getuid()}", str(agent_file()))
        assert started.returncode == 0, started.stderr
        await until(answers, 20)
        first = number()
        assert first
        os.kill(first, signal.SIGKILL)
        await until(lambda: number() not in (None, first) and answers(), 25)
        again = run(PROGRAM, "--install-service")
        assert "bootout" in again.stdout
        os.kill(number(), signal.SIGINT)  # what Quit does
        await until(lambda: number() is None, 10)
        await asyncio.sleep(12)  # longer than launchd waits between two starts
        assert number() is None
    finally:
        removed = run(PROGRAM, "--remove-service")
    assert "Stopped" in removed.stdout
    assert not agent_file().exists()
    assert run("launchctl", "print", agent).returncode


@changes_this_mac
async def test_the_real_microphone_and_speakers():
    """Each is changed, seen changed by a second look at CoreAudio, and put back."""
    audio, second = MacAudio(CoreAudio()), CoreAudio()
    found = await audio.read()
    print(found)
    for dial, side in ((MIC, INPUT), (SPEAKERS, OUTPUT)):
        (target,) = found[dial]
        device = second.default(side)
        assert target.id == second.uid(device) and target.name
        for muted in (True, False):
            await audio.set_muted(target, muted)
            assert (await audio.read())[dial][0].muted is muted
        await audio.set_level(target, 0.4)
        assert second.level(device, side) == pytest.approx(0.4, abs=0.05)
        await audio.set_level(target, target.level)
    assert await audio.mute_microphones()
    assert (await audio.read())[MIC][0].muted
    await audio.set_muted(found[MIC][0], False)
