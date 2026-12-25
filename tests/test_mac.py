"""The real program on a real Mac, with a made-up MiniLab. conftest.py leaves it out elsewhere."""

import asyncio
import contextlib
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import aiohttp
import pytest
from test_app import DIAL_9_DOWN, DIAL_9_UP, FakeMiniLab, cards, open_page, until
from test_terminal import (  # noqa: F401 - the last two are fixtures
    FAKE,
    TEXT,
    PrivateScreen,
    folder,
    read_place,
    refused,
    screen,
    send,
    sent,
)

from fifthwheel import sound, terminal
from fifthwheel.audio import MIC, SPEAKERS
from fifthwheel.audio_mac import INPUT, OUTPUT, MacAudio
from fifthwheel.coreaudio import CoreAudio
from fifthwheel.hook import Process, process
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


# Code: what macOS says about a process


def test_a_process_has_its_real_start_time_and_parent():
    before = time.time()
    child = subprocess.Popen(["sleep", "60"])
    try:
        found = process(child.pid)
        assert before <= found.started / 1_000_000 <= time.time()
        assert found.parent == os.getpid()
    finally:
        child.kill()
        child.wait()
    assert process(child.pid) is None


def test_of_another_users_process_only_the_parent_is_known():
    assert process(1) == Process(0, 0, "", False)


# Code: which of the two GNU screens to ask. test_terminal.py has everything else.


class ApplesScreen(PrivateScreen):
    program = "/usr/bin/screen"

    def fake(self, count):
        """A made-up Claude in a new window. This GNU screen cannot say what is in it."""
        place, record = self.folder / f"place{count}", self.folder / f"sent{count}"
        record.touch()
        self.new([sys.executable, str(FAKE), str(place), str(record), "plain"])
        return read_place(place), record

    def in_front(self):
        """GNU screen names a copy of the window in front after its number."""
        for old in self.folder.glob("hardcopy.*"):
            old.unlink()
        self.command("-X", "hardcopydir", str(self.folder))
        self.command("-X", "hardcopy")
        (copy,) = self.until(lambda: list(self.folder.glob("hardcopy.*")))
        return int(copy.suffix[1:])


async def test_apples_screen_shows_a_window_but_gets_no_prompt(folder, monkeypatch):  # noqa: F811
    (folder / "sockets").mkdir(mode=0o700)
    monkeypatch.setenv("SCREENDIR", f"{folder}/sockets")
    apples = ApplesScreen(folder)
    try:
        (one, first), (two, second) = apples.fake(1), apples.fake(2)
        assert (one.sty, one.number, two.number) == (apples.sty, 1, 2)
        with pytest.raises(terminal.Refused, match="not open in a terminal"):
            await terminal.show(one)
        apples.open()
        for place in (one, two, one):
            await terminal.show(place)
            assert apples.in_front() == place.number
        await refused(one, "Apple's old GNU screen")
        assert (await sent(first), await sent(second)) == ([], [])
    finally:
        apples.close()


async def test_homebrews_screen_as_the_login_service_sees_it(screen, monkeypatch):  # noqa: F811
    """launchd's PATH has only Apple's, which does not know this session."""
    place, record = screen.claude()
    screen.open()
    with monkeypatch.context() as service:
        service.setenv("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")
        service.delenv("LC_ALL")
        await terminal.show(place)
        await send(place)
    assert screen.in_front() == place.number
    assert await sent(record) == [TEXT]


async def test_a_screen_that_homebrew_replaced_since(folder, monkeypatch):  # noqa: F811
    (folder / "sockets").mkdir(mode=0o700)
    monkeypatch.setenv("SCREENDIR", f"{folder}/sockets")
    old = folder / "screen-5.0.0"
    shutil.copy(shutil.which("screen"), old)
    with monkeypatch.context() as before:
        before.setattr(PrivateScreen, "program", str(old))
        session = PrivateScreen(folder)
    try:
        old.unlink()
        place, record = session.claude()
        await send(place)
        assert await sent(record) == [TEXT]
    finally:
        session.close()


async def test_another_program_is_never_run_as_gnu_screen():
    """STY is only what the session says, so its number may be of anything above Claude."""
    with pytest.raises(terminal.Refused, match="not in the GNU screen session"):
        terminal._program_of(os.getpid())
    assert terminal._program_of(2**31 - 1) == terminal.BREW / "screen"
