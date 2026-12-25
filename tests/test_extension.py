"""The real extension in a headless Chrome, against made-up Meet and Slack pages and the real server.

Nothing here reaches the internet, the user's own Chrome or a running Fifthwheel.
"""

import asyncio
import base64
import contextlib
import fcntl
import itertools
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from helpers import SESSION_BUS

from fifthwheel import meet
from fifthwheel.server import Display

EXTENSION = Path(__file__).parent.parent / "fifthwheel/extension"
FIXTURES = Path(__file__).parent / "fixtures"
MEET, SLACK = "https://meet.google.com", "https://app.slack.com"
PAGES = {
    MEET: (FIXTURES / "meet.html").read_bytes(),
    SLACK: (FIXTURES / "slack.html").read_bytes(),
}
FLATPAK = "com.google.Chrome"


def chrome_command(folder):
    for name in ("google-chrome", "chromium", "chromium-browser"):
        if path := shutil.which(name):
            return [path]
    if shutil.which("flatpak"):
        found = subprocess.run(["flatpak", "info", FLATPAK], capture_output=True, check=False)
        if found.returncode == 0:
            return ["flatpak", "run", "--die-with-parent", f"--filesystem={folder}", FLATPAK]
    return None


async def until(check, seconds=8.0):
    for _ in range(int(seconds / 0.02)):
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out")


class Chrome:
    """Talks to Chrome's DevTools through a pipe, the only way it takes an extension by itself."""

    async def start(self, command, folder):
        self.ids = itertools.count(1)
        self.answers = {}
        self.tasks = set()
        # As for the player. Without Developer mode Chrome does not load an extension again.
        preferences = folder / "profile/Default/Preferences"
        preferences.parent.mkdir(parents=True)
        preferences.write_text('{"extensions": {"ui": {"developer_mode": true}}}')
        ends = [os.pipe(), os.pipe()]
        env = dict(os.environ)
        if SESSION_BUS:
            env["DBUS_SESSION_BUS_ADDRESS"] = SESSION_BUS
        # High numbers, so that the shell's own 3 and 4 cannot collide with them.
        theirs = [fcntl.fcntl(fd, fcntl.F_DUPFD, 50) for fd in (ends[0][0], ends[1][1])]
        self.process = await asyncio.create_subprocess_exec(
            "bash", "-c", f'exec "$@" 3<&{theirs[0]} 4>&{theirs[1]}', "chrome", *command,
            "--headless=new", f"--user-data-dir={folder}/profile", "--no-first-run",
            "--disable-background-networking", "--disable-component-update",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            "--remote-debugging-pipe", "--enable-unsafe-extension-debugging", "about:blank",
            pass_fds=theirs, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        for fd in (ends[0][0], ends[1][1], *theirs):
            os.close(fd)
        self.to = os.fdopen(ends[0][1], "wb", buffering=0)
        reader = asyncio.StreamReader(limit=2**24)
        self.transport, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(ends[1][0], "rb")
        )
        self.listener = asyncio.create_task(self._listen(reader))

    async def _listen(self, reader):
        with contextlib.suppress(asyncio.IncompleteReadError):
            while True:
                message = json.loads((await reader.readuntil(b"\0"))[:-1])
                if message.get("id") in self.answers:
                    self.answers.pop(message["id"]).set_result(message)
                elif message.get("method") == "Fetch.requestPaused":
                    task = asyncio.create_task(self._serve(message))
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)

    async def _serve(self, message):
        url = message["params"]["request"]["url"]
        page = next(page for site, page in PAGES.items() if url.startswith(site + "/"))
        await self.ask(
            "Fetch.fulfillRequest", message["sessionId"],
            requestId=message["params"]["requestId"], responseCode=200,
            responseHeaders=[{"name": "Content-Type", "value": "text/html"}],
            body=base64.b64encode(page).decode(),
        )  # fmt: skip

    async def ask(self, method, session=None, seconds=15, **params):
        number = next(self.ids)
        answer = self.answers[number] = asyncio.get_running_loop().create_future()
        message = {"id": number, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        self.to.write(json.dumps(message).encode() + b"\0")
        reply = await asyncio.wait_for(answer, seconds)
        assert "error" not in reply, reply
        return reply["result"]

    async def open(self, path="/call", site=MEET):
        target = (await self.ask("Target.createTarget", url="about:blank"))["targetId"]
        attached = await self.ask("Target.attachToTarget", targetId=target, flatten=True)
        tab = Tab(self, target, attached["sessionId"])
        await self.ask("Fetch.enable", tab.session, patterns=[{"urlPattern": "*"}])
        await self.ask("Page.navigate", tab.session, url=site + path)
        return tab

    async def window(self):
        """The page behind the extension's icon, in a tab."""
        made = await self.ask("Target.createTarget", url=f"{meet.ORIGIN}/popup.html")
        target = made["targetId"]
        attached = await self.ask("Target.attachToTarget", targetId=target, flatten=True)
        return Window(self, target, attached["sessionId"])

    async def workers(self):
        targets = (await self.ask("Target.getTargets"))["targetInfos"]
        return [
            t["targetId"]
            for t in targets
            if t["type"] == "service_worker" and t["url"].startswith(meet.ORIGIN)
        ]

    async def stop(self):
        with contextlib.suppress(Exception):
            await self.ask("Browser.close", seconds=3)
        try:
            await asyncio.wait_for(self.process.wait(), 3)
        except TimeoutError:
            self.process.kill()
            await self.process.wait()
        self.listener.cancel()
        self.transport.close()
        self.to.close()


class Tab:
    def __init__(self, chrome, target, session):
        self.chrome, self.target, self.session = chrome, target, session

    async def run(self, script):
        reply = await self.chrome.ask(
            "Runtime.evaluate", self.session, expression=script, returnByValue=True,
            userGesture=True,
        )  # fmt: skip
        assert "exceptionDetails" not in reply, reply
        return reply["result"].get("value")

    async def muted(self):
        return await self.run("value('mic')") == "true"

    async def until_muted(self, muted=True, seconds=5.0):
        """How long it took."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        while loop.time() - start < seconds:
            if await self.muted() == muted:
                return loop.time() - start
            await asyncio.sleep(0.02)
        raise AssertionError("still live" if muted else "still muted")

    async def stays_muted(self, seconds):
        for _ in range(int(seconds / 0.05)):
            assert await self.muted()
            await asyncio.sleep(0.05)

    async def close(self):
        await self.chrome.ask("Target.closeTarget", targetId=self.target)


class Window(Tab):
    async def text(self):
        return await self.run("document.querySelector('main')?.innerText ?? ''")

    async def says(self, *wanted, seconds=8.0):
        """Waits until all of it is there, and gives the whole text."""
        for _ in range(int(seconds / 0.05)):
            text = (await self.text()).replace("\t", " ")
            if all(part in text for part in wanted):
                return text
            await asyncio.sleep(0.05)
        raise AssertionError(f"{wanted} is not in {text!r}")


async def until_loaded(tab):
    while not await tab.run("typeof join === 'function'"):
        await asyncio.sleep(0.05)


class Rig:
    async def start(self, chrome, port):
        self.chrome, self.port = chrome, port
        self.link = meet.Link()
        self.display = Display(port, self.link)
        await self.display.start()

    async def call(self):
        tab = await self.chrome.open()
        await until(lambda: self.link.calls == 1)
        assert self.link.mic == "muted"
        return tab

    async def huddle(self):
        """The Slack tab. Its functions reach into the huddle's own window."""
        tab = await self.chrome.open("/client/T1/C1", SLACK)
        await until_loaded(tab)
        await tab.run("preview()")
        await tab.run("join()")
        await until(lambda: self.link.calls == 1)
        assert (self.link.site, self.link.mic) == ("Slack", "muted")
        return tab

    async def huddle_again(self, tab):
        await tab.run("leave()")
        await until(lambda: self.link.calls == 0)
        await tab.close()
        return await self.huddle()

    async def hold(self, seconds):
        """Holds push-to-talk without letting go."""
        for _ in range(int(seconds / 0.2)):
            self.link.hold_mic(True)
            await asyncio.sleep(0.2)


async def started_chrome(command, folder, extension=None):
    """Chrome, with the extension if one is given. Now and then it hangs while it starts, so it gets three tries."""
    for attempt in range(3):
        chrome = Chrome()
        await chrome.start(command, folder / f"chrome{attempt}")
        try:
            await chrome.ask("Browser.getVersion", seconds=8)
            if extension:
                loaded = await chrome.ask("Extensions.loadUnpacked", seconds=8, path=str(extension))
                assert f"chrome-extension://{loaded['id']}" == meet.ORIGIN
        except TimeoutError:
            await chrome.stop()
        except BaseException:
            await chrome.stop()
            raise
        else:
            return chrome
    raise AssertionError("Chrome did not load the extension in three tries")


@pytest.fixture
async def rig(unused_tcp_port, tmp_path):
    command = chrome_command(tmp_path)
    if command is None:
        pytest.skip("Chrome is not installed")
    # A copy with this test's port. The original would talk to a running Fifthwheel.
    copy = shutil.copytree(EXTENSION, tmp_path / "extension")
    worker = (copy / "worker.js").read_text()
    assert worker.count(":8765/") == 1
    (copy / "worker.js").write_text(worker.replace(":8765/", f":{unused_tcp_port}/"))
    rig = Rig()
    rig.folder = copy
    chrome = await started_chrome(command, tmp_path, copy)
    try:
        await rig.start(chrome, unused_tcp_port)
        yield rig
    finally:
        await chrome.stop()
        await rig.display.stop()


async def test_a_whole_call(rig):
    link = rig.link
    tab = await rig.chrome.open("/lobby")
    await asyncio.sleep(2)
    assert link.calls == 0
    await tab.run("join()")
    await until(
        lambda: (link.calls, link.mic, link.camera, link.hand) == (1, "muted", "off", "down")
    )

    link.set_mic(False)  # already so, and pressing would unmute
    await asyncio.sleep(0.5)
    assert await tab.run("presses.mic") == 0
    link.set_mic(True)
    link.set_camera(True)
    link.set_hand(True)
    await until(lambda: (link.mic, link.camera, link.hand) == ("live", "on", "up"))
    assert await tab.run("presses") == {"mic": 1, "camera": 1, "hand": 1, "leave": 0}
    link.set_mic(False)
    link.set_camera(False)
    link.set_hand(False)
    await until(lambda: (link.mic, link.camera, link.hand) == ("muted", "off", "down"))

    await tab.run("flip('mic')")  # by hand, in Meet
    await until(lambda: link.mic == "live")
    link.leave()
    await until(lambda: link.calls == 0)
    assert not link.lost
    assert await tab.run("presses.leave") == 1


async def test_what_cannot_be_read_is_unknown_and_never_pressed(rig):
    tab = await rig.call()
    for broken in (
        "get('mic').removeAttribute('data-is-muted')",
        "get('mic').setAttribute('data-is-muted', 'maybe')",
        "add('mic', 'true')",
        "get('mic').remove()",
    ):
        await tab.run(broken)
        await until(lambda: rig.link.mic == "unknown")
        rig.link.set_mic(True)
        rig.link.set_mic(False)
        await asyncio.sleep(0.3)
        assert await tab.run("presses.mic") == 0, broken
        await tab.run("join()")
        await until(lambda: rig.link.mic == "muted")


async def test_a_press_without_effect_is_unknown(rig):
    tab = await rig.call()
    await tab.run("deaf = 1")
    rig.link.set_camera(True)
    await until(lambda: rig.link.camera == "unknown", 3)
    await until(lambda: rig.link.camera == "off", 4)
    assert await tab.run("presses.camera") == 1


async def test_muting_is_tried_again(rig):
    tab = await rig.call()
    rig.link.set_mic(True)
    await until(lambda: rig.link.mic == "live")
    await tab.run("deaf = 1")
    rig.link.set_mic(False)
    await tab.until_muted()
    await until(lambda: rig.link.mic == "muted")


async def test_push_to_talk_ends_muted(rig):
    tab = await rig.call()
    await rig.hold(1.6)
    assert not await tab.muted()
    assert rig.link.mic == "live"
    rig.link.hold_mic(False)
    assert await tab.until_muted() < 0.8

    # Let go before Meet has shown the first press.
    rig.link.hold_mic(True)
    await asyncio.sleep(0.05)
    rig.link.hold_mic(False)
    await asyncio.sleep(0.5)
    await tab.until_muted()
    await tab.stays_muted(1)

    # The same, with a Meet so slow that the press already counts as failed.
    await tab.run("delay = 1500")
    rig.link.hold_mic(True)
    await asyncio.sleep(0.05)
    rig.link.hold_mic(False)
    await tab.until_muted(False)
    await tab.until_muted()
    await tab.stays_muted(2)


async def test_push_to_talk_ends_muted_when_meet_answers_very_late(rig):
    """Later than the extension waits before it calls a press failed."""
    tab = await rig.call()
    await tab.run("delay = 3500")
    rig.link.hold_mic(True)
    await asyncio.sleep(0.05)
    rig.link.hold_mic(False)
    await asyncio.sleep(0.2)
    await tab.run("delay = 300")  # only the first press is slow
    await tab.until_muted(False)
    assert await tab.until_muted() < 0.8
    await tab.stays_muted(1)

    # A press on Meet's own button is left alone.
    await tab.run("document.querySelector('[data-is-muted]').click()")
    await tab.until_muted(False)
    await asyncio.sleep(1)
    assert not await tab.muted()


async def test_push_to_talk_ends_when_renewals_stop(rig):
    tab = await rig.call()
    await rig.hold(1)
    assert not await tab.muted()
    assert await tab.until_muted() < 2
    rig.link._send({"do": "hold", "phase": "renew"})  # one that was held up on the way
    await tab.stays_muted(0.8)


async def test_push_to_talk_ends_muted_once_the_button_works_again(rig):
    tab = await rig.call()
    for broken, mended in (
        ("get('mic').disabled = true", "get('mic').disabled = false"),
        (
            "get('mic').setAttribute('aria-disabled', 'true')",
            "get('mic').setAttribute('aria-disabled', 'false')",
        ),
        (
            "get('mic').removeAttribute('data-is-muted')",
            "get('mic').setAttribute('data-is-muted', 'false')",
        ),
    ):
        await rig.hold(0.8)
        assert not await tab.muted()
        presses = await tab.run("presses.mic")
        await tab.run(broken)
        await asyncio.sleep(3.5)  # so that no timer of an earlier press is left
        assert await tab.run("presses.mic") == presses
        await tab.run(mended)
        await tab.until_muted()
        await until(lambda: rig.link.mic == "muted")


async def test_push_to_talk_ends_in_a_hidden_tab(rig):
    """Chrome slows the timers of hidden tabs."""
    tab = await rig.call()
    other = await rig.chrome.open("/lobby")
    await rig.chrome.ask("Target.activateTarget", targetId=other.target)
    assert await tab.run("document.hidden")
    await rig.hold(2.4)
    assert not await tab.muted()
    loop = asyncio.get_running_loop()
    start = loop.time()
    while await tab.run("presses.mic") < 2:
        await asyncio.sleep(0.02)
    print("pressed after", loop.time() - start)
    assert loop.time() - start < 3
    await tab.until_muted()


async def test_push_to_talk_leaves_a_live_microphone_live(rig):
    tab = await rig.call()
    rig.link.set_mic(True)
    await until(lambda: rig.link.mic == "live")
    await rig.hold(0.6)
    rig.link.hold_mic(False)
    await asyncio.sleep(1.5)
    assert not await tab.muted()


async def test_muted_and_lost_when_the_worker_dies(rig):
    tab = await rig.call()
    await rig.hold(0.8)
    assert not await tab.muted()
    (worker,) = await rig.chrome.workers()
    await rig.chrome.ask("Target.closeTarget", targetId=worker)
    assert await tab.until_muted() < 0.9  # sooner than the hold timer
    await until(lambda: rig.link.lost)
    await until(lambda: rig.link.calls == 1)  # it comes back by itself
    assert (rig.link.lost, rig.link.mic) == (False, "muted")


async def test_muted_and_lost_when_the_extension_is_removed(rig):
    tab = await rig.call()
    await rig.hold(0.8)
    assert not await tab.muted()
    await rig.chrome.ask("Extensions.uninstall", id=meet.ORIGIN.removeprefix("chrome-extension://"))
    assert await tab.until_muted() < 0.9  # sooner than the hold timer
    await until(lambda: rig.link.lost)


async def test_muted_when_fifthwheel_stops_and_back_when_it_starts(rig):
    tab = await rig.call()
    await rig.hold(0.8)
    assert not await tab.muted()
    await rig.display.stop()
    assert await tab.until_muted() < 2
    await rig.start(rig.chrome, rig.port)
    await until(lambda: rig.link.calls == 1)


async def test_two_calls(rig):
    first = await rig.call()
    rig.link.set_mic(True)
    await until(lambda: rig.link.mic == "live")
    second = await rig.chrome.open()
    await until(lambda: rig.link.calls == 2)
    await second.run("flip('mic')")
    await asyncio.sleep(0.3)
    rig.link.set_mic(False)
    await until(lambda: rig.link.mic == "muted")
    assert await first.muted()
    assert await second.muted()
    await second.close()
    await until(lambda: rig.link.calls == 1)
    assert not rig.link.lost


# A Slack huddle


async def test_a_whole_huddle(rig):
    link = rig.link
    tab = await rig.chrome.open("/client/T1/C1", SLACK)
    await until_loaded(tab)
    await tab.run("preview()")
    await asyncio.sleep(2)
    assert link.calls == 0
    await tab.run("join()")
    await until(lambda: link.calls > 0)
    await asyncio.sleep(0.5)
    assert link.calls == 1  # the Slack tab shows a leave button too
    assert (link.site, link.mic, link.camera, link.hand) == ("Slack", "muted", "off", "none")

    # By hand, in Slack. First, because after a press the extension looks again by itself.
    await tab.run("flip('mic')")
    await until(lambda: link.mic == "live")
    await tab.run("flip('mic')")
    await until(lambda: link.mic == "muted")

    link.set_mic(False)  # already so, and pressing would unmute
    await asyncio.sleep(0.5)
    assert await tab.run("presses.mic") == 0
    link.set_mic(True)
    link.set_camera(True)
    await until(lambda: (link.mic, link.camera) == ("live", "on"))
    link.set_mic(False)
    link.set_camera(False)
    await until(lambda: (link.mic, link.camera) == ("muted", "off"))
    assert await tab.run("presses") == {"mic": 2, "camera": 2, "leave": 0}

    link.leave()
    await until(lambda: link.calls == 0)
    assert not link.lost
    assert await tab.run("presses.leave") == 1


async def test_slack_without_a_huddle_changes_nothing(rig):
    """Not before a huddle, not in its preview, and not with only the bar in the Slack tab."""
    link, changes = rig.link, []
    link._on_change = lambda: changes.append(link.calls)
    tab = await rig.chrome.open("/client/T1/C1", SLACK)
    await until_loaded(tab)
    await until(lambda: link._open)  # it is connected, and says that there is no call
    everything = [
        {"do": what, "on": on} for what in ("mic", "camera", "hand") for on in (True, False)
    ]
    everything += [
        {"do": "leave"},
        {"do": "hold", "phase": "start"},
        {"do": "hold", "phase": "end"},
    ]
    for step in ("0", "preview()", "add(document.getElementById('bar'), 'leave')"):
        await tab.run(step + "; 0")
        await asyncio.sleep(0.5)
        for command in everything:  # more than Fifthwheel would send without a call
            link._send(command)
        await asyncio.sleep(1)
        assert await tab.run("presses") == {"mic": 0, "camera": 0, "leave": 0}, step
    assert (link.calls, link.lost, changes) == (0, False, [])


async def test_a_huddle_that_cannot_be_read_is_unknown_and_never_pressed(rig):
    tab = await rig.huddle()
    for label in ("Stummschaltung aufheben", "Mute microphone and more", ""):
        await tab.run(f"get('mic').setAttribute('aria-label', '{label}')")
        await until(lambda: rig.link.mic == "unknown")
        rig.link.set_mic(True)
        rig.link.set_mic(False)
        await asyncio.sleep(0.3)
        assert await tab.run("presses.mic") == 0, label
        await tab.run("get('mic').setAttribute('aria-label', 'Unmute microphone')")
        await until(lambda: rig.link.mic == "muted")
    twice = "add(huddle.document.body, 'mic', true)"
    gone = "for (const _ of [1, 2]) get('mic').remove()"
    for broken in (twice, gone):
        await tab.run(broken)
        await until(lambda: rig.link.mic == "unknown")
        assert rig.link.calls == 1
        rig.link.set_mic(True)
        rig.link.set_mic(False)
        await asyncio.sleep(0.3)
        assert await tab.run("presses.mic") == 0, broken
        assert rig.link.calls == 1

    tab = await rig.huddle_again(tab)
    for broken in ("get('camera').setAttribute('aria-label', 'Kamera')", "get('camera').remove()"):
        await tab.run(broken)
        await until(lambda: rig.link.camera == "unknown")
        rig.link.set_camera(True)
        rig.link.set_camera(False)
        await asyncio.sleep(0.3)
        assert await tab.run("presses.camera") == 0, broken
    await tab.run("add(huddle.document.body, 'leave')")  # not clear which
    rig.link.leave()
    await asyncio.sleep(0.3)
    assert (await tab.run("presses.leave"), rig.link.calls) == (0, 1)


async def test_push_to_talk_in_a_huddle_ends_muted(rig):
    tab = await rig.huddle()
    await rig.hold(1)
    assert not await tab.muted()
    rig.link.hold_mic(False)
    assert await tab.until_muted() < 0.8
    await until(lambda: rig.link.mic == "muted")

    await rig.hold(1)
    assert not await tab.muted()
    assert await tab.until_muted() < 2  # the renewals stopped
    await until(lambda: rig.link.mic == "muted")

    await rig.hold(0.8)
    assert not await tab.muted()
    (worker,) = await rig.chrome.workers()
    await rig.chrome.ask("Target.closeTarget", targetId=worker)
    assert await tab.until_muted() < 0.9  # sooner than the hold timer
    await tab.stays_muted(1)


async def test_a_huddle_is_muted_when_fifthwheel_or_the_extension_stops(rig):
    tab = await rig.huddle()
    await rig.hold(0.8)
    assert not await tab.muted()
    await rig.display.stop()
    assert await tab.until_muted() < 2
    await rig.start(rig.chrome, rig.port)
    await until(lambda: rig.link.calls == 1)

    await rig.hold(0.8)
    assert not await tab.muted()
    await rig.chrome.ask("Extensions.uninstall", id=meet.ORIGIN.removeprefix("chrome-extension://"))
    assert await tab.until_muted() < 0.9  # sooner than the hold timer
    await until(lambda: rig.link.lost)


async def test_closing_the_huddle_window_ends_the_call(rig):
    tab = await rig.huddle()
    await rig.hold(0.8)
    await tab.run("huddle.close()")
    await until(lambda: rig.link.calls == 0)
    assert not rig.link.lost


async def test_a_huddle_and_a_meet_call(rig):
    slack = await rig.huddle()
    meet_tab = await rig.chrome.open()
    await until(lambda: rig.link.calls == 2)
    assert rig.link.site == "Every call"
    rig.link.set_mic(True)
    rig.link.hold_mic(True)
    rig.link.leave()
    await asyncio.sleep(0.8)
    assert await slack.muted()
    assert await meet_tab.muted()
    assert await slack.run("presses.leave") == await meet_tab.run("presses.leave") == 0

    await slack.run("flip('mic')")
    await meet_tab.run("flip('mic')")
    await until(lambda: rig.link.mic == "live")
    rig.link.set_mic(False)
    await until(lambda: rig.link.mic == "muted")
    assert await slack.muted()
    assert await meet_tab.muted()
    await meet_tab.close()
    await until(lambda: (rig.link.calls, rig.link.site) == (1, "Slack"))
    assert not rig.link.lost


# The window behind the extension's icon


async def test_the_window_follows_a_call_and_names_a_missing_button(rig, monkeypatch):
    heard, parse = [], meet.parse
    monkeypatch.setattr(meet, "parse", lambda text: heard.append(json.loads(text)) or parse(text))
    window = await rig.chrome.window()
    tab = await rig.chrome.open("/lobby")
    text = await window.says("Connected to Fifthwheel.", "Google Meet: no call found")
    assert "Microphone" not in text
    await tab.run("join()")
    text = await window.says("Google Meet: a call is open")
    for line in ("Microphone Muted", "Camera Off", "Raise hand Down", "Leave Found"):
        assert line in text
    assert "no call found" not in text

    for name in ("mic", "camera", "hand"):
        await tab.run(f"flip('{name}')")
    await window.says("Microphone On", "Camera On", "Raise hand Raised")
    await tab.run("get('hand').setAttribute('aria-label', 'Baisser la main')")
    await window.says("Raise hand Found, but not clear if it is on")
    await tab.run("get('hand').remove()")
    await tab.run("add('camera', 'true')")
    await window.says("Raise hand Not found", "Camera Found 2 times, so not used", "Microphone On")
    await until(lambda: (rig.link.camera, rig.link.hand) == ("unknown", "unknown"))
    await tab.run("get('leave').remove()")
    await window.says("Google Meet: no call found", "may have changed its buttons")

    # It only shows, and Fifthwheel hears no more than before.
    assert await tab.run("presses") == {"mic": 0, "camera": 0, "hand": 0, "leave": 0}
    assert await window.run("document.querySelectorAll('button, a, input, form').length") == 0
    assert any(message["calls"] for message in heard)
    for message in heard:
        assert set(message) == {"calls", "version"}
        for call in message["calls"]:
            assert set(call) == {"site", "mic", "camera", "hand"}


async def test_the_window_while_something_is_not_running(rig):
    await rig.call()
    window = await rig.chrome.window()
    await window.says("Connected to Fifthwheel.")
    await rig.display.stop()
    await window.says("Not connected to Fifthwheel. Is it running", "a call is open")
    await rig.start(rig.chrome, rig.port)
    await window.says("Connected to Fifthwheel.")

    # The worker stops. The window says that it does not know, and then asks the new one.
    (worker,) = await rig.chrome.workers()
    await rig.chrome.ask("Target.closeTarget", targetId=worker)
    await window.says("Checking...", seconds=0.4)  # sooner than anything connects again
    await window.says("Connected to Fifthwheel.", "Microphone Muted")


async def test_the_window_when_no_page_has_reported(rig):
    ident = meet.ORIGIN.removeprefix("chrome-extension://")
    await rig.chrome.ask("Extensions.uninstall", id=ident)
    await rig.chrome.ask("Extensions.loadUnpacked", path=str(rig.folder))
    window = await rig.chrome.window()
    assert "Checking..." in await window.says("e")  # its worker has just started
    await window.says("No Google Meet or Slack tab has reported. If one is open, reload it.")
    await asyncio.sleep(2.5)
    assert not rig.link._outbox  # looking is no reason to connect, which would clear a warning


async def test_a_call_from_before_the_installation_is_found_without_a_reload(rig):
    ident = meet.ORIGIN.removeprefix("chrome-extension://")
    await rig.chrome.ask("Extensions.uninstall", id=ident)
    tab = await rig.chrome.open()
    await until_loaded(tab)
    await rig.chrome.ask("Extensions.loadUnpacked", path=str(rig.folder))
    window = await rig.chrome.window()
    await window.says("Connected to Fifthwheel.", "Google Meet: a call is open")
    await tab.close()
    await window.says("No Google Meet or Slack tab has reported.")


async def test_the_window_in_a_huddle(rig):
    window = await rig.chrome.window()
    tab = await rig.huddle()
    text = await window.says("Slack: a call is open", "Microphone Muted", "Raise hand Not in Slack")
    assert "no call found" not in text  # although the Slack tab itself has none
    await tab.run("get('camera').remove()")
    await window.says("Camera Not found")
    await rig.chrome.open()
    text = await window.says("Google Meet: a call is open", "Slack: a call is open")
    await tab.run("leave()")
    await window.says("Slack: no call found", "Google Meet: a call is open")


async def test_the_only_permission_is_for_tabs_that_are_open_already(rig):
    window = await rig.chrome.window()
    await window.says("No Google Meet")
    script = "chrome.permissions.getAll().then((all) => { granted = all }); 0"
    await window.run(script)
    await asyncio.sleep(0.3)
    granted = await window.run("granted")
    assert granted == {"origins": [f"{SLACK}/*", f"{MEET}/*"], "permissions": ["scripting"]}


# Updates


def new_version(rig, version="9.9.9"):
    """What Fifthwheel does to the folder. The script of the new version leaves a trace in the page."""
    manifest = rig.folder / "manifest.json"
    text = json.loads(manifest.read_text()) | {"version": version}
    with (rig.folder / "call.js").open("a") as script:
        script.write(
            "\ndocument.documentElement.dataset.version = chrome.runtime.getManifest().version;"
        )
    manifest.write_text(json.dumps(text))
    rig.link.newest = version


async def errors(chrome):
    """What Chrome shows behind the button "Errors" on the extension's card."""
    made = await chrome.ask("Target.createTarget", url="chrome://extensions")
    attached = await chrome.ask("Target.attachToTarget", targetId=made["targetId"], flatten=True)
    tab = Tab(chrome, made["targetId"], attached["sessionId"])
    while not await tab.run("typeof chrome.developerPrivate === 'object'"):
        await asyncio.sleep(0.05)
    await tab.run(
        "chrome.developerPrivate.getExtensionsInfo({}, (all) => {"
        " window.found = JSON.stringify(all.flatMap((e) => [...e.manifestErrors, ...e.runtimeErrors])) })"
    )
    while (found := await tab.run("window.found")) is None:
        await asyncio.sleep(0.05)
    return json.loads(found)


async def test_an_update_loads_itself_and_open_tabs_go_on(rig):
    first = await rig.chrome.open("/lobby")
    slack = await rig.chrome.open("/client/T1/C1", SLACK)
    await until(lambda: rig.link._outbox)
    new_version(rig)
    await first.run(
        "document.getElementById('bar').replaceChildren(); lobby(); add('hand', HAND[0])"
    )
    await first.run("add('leave'); get('leave').remove()")
    rig.link._refresh()
    for tab in (first, slack):
        for _ in range(600):
            if await tab.run("document.documentElement.dataset.version") == "9.9.9":
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("the open tab did not get the new script")
    # The same tab, never loaded again. The old script is still in it, and must not press as well.
    await first.run("join()")
    await until(lambda: (rig.link.calls, rig.link.mic) == (1, "muted"))
    rig.link.set_mic(True)
    await until(lambda: rig.link.mic == "live")
    await asyncio.sleep(1.5)
    assert await first.run("presses.mic") == 1
    rig.link.set_mic(False)
    await until(lambda: rig.link.mic == "muted")
    assert await first.run("presses.mic") == 2
    assert await errors(rig.chrome) == []


async def test_an_update_waits_for_the_end_of_the_call(rig):
    tab = await rig.call()
    new_version(rig)
    for name in ("mic", "camera", "mic"):
        await tab.run(f"flip('{name}')")
        await asyncio.sleep(0.5)
    assert (rig.link.calls, rig.link._asks) == (1, 0)
    # Even if Fifthwheel were wrong about that, the extension knows about its own call.
    rig.link._send({"do": "update"})
    await asyncio.sleep(2)
    assert await tab.run("document.documentElement.dataset.version") is None  # not loaded again
    assert rig.link.calls == 1 and not rig.link.lost
    await tab.run("get('leave').remove()")
    for _ in range(300):
        if await tab.run("document.documentElement.dataset.version") == "9.9.9":
            return
        await asyncio.sleep(0.05)
    raise AssertionError("it did not update after the call")
