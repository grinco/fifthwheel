"""The pages for a tablet: what the network may see, and who may see it."""

import asyncio
import json
import re
import stat
import time

import aiohttp
import pytest
from helpers import FakeSound
from test_app import running, until
from test_extension import Tab, chrome_command, started_chrome

from fifthwheel import tablet
from fifthwheel.apps import on_tablet
from fifthwheel.device import Pad
from fifthwheel.jam import Jam
from fifthwheel.lessons import Lessons
from fifthwheel.pads import PadState
from fifthwheel.tablet import AWAY, SECRET_FILE, Tablet, own_secret

PRIVATE = ("Secret Project", "My Microphone", "Spotify", "Google Meet")


@pytest.fixture
async def open_app(unused_tcp_port_factory, tmp_path, monkeypatch):
    """The app with the pages open to the network, and the address of the tablet's pages."""
    monkeypatch.setattr("fifthwheel.app.SCAN_SECONDS", 0.05)
    port = unused_tcp_port_factory()
    async with running(unused_tcp_port_factory(), data=tmp_path, tablet=port) as (app, _fake):
        await until(lambda: app.tablet.works)
        yield app, f"http://127.0.0.1:{port}", app.tablet.secret


async def status(session, address, method="GET", **headers):
    async with session.request(method, address, headers=headers) as response:
        return response.status


async def test_only_who_has_the_secret_sees_the_pages(open_app):
    _app, base, secret = open_app
    async with aiohttp.ClientSession() as session:
        for page in ("", "guitar", "guitar.js", "shared.js", "app.js", "style.css"):
            assert await status(session, f"{base}/{secret}/{page}") == 200, page
            assert await status(session, f"{base}/{secret[:-1]}/{page}") == 404, page
            assert await status(session, f"{base}/{page}") == 404, page
        with pytest.raises(aiohttp.WSServerHandshakeError):
            await session.ws_connect(f"{base}/wrong/state", origin=base)


async def test_nothing_that_reports_or_changes_is_there(open_app):
    app, base, secret = open_app
    own = f"http://127.0.0.1:{app.display.port}"
    async with aiohttp.ClientSession() as session:
        for path in ("/hook", "/extension", "/tablet", "/tablet.svg", "/app.webmanifest"):
            assert await status(session, own + path) != 404, path  # it is a real address
            for before in ("", f"/{secret}"):
                assert await status(session, base + before + path) == 404, path
                assert await status(session, base + before + path, "POST") in (404, 405), path
        assert await status(session, f"{base}/{secret}/../app.py") == 404
        assert await status(session, f"{base}/{secret}/%2e%2e%2fapp.py") == 404


async def test_another_site_or_name_is_refused_even_with_the_secret(open_app):
    _app, base, secret = open_app
    page = f"{base}/{secret}/guitar"
    async with aiohttp.ClientSession() as session:
        assert await status(session, page, Host="evil.example") == 403
        assert await status(session, page, Host=base[7:].replace("127.0.0.1", "localhost")) == 403
        assert await status(session, page, Origin="https://evil.example") == 403
        assert await status(session, f"{base}/{secret}/state") == 403  # without an Origin


async def test_only_a_private_network_is_served(open_app, monkeypatch):
    _app, base, secret = open_app
    async with aiohttp.ClientSession() as session:
        for remote, answer in (("192.168.1.7", 200), ("8.8.8.8", 403)):
            monkeypatch.setattr("aiohttp.web.Request.remote", remote)
            assert await status(session, f"{base}/{secret}/guitar") == answer


async def test_this_computer_alone_hears_what_is_private(open_app, monkeypatch):
    app, base, secret = open_app
    app.meeting.header = lambda: PRIVATE[3]
    app.effects.words = lambda: PRIVATE[1]
    app.quiet.words = lambda: PRIVATE[2]
    app.code.strip = lambda: {"news": PRIVATE[0], "rest": ""}
    app._recording = lambda: PRIVATE[1]
    app.modes.pads = lambda: {1: PadState("red", "", PRIVATE[2])}  # those of the mixer or a view
    app.mixer.dial_view = lambda: [{"number": 12, "label": PRIVATE[2], "value": 1, "text": ""}]
    app.mixer.show_until = time.monotonic() + 60
    here, there = [], []

    async def listen(page, seen):
        async for message in page:
            seen.append(message.data)

    own = f"http://127.0.0.1:{app.display.port}"
    async with (
        aiohttp.ClientSession() as session,
        session.ws_connect(f"{own}/state", origin=own) as local,
        session.ws_connect(f"{base}/{secret}/state", origin=base) as page,
        asyncio.TaskGroup() as tasks,
    ):
        listening = [tasks.create_task(listen(*pair)) for pair in ((local, here), (page, there))]
        for mode in app.modes.modes:
            app.modes.change(mode)
            app._refresh()
            wanted = mode.name if mode.name in tablet.MODES else ""
            await until(lambda m=mode: here and json.loads(here[-1])["mode"] == m.name)
            await until(lambda w=wanted: there and json.loads(there[-1]).get("mode") == w)
        for task in listening:
            task.cancel()
    # The test can fail: all of it is on this computer's own page.
    assert [name for name in PRIVATE if name in "".join(here)] == list(PRIVATE)
    assert not [name for name in PRIVATE if name in "".join(there)]
    parts = {"mode", "view", "dials", "pads", "recording", "connected"}
    assert {frozenset(json.loads(m)) for m in there} <= {
        frozenset(parts), frozenset(AWAY), frozenset(),
    }  # fmt: skip


def test_whatever_is_new_in_a_music_view_needs_a_decision():
    """These go to the network as they are. Add a name only if everybody there may see it."""
    jam = Jam(FakeSound())
    assert set(jam.view()) == {
        "home", "style", "wheel", "chord", "repeat", "chord_mode", "guitar", "bass", "bass_line",
        "drums", "guitarist", "scale", "scale_name", "keys", "beat", "dials",
    }  # fmt: skip
    assert set(Lessons(jam.sound, jam.dials).view()) == {
        "song", "mistakes", "steps", "chords", "say", "hint", "feedback", "count", "keys", "practising", "stand", "dials",
    }  # fmt: skip


async def test_every_file_of_the_pages_is_there(open_app):
    _app, base, secret = open_app
    async with aiohttp.ClientSession() as session:
        for page in ("", "guitar"):
            async with session.get(f"{base}/{secret}/{page}") as answer:
                files = re.findall(r'(?:src|href)="([^"]+)"', await answer.text())
            for file in set(files) - {"app.webmanifest"}:  # only for this computer
                assert await status(session, f"{base}/{secret}/{file}") == 200, file


async def test_the_page_says_how_many_look(open_app):
    app, base, secret = open_app
    assert app.view()["network"] == "Open to your network: 0 pages"
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"{base}/{secret}/state", origin=base):
            await until(lambda: '"Open to your network: 1 page"' in app.display._latest)
        await until(lambda: '"Open to your network: 0 pages"' in app.display._latest)


async def test_the_number_of_pages_has_an_end(open_app, monkeypatch):
    _app, base, secret = open_app
    monkeypatch.setattr(tablet, "MOST_PAGES", 1)
    async with (
        aiohttp.ClientSession() as session,
        session.ws_connect(f"{base}/{secret}/state", origin=base),
    ):
        with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
            await session.ws_connect(f"{base}/{secret}/state", origin=base)
        assert refused.value.status == 503


async def test_the_address_and_its_code_are_only_on_this_computer(open_app, monkeypatch):
    app, _base, secret = open_app
    monkeypatch.setattr(tablet, "own_address", lambda: "192.168.1.5")
    own = f"http://127.0.0.1:{app.display.port}"
    async with aiohttp.ClientSession() as session:
        async with session.get(own + "/tablet") as answer:
            text = await answer.text()
            assert f"http://192.168.1.5:{app.tablet.port}/{secret}/guitar" in text
        async with session.get(own + "/tablet.svg") as answer:
            assert (answer.status, answer.content_type) == (200, "image/svg+xml")
        assert secret not in app.display._latest  # the page itself may be shared in a call
        monkeypatch.setattr(tablet, "own_address", lambda: "")
        assert await status(session, own + "/tablet") == 200
        assert await status(session, own + "/tablet.svg") == 404


async def test_off_unless_the_player_turns_it_on(unused_tcp_port, tmp_path, monkeypatch):
    file = tmp_path / "config.toml"
    for text, on in (
        (None, False), ("", False), ("tablet = false", False), ('tablet = "yes"', False),
        ("tablet = 1", False), ("tablet = true", True), ("tablet = true\n[", False),
    ):  # fmt: skip
        if text is not None:
            file.write_text(text)
        assert on_tablet(file) is on, text
    async with (
        running(unused_tcp_port) as (app, _fake),
        aiohttp.ClientSession() as session,
    ):
        assert app.tablet is None and app.view()["network"] == ""
        assert await status(session, f"http://127.0.0.1:{unused_tcp_port}/tablet") == 404


def test_the_secret_stays_and_nobody_else_can_read_it(tmp_path):
    file = tmp_path / "folder" / SECRET_FILE
    first = own_secret(file)
    assert len(first) >= 22 and own_secret(file) == first
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    file.chmod(0o644)  # others could read it, so it is no secret any more
    opened, first = first, own_secret(file)
    assert first != opened and stat.S_IMODE(file.stat().st_mode) == 0o600
    file.write_text("short")
    second = own_secret(file)
    assert second not in ("short", first)
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert own_secret(tmp_path / "other") not in (first, second)


async def test_a_port_in_use_stops_only_the_tablet(unused_tcp_port, tmp_path):
    first, second = (Tablet(unused_tcp_port, tmp_path, lambda: None) for _ in range(2))
    await first.start()
    await second.start()
    assert (first.works, second.works, second.address()) == (True, False, "")
    assert second.words() == "The tablet page does not work"
    await second.stop()
    await first.stop()


async def test_the_pages_work_in_a_browser_from_there(open_app, tmp_path):
    app, base, secret = open_app
    command = chrome_command(tmp_path / "chrome")
    if not command:
        pytest.skip("Chrome is not installed")
    (tmp_path / "chrome").mkdir()
    chrome = await started_chrome(command, tmp_path / "chrome")
    try:
        target = (await chrome.ask("Target.createTarget", url="about:blank"))["targetId"]
        session = await chrome.ask("Target.attachToTarget", targetId=target, flatten=True)
        tab = Tab(chrome, target, session["sessionId"])

        async def shows(page, script):
            await chrome.ask("Page.navigate", tab.session, url=f"{base}/{secret}/{page}")
            for _ in range(100):
                if await tab.run(f"(() => {{ try {{ return {script}; }} catch {{}} }})()"):
                    return True
                await asyncio.sleep(0.05)
            return False

        app.modes.handle(Pad(2, True), 0.0)
        app._refresh()
        assert await shows("guitar", 'document.getElementById("chord").textContent === "G"')
        assert await shows("", 'document.querySelectorAll("#pads .pad.white").length === 1')
        assert await tab.run('document.getElementById("mic").textContent') == ""
        assert await tab.run('document.getElementById("call-time").textContent') == ""
        link = 'document.querySelector("#network a").getAttribute("href")'
        assert await tab.run(link) is None  # the address is only on this computer
        await chrome.ask("Page.navigate", tab.session, url=f"http://127.0.0.1:{app.display.port}/")
        await asyncio.sleep(1)
        assert await tab.run(link) == "tablet"
        app.modes.change(app.call)
        app._refresh()
        away = 'document.getElementById("message-title").textContent === "Not in Jam or Lessons"'
        assert await shows("guitar", away)
        assert await shows("", 'document.getElementById("status").textContent.startsWith("Not in")')
    finally:
        await chrome.stop()
