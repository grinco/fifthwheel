"""Google Meet calls and Slack huddles, through the Chrome extension in the extension folder."""

import asyncio
import json
import logging
import time
from collections.abc import Callable

from aiohttp import WSMsgType, web

log = logging.getLogger(__name__)

PATH = "/extension"
# Follows from the "key" in extension/manifest.json, so it is the same on every install. The Chrome
# Web Store gives another key: change both together, as docs/CHROME-STORE.md says. Never accept two.
ORIGIN = "chrome-extension://jphjjoehlmdeiimngkaokbaaaglidhbk"
HEARTBEAT_SECONDS = 5.0
SILENCE_SECONDS = 45.0  # the extension speaks every 20 s
SEND_SECONDS = 1.0  # a command that waits longer could arrive when it is no longer wanted
CONFIRM_SECONDS = 1.5  # the extension answers within 1 s, even if only with "unknown"
UPDATE_ASKS = 3  # in one run, so that an extension from another folder cannot reload for ever
HOLD_SECONDS = 1.0  # the extension ends push-to-talk when it is not renewed for this long

# "mic", "camera" and "hand", each "on", "off" or "unknown", and "site". A hand can also be "none",
# where the site has no button for it.
Call = dict[str, str]
SITES = ("Google Meet", "Slack")
WORDS = {
    "mic": {"on": "live", "off": "muted"},
    "camera": {"on": "on", "off": "off"},
    "hand": {"on": "up", "off": "down", "none": "none"},
}


def parse(text: str) -> list[Call]:
    """The open calls in a message. A state that is not understood is "unknown"."""
    message = json.loads(text)
    calls = message.get("calls") if isinstance(message, dict) else None
    if not isinstance(calls, list) or not all(isinstance(call, dict) for call in calls):
        raise ValueError("not a list of calls")
    return [
        {
            "site": call["site"] if call.get("site") in SITES else SITES[0],
            **{
                what: call[what] if call.get(what) in tuple(WORDS[what]) else "unknown"
                for what in WORDS
            },
        }
        for call in calls
    ]


class Link:
    """What the calls in Chrome are doing, and the commands for them."""

    def __init__(self, on_change: Callable[[], None] = lambda: None) -> None:
        self.calls = 0
        self.lost = False
        self.site = ""  # of the open call, or "Every call" when they differ
        self.mic = self.camera = self.hand = "unknown"
        self._on_change = on_change
        self.newest: str | None = None  # the version of the extension that Chrome can load now
        self._asks = 0  # how often one was asked to update itself
        # One connection for each Chrome profile that has the extension.
        self._outbox: dict[web.WebSocketResponse, asyncio.Queue[str]] = {}
        self._open: dict[web.WebSocketResponse, list[Call]] = {}  # from its first message on
        self._waiting: dict[str, tuple[str, asyncio.TimerHandle]] = {}  # not yet obeyed
        self._doubted: dict[str, str] = {}  # what did not obey, and the state it stayed in
        self._renewed: float | None = None  # when push-to-talk was last held

    def set_mic(self, live: bool) -> None:
        if not live:
            self._renewed = None
        self._set("mic", live)

    def set_camera(self, on: bool) -> None:
        self._set("camera", on)

    def set_hand(self, up: bool) -> None:
        if self.calls == 1 and self.hand != "none":
            self._set("hand", up)

    def leave(self) -> None:
        if self.calls == 1:
            self._send({"do": "leave"})

    def hold_mic(self, held: bool) -> None:
        """Push-to-talk. While it is held, call this several times a second."""
        if not held or self.calls != 1:
            if self._renewed is not None:
                self._send({"do": "hold", "phase": "end"})
            self._renewed = None
            return
        now = time.monotonic()
        going = self._renewed is not None and now - self._renewed < HOLD_SECONDS
        self._renewed = now
        if not going:
            self._forget("mic")
        self._send({"do": "hold", "phase": "renew" if going else "start"})

    async def handle(self, request: web.Request) -> web.StreamResponse:
        """The WebSocket. The server lets in only the extension."""
        socket = web.WebSocketResponse(
            heartbeat=HEARTBEAT_SECONDS, receive_timeout=SILENCE_SECONDS, max_msg_size=4096
        )
        await socket.prepare(request)
        self._outbox[socket] = asyncio.Queue()
        writer = asyncio.create_task(self._write(socket, self._outbox[socket]))
        try:
            async for message in socket:
                if message.type is not WSMsgType.TEXT:
                    break
                calls = parse(message.data)
                if socket not in self._open:
                    self.lost = False
                self._open[socket] = calls
                self._refresh()
                if not calls:
                    self._update(socket, json.loads(message.data).get("version"))
        except (TimeoutError, ValueError):
            pass  # silent or not understood, so its last word no longer counts
        finally:
            writer.cancel()
            del self._outbox[socket]
            if self._open.pop(socket, []):
                self.lost = True
            self._refresh()
            await socket.close()
        return socket

    def _update(self, socket: web.WebSocketResponse, version: object) -> None:
        """Asks an extension of another version to load itself again. It does so only without a call.
        Versions before 0.4.0 do not say which they are, and cannot do it."""
        if not self.newest or not isinstance(version, str) or version == self.newest:
            return
        if self._asks == UPDATE_ASKS:
            log.warning(
                "The Chrome extension stays at another version than %s. Was it loaded from another "
                "folder than fifthwheel --extension names?", self.newest,
            )  # fmt: skip
        self._asks += 1
        if self._asks <= UPDATE_ASKS:
            self._outbox[socket].put_nowait(json.dumps({"do": "update"}))

    async def close(self) -> None:
        self._on_change = lambda: None  # stopping Fifthwheel is not losing the extension
        for what in WORDS:
            self._forget(what)
        for socket in list(self._outbox):
            await socket.close()

    def _set(self, what: str, on: bool) -> None:
        # With two calls open only "off" works, and it acts on both.
        if self.calls == 0 or (on and self.calls > 1):
            return
        self._forget(what)
        timer = asyncio.get_running_loop().call_later(CONFIRM_SECONDS, self._no_answer, what)
        self._waiting[what] = ("on" if on else "off", timer)
        self._send({"do": what, "on": on})
        self._refresh()

    def _forget(self, what: str) -> None:
        """An earlier command no longer matters."""
        if what in self._waiting:
            self._waiting.pop(what)[1].cancel()
        self._doubted.pop(what, None)

    def _no_answer(self, what: str) -> None:
        del self._waiting[what]
        self._doubted[what] = self._combined(what)
        self._refresh()

    def _combined(self, what: str) -> str:
        """With two calls it is on if either is, because then you can be heard or seen."""
        states = {call[what] for calls in self._open.values() for call in calls}
        if not states or "unknown" in states:
            return "unknown"
        return next(state for state in ("on", "off", "none") if state in states)

    def _shown(self, what: str) -> str:
        state = self._combined(what)
        if what in self._waiting and self._waiting[what][0] == state:
            self._forget(what)
        if self._doubted.get(what) == state:
            return "unknown"
        self._doubted.pop(what, None)
        return WORDS[what].get(state, "unknown")

    def _refresh(self) -> None:
        old = (self.calls, self.lost, self.site, self.mic, self.camera, self.hand)
        self.calls = sum(len(calls) for calls in self._open.values())
        if self._renewed is not None and self.calls != 1:
            self.hold_mic(False)
        self.mic, self.camera, self.hand = map(self._shown, ("mic", "camera", "hand"))
        sites = {call["site"] for calls in self._open.values() for call in calls}
        self.site = "Every call" if len(sites) > 1 else "".join(sites)
        if old != (self.calls, self.lost, self.site, self.mic, self.camera, self.hand):
            self._on_change()

    def _send(self, command: dict[str, object]) -> None:
        for outbox in self._outbox.values():
            outbox.put_nowait(json.dumps(command))

    async def _write(self, socket: web.WebSocketResponse, outbox: asyncio.Queue[str]) -> None:
        try:
            while True:
                text = await outbox.get()
                await asyncio.wait_for(socket.send_str(text), SEND_SECONDS)
        except (ConnectionError, RuntimeError, TimeoutError):
            await socket.close()
