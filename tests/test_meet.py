"""The server end of the Chrome extension, with a made-up extension."""

import asyncio
import base64
import hashlib
import json
from pathlib import Path

import aiohttp
import pytest

from fifthwheel import meet
from fifthwheel.server import Display

CALL = {"mic": "off", "camera": "off", "hand": "off"}


async def until(check, seconds=5.0):
    for _ in range(int(seconds / 0.01)):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


class Rig:
    def __init__(self, port, session):
        self.address = f"http://127.0.0.1:{port}"
        self.session = session
        self.changes = 0
        self.link = meet.Link(self._changed)
        self.display = Display(port, self.link)

    def _changed(self):
        self.changes += 1

    async def connect(self, *calls):
        socket = await self.session.ws_connect(self.address + meet.PATH, origin=meet.ORIGIN)
        await self.say(socket, *calls)
        return socket

    async def say(self, socket, *calls):
        await socket.send_json({"calls": calls})
        await asyncio.sleep(0.03)

    async def status(self, path, **headers):
        async with self.session.get(self.address + path, headers=headers) as answer:
            return answer.status


@pytest.fixture
async def rig(unused_tcp_port):
    async with aiohttp.ClientSession() as session:
        rig = Rig(unused_tcp_port, session)
        await rig.display.start()
        yield rig
        await asyncio.wait_for(rig.display.stop(), 3)


async def hear(socket):
    """Every command so far."""
    commands = []
    while True:
        try:
            commands.append(await socket.receive_json(timeout=0.05))
        except TimeoutError:
            return commands


def test_the_id_follows_from_the_key_in_the_manifest():
    manifest = json.loads(
        (Path(__file__).parent.parent / "fifthwheel/extension/manifest.json").read_text()
    )
    digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
    ident = "".join(chr(ord("a") + int(c, 16)) for c in digest)
    assert f"chrome-extension://{ident}" == meet.ORIGIN


def test_the_extension_asks_for_nothing_but_meet_and_slack():
    manifest = json.loads(
        (Path(__file__).parent.parent / "fifthwheel/extension/manifest.json").read_text()
    )
    sites = ["https://meet.google.com/*", "https://app.slack.com/*"]
    # Only to give the script to tabs of these two that are open already.
    assert manifest["permissions"] == ["scripting"]
    assert manifest["host_permissions"] == sites
    assert not {"optional_permissions", "optional_host_permissions"} & set(manifest)
    assert [s["matches"] for s in manifest["content_scripts"]] == [
        sites[:1],
        sites[1:],
    ]
    assert not any("all_frames" in s for s in manifest["content_scripts"])
    # Only Slack: a huddle's own window starts empty.
    assert [s.get("match_about_blank", False) for s in manifest["content_scripts"]] == [False, True]


async def test_only_the_extension_gets_in_and_only_there(rig):
    own = rig.address
    other = "chrome-extension://" + "a" * 32
    for origin in ("https://meet.google.com", "https://evil.example", own, other, "null"):
        assert await rig.status(meet.PATH, Origin=origin) == 403
    assert await rig.status(meet.PATH) == 403
    assert await rig.status(meet.PATH, Origin=meet.ORIGIN, Host="evil.example") == 403
    for path in ("/", "/app.js", "/style.css", "/state"):
        assert await rig.status(path, Origin=meet.ORIGIN) == 403
    assert await rig.status("/", Origin=own) == 200
    await rig.connect()


async def test_states_have_their_own_words(rig):
    link = rig.link
    assert (link.calls, link.lost, link.mic, link.camera, link.hand) == (
        0, False, "unknown", "unknown", "unknown",
    )  # fmt: skip
    socket = await rig.connect(CALL)
    assert (link.calls, link.mic, link.camera, link.hand) == (1, "muted", "off", "down")
    assert rig.changes == 1
    await rig.say(socket, CALL)
    assert rig.changes == 1
    await rig.say(socket, {"mic": "on", "camera": "on", "hand": "on"})
    assert (link.mic, link.camera, link.hand) == ("live", "on", "up")
    await rig.say(socket, {"mic": "perhaps", "camera": True})
    assert (link.mic, link.camera, link.hand) == ("unknown",) * 3


async def test_the_site_and_a_hand_that_it_does_not_have(rig):
    link = rig.link
    slack = {**CALL, "site": "Slack", "hand": "none"}
    socket = await rig.connect(slack)
    assert (link.site, link.mic, link.hand) == ("Slack", "muted", "none")
    link.set_hand(True)
    assert await hear(socket) == []
    await rig.say(socket, slack, {**CALL, "site": "Google Meet"})
    assert (link.calls, link.site) == (2, "Every call")
    for site in ("Zoom", ["Slack"], None):
        await rig.say(socket, {**CALL, "site": site, "mic": "none", "hand": ["none"]})
        assert (link.site, link.mic, link.hand) == ("Google Meet", "unknown", "unknown")


async def test_commands(rig):
    socket = await rig.connect(CALL)
    rig.link.set_mic(True)
    rig.link.set_camera(False)
    rig.link.set_hand(True)
    rig.link.leave()
    assert await hear(socket) == [
        {"do": "mic", "on": True},
        {"do": "camera", "on": False},
        {"do": "hand", "on": True},
        {"do": "leave"},
    ]


async def test_nothing_is_kept_for_a_later_call(rig):
    rig.link.set_mic(True)
    rig.link.hold_mic(True)
    rig.link.leave()
    socket = await rig.connect(CALL)
    assert await hear(socket) == []


async def test_push_to_talk_starts_renews_and_ends(rig, monkeypatch):
    monkeypatch.setattr(meet, "HOLD_SECONDS", 0.2)
    socket = await rig.connect(CALL)
    for held in (True, True, False, False):
        rig.link.hold_mic(held)
    assert [c["phase"] for c in await hear(socket)] == ["start", "renew", "end"]
    rig.link.hold_mic(True)
    await asyncio.sleep(0.25)
    rig.link.hold_mic(True)  # the extension has given up by now, so this is a new hold
    assert [c["phase"] for c in await hear(socket)] == ["start", "start"]


async def test_two_calls_can_only_be_switched_off(rig):
    socket = await rig.connect(CALL)
    rig.link.hold_mic(True)
    await rig.say(socket, CALL, {**CALL, "mic": "on"})
    assert (rig.link.calls, rig.link.mic) == (2, "live")
    assert [c["phase"] for c in await hear(socket)] == ["start", "end"]
    rig.link.hold_mic(True)
    rig.link.set_mic(True)
    rig.link.set_camera(True)
    rig.link.set_hand(True)
    rig.link.set_hand(False)
    rig.link.leave()
    assert await hear(socket) == []
    rig.link.set_mic(False)
    rig.link.set_camera(False)
    assert await hear(socket) == [{"do": "mic", "on": False}, {"do": "camera", "on": False}]
    await rig.say(socket, CALL, {**CALL, "mic": "unknown"})
    assert rig.link.mic == "unknown"


async def test_losing_the_extension(rig):
    link = rig.link
    socket = await rig.connect({**CALL, "camera": "on"})
    await socket.close()
    await until(lambda: link.lost)
    assert (link.calls, link.mic, link.camera) == (0, "unknown", "unknown")
    assert rig.changes == 2
    socket = await rig.connect(CALL)
    assert (link.lost, link.calls, link.mic) == (False, 1, "muted")
    await rig.say(socket)  # the call ends first
    await socket.close()
    await asyncio.sleep(0.05)
    assert not link.lost


async def test_a_second_chrome_profile_does_not_hide_a_lost_one(rig):
    other = await rig.connect()
    socket = await rig.connect(CALL)
    await socket.close()
    await until(lambda: rig.link.lost)
    await rig.say(other)
    assert rig.link.lost


@pytest.mark.parametrize("text", ["{", "[]", "{}", '{"calls": 1}', '{"calls": [1]}'])
async def test_nonsense_counts_as_lost(rig, text):
    socket = await rig.connect(CALL)
    await socket.send_str(text)
    await until(lambda: rig.link.lost)
    assert rig.link.mic == "unknown"


async def test_silence_counts_as_lost(rig, monkeypatch):
    monkeypatch.setattr(meet, "SILENCE_SECONDS", 0.2)
    await rig.connect(CALL)
    await until(lambda: rig.link.lost)


async def test_a_command_without_an_answer_makes_the_state_unknown(rig, monkeypatch):
    monkeypatch.setattr(meet, "CONFIRM_SECONDS", 0.1)
    live = {**CALL, "mic": "on"}
    socket = await rig.connect(live)
    rig.link.set_mic(False)
    await until(lambda: rig.link.mic == "unknown")
    await rig.say(socket, live)  # an old state, said again
    assert rig.link.mic == "unknown"
    await rig.say(socket, CALL)
    assert rig.link.mic == "muted"


async def test_a_command_that_was_obeyed_is_done(rig, monkeypatch):
    monkeypatch.setattr(meet, "CONFIRM_SECONDS", 0.2)
    socket = await rig.connect(CALL)
    rig.link.set_mic(True)
    await rig.say(socket, {**CALL, "mic": "on"})
    await rig.say(socket, CALL)  # muted by hand, in Meet
    await asyncio.sleep(0.3)
    assert rig.link.mic == "muted"
