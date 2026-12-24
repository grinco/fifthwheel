"""Takes in what the hook script sends. All it can do is report a session's state."""

import json
from collections.abc import Awaitable, Callable

from aiohttp import web

from .hook import HEADER, HEADER_VALUE
from .sessions import Report, read_report

LONGEST = 4096  # bytes; real reports are about 300


def receiver(hear: Callable[[Report], None]) -> Callable[[web.Request], Awaitable[web.Response]]:
    """The handler for POST requests to hook.PATH. The server checks the Host for it."""

    async def receive(request: web.Request) -> web.Response:
        # A browser always names the page a POST came from. The script is not a browser.
        if request.headers.get(HEADER) != HEADER_VALUE or "Origin" in request.headers:
            raise web.HTTPForbidden
        if (request.content_length or LONGEST + 1) > LONGEST:
            raise web.HTTPBadRequest
        try:
            report = read_report(json.loads(await request.read()))
        except ValueError:
            report = None
        if report is None:
            raise web.HTTPBadRequest
        hear(report)
        return web.Response(status=204)

    return receive
