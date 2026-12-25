"""Serves the pages and pushes state to them. Nothing sent here can change anything."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING

from aiohttp import WSMsgType, web

from . import hook, meet
from .events import receiver
from .sessions import Report

if TYPE_CHECKING:
    from .tablet import Tablet

STATIC = Path(__file__).parent / "static"
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; img-src 'self'; manifest-src 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}
SEND_SECONDS = 1.0  # a page that cannot keep up must not hold back the others
# Everything the page loads. A new mode adds its script here and in index.html.
FILES = {
    "/": "index.html",
    "/guitar": "guitar.html",
    "/guitar.css": "guitar.css",
    "/guitar.js": "guitar.js",
    "/style.css": "style.css",
    "/shared.js": "shared.js",
    "/fit.js": "fit.js",
    "/jam.js": "jam.js",
    "/lessons.js": "lessons.js",
    "/call.js": "call.js",
    "/call.css": "call.css",
    "/code.js": "code.js",
    "/effects.js": "effects.js",
    "/tracks.js": "tracks.js",
    "/tracks.css": "tracks.css",
    "/effects.css": "effects.css",
    "/app.js": "app.js",
    "/tablet.css": "tablet.css",
    "/app.webmanifest": "app.webmanifest",  # with it, a browser can install the page as an app
    "/icon.svg": "icon.svg",
    "/icon-192.png": "icon-192.png",
    "/icon-512.png": "icon-512.png",
    "/apple-touch-icon.png": "apple-touch-icon.png",
}


class Display:
    def __init__(
        self,
        port: int,
        link: meet.Link | None = None,
        hear: Callable[[Report], None] | None = None,
        tablet: "Tablet | None" = None,
    ) -> None:
        self.port = port
        self.link = link  # None leaves the Chrome extension out
        self.hear = hear  # None leaves the Claude Code sessions out
        self.tablet = tablet  # None when the pages are only for this computer
        self._latest = "{}"
        self._pages: set[web.WebSocketResponse] = set()
        self._runner: web.AppRunner | None = None

    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard])
        for path, file in FILES.items():
            app.router.add_get(path, self._file(file))
        app.router.add_get("/state", self._state)
        if self.link:
            app.router.add_get(meet.PATH, self.link.handle)
        if self.hear:
            app.router.add_post(hook.PATH, receiver(self.hear))
        if self.tablet:
            app.router.add_get("/tablet", self.tablet.show_address)
            app.router.add_get("/tablet.svg", self.tablet.show_code)
        return app

    async def start(self) -> None:
        await self._listen("127.0.0.1")

    async def _listen(self, host: str) -> None:
        self._runner = web.AppRunner(self.app(), access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, host, self.port).start()

    async def stop(self) -> None:
        for page in list(self._pages):
            await page.close()
        if self.link:
            await self.link.close()
        if self._runner:
            await self._runner.cleanup()

    async def show(self, view: dict[str, object]) -> None:
        text = json.dumps(view)
        if text == self._latest:
            return
        self._latest = text
        await asyncio.gather(*(self._send(page, text) for page in self._pages))

    async def _send(self, page: web.WebSocketResponse, text: str) -> None:
        try:
            await asyncio.wait_for(page.send_str(text), SEND_SECONDS)
        except (ConnectionError, RuntimeError, TimeoutError):
            self._pages.discard(page)  # it connects again by itself if it is still open
            if page.task is not None:
                page.task.cancel()

    @web.middleware
    async def _guard(
        self,
        request: web.Request,
        handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
    ) -> web.StreamResponse:
        hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        origin = request.headers.get("Origin")
        if request.path == meet.PATH:
            allowed = origin == meet.ORIGIN  # not even our own page
        else:
            allowed = not origin or origin in {f"http://{h}" for h in hosts}
        if request.host not in hosts or not allowed:
            raise web.HTTPForbidden
        return await handler(request)

    def _file(self, name: str) -> Callable[[web.Request], Awaitable[web.StreamResponse]]:
        async def send(_request: web.Request) -> web.StreamResponse:
            return web.FileResponse(STATIC / name, headers=HEADERS)

        return send

    async def _state(self, request: web.Request) -> web.StreamResponse:
        if "Origin" not in request.headers:
            raise web.HTTPForbidden
        page = web.WebSocketResponse(heartbeat=20, max_msg_size=4096)
        await page.prepare(request)
        self._pages.add(page)
        self._pages_changed()
        try:
            await page.send_str(self._latest)
            async for message in page:  # whatever a page says is ignored
                if message.type is WSMsgType.ERROR:
                    break
        finally:
            self._pages.discard(page)
            self._pages_changed()
        return page

    def _pages_changed(self) -> None:
        """A page opened or closed. Only the one for the network says how many there are."""
