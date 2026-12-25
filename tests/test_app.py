"""The whole app against a fake MiniLab on a virtual MIDI port, with no sound output."""

import asyncio
import contextlib
import itertools
import json
import re
import sys
import tempfile
import threading
import time
import uuid
import wave
from array import array
from functools import partial
from pathlib import Path

import aiohttp
import pytest
import rtmidi
from helpers import FakeMode, recording
from test_audio_mac import FakeCore

from fifthwheel import sound, system
from fifthwheel.app import Fifthwheel, serve
from fifthwheel.audio import MIC, SPEAKERS, Audio
from fifthwheel.audio_mac import INPUT, LOOK_SECONDS, OUTPUT, MacAudio
from fifthwheel.call import marker
from fifthwheel.device import BANK_BUTTON, IDENTITY_REQUEST, LIGHT_VALUES, SHIFT, DialAt
from fifthwheel.loop import State
from fifthwheel.loop_sound import LOOP_CHANNELS
from fifthwheel.meet import ORIGIN
from fifthwheel.repeat import READY, READY_CHORUS

IDENTITY = recording("full_pass.log")[0]  # the real MiniLab's answer
COLOURS = {v: k for k, v in LIGHT_VALUES.items()}


class FakeMiniLab:
    def __init__(self, name):
        self.name = name
        self.lights = {}
        self.light_count = 0
        self.plug_in()

    def plug_in(self):
        self.keys = rtmidi.MidiOut(name=self.name)
        self.keys.open_virtual_port(f"{self.name} out")  # a Mac shows only this name
        self.lamps = rtmidi.MidiIn(name=self.name)
        self.lamps.ignore_types(sysex=False)
        self.lamps.open_virtual_port(f"{self.name} in")
        self.plugged = True
        self.listener = threading.Thread(target=self._listen, daemon=True)
        self.listener.start()

    def unplug(self):
        self.plugged = False
        self.listener.join()
        self.lamps.delete()
        self.keys.delete()

    def _listen(self):
        while self.plugged:
            while event := self.lamps.get_message():
                self._light(event[0])
            time.sleep(0.001)

    def _light(self, message):
        if message == IDENTITY_REQUEST:
            self.keys.send_message(IDENTITY)
            return
        assert message[:9] == [0xF0, 0, 0x20, 0x6B, 0x7F, 0x42, 2, 0, 0x10]
        self.lights[message[9] - 0x6F] = COLOURS[message[10]]
        self.light_count += 1

    def pad(self, number, down=True):
        if number <= 8:
            self.keys.send_message([0x99 if down else 0x89, 35 + number, 16 if down else 0])
        else:
            self.keys.send_message([0xB0, 13 + number, 127 if down else 0])


DIAL_1_DOWN, DIAL_1_UP = [0xB0, 113, 127], [0xB0, 113, 0]
DIAL_9_DOWN, DIAL_9_UP = [0xB0, 115, 127], [0xB0, 115, 0]


SHIFT_DOWN, SHIFT_UP = [*SHIFT, 0x7F, 0xF7], [*SHIFT, 0, 0xF7]


async def until(check, seconds=5.0):
    for _ in range(int(seconds / 0.02)):
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out")


@contextlib.asynccontextmanager
async def running(
    port,
    audio=None,
    other_modes=(),
    data=None,
    songs=None,
    prompts=None,
    calendar="",
    recordings=None,
    driver=None,
    tablet=None,
):
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")
    name = f"FakeLab{uuid.uuid4().hex[:6]}"
    try:
        fake = FakeMiniLab(name)
    except rtmidi.RtMidiError:
        pytest.skip("no access to MIDI; log in to the desktop")
    folder = tempfile.TemporaryDirectory()  # never the player's own
    data = data or Path(folder.name)
    app = Fifthwheel(
        sound.Synth(driver=driver), audio, port, name, other_modes, data,
        songs=songs, prompts=prompts, calendar=calendar,
        recordings=recordings or Path(folder.name) / "Music",
        tablet=tablet,
    )  # fmt: skip
    task = asyncio.create_task(app.run())
    try:
        await until(lambda: len(fake.lights) == 16)
        yield app, fake
    finally:  # also when a test fails: the thread of a recording would keep pytest from ending
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await app.close()
        await asyncio.sleep(0.1)
        lights = set(fake.lights.values())
        if fake.plugged:
            fake.unplug()
        folder.cleanup()
    assert lights == {"off"}


@pytest.fixture(autouse=True)
def no_desktop_notifications(monkeypatch):
    async def quiet(_call): ...

    monkeypatch.setattr("fifthwheel.app.watch_camera", quiet)


@pytest.fixture
async def rig(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.app.SCAN_SECONDS", 0.05)
    async with running(unused_tcp_port) as rig:
        yield rig


@pytest.fixture
async def desk(desktop, unused_tcp_port, monkeypatch):
    """The app with a private audio system in which Spotify plays."""
    monkeypatch.setattr("fifthwheel.app.SCAN_SECONDS", 0.05)
    monkeypatch.setattr("fifthwheel.app.RETRY_SECONDS", 0.2)
    desktop.play("Spotify", "spotify")
    async with running(unused_tcp_port, Audio(desktop.server)) as (app, fake):
        await until(lambda: app.mixer.mic == "live")
        yield app, fake, desktop


async def run_the_clock(synth):
    """Without a sound card nothing moves the drums on, so this does, in real time."""
    began, done = time.monotonic(), 0
    while True:
        due = int((time.monotonic() - began) * 48000)
        synth._synth.get_samples(due - done)
        done = due
        await asyncio.sleep(0.01)


class Page:
    def __init__(self, socket):
        self.socket = socket
        self.state = {}

    async def settle(self):
        """Reads until the page has had nothing new for a moment."""
        while True:
            try:
                self.state = json.loads(await self.socket.receive_str(timeout=0.15))
            except TimeoutError:
                return self.state

    async def shows(self, check, seconds=5.0):
        """Reads until the page shows this, however busy the computer is."""
        async with asyncio.timeout(seconds):
            while not (self.state and check(self.state)):
                self.state = json.loads(await self.socket.receive_str())


async def open_page(session, port):
    origin = f"http://127.0.0.1:{port}"
    return Page(await session.ws_connect(f"{origin}/state", origin=origin))


def cards(state):
    return {p["number"]: p["colour"] for p in state["pads"]}


async def test_the_synth_may_rest_only_while_every_card_stays_open(desk):
    app, _, desktop = desk
    assert not app.synth.may_rest  # no card is known here yet
    stays = "device.id=1 session.suspend-timeout-seconds=0"
    desktop.add("card", "Audio/Sink", f'"{stays}"')
    await until(lambda: app.synth.may_rest)
    desktop.add("headphones", "Audio/Sink", "device.id=2")
    await until(lambda: not app.synth.may_rest)


async def test_lights_match_cards(rig):
    app, fake = rig
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        assert (await page.settle())["connected"] is True
        assert fake.lights == cards(page.state)
        for pad in (2, 3, 8, 8, 1, 14, 11, 13, 7, 15, 14, 1, 16):
            fake.pad(pad)
            fake.pad(pad, down=False)
            state = await page.settle()
            assert fake.lights == cards(state), f"after pad {pad}"


async def test_the_drums_from_the_pads_to_the_next_start(unused_tcp_port, tmp_path, monkeypatch):
    """The real drum sequencer, the pads, the lights, the page, and a second start."""
    monkeypatch.setattr("fifthwheel.app.REMEMBER_SECONDS", 0.1)

    async def press(fake, *pads):
        for pad in pads:
            fake.pad(pad)
            fake.pad(pad, down=False)

    async with running(unused_tcp_port, data=tmp_path) as (app, fake):
        hits = []
        note_on = app.synth._sequencer.note_on
        app.synth._sequencer.note_on = lambda at, channel, drum, loud, **rest: (
            hits.append((channel, drum)), note_on(at, channel, drum, loud, **rest),
        )  # fmt: skip
        async with aiohttp.ClientSession() as session, asyncio.TaskGroup() as tasks:
            clock = tasks.create_task(run_the_clock(app.synth))
            page = await open_page(session, app.display.port)
            await press(fake, 14)
            brush, jazz = (sound.DRUM_CHANNELS[kit] for kit in (40, 32))
            await until(lambda: (brush, 39) in hits)  # the slap of the folk beat
            await press(fake, 7, 11)  # jazz, and its bossa nova
            await until(lambda: (jazz, 37) in hits)
            assert (jazz, 51) not in hits  # the ride cymbal is only in the busier version
            await press(fake, 11)
            await until(lambda: (jazz, 51) in hits)
            state = await page.settle()
            assert (state["view"]["beat"]["name"], state["view"]["beat"]["version"]) == (
                "Bossa", "busier",
            )  # fmt: skip
            labels = {p["number"]: p["label"] for p in state["pads"]}
            assert (labels[10], labels[11]) == ("Ballad", "Bossa: busier")
            assert fake.lights == cards(state)
            assert (fake.lights[10], fake.lights[11]) == ("yellow", "white")
            hits.clear()
            await press(fake, 13)
            await until(lambda: (jazz, 49) in hits)  # the crash that ends the fill
            clock.cancel()
    async with running(unused_tcp_port, data=tmp_path) as (app, _fake):
        assert app.jam.view()["beat"]["version"] == "busier"
        assert app.jam.pads()[11].label == "Bossa: busier"
        assert not app.jam.playing


async def test_light_is_sent_again_after_release_and_bank_change(rig, monkeypatch):
    monkeypatch.setattr("fifthwheel.app.SETTLE_SECONDS", 0.5)  # room for a busy computer
    _app, fake = rig
    fake.pad(16)
    fake.pad(16, down=False)
    await asyncio.sleep(0.03)
    fake.lights[16] = "red"  # as if the device changed it just after the release
    await until(lambda: fake.lights[16] == "cyan")
    for value in (127, 0):
        await asyncio.sleep(0.1)
        fake.lights = {}
        fake.keys.send_message([*BANK_BUTTON, value, 0xF7])
        await until(lambda: len(fake.lights) == 16)


async def test_quick_replug_between_two_checks(rig):
    app, fake = rig
    fake.keys.send_message([0x90, 67, 90])
    await until(lambda: app.jam.held == {67})
    fake.unplug()
    fake.lights = {}
    fake.plug_in()
    await until(lambda: len(fake.lights) == 16)
    assert app.jam.held == set()
    fake.pad(3)
    await until(lambda: fake.lights[3] == "white")


async def test_connection_stays_up_while_idle(rig):
    app, fake = rig
    before = fake.light_count
    for _ in range(30):
        await asyncio.sleep(0.05)
        assert app.minilab.connected
    assert fake.light_count == before


async def test_unplugging_silences_and_plugging_in_relights(rig):
    app, fake = rig
    fake.pad(2)
    fake.keys.send_message([0x90, 67, 90])
    await until(lambda: app.jam.held == {67} and app.jam.ringing is not None)
    fake.unplug()
    await until(lambda: not app.minilab.connected)
    assert (app.jam.ringing, app.jam.held) == (None, set())
    fake.lights = {}
    fake.plug_in()
    await until(lambda: len(fake.lights) == 16)
    fake.pad(3)
    await until(lambda: fake.lights[3] == "white")


async def test_real_recording_through_the_whole_app(rig):
    app, fake = rig
    for message in recording("full_pass.log"):
        fake.keys.send_message(message)
        await asyncio.sleep(0.0005)
    await asyncio.sleep(0.3)
    await until(lambda: app.jam.held == set())
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        for _ in range(10):  # a busy computer needs a moment
            if fake.lights == cards(await page.settle()):
                break
        assert fake.lights == cards(page.state)


async def test_page_cannot_change_anything(rig):
    app, _fake = rig
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        before = await page.settle()
        for text in ('{"pad": 2}', "[]", "x" * 1000):
            await page.socket.send_str(text)
        await asyncio.sleep(0.1)
        other = await open_page(session, app.display.port)
        assert await other.settle() == before


async def test_other_sites_are_refused(rig):
    app, _fake = rig
    base = f"http://127.0.0.1:{app.display.port}"
    async with aiohttp.ClientSession() as session:

        async def status(path, **headers):
            async with session.get(base + path, headers=headers) as response:
                return response.status

        assert await status("/") == 200
        assert await status("/", Host="evil.example") == 403
        assert await status("/", Origin="https://evil.example") == 403
        assert await status("/state", Origin="https://evil.example") == 403
        assert await status("/state") == 403
        assert await status("/../app.py") == 404
        async with session.post(base + "/") as response:
            assert response.status == 405


async def test_guitar_page_is_served_as_safely_as_the_main_one(rig):
    app, _fake = rig
    base = f"http://127.0.0.1:{app.display.port}"
    async with aiohttp.ClientSession() as session:
        for path, script in (("/", "app.js"), ("/guitar", "guitar.js")):
            async with session.get(base + path) as response:
                assert response.status == 200
                assert "default-src 'none'" in response.headers["Content-Security-Policy"]
                files = re.findall(r'(?:src|href)="([^"]+)"', await response.text())
            assert {"shared.js", script} <= set(files)
            for file in files:
                async with session.get(f"{base}/{file}") as response:
                    assert response.status == 200, file
        async with session.get(base + "/guitar", headers={"Host": "evil.example"}) as response:
            assert response.status == 403
        async with session.post(base + "/guitar") as response:
            assert response.status == 405


async def test_guitarist_sees_chords_while_dial_9_is_held(rig):
    app, fake = rig
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        fake.pad(2)
        fake.pad(2, down=False)
        before = (await page.settle())["view"]["guitarist"]
        assert (before["chord"], before["state"]) == ("G", "playing")
        fake.keys.send_message(DIAL_9_DOWN)
        state = await page.settle()
        assert app.mixer.held
        assert state["view"]["guitarist"] == before


async def test_failed_send_does_not_stop_the_app(rig):
    app, fake = rig

    class Broken:
        def send_message(self, _message):
            raise rtmidi.RtMidiError("unplugged")

        def delete(self):
            real.delete()

    real, app.minilab._out = app.minilab._out, Broken()
    fake.lights = {}
    fake.pad(2)
    await until(lambda: len(fake.lights) == 16)  # connected again by itself
    assert fake.lights[2] == "magenta"  # reconnecting stops the chord
    fake.pad(2)
    await until(lambda: fake.lights[2] == "white")


async def test_stuck_page_does_not_hold_back_the_others(rig, monkeypatch):
    monkeypatch.setattr("fifthwheel.server.SEND_SECONDS", 0.05)
    app, fake = rig
    async with aiohttp.ClientSession() as session:
        stuck = await open_page(session, app.display.port)
        await stuck.settle()
        (server_side,) = app.display._pages

        async def never(_text):
            await asyncio.Event().wait()

        monkeypatch.setattr(server_side, "send_str", never)
        good = await open_page(session, app.display.port)
        await good.settle()
        fake.pad(2)
        await until(lambda: server_side not in app.display._pages)
        state = await good.settle()
        assert cards(state)[2] == "white"
        message = await stuck.socket.receive(timeout=2)
        while message.type is aiohttp.WSMsgType.TEXT:
            message = await stuck.socket.receive(timeout=2)
        assert message.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED)


def muted(desktop, name="mic"):
    return "yes" in desktop.pactl("get-source-mute", name)


async def test_tapping_dial_9_mutes_the_mic_and_the_page_says_so(desk):
    app, fake, desktop = desk
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        assert (await page.settle())["call"]["mic"] == "live"
        for state in ("muted", "live"):
            fake.keys.send_message(DIAL_9_DOWN)
            fake.keys.send_message(DIAL_9_UP)
            await until(lambda s=state: app.mixer.mic == s)
            assert muted(desktop) == (state == "muted")
            assert (await page.settle())["call"]["mic"] == state
        for _ in range(2):  # a fast double tap changes nothing in the end
            fake.keys.send_message(DIAL_9_DOWN)
            fake.keys.send_message(DIAL_9_UP)
        await asyncio.sleep(0.3)
        assert (muted(desktop), app.mixer.mic) == (False, "live")


async def test_changes_in_the_desktop_show_on_the_page(desk):
    app, _fake, desktop = desk
    desktop.pactl("set-source-mute", "mic", "1")
    await until(lambda: app.mixer.mic == "muted")
    desktop.pactl("set-sink-volume", "speakers", "33%")
    await until(lambda: app.mixer.channels[SPEAKERS].dial.number == 33)
    desktop.default("source", "headset")  # not muted, so it gets muted too
    await until(lambda: muted(desktop, "headset"))
    await until(lambda: app.mixer.mic == "muted")


async def test_turning_dials_changes_volumes_once_the_last_turn_is_in(desk):
    app, fake, desktop = desk
    desktop.pactl("set-sink-volume", "speakers", "100%")
    await until(lambda: app.mixer.channels[SPEAKERS].dial.number == 100)
    for position in range(127, 62, -1):
        fake.keys.send_message([0xB0, 18, position])
        await asyncio.sleep(0.002)
    await asyncio.sleep(0.4)
    assert app.mixer.channels[SPEAKERS].dial.number == 50
    assert " 50% " in desktop.pactl("get-sink-volume", "speakers")
    assert not muted(desktop)


async def test_unmuting_elsewhere_shows_while_a_dial_keeps_turning(desk):
    app, _fake, desktop = desk
    desktop.pactl("set-source-mute", "mic", "1")
    await until(lambda: app.mixer.mic == "muted")

    async def turn():
        for step in itertools.count():
            app.mixer.handle(DialAt(10, 50 + abs(step % 20 - 10)), 0)
            app._audio_changed.set()
            await asyncio.sleep(0.001)

    turning = asyncio.create_task(turn())
    try:
        await asyncio.to_thread(desktop.pactl, "set-source-mute", "mic", "0")
        await until(lambda: app.mixer.mic == "live")
    finally:
        turning.cancel()


async def test_pads_mute_channels_while_dial_9_is_held(desk):
    app, fake, desktop = desk
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        fake.keys.send_message(DIAL_9_DOWN)
        await until(lambda: fake.lights[4] == "green")  # Spotify
        fake.pad(4)
        fake.pad(4, down=False)
        await until(lambda: fake.lights[4] == fake.lights[12] == "red")
        assert "Mute: yes" in desktop.pactl("list", "sink-inputs")
        fake.pad(8)  # Fifthwheel itself
        fake.pad(8, down=False)
        await until(lambda: fake.lights[8] == "red")
        state = await page.settle()
        assert fake.lights == cards(state)
        assert [d["number"] for d in state["dials"]] == list(range(9, 17))
        fake.keys.send_message(DIAL_9_UP)
        await until(lambda: fake.lights[4] == "cyan")
        assert (app.mixer.mic, app.jam.ringing) == ("live", None)


async def test_app_that_stops_while_its_dial_turns(desk):
    app, fake, desktop = desk
    for position in range(100, 40, -1):
        if position == 70:
            desktop.apps.pop().kill()
        fake.keys.send_message([0xB0, 16, position])
        await asyncio.sleep(0.003)
    await until(lambda: not app.mixer.channels[12].targets)
    desktop.play("Spotify", "spotify")
    await until(lambda: app.mixer.channels[12].targets)


async def test_audio_system_restart(desk):
    app, _fake, desktop = desk
    desktop.stop()
    await until(lambda: app.mixer.mic == "unknown")
    desktop.start()
    await until(lambda: app.mixer.mic == "live")
    desktop.pactl("set-source-mute", "mic", "1")
    await until(lambda: app.mixer.mic == "muted")


async def test_one_failed_read_is_tried_again(desk, monkeypatch):
    app, _fake, _desktop = desk
    read = app.audio.read
    answers = [None]

    async def fails_once():
        return answers.pop() if answers else await read()

    monkeypatch.setattr(app.audio, "read", fails_once)
    app._audio_changed.set()
    await until(lambda: app.mixer.mic == "unknown")
    await until(lambda: app.mixer.mic == "live")


async def test_a_key_read_just_before_unplugging_does_not_sound_on(monkeypatch):
    app = Fifthwheel(sound.Synth(driver=None))
    monkeypatch.setattr(app.minilab, "read", lambda: iter([[0x90, 62, 80]]))
    reading = app._read()
    reading.send(None)  # one look for messages
    app.jam.stop()  # what a disconnect does
    await asyncio.sleep(0.01)
    assert app.jam.held == set()
    reading.close()
    await app.close()


async def test_unplugging_a_busy_minilab(rig):
    """Closing a port while messages pour in once froze the whole program."""
    app, fake = rig
    for step in range(20):
        for position in range(300):
            fake.keys.send_message([0xB0, 1, position % 128])
        app.minilab.disconnect()
        await until(lambda: app.minilab.connected)
        await asyncio.sleep(0.002 * (step % 3))


async def test_unplugging_while_dial_9_is_held(desk):
    app, fake, desktop = desk
    fake.keys.send_message(DIAL_9_DOWN)
    await until(lambda: app.mixer.held)
    fake.unplug()
    await until(lambda: not app.mixer.held)
    fake.lights = {}
    fake.plug_in()
    await until(lambda: len(fake.lights) == 16 and fake.lights[2] == "magenta")
    assert not muted(desktop)
    assert app.mixer.channels[MIC].wanted is None


async def test_hold_mode_through_the_whole_app(rig):
    app, fake = rig
    for value in (127, 0):
        fake.keys.send_message([0xB0, 113, value])
    await until(lambda: not app.jam.sticky)
    fake.pad(3)
    await until(lambda: fake.lights[3] == "white")
    fake.pad(3, down=False)
    await until(lambda: fake.lights[3] == "yellow")
    assert app.jam.ringing is None


@pytest.fixture
async def two_modes(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.app.SCAN_SECONDS", 0.05)
    other = FakeMode()
    async with running(unused_tcp_port, other_modes=[other]) as (app, fake):
        yield app, fake, other


def menu_lights(current):
    lights = dict.fromkeys(range(1, 17), "off") | dict.fromkeys((8, 16), "cyan")  # Effects
    for pad in (1, 2, 3, 4, 5, 9, 10, 11, 12, 13):
        lights[pad] = "white" if (pad - 1) % 8 + 1 == current else "blue"
    if current == 1:  # its own pad opens Tracks, and Jam adds Repeat and Record
        lights |= dict.fromkeys((1, 9), "cyan")
        lights |= dict.fromkeys((6, 7, 14, 15), "cyan")
    return lights


async def test_menu_opens_while_dial_1_is_held_and_changes_the_mode(two_modes, monkeypatch):
    monkeypatch.setattr("fifthwheel.modes.MENU_SECONDS", 60)  # the next test lets it close
    app, fake, other = two_modes
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        fake.pad(2)
        fake.pad(2, down=False)
        await until(lambda: app.jam.ringing is not None)
        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: fake.lights == menu_lights(current=1))  # nothing else was sent
        await page.shows(lambda state: state["menu"])
        state = page.state
        labels = ["Tracks", "Lessons", "Call", "Code", "Other", "Repeat", "Record", "Effects"]
        assert (state["mode"], [p["label"] for p in state["menu"]]) == ("Jam", labels)
        assert fake.lights == cards(state)
        assert [p["label"] for p in state["pads"]][:8] == labels
        fake.keys.send_message(DIAL_1_UP)
        fake.pad(13)
        fake.pad(13, down=False)
        await until(lambda: app.modes.current is other)
        assert (app.jam.ringing, app.jam.sticky) == (None, True)
        await until(lambda: fake.lights[1] == "off")
        await page.shows(lambda state: (state["mode"], state["menu"]) == ("Other", None))
        assert [d["number"] for d in page.state["dials"]] == [1, 16]
        assert other.events == []  # neither the pad nor dial 1 was meant for it


async def test_menu_closes_by_itself_with_the_dial_still_held(two_modes, monkeypatch):
    monkeypatch.setattr("fifthwheel.modes.MENU_SECONDS", 0.6)
    app, fake, _other = two_modes
    fake.keys.send_message(DIAL_1_DOWN)
    await until(lambda: fake.lights == menu_lights(current=1))
    await until(lambda: fake.lights[2] == "magenta" and fake.lights[16] == "cyan")
    await asyncio.sleep(0.6)
    fake.keys.send_message(DIAL_1_UP)
    await asyncio.sleep(0.1)
    assert (app.modes.open, app.jam.sticky) == (False, True)


async def test_blinking_light_matches_its_card(two_modes):
    app, fake, other = two_modes
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        app.modes.change(other)
        seen = []
        for _ in range(100):
            await asyncio.sleep(0.02)
            if not seen or seen[-1] != fake.lights[2]:
                seen.append(fake.lights[2])
        assert {"red", "off"} <= set(seen)
        assert 5 <= len(seen) <= 11  # 2 s of 0.25 s on and off
        state = await page.settle()
        assert [p["number"] for p in state["pads"] if p["blink"]] == [2]
        assert cards(state)[2] == "red"
        others = {n: c for n, c in cards(state).items() if n != 2}
        assert {n: c for n, c in fake.lights.items() if n != 2} == others


async def test_own_volume_works_in_every_mode(two_modes):
    app, fake, other = two_modes
    app.modes.change(other)
    for position in (100, 0):
        fake.keys.send_message([0xB0, 72, position])
    await until(lambda: app.jam.dials[16].value == 0)
    assert other.events == []


async def test_unplugging_closes_the_menu_and_stops_the_current_mode(two_modes):
    app, fake, other = two_modes
    app.modes.change(other)
    fake.keys.send_message(DIAL_1_DOWN)
    await until(lambda: app.modes.open)
    fake.unplug()
    await until(lambda: not app.minilab.connected)
    assert (other.stops, app.modes.open) == (1, False)
    fake.plug_in()
    await until(lambda: app.minilab.connected)


async def test_mixer_comes_before_the_menu(two_modes):
    app, fake, _other = two_modes
    fake.keys.send_message(DIAL_1_DOWN)
    await until(lambda: app.modes.open)
    fake.keys.send_message(DIAL_9_DOWN)
    await until(lambda: app.mixer.held)
    assert (app.view()["menu"], app.modes.open) == (None, False)  # nor when dial 9 is let go
    fake.pad(8)  # Fifthwheel's own mute, not a mode
    await until(lambda: app.jam.muted)
    assert app.pads() == app.mixer.pads()
    fake.keys.send_message(DIAL_9_UP)
    await until(lambda: not app.mixer.held)


async def test_a_lesson_from_the_menu(rig):
    app, fake = rig
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        fake.pad(2)  # a sticky chord of Jam
        fake.pad(2, down=False)
        await until(lambda: app.jam.ringing is not None)
        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        fake.keys.send_message(DIAL_1_UP)
        fake.pad(2)
        fake.pad(2, down=False)
        await until(lambda: app.modes.current.name == "Lessons")
        assert app.jam.ringing is None
        state = await page.settle()
        assert (state["mode"], state["view"]["say"]) == ("Lessons", "Press Em, pad 1")
        assert [p["number"] for p in state["pads"] if p["blink"]] == [1]
        fake.pad(1)
        fake.pad(1, down=False)
        await until(lambda: app.modes.current.view()["say"] == "Press D, pad 2")
        state = await page.settle()
        assert [p["number"] for p in state["pads"] if p["blink"]] == [2]
        steady = {n: c for n, c in cards(state).items() if n != 2}
        assert {n: c for n, c in fake.lights.items() if n != 2} == steady


async def test_own_songs_are_read_when_lessons_opens(unused_tcp_port, tmp_path):
    songs = tmp_path / "songs.toml"
    async with (
        running(unused_tcp_port, songs=songs) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        mine = '[[song]]\nkey = "G"\nbpm = 90\nchords = "G D7"\n'
        songs.write_text(f'{mine}title = "Mine"\n{mine}title = "Bad"\nbeats = 3\n')
        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        fake.keys.send_message(DIAL_1_UP)
        fake.pad(2)
        fake.pad(2, down=False)
        await until(lambda: app.modes.current.name == "Lessons")
        fake.pad(7)
        fake.pad(7, down=False)
        await until(lambda: app.lessons.song.title == "Mine")
        view = (await page.settle())["view"]
        assert view["song"]["place"] == "19 of 19, your own"
        (mistake,) = view["mistakes"]
        assert mistake.startswith("songs.toml: 'Bad' has beats = 3.")


async def test_own_prompts_are_read_when_code_opens(unused_tcp_port, tmp_path):
    prompts = tmp_path / "prompts.toml"
    async with (
        running(unused_tcp_port, prompts=prompts) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        prompts.write_text('[[set]]\nname = "Mine"\nGo = "Go on"\nBad = "Why?"\n')
        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        fake.keys.send_message(DIAL_1_UP)
        fake.pad(4)
        fake.pad(4, down=False)
        await until(lambda: app.modes.current.name == "Code")
        for position in (0, 127):
            fake.keys.send_message([0xB0, 77, position])  # dial 5
        await until(lambda: app.code.view()["set"] == "Mine")
        state = await page.settle()
        assert (state["view"]["own"], state["dials"][4]["text"]) == (True, "3 of 3")
        assert [p["label"] for p in state["pads"][8:11]] == ["Go", "No prompt", "No prompt"]
        (mistake,) = state["view"]["mistakes"]
        assert mistake.startswith("prompts.toml: 'Bad' in 'Mine' cannot be typed with ?")


async def test_the_count_on_the_page_stays_with_the_drums(rig):
    """Listen, with a dial that turns and a page that connects later."""
    app, fake = rig
    synth, start = app.synth, time.monotonic()
    synth._heard = True
    begun = synth._sequencer.get_tick()
    hits = {}  # when each half beat is heard
    hit = synth._hit
    synth._hit = lambda at, drum, velocity: (
        hits.setdefault(synth._step, at),
        hit(at, drum, velocity),
    )

    async def play_in_real_time():
        rendered = 0
        while True:
            wanted = round((time.monotonic() - start) * 48000)
            synth._synth.get_samples(wanted - rendered)
            rendered = wanted
            await asyncio.sleep(0.003)

    async def follow(page, seen):
        while True:
            state = json.loads(await page.socket.receive_str())
            now = (time.monotonic() - start) * 1000 + begun
            if count := state["view"].get("count"):
                beat = app.lessons.half // 2
                if beat % 4 + 1 != count["beat"]:
                    beat -= 1  # sent just before the app went on to the next beat
                seen.setdefault(beat * 2, (now, count))

    app.modes.change(app.lessons)
    async with aiohttp.ClientSession() as session, asyncio.TaskGroup() as tasks:
        sound_card = tasks.create_task(play_in_real_time())
        first, second = {}, {}
        followers = [tasks.create_task(follow(await open_page(session, app.display.port), first))]
        fake.pad(13)
        fake.pad(13, down=False)
        await until(lambda: app.lessons.listening)
        tempo = app.lessons.bpm
        for place in range(20, 80):
            fake.keys.send_message([0xB0, 74, place])
            await asyncio.sleep(0.03)
        followers.append(
            tasks.create_task(follow(await open_page(session, app.display.port), second))
        )
        assert app.lessons.bpm > tempo + 20
        await until(lambda: app.lessons.last_change == 1, 15)
        await until(lambda: fake.lights[2] == "white" and fake.lights[1] != "white")
        fake.pad(14)
        await until(lambda: not app.lessons.listening)
        for task in (sound_card, *followers):
            task.cancel()
    second.pop(min(second))  # sent on connecting, at any time in the beat
    late = [now - hits[half] for seen in (first, second) for half, (now, _) in seen.items()]
    print("late, ms:", [round(ms) for ms in late])  # shown with pytest -s
    assert min(first) == -8 and len(first) >= 8 and len(second) >= 3
    assert [c["beat"] for _, (_, c) in sorted(first.items())][:6] == [1, 2, 3, 4, 1, 2]
    # On average, because the computer may be busy for a moment.
    assert -50 < sum(late) / len(late) < 50


async def talk(app, fake, desktop):
    """Mutes in Call mode, then holds pad 2 until the microphone is open."""
    app.modes.change(app.call)
    fake.pad(1)
    fake.pad(1, down=False)
    await until(lambda: app.call.mic == "muted" and muted(desktop))
    fake.pad(2)
    await until(lambda: app.call.mic == "live")
    assert not muted(desktop)
    assert marker(app.data).exists()


async def test_hold_to_talk_through_the_whole_app(desk):
    app, fake, desktop = desk
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        await talk(app, fake, desktop)
        state = await page.settle()
        assert (state["mode"], state["call"]["mic"], state["view"]["talking"]) == (
            "Call", "live", True,
        )  # fmt: skip
        fake.pad(2, down=False)
        await until(lambda: muted(desktop))
        await until(lambda: not marker(app.data).exists())
        assert (await page.settle())["call"]["mic"] == "muted"


async def test_a_meet_call_through_the_whole_app(desk):
    """The test plays the extension: Meet is muted and its camera is on."""
    app, fake, desktop = desk
    url = f"http://127.0.0.1:{app.display.port}/extension"
    states = {"mic": "off", "camera": "on", "hand": "off"}
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        chrome = await session.ws_connect(url, origin=ORIGIN)

        async def told(wanted):
            while (command := json.loads(await chrome.receive_str(timeout=2))) != wanted:
                assert command == {"do": "hold", "phase": "renew"}

        await chrome.send_json({"calls": [states]})
        await until(lambda: app.link.calls == 1)
        call = (await page.settle())["call"]
        assert (call["in_call"], call["mic"], call["camera"]) == (True, "muted", "on")
        assert app.modes.current is app.call
        await until(lambda: time.monotonic() >= app.modes.ignore_until)
        fake.pad(2)
        await told({"do": "hold", "phase": "start"})
        await chrome.send_json({"calls": [states | {"mic": "on"}]})
        await until(lambda: app.call.mic == "live")
        await told({"do": "hold", "phase": "renew"})
        fake.pad(2, down=False)
        await told({"do": "hold", "phase": "end"})
        assert not muted(desktop)
        # Meet does not obey, so the system microphone is muted instead.
        await until(lambda: muted(desktop))
        await chrome.close()
        await until(lambda: app.link.lost)
        call = (await page.settle())["call"]
        assert (call["mic"], call["camera"], len(call["warnings"])) == ("muted", "unknown", 2)


async def test_a_call_opens_call_mode_and_goes_back_after_it(rig, monkeypatch):
    monkeypatch.setattr("fifthwheel.modes.IGNORE_SECONDS", 60)
    app, fake = rig
    url = f"http://127.0.0.1:{app.display.port}/extension"
    in_call = {"calls": [{"mic": "off", "camera": "off", "hand": "off"}]}
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        fake.pad(2)  # a sticky chord of Jam
        await until(lambda: app.jam.ringing is not None)
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json({"calls": []})  # the lobby
        await until(lambda: app.link._open)
        assert app.modes.current is app.jam
        await chrome.send_json(in_call)
        await until(lambda: app.modes.current is app.call)
        assert app.jam.ringing is None
        state = await page.settle()
        assert state["mode"] == "Call"
        await until(lambda: fake.lights == cards(state))
        fake.pad(5)  # too early to count for Leave
        fake.pad(5, down=False)
        fake.keys.send_message(DIAL_9_DOWN)
        await until(lambda: app.mixer.held)  # so the pad before it was seen too
        assert app.call._leave_until is None

        await chrome.close()
        await until(lambda: app.link.lost)
        assert (await page.settle())["mode"] == "Call"
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json(in_call)
        await until(lambda: not app.link.lost)
        assert (await page.settle())["mode"] == "Call"

        await chrome.send_json({"calls": []})
        await until(lambda: app.modes.current is app.jam)
        assert (await page.settle())["mode"] == "Jam"


async def test_the_meeting_timer_in_every_mode(unused_tcp_port, tmp_path, monkeypatch):
    monkeypatch.setattr("fifthwheel.modes.IGNORE_SECONDS", 0)
    url = f"http://127.0.0.1:{unused_tcp_port}/extension"
    in_call = {"calls": [{"mic": "off", "camera": "off", "hand": "off"}]}
    async with (
        running(unused_tcp_port, data=tmp_path) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json(in_call)
        await until(lambda: app.modes.current is app.call)
        for dial, positions in ((74, (0, 32)), (71, (100, 110))):
            for position in positions:
                fake.keys.send_message([0xB0, dial, position])
        await until(lambda: app.call.timer.minutes == 30 and app.call.timer.warn.number > 5)
        warn = app.call.timer.warn.number
        state = await page.settle()
        assert (state["call"]["timer"], state["call"]["warnings"]) == ("Call: 0 of 30 min", [])
        lights = dict(fake.lights)

        app.call.timer._since -= 28 * 60  # as if 28 minutes went by
        state = await page.settle()
        assert state["call"]["timer"] == "Call: 28 of 30 min"
        assert state["call"]["warnings"] == state["view"]["warnings"] == ["2 minutes left."]
        assert fake.lights == lights == cards(state)
        for number, mode in enumerate(app.modes.modes, start=1):
            fake.keys.send_message(DIAL_1_DOWN)
            await until(lambda: app.modes.open)
            fake.keys.send_message(DIAL_1_UP)
            fake.pad(number)
            fake.pad(number, down=False)
            await until(lambda mode=mode: app.modes.current is mode and not app.modes.open)
            state = await page.settle()
            assert (state["mode"], state["call"]["warnings"]) == (mode.name, ["2 minutes left."])

        await chrome.close()
        await until(lambda: app.link.lost)
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json(in_call)
        await until(lambda: app.link.calls == 1)
        assert (await page.settle())["call"]["timer"] == "Call: 28 of 30 min"
        await chrome.send_json({"calls": []})
        await until(lambda: not app.call.timer.running)
        call = (await page.settle())["call"]
        assert (call["timer"], call["warnings"]) == ("", [])
        await chrome.send_json(in_call)  # as after a reload of Meet
        await until(lambda: app.call.timer.running)
        assert (await page.settle())["call"]["timer"] == "Call: 28 of 30 min"
        await chrome.close()
    async with running(unused_tcp_port, data=tmp_path) as (app, _fake):
        assert (app.call.timer.minutes, app.call.timer.warn.number) == (0, warn)


async def test_the_menu_ends_hold_to_talk(desk):
    app, fake, desktop = desk
    await talk(app, fake, desktop)
    fake.keys.send_message(DIAL_1_DOWN)
    await until(lambda: app.modes.open)
    await until(lambda: muted(desktop))


async def test_unplugging_ends_hold_to_talk(desk):
    app, fake, desktop = desk
    await talk(app, fake, desktop)
    fake.unplug()
    await until(lambda: muted(desktop))
    fake.plug_in()
    await until(lambda: app.minilab.connected)


async def test_stopping_the_app_ends_hold_to_talk(desktop, unused_tcp_port, tmp_path):
    async with running(unused_tcp_port, Audio(desktop.server), data=tmp_path) as (app, fake):
        await until(lambda: app.mixer.mic == "live")
        await talk(app, fake, desktop)
    assert muted(desktop)
    assert not marker(tmp_path).exists()


async def test_starting_after_a_crash_during_hold_to_talk(desktop, unused_tcp_port, tmp_path):
    marker(tmp_path).write_text("mic")
    assert not muted(desktop)
    async with running(unused_tcp_port, Audio(desktop.server), data=tmp_path):
        assert muted(desktop)


async def test_the_files_of_the_page_are_served(rig):
    app, _fake = rig
    base = f"http://127.0.0.1:{app.display.port}/"
    async with aiohttp.ClientSession() as session:
        async with session.get(base) as response:
            page = await response.text()
        for file in re.findall(r'(?:src|href)="([^"]+)"', page):
            async with session.get(base + file) as response:
                assert response.status == 200, file
        for mode in app.modes.modes:
            name = mode.name.lower()
            assert f'src="{name}.js"' in page and f'id="{name}"' in page


async def test_every_mode_has_its_part_of_the_page(unused_tcp_port):
    page = (Path(sound.__file__).parent / "static/index.html").read_text()
    async with running(unused_tcp_port) as (app, _):
        assert len(app.modes.modes) == 4
        hints = page[page.index('<ul id="hints"') : page.index("</footer>")]
        for control in ("Tap Shift", "Tap Shift twice", "Tap dial 9", "Hold dial 9", "Bank button"):
            assert f"<b>{control}</b>" in hints
        for mode in app.modes.modes:
            name = mode.name.lower()
            assert f'<section id="{name}"' in page and f'<script src="{name}.js"' in page
            async with aiohttp.ClientSession() as session:
                url = f"http://127.0.0.1:{unused_tcp_port}/{name}.js"
                async with session.get(url) as answer:
                    assert f"function draw{mode.name}(" in await answer.text()


async def report(port, event, **more):
    """Runs the real hook script, as Claude Code does."""
    script = Path(sound.__file__).with_name("hook.py")
    said = {"hook_event_name": event, "session_id": "one", "cwd": "/tmp/fifthwheel"} | more
    process = await asyncio.create_subprocess_exec(
        sys.executable, script, str(port), stdin=asyncio.subprocess.PIPE
    )
    await process.communicate(json.dumps(said).encode())


async def test_a_claude_code_session_through_the_whole_app(unused_tcp_port, monkeypatch):
    """The real hook script reports, in another mode, and Code shows it when it opens."""
    monkeypatch.setattr("fifthwheel.terminal.running", lambda place: True)

    hook = partial(report, unused_tcp_port)
    async with running(unused_tcp_port) as (app, fake), aiohttp.ClientSession() as session:
        page = await open_page(session, unused_tcp_port)
        await hook("SessionStart", source="startup")
        await hook("UserPromptSubmit", prompt="a secret plan")
        assert app.modes.current is app.jam
        app.modes.change(app.code)
        app._refresh()
        state = await page.settle()
        assert (state["mode"], state["pads"][0]["label"]) == ("Code", "fifthwheel")
        assert fake.lights[1] == "blue"
        assert "secret" not in json.dumps(state)
        await hook("PermissionRequest", tool_name="Bash")
        await until(lambda: app.pads()[1].blink)
        assert app.pads()[1].colour == "yellow"


async def test_jam_says_what_claude_does_and_plays_on(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.terminal.running", lambda place: True)
    monkeypatch.setattr("fifthwheel.modes.IGNORE_SECONDS", 0)
    hook = partial(report, unused_tcp_port)
    async with running(unused_tcp_port) as (app, fake), aiohttp.ClientSession() as session:
        page = await open_page(session, unused_tcp_port)

        async def choose(pad):
            """The way there is with the menu."""
            fake.keys.send_message(DIAL_1_DOWN)
            await until(lambda: app.modes.open)
            fake.keys.send_message(DIAL_1_UP)
            fake.pad(pad)
            fake.pad(pad, down=False)
            await until(lambda: app.modes.current is app.modes.modes[pad - 1])
            return (await page.settle())["claude"]

        fake.pad(2)
        fake.pad(2, down=False)
        await until(lambda: app.jam.ringing is not None)
        ringing = app.jam.ringing
        await hook("UserPromptSubmit", prompt="a secret plan")
        working = {"news": "", "rest": "Claude: fifthwheel is working"}
        assert (await page.settle())["claude"] == working
        await hook("PermissionRequest", tool_name="Bash")
        asks = {"news": "Claude needs you: fifthwheel", "rest": ""}
        assert (await page.settle())["claude"] == asks
        assert not {"secret", "Bash"} & set(re.findall(r"\w+", json.dumps(page.state)))
        assert (page.state["mode"], app.jam.ringing) == ("Jam", ringing)  # nothing was interrupted
        assert await choose(2) == asks  # Lessons too
        assert await choose(4) is None  # Code has its own page
        assert await choose(1) == {"news": "", "rest": "Claude: fifthwheel needs you"}
        await hook("Stop")
        done = {"news": "Claude is done: fifthwheel", "rest": ""}
        assert (await page.settle())["claude"] == done

        url = f"http://127.0.0.1:{unused_tcp_port}/extension"
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json({"calls": [{"mic": "off", "camera": "off", "hand": "off"}]})
        await until(lambda: app.modes.current is app.call)
        assert await choose(1) is None  # in Jam by hand, but still in the call
        await chrome.send_json({"calls": []})
        await until(lambda: app.link.calls == 0)
        assert (await page.settle())["claude"] == done


def test_the_guitar_page_never_mentions_claude():
    static = Path(sound.__file__).parent / "static"
    for file in ("guitar.html", "guitar.js", "shared.js"):
        assert "claude" not in (static / file).read_text().lower()


if sys.platform == "linux":  # dbus-fast is not installed elsewhere

    async def test_quit_in_the_tray_ends_the_program_like_a_normal_stop(
        bus, unused_tcp_port, monkeypatch, tmp_path
    ):
        """Without an error, or systemd would start it again (Restart=on-failure)."""
        from dbus_fast import Variant
        from test_tray import MENU, Panel

        from fifthwheel import tray

        if not sound.SOUNDFONT.exists():
            pytest.skip("the sounds are not downloaded")
        # serve() by itself would play aloud, and look for the real MiniLab.
        monkeypatch.setattr(sound, "Synth", partial(sound.Synth, driver=None))
        made_up = partial(Fifthwheel, device_name="No such MiniLab", data=tmp_path)
        monkeypatch.setattr("fifthwheel.app.Fifthwheel", made_up)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        panel = await Panel().start(bus.address)
        program = asyncio.create_task(serve(unused_tcp_port))
        await until(lambda: panel.icons)
        clicked = (tray.QUIT, "clicked", Variant("s", ""), 0)
        await panel.ask("Event", "isvu", *clicked, interface=MENU)
        await asyncio.wait_for(program, 5)
        assert program.exception() is None
        await panel.stop()


async def test_a_mac_shows_and_changes_its_own_microphone(unused_tcp_port, monkeypatch):
    monkeypatch.setattr(system, "MAC", True)
    watched = []
    monkeypatch.setattr("fifthwheel.app.watch_camera", watched.append)
    core = FakeCore()
    core.add(1, INPUT, False, 0.4, default=True)
    core.add(2, OUTPUT, False, 0.6, default=True)
    async with (
        running(unused_tcp_port, MacAudio(core)) as (_app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        assert (await page.settle())["lacks"] == system.MAC_LACKS
        assert page.state["call"]["mic"] == "live"
        for message in (DIAL_9_DOWN, DIAL_9_UP):  # a tap
            fake.keys.send_message(message)
        await until(lambda: core.sides[1, INPUT][0])
        assert (await page.settle())["call"]["mic"] == "muted"
        fake.keys.send_message(DIAL_9_DOWN)
        fake.pad(2)
        await until(lambda: core.sides[2, OUTPUT][0])
        state = await page.settle()
        assert [p["role"] for p in state["pads"]][:3] == ["Muted", "Muted", "Not on a Mac"]
        assert state["pads"][7]["role"] == "On"  # Fifthwheel's own sound
        fake.keys.send_message(DIAL_9_UP)
        # A microphone that cannot be muted comes into use.
        core.add(3, INPUT, None, 0, used=True)
        await asyncio.sleep(LOOK_SECONDS)
        assert (await page.settle())["call"]["mic"] == "unknown"
        assert not watched


async def test_linux_says_nothing_about_a_mac(rig):
    app, _fake = rig
    assert app.view()["lacks"] == ""
    assert app.mixer.idle == "Idle"


class Heard(sound.Synth):
    """Renders as time passes, so that the drums and chords go on as with a sound card."""

    def __init__(self, **_options):
        super().__init__(driver=None)
        self._heard = True
        self._rendered = time.monotonic()

    def pump(self):
        super().pump()
        samples = int((time.monotonic() - self._rendered) * 48000)
        self._synth.get_samples(samples)
        self._rendered += samples / 48000


async def test_chords_played_over_the_beat_repeat_until_a_pad_takes_over(
    unused_tcp_port, monkeypatch
):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with running(unused_tcp_port) as (app, fake), aiohttp.ClientSession() as session:
        page = await open_page(session, unused_tcp_port)
        app.jam.dials[2].set(120)
        fake.pad(14)
        place = app.synth.beat_place

        async def tap(pad):
            fake.pad(pad)
            await asyncio.sleep(0.03)
            fake.pad(pad, down=False)

        await until(lambda: app.jam.playing)
        for bar, pad in enumerate((2, 1)):  # G and C, a bar each
            await until(lambda bar=bar: place() >= bar * 4 - 0.1)
            await tap(pad)
        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        fake.keys.send_message(DIAL_1_UP)
        await tap(6)
        await until(lambda: app.jam.repeat.on)
        assert place() < 8

        for bar, name, pad, after in ((2, "G", 2, "C"), (3, "C", 1, "G"), (4, "G", 2, "C")):
            await until(lambda bar=bar: place() >= bar * 4)
            await until(lambda pad=pad: fake.lights[pad] == "white")
            assert place() < bar * 4 + 0.6, "the light is late"
            state = await page.settle()
            view = state["view"]
            assert (view["chord"], view["repeat"]) == (name, f"Chords repeat. Next: {after}")
            assert (view["guitarist"]["chord"], view["guitarist"]["state"]) == (name, "playing")
            assert fake.lights == cards(state)

        await tap(3)
        await until(lambda: fake.lights[3] == "white")
        await until(lambda: place() >= 21)  # past the next change
        state = await page.settle()
        assert (state["view"]["chord"], state["view"]["repeat"]) == ("D", "")
        assert state["view"]["beat"]["playing"]
        fake.unplug()
        await until(lambda: not app.minilab.connected)
        assert app.jam.ringing is None
        fake.plug_in()
        await until(lambda: app.minilab.connected)


async def open_menu_and_press(app, fake, pad):
    fake.keys.send_message(DIAL_1_DOWN)
    await until(lambda: app.modes.open)
    fake.keys.send_message(DIAL_1_UP)
    fake.pad(pad)
    fake.pad(pad, down=False)
    await until(lambda: not app.modes.open)


def loudest(file):
    """How loud each second of a recording is, up to 1."""
    with wave.open(str(file)) as sound_file:
        samples = array("h", sound_file.readframes(sound_file.getnframes()))
    return [max(samples[i : i + 96000]) / 32767 for i in range(0, len(samples) - 95999, 96000)]


async def test_a_jam_is_recorded_until_its_end_and_every_page_says_so(
    unused_tcp_port, monkeypatch, desktop
):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    monkeypatch.setattr("fifthwheel.app.SCAN_SECONDS", 0.05)
    desktop.play("Spotify", "spotify")
    desktop.play("Other", "other", record="mic")
    streams = desktop._streams()
    base = f"http://127.0.0.1:{unused_tcp_port}"
    async with (
        running(unused_tcp_port, Audio(desktop.server)) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        assert (await page.settle())["recording"] == ""
        folder = app.recorder._folder
        assert not folder.exists()

        async def says(text):
            async with asyncio.timeout(5):
                while text not in page.state["recording"]:
                    page.state = json.loads(await page.socket.receive_str())

        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        state = await page.settle()
        assert {"number": 7, "colour": "cyan", "role": "Sound file", "label": "Record",
                "blink": False} in state["menu"]  # fmt: skip
        await until(lambda: fake.lights[7] == fake.lights[15] == "cyan")
        fake.pad(7)
        fake.keys.send_message(DIAL_1_UP)
        await until(lambda: app.recorder.on)
        fake.pad(14)
        fake.pad(1)
        await says("Recording 0:02. To stop: tap Shift, then press pad 7.")
        assert desktop._streams() == streams  # it listens to nothing

        # Another mode ends it, and shows for a while where it is.
        await open_menu_and_press(app, fake, 4)
        await says("Recording saved in ")
        assert page.state["mode"] == "Code"
        (file,) = folder.iterdir()
        assert page.state["recording"].endswith(f": {file.name}")
        heard = loudest(file)
        assert len(heard) in (5, 6)  # 2 or 3 s, and 3 s to fade
        assert heard[1] > 0.03
        for address in (f"/{file.name}", f"/Music/{file.name}", f"/../{file.name}"):
            async with session.get(base + address.replace(" ", "%20")) as response:
                assert response.status == 404

        # So does a lost MiniLab. Nothing goes on by itself when it is back.
        await open_menu_and_press(app, fake, 1)
        assert not app.recorder.on
        await open_menu_and_press(app, fake, 7)
        await until(lambda: app.recorder.on)
        fake.unplug()
        await until(lambda: not app.recorder.on)
        fake.lights = {}
        fake.plug_in()
        await until(lambda: len(fake.lights) == 16)
        await says("Recording saved in ")
        assert len(list(folder.iterdir())) == 2
        assert not app.recorder.on


async def test_a_call_ends_the_recording(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with running(unused_tcp_port) as (app, fake):
        await open_menu_and_press(app, fake, 7)
        await until(lambda: app.recorder.on)
        app.modes.follow_call(True, app.call, time.monotonic())
        assert not app.recorder.on
        await until(lambda: "Recording saved in" in app.view()["recording"])


async def test_a_normal_stop_saves_and_the_next_start_does_not_go_on(
    unused_tcp_port, monkeypatch, tmp_path
):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    folder = tmp_path / "Music"
    async with running(unused_tcp_port, data=tmp_path, recordings=folder) as (app, fake):
        await open_menu_and_press(app, fake, 7)
        await until(lambda: app.recorder.on)
        fake.pad(1)
        await until(lambda: "Recording 0:01" in app.view()["recording"])
    (file,) = folder.iterdir()
    assert len(loudest(file)) >= 4  # the last notes have faded
    assert loudest(file)[1] > 0.03
    async with running(unused_tcp_port, data=tmp_path, recordings=folder) as (app, _fake):
        assert not app.recorder.on
        assert app.view()["recording"] == ""


async def test_the_bass_from_the_menu_follows_the_chords_until_the_minilab_is_lost(
    unused_tcp_port, monkeypatch
):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with running(unused_tcp_port) as (app, fake), aiohttp.ClientSession() as session:
        page = await open_page(session, unused_tcp_port)
        app.jam.dials[2].set(120)
        started = []
        send = app.synth._bass_send

        def note(step):
            if step.starts:
                started.append(step.starts[1])
            send(step)

        app.synth._bass_send = note

        async def tap(pad):
            fake.pad(pad)
            await asyncio.sleep(0.03)
            fake.pad(pad, down=False)

        async def bass(label):
            """Presses pad 10 of Tracks, which must say this."""
            state = await page.settle()
            assert state["pads"][9]["label"] == label
            await until(lambda: fake.lights == cards(state))  # they are sent one by one
            before = app.jam.bass
            await tap(10)
            await until(lambda: app.jam.bass != before)
            return (await page.settle())["view"]

        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        fake.keys.send_message(DIAL_1_UP)
        state = await page.settle()
        assert state["menu"][0]["number"] == 1 and state["menu"][0]["label"] == "Tracks"
        await tap(1)
        await until(lambda: app.modes.over is app.tracks)
        view = await bass("Bass: off")
        assert view["bass_line"] and view["dials"][2]["label"] == "Drums, bass"
        await tap(14)
        await until(lambda: app.jam.playing)
        assert not started  # no chord yet
        for pad, root in ((2, 31), (1, 36)):  # G and C, with their fifths
            started.clear()
            await tap(pad)
            await until(lambda root=root: root in started)
            assert started[0] == root and set(started) <= {root, root + 7, root - 5}
            assert app.synth._steps[-1].sounds or app.synth._steps[-1].letter == "."
        assert not (await bass("Bass: on"))["bass_line"]
        assert (await bass("Bass: off"))["bass_line"]
        fake.unplug()
        await until(lambda: not app.minilab.connected)
        assert not app.synth._steps
        started.clear()
        await asyncio.sleep(0.5)
        assert not started
        assert json.loads(app._settings())["jam"]["bass"]
        fake.plug_in()
        await until(lambda: app.minilab.connected)


async def test_a_loop_from_the_keys_in_the_running_app(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with running(unused_tcp_port) as (app, fake), aiohttp.ClientSession() as session:
        page = await open_page(session, unused_tcp_port)
        app.jam.dials[2].set(160)
        place, looped, passed = app.synth.beat_place, [], app.synth.tape._pass

        def note(at, call):
            if call[0] == "noteon" and call[1][0] in LOOP_CHANNELS:
                looped.append(call[1][1])
            passed(at, call)

        app.synth.tape._pass = note

        async def shows(label):
            await page.shows(lambda state: state["pads"][11]["label"] == label)
            state = await page.settle()
            pads = {p["number"]: p["colour"] for p in state["pads"] if not p["blink"]}
            await until(lambda: {n: fake.lights[n] for n in pads} == pads)
            assert state["over"]["name"] == "Tracks"

        async def tap(pad):
            fake.pad(pad)
            await asyncio.sleep(0.03)
            fake.pad(pad, down=False)

        await open_menu_and_press(app, fake, 1)
        await shows("Loop: empty")
        await tap(12)
        await until(lambda: app.jam.playing)
        assert place() < 0  # it counts in
        await shows("Loop: waiting")
        await until(lambda: place() >= 0.5)
        fake.keys.send_message([0x90, 67, 90])
        await until(lambda: 67 in app.jam.held)
        fake.keys.send_message([0x90, 67, 0])
        await until(lambda: not app.jam.held)
        await tap(12)
        await until(lambda: app.jam.loop.layers)
        await shows("Loop: playing")
        await until(lambda: len(looped) >= 2)
        assert set(looped) == {67}

        # A held pad clears it by itself, and letting go does nothing more.
        fake.pad(16)
        await page.shows(lambda state: state["pads"][15]["label"].startswith("Clear loop in"))
        await until(lambda: not app.jam.loop.layers)
        fake.pad(16, down=False)
        await shows("Loop: empty")
        count = len(looped)
        await tap(16)
        await until(lambda: len(looped) > count)

        # Another mode silences it, and it is still there afterwards.
        await open_menu_and_press(app, fake, 2)
        assert not app.jam.playing and app.jam.loop.layers
        assert not app.synth._loop._sounds
        await open_menu_and_press(app, fake, 1)
        await tap(14)
        count = len(looped)
        await until(lambda: len(looped) > count)
        assert json.loads(app._settings())["tracks"] == {"Bass": 0.5, "Loop": 0.8}


async def test_a_song_plays_to_its_end_in_the_running_app(unused_tcp_port, monkeypatch):
    """With lights, cards and notes, and without the view, which closes halfway."""
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    for module in ("parts", "jam", "tracks"):
        monkeypatch.setattr(f"fifthwheel.{module}.SONG", ("Verse", "Chorus"))
    monkeypatch.setattr("fifthwheel.parts.LEAST_BARS", 2)
    monkeypatch.setitem(READY, "Folk", (2, 1))
    monkeypatch.setitem(READY_CHORUS, "Folk", (3, 1))
    async with running(unused_tcp_port) as (app, fake), aiohttp.ClientSession() as session:
        page = await open_page(session, unused_tcp_port)
        app.jam.dials[2].set(160)
        kits = sound.DRUM_CHANNELS.values()
        place, crashes, passed = app.synth.beat_place, [], app.synth.tape._pass

        def note(at, call):
            if call[0] == "noteon" and call[1][1] == 49 and call[1][0] in kits:
                crashes.append(at)
            passed(at, call)

        app.synth.tape._pass = note

        async def shows(label):
            await page.shows(lambda state: state["pads"][14]["label"] == label)
            state = page.state
            # Not the chords, which may be further already.
            pads = {p["number"]: p["colour"] for p in state["pads"][6:] if not p["blink"]}
            await until(lambda: {n: fake.lights[n] for n in pads} == pads)
            return state

        await open_menu_and_press(app, fake, 1)
        assert (await shows("Verse"))["pads"][14]["colour"] == "cyan"
        fake.pad(15)
        await shows("Song: verse")  # while the pad is still held
        fake.pad(15, down=False)
        assert place() < 0  # it counts in
        await until(lambda: place() > 7.5)
        assert app.jam.parts.now.name == "Verse"
        state = await shows("Song: chorus")
        assert [part["state"] for part in state["over"]["parts"]] == ["done", "now"]
        assert app.jam.busier
        await until(lambda: len(crashes) == 1)  # the tape has it up to 25 ms later
        await until(lambda: app.jam.ringing and app.jam.ringing.name == "D")
        await open_menu_and_press(app, fake, 1)  # back to Jam, where the song goes on
        await page.shows(
            lambda state: state["over"] is None and "2 of 2" in state["view"]["repeat"]
        )
        await page.shows(lambda state: "The song ends" in state["view"]["repeat"], 8)
        assert app.jam.ringing.name == "G" and app.jam.playing
        await until(lambda: not app.jam.playing)
        assert len(crashes) == 2 and app.jam.ringing is None
        assert app.jam.parts.now.name == "Verse"
        await page.settle()
        assert page.state["view"]["chord"] is None
        assert not app.synth.tape._sounding

        # A tap goes to the chorus, and another mode keeps it but stops the sound.
        await open_menu_and_press(app, fake, 1)
        fake.pad(14)
        fake.pad(14, down=False)
        await until(lambda: app.jam.playing)
        fake.pad(15)
        await asyncio.sleep(0.05)
        fake.pad(15, down=False)
        await page.shows(lambda state: state["pads"][14]["label"] == "Chorus: waiting")
        assert page.state["pads"][14]["blink"]
        await shows("Chorus")
        await open_menu_and_press(app, fake, 2)
        assert not app.jam.playing and not app.synth.tape._sounding
        assert app.synth._arranged is None  # Lessons has beats of its own
        assert json.loads(app._settings())["jam"]["busier"] is False


async def test_a_late_press_does_not_double_the_loop_in_the_running_app(
    unused_tcp_port, monkeypatch
):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with running(unused_tcp_port) as (app, fake):
        app.jam.dials[2].set(60)
        place = app.synth.beat_place

        async def strike(key, beat):
            await until(lambda: place() is not None and place() >= beat, 10)
            fake.keys.send_message([0x90, key, 90])
            await until(lambda: key in app.jam.held)

        await open_menu_and_press(app, fake, 1)
        fake.pad(12)
        fake.pad(12, down=False)
        await until(lambda: app.jam.playing)
        await strike(67, 0.5)
        fake.keys.send_message([0x90, 67, 0])
        await strike(69, 4.02)  # the next round has begun already
        fake.pad(12)
        fake.pad(12, down=False)
        await until(lambda: app.jam.loop.state is not State.RECORDING)
        assert 4 < place() < 5, "the computer was too slow for this test"
        assert app.jam.loop.bars == 1
        assert [note.key for note in app.jam.loop.layers[0]] == [67]
        assert app.pads()[12].label == "Loop: playing"
        fake.keys.send_message([0x90, 69, 0])
        await until(lambda: not app.jam.held)
        await until(lambda: any(s.key == 67 for s in app.synth._loop._sounds))
        assert all(s.key == 67 for s in app.synth._loop._sounds)


async def tap_shift(app, fake):
    fake.keys.send_message(SHIFT_DOWN)
    await asyncio.sleep(0.05)
    assert not app.modes.open
    fake.keys.send_message(SHIFT_UP)
    await until(lambda: app.modes.open)


async def shift_twice(app, fake):
    await tap_shift(app, fake)
    fake.keys.send_message(SHIFT_DOWN)
    await until(lambda: not app.modes.open)


async def test_shift_twice_ends_every_sound_of_a_jam_and_nothing_else(
    unused_tcp_port, monkeypatch, desktop
):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with (
        running(unused_tcp_port, Audio(desktop.server)) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        await until(lambda: app.mixer.mic == "live")
        app.jam.dials[2].set(160)
        app.synth.echo(0.9, 4, 0.5)
        place = app.synth.beat_place
        peaks, notes = [], []  # of each piece of sound, and the channel of each new note
        render, passed = app.synth._synth.get_samples, app.synth.tape._pass

        def heard(samples):
            piece = render(samples)
            peaks.append(max(map(abs, piece), default=0))
            return piece

        def note(at, call):
            if call[0] == "noteon":
                notes.append(call[1][0])
            passed(at, call)

        app.synth._synth.get_samples, app.synth.tape._pass = heard, note
        await open_menu_and_press(app, fake, 7)
        await until(lambda: app.recorder.on)

        # A loop, a chord that repeats, the drums, and a key with its echo.
        await open_menu_and_press(app, fake, 1)
        fake.pad(12)
        fake.pad(12, down=False)
        await until(lambda: place() is not None and place() >= 0.5)
        fake.keys.send_message([0x90, 67, 90])
        await until(lambda: app.jam.held)
        fake.keys.send_message([0x90, 67, 0])
        fake.pad(12)
        fake.pad(12, down=False)
        await until(lambda: app.jam.loop.layers)
        fake.pad(2)
        fake.pad(2, down=False)
        fake.pad(11)
        fake.pad(11, down=False)
        await until(lambda: app.jam.repeat.on and app.jam.ringing)
        fake.keys.send_message([0x90, 69, 90])  # and this one stays down
        await until(lambda: app.jam.held == {69})
        kinds = (
            LOOP_CHANNELS, sound.CHORD_CHANNELS, sound.DRUM_CHANNELS.values(),
            sound.ECHO_CHANNELS, (sound.KEYS,),
        )  # fmt: skip
        notes.clear()
        fake.keys.send_message([0x90, 71, 90])
        await until(lambda: all(set(kind) & set(notes) for kind in kinds), 10)
        assert max(peaks[-20:]) > 300  # of 32767
        streams, dials = desktop.pactl("list", "sources"), app._settings()

        await tap_shift(app, fake)
        assert app.jam.playing  # the first press stops nothing
        await until(lambda: fake.lights == cards(app.view()))
        fake.keys.send_message(SHIFT_DOWN)
        await until(lambda: not app.modes.open)
        notes.clear()
        jam = app.jam
        assert (jam.playing, jam.ringing, jam.repeat.on, jam.held) == (False, None, False, set())
        assert jam.loop.layers and app.modes.over is app.tracks
        fake.keys.send_message(SHIFT_UP)
        for key in (69, 71):
            fake.keys.send_message([0x90, key, 0])
        await asyncio.sleep(3)  # over an echo, a bar and the tail of the room
        assert notes == [] and not app.modes.open
        assert max(peaks[-20:]) <= 3  # the noise that FluidSynth adds when it rounds
        state = await page.settle()
        assert fake.lights == cards(state)
        assert "Recording" in state["recording"] and app.recorder.on
        assert app._settings() == dials
        assert desktop.pactl("list", "sources") == streams and not app.mixer.pending

        fake.pad(14)  # the loop is still there, and is in the same recording
        await until(lambda: set(LOOP_CHANNELS) & set(notes))
        assert app.recorder.on


async def test_shift_twice_ends_a_round_of_lessons(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with running(unused_tcp_port) as (app, fake):
        await open_menu_and_press(app, fake, 2)
        fake.pad(13)
        await until(lambda: app.lessons.listening and app.lessons.ringing, 10)
        await shift_twice(app, fake)
        assert not app.lessons.listening and app.lessons.ringing is None
        assert app.synth.beat_place() is None and not app.synth._chord
        assert app.modes.current is app.lessons


async def test_shift_shows_the_menu_in_both_banks_although_the_minilab_changes_lights(rig):
    app, fake = rig
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        fake.keys.send_message(SHIFT_DOWN)
        await asyncio.sleep(0.4)
        for pad in (6, 16):  # cyan before and in the menu, so nothing else sends them
            assert fake.lights[pad] == "cyan"
            fake.lights[pad] = "red"  # as if the device showed its memory there
        fake.keys.send_message(SHIFT_UP)
        await until(lambda: app.modes.open)
        state = await page.settle()
        await until(lambda: fake.lights == cards(state), 1)
        assert [fake.lights[n] for n in range(1, 9)] == [fake.lights[n] for n in range(9, 17)]
        assert [p["label"] for p in state["menu"]] == [
            "Tracks", "Lessons", "Call", "Code", "Bass: off", "Repeat", "Record", "Effects",
        ]  # fmt: skip


async def test_unplugging_while_shift_is_down_opens_nothing_later(rig):
    app, fake = rig
    fake.keys.send_message(SHIFT_DOWN)
    await until(lambda: app.modes._shifted)
    fake.unplug()
    await until(lambda: not app.minilab.connected)
    fake.lights = {}
    fake.plug_in()
    await until(lambda: len(fake.lights) == 16)
    fake.keys.send_message(SHIFT_UP)
    fake.pad(3)
    await until(lambda: fake.lights[3] == "white")
    assert not app.modes.open


async def test_shift_opens_no_menu_while_dial_9_is_held(rig):
    app, fake = rig
    fake.keys.send_message(DIAL_9_DOWN)
    await until(lambda: app.mixer.held)
    fake.keys.send_message(SHIFT_DOWN)
    fake.keys.send_message(SHIFT_UP)
    await asyncio.sleep(0.1)
    assert not app.modes.open
    fake.pad(8)
    await until(lambda: app.jam.muted)
    assert app.pads() == app.mixer.pads()
    fake.keys.send_message(DIAL_9_UP)
    await until(lambda: not app.mixer.held)
    assert not app.modes.open


async def test_shift_ends_hold_to_talk_at_the_press_and_twice_changes_nothing_more(desk):
    """The MiniLab may not send the release of pad 2 while Shift is down."""
    app, fake, desktop = desk
    await talk(app, fake, desktop)
    fake.keys.send_message(SHIFT_DOWN)
    await until(lambda: app.call.mic == "muted" and muted(desktop))
    fake.keys.send_message(SHIFT_UP)
    await until(lambda: app.modes.open)
    fake.keys.send_message(SHIFT_DOWN)
    await until(lambda: not app.modes.open)
    await asyncio.sleep(0.3)
    assert muted(desktop) and not app.mixer.pending and app.modes.current is app.call


async def test_shift_twice_asks_nothing_of_a_call(desk):
    app, fake, desktop = desk
    url = f"http://127.0.0.1:{app.display.port}/extension"
    async with aiohttp.ClientSession() as session:
        chrome = await session.ws_connect(url, origin=ORIGIN)
        await chrome.send_json({"calls": [{"mic": "on", "camera": "on", "hand": "up"}]})
        await until(lambda: app.link.calls == 1 and app.modes.current is app.call)
        while True:  # what it says at the start of a call
            try:
                await chrome.receive_str(timeout=0.3)
            except TimeoutError:
                break
        await shift_twice(app, fake)
        fake.keys.send_message(SHIFT_UP)
        with pytest.raises(TimeoutError):
            await chrome.receive_str(timeout=0.5)
        assert (app.call.mic, muted(desktop), app.link.calls) == ("live", False, 1)
        await chrome.close()


@pytest.mark.parametrize("song", [False, True])
async def test_shift_twice_ends_a_chorus_and_a_song(unused_tcp_port, monkeypatch, song):
    monkeypatch.setattr("fifthwheel.sound.Synth", Heard)
    async with running(unused_tcp_port) as (app, fake):
        jam, started, passed = app.jam, [], app.synth.tape._pass
        jam.dials[2].set(160)

        def note(at, call):
            if call[0] == "noteon":
                started.append(call[1][0])
            passed(at, call)

        async def tap(pad):
            fake.pad(pad)
            await asyncio.sleep(0.05)
            fake.pad(pad, down=False)

        app.synth.tape._pass = note
        await open_menu_and_press(app, fake, 7)
        await until(lambda: app.recorder.on)
        await open_menu_and_press(app, fake, 1)
        if song:
            fake.pad(15)
            await until(lambda: jam.parts.place is not None)
            fake.pad(15, down=False)
        else:
            await tap(15)
            await until(lambda: jam.parts.now is jam.parts.chorus)
            await tap(11)
        await until(lambda: jam.ringing and jam.repeat.on and app.synth.beat_place() > 1)
        part = jam.parts.now
        assert (jam.parts.change is not None) == song

        await shift_twice(app, fake)
        started.clear()
        fake.keys.send_message(SHIFT_UP)
        assert (jam.playing, jam.ringing, jam.repeat.on) == (False, None, False)
        assert (jam.parts.now, jam.parts.place, jam.parts.change) == (part, None, None)
        assert app.synth.beat_place() is None and not app.synth.tape._sounding
        await asyncio.sleep(2)  # more than a bar
        assert started == [] and app.recorder.on

        # The next start has only the drums, from the first bar of the same part.
        await tap(14)
        await until(lambda: (app.synth.beat_place() or 0) > 5)
        assert set(started) <= set(sound.DRUM_CHANNELS.values())
        assert started and jam.ringing is None and not jam.repeat.on
        assert (jam.parts.now, jam.parts.place, jam.parts.change) == (part, None, None)
        assert app.recorder.on
