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
from AppKit import NSApplicationActivationPolicyAccessory, NSRunningApplication
from test_app import DIAL_9_DOWN, DIAL_9_UP, FakeMiniLab, cards, open_page, until
from test_icon_mac import started

from fifthwheel import icon_mac, sound, window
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
            PROGRAM, "--port", port, env=env, stderr=output, start_new_session=True
        )
    try:
        await until(lambda: len(fake.lights) == 16 or program.returncode is not None, 20)
        assert program.returncode is None, log.read_text()
        async with aiohttp.ClientSession() as session:
            page = await open_page(session, unused_tcp_port)
            state = await page.settle()
            assert state["connected"] and "On a Mac" in state["lacks"]
            helper = icon_of(program.pid)
            await until(lambda: policy(helper) == NSApplicationActivationPolicyAccessory)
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

        os.killpg(program.pid, signal.SIGINT)  # as Ctrl+C in the terminal does
        assert await asyncio.wait_for(program.wait(), 10) == 0
        assert not alive(helper)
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


def icon_of(program):
    """The process that shows the icon of this one."""
    return int(run("pgrep", "-P", str(program), "-f", "icon_mac_helper").stdout)


def policy(pid):
    """An "accessory" is not in the Dock. None is a program without anything to show."""
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return app and app.activationPolicy()


def alive(pid):
    return run("ps", "-p", str(pid)).returncode == 0


# The real helper, which also presses its own icon and the lines of its menu.
PRESSES = """
import sys
from AppKit import NSTimer
from fifthwheel import icon_mac_helper as helper

def press(timer):
    icon.menu.update()
    lines = [icon.menu.itemAtIndex_(n) for n in range(3)]
    if lines[0].title() == "MiniLab connected":
        timer.invalidate()
        button = icon.item.button()
        print([line.title() for line in lines], [line.isEnabled() for line in lines],
              button.toolTip(), icon.item.isVisible(), button.window().frame(), file=sys.stderr)
        button.performClick_(None)
        icon.menu.performActionForItemAtIndex_(1)
        icon.menu.performActionForItemAtIndex_(2)

def show(real=helper.show):
    global icon
    icon = real()
    NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.2, True, press)
    return icon

helper.show = show
helper.main()
"""


async def test_the_icon_opens_the_page_and_quits(monkeypatch, tmp_path, unused_tcp_port, capfd):
    monkeypatch.setattr(icon_mac, "HELPER", (sys.executable, "-c", PRESSES))
    opened = []
    monkeypatch.setattr(icon_mac, "open_window", opened.append)
    fake = FakeMiniLab("FakeLab of the icon")
    program = started(monkeypatch, tmp_path, unused_tcp_port, fake.name)
    await asyncio.wait_for(program, 15)
    fake.unplug()
    assert opened == [f"http://127.0.0.1:{unused_tcp_port}/"] * 2
    said = capfd.readouterr().err
    print(said)
    assert "['MiniLab connected', 'Open Fifthwheel', 'Quit Fifthwheel'] [False, True, True]" in said
    assert "Fifthwheel: MiniLab connected True" in said


@changes_this_mac
async def test_chrome_opens_a_window_each_time(unused_tcp_port):
    asked = []

    async def answer(reader, writer):
        asked.append((await reader.readline()).split()[1])
        writer.write(b"HTTP/1.0 200 OK\r\n\r\n<title>Made up</title>")
        writer.close()

    async with await asyncio.start_server(answer, "127.0.0.1", unused_tcp_port):
        for path in ("/first", "/second"):  # Chrome already runs the second time
            address = f"http://127.0.0.1:{unused_tcp_port}{path}"
            assert "Google Chrome.app" in " ".join(window.browser(address))
            window.open_window(address)
            await until(lambda path=path: path.encode() in asked, 30)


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
        icon = icon_of(first)
        os.kill(first, signal.SIGKILL)
        await until(lambda: not alive(icon))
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
