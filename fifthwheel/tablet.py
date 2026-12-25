"""Shows the music pages to a tablet in the home network. Section 7 of hld.md has the rules.

This is a server of its own, on its own port. It only has these pages, so nothing that can report
or change something can be reached through it. The address has a secret in it.
"""

import asyncio
import hmac
import html
import io
import ipaddress
import logging
import os
import re
import secrets
import socket
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path

import segno
from aiohttp import web

from .pads import PadState
from .server import HEADERS, STATIC, Display

log = logging.getLogger(__name__)
SECRET_FILE = "tablet-address"
MOST_PAGES = 8  # open at the same time
MODES = ("Jam", "Lessons")
AWAY: dict[str, object] = {"mode": "", "away": True}
OWN_HEADERS = {**HEADERS, "Referrer-Policy": "no-referrer"}
# Named one by one, so that a new file of the page stays on this computer until it is added here.
PAGES = {
    "": "index.html",
    "guitar": "guitar.html",
    **{
        name: name
        for name in (
            "guitar.css", "guitar.js", "style.css", "shared.js", "fit.js", "jam.js", "lessons.js",
            "call.js", "call.css", "code.js", "effects.js", "effects.css", "tracks.js", "tracks.css",
            "app.js", "icon.svg", "apple-touch-icon.png",
        )
    },
}  # fmt: skip


def public(
    view: Mapping[str, object], pads: Mapping[int, PadState], recording: bool
) -> dict[str, object]:
    """What others may see: the music, and never a call, a session, a microphone or another app.

    It names what goes out, so that something new on the page stays here until it is added.
    `pads` are those of the mode itself, because a view or the mixer over it can name such things.
    """
    if view["mode"] not in MODES:
        return AWAY
    music = view["view"]
    assert isinstance(music, dict)
    return {
        "mode": view["mode"],
        "view": music,
        "dials": music["dials"],
        "pads": [{"number": n, **vars(pad)} for n, pad in sorted(pads.items())],
        "recording": "This is being recorded" if recording else "",
        "connected": view["connected"],
    }


def own_secret(file: Path) -> str:
    """The same after each start, so that the tablet can keep the page as a bookmark."""
    try:
        old = file.read_text(encoding="ascii")
        others = file.stat().st_mode & 0o077  # then somebody else may know it
        if re.fullmatch(r"[\w-]{22,}", old) and not others:
            return old
    except (OSError, ValueError):
        pass
    new = secrets.token_urlsafe(16)
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.unlink(missing_ok=True)  # it may have been readable by others
        with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
            output.write(new)
    except OSError as error:
        log.error("The tablet's address changes at the next start: %s", error)
    return new


def own_address() -> str:
    """This computer's address in the network it uses, or "" without one. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # an address that is only for examples
        except OSError:
            return ""
        return str(probe.getsockname()[0])


class Tablet(Display):
    def __init__(self, port: int, folder: Path, changed: Callable[[], None]) -> None:
        super().__init__(port)
        self.secret = own_secret(folder / SECRET_FILE)
        self.works = False
        self._changed = changed  # called when a page opens or closes
        self._next: Mapping[str, object] = AWAY
        self._new = asyncio.Event()

    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard])
        app.router.add_get("/{secret}/{page}", self._page)
        app.router.add_get("/{secret}/", self._page)
        return app

    async def start(self) -> None:
        try:
            await self._listen("0.0.0.0")
            self.works = True
        except OSError as error:  # everything else goes on without it
            log.error("The pages cannot be opened on a tablet: %s", error)

    def put(self, view: Mapping[str, object]) -> None:
        self._next = view
        self._new.set()

    async def run(self) -> None:
        """Sends in a task of its own, so that a slow tablet never holds back this computer."""
        while True:
            await self._new.wait()
            self._new.clear()
            await self.show(dict(self._next))

    def words(self) -> str:
        if not self.works:
            return "The tablet page does not work"
        count = len(self._pages)
        return f"Open to your network: {count} {'page' if count == 1 else 'pages'}"

    def address(self) -> str:
        here = own_address()
        return f"http://{here}:{self.port}/{self.secret}/guitar" if here and self.works else ""

    @web.middleware
    async def _guard(
        self,
        request: web.Request,
        handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
    ) -> web.StreamResponse:
        """Only by number and from a private network. A web page elsewhere would come by a name."""
        here = request.transport.get_extra_info("sockname") if request.transport else None
        host = f"{here[0]}:{here[1]}" if here else ""
        origin = request.headers.get("Origin")
        near = ipaddress.ip_address(request.remote or "0.0.0.0").is_private
        if not (host and near) or request.host != host or origin not in (None, f"http://{host}"):
            raise web.HTTPForbidden
        return await handler(request)

    async def _page(self, request: web.Request) -> web.StreamResponse:
        given = request.match_info["secret"].encode()
        name = request.match_info.get("page", "")
        if not hmac.compare_digest(given, self.secret.encode()):
            raise web.HTTPNotFound
        if name == "state":
            if len(self._pages) >= MOST_PAGES:
                raise web.HTTPServiceUnavailable
            return await self._state(request)
        if name not in PAGES:
            raise web.HTTPNotFound
        return web.FileResponse(STATIC / PAGES[name], headers=OWN_HEADERS)

    def _pages_changed(self) -> None:
        self._changed()

    # The page that shows the address. Only this computer's own server has it.

    async def show_address(self, _request: web.Request) -> web.Response:
        address = self.address()
        say = (
            f'<img src="tablet.svg" alt="The same address as a QR code"><p>{html.escape(address)}</p>'
            "<p>Scan it with the tablet, which must be in the same network. "
            "Whoever has this address can see the music pages, so do not show it in a call.</p>"
            if address
            else "<p>There is no network, or the port is in use. The log says more.</p>"
        )
        text = (
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<title>Fifthwheel on a tablet</title><link rel="stylesheet" href="tablet.css"></head>'
            f"<body><h1>Open Fifthwheel on a tablet</h1>{say}</body></html>"
        )
        return web.Response(text=text, content_type="text/html", headers=OWN_HEADERS)

    async def show_code(self, _request: web.Request) -> web.Response:
        address = self.address()
        if not address:
            raise web.HTTPNotFound
        out = io.BytesIO()
        segno.make(address, micro=False).save(out, kind="svg", scale=8, border=4, light="#fff")
        return web.Response(body=out.getvalue(), content_type="image/svg+xml", headers=OWN_HEADERS)
