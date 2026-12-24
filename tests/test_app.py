"""The whole app against a fake MiniLab on a virtual MIDI port, with no sound output."""

import asyncio
import json
import uuid

import aiohttp
import pytest
import rtmidi
from helpers import recording

from fifthwheel import sound
from fifthwheel.app import Fifthwheel
from fifthwheel.device import BANK_BUTTON, IDENTITY_REQUEST, LIGHT_VALUES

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
        self.keys.open_virtual_port("out")
        self.lamps = rtmidi.MidiIn(name=self.name)
        self.lamps.ignore_types(sysex=False)
        self.lamps.set_callback(self._light)
        self.lamps.open_virtual_port("in")

    def unplug(self):
        self.lamps.delete()  # first, because it answers through the other port
        self.keys.delete()

    def _light(self, event, _data):
        message = event[0]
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


async def until(check, seconds=5.0):
    for _ in range(int(seconds / 0.02)):
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out")


@pytest.fixture
async def rig(unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.app.SCAN_SECONDS", 0.05)
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")
    name = f"FakeLab{uuid.uuid4().hex[:6]}"
    try:
        fake = FakeMiniLab(name)
    except rtmidi.RtMidiError:
        pytest.skip("no access to MIDI; log in to the desktop")
    app = Fifthwheel(sound.Synth(driver=None), unused_tcp_port, name)
    task = asyncio.create_task(app.run())
    await until(lambda: len(fake.lights) == 16)
    yield app, fake
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await app.close()
    await until(lambda: set(fake.lights.values()) == {"off"})
    fake.unplug()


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


async def open_page(session, port):
    origin = f"http://127.0.0.1:{port}"
    return Page(await session.ws_connect(f"{origin}/state", origin=origin))


def cards(state):
    return {p["number"]: p["colour"] for p in state["pads"]}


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


async def test_light_is_sent_again_after_release_and_bank_change(rig):
    _app, fake = rig
    fake.pad(16)
    fake.pad(16, down=False)
    await asyncio.sleep(0.03)
    fake.lights[16] = "red"  # as if the device changed it just after the release
    await until(lambda: fake.lights[16] == "off")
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
    assert app.jam.held == set()
    async with aiohttp.ClientSession() as session:
        page = await open_page(session, app.display.port)
        assert fake.lights == cards(await page.settle())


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
