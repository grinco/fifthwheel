"""The icon in the tray, on Linux: a StatusNotifierItem and its menu, over D-Bus.

Only programs of the same user can reach it here. Neither the page nor the network can.
"""

import asyncio
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from dbus_fast import Message, MessageFlag, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.annotations import (
    DBusBool,
    DBusInt32,
    DBusObjectPath,
    DBusSignature,
    DBusStr,
    DBusUInt32,
    DBusVariant,
)
from dbus_fast.constants import PropertyAccess
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property, dbus_signal

from .window import open_window

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
WATCHER = "org.kde.StatusNotifierWatcher"  # the name on every desktop, not only KDE
ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
CONNECT_SECONDS = 5.0
LOOK_SECONDS = 2.0  # between two looks at whether the MiniLab is connected
OPEN, QUIT = 1, 2
LABELS = {OPEN: "Open Fifthwheel", QUIT: "Quit Fifthwheel"}

Pixmaps = Annotated[list[list[Any]], DBusSignature("a(iiay)")]
ToolTip = Annotated[list[Any], DBusSignature("(sa(iiay)ss)")]
Layout = Annotated[list[Any], DBusSignature("u(ia{sv}av)")]
Ids = Annotated[list[int], DBusSignature("ai")]
Names = Annotated[list[str], DBusSignature("as")]
ItemProperties = Annotated[list[list[Any]], DBusSignature("a(ia{sv})")]
Events = Annotated[list[list[Any]], DBusSignature("a(isvu)")]
TwoIds = Annotated[list[list[int]], DBusSignature("aiai")]
READ = PropertyAccess.READ


class Item(ServiceInterface):
    def __init__(self, open_page: Callable[[str], None]) -> None:
        super().__init__("org.kde.StatusNotifierItem")
        self.connected = False
        self._open_page = open_page
        self._token = ""
        self._pixmaps = [
            [size, size, (STATIC / f"tray-{size}.argb").read_bytes()] for size in (22, 44)
        ]

    @dbus_method()
    def Activate(self, _x: DBusInt32, _y: DBusInt32) -> None:
        self.open()

    @dbus_method()
    def SecondaryActivate(self, _x: DBusInt32, _y: DBusInt32) -> None:
        pass

    @dbus_method()
    def ContextMenu(self, _x: DBusInt32, _y: DBusInt32) -> None:
        pass  # the panel draws the menu itself

    @dbus_method()
    def Scroll(self, _delta: DBusInt32, _orientation: DBusStr) -> None:
        pass

    @dbus_method()
    def ProvideXdgActivationToken(self, token: DBusStr) -> None:
        """Plasma sends this just before a click, so that the new window may take the focus."""
        self._token = token

    def open(self) -> None:
        token, self._token = self._token, ""  # each is good for one window
        self._open_page(token)

    @dbus_property(READ)
    def Category(self) -> DBusStr:
        return "ApplicationStatus"

    @dbus_property(READ)
    def Id(self) -> DBusStr:
        return "fifthwheel"

    @dbus_property(READ)
    def Title(self) -> DBusStr:
        return "Fifthwheel"

    @dbus_property(READ)
    def Status(self) -> DBusStr:
        return "Active"

    @dbus_property(READ)
    def IconName(self) -> DBusStr:
        return ""

    @dbus_property(READ)
    def IconPixmap(self) -> Pixmaps:
        return self._pixmaps

    @dbus_property(READ)
    def ToolTip(self) -> ToolTip:
        state = "connected" if self.connected else "not connected"
        return ["", [], "Fifthwheel", f"MiniLab {state}"]

    @dbus_property(READ)
    def ItemIsMenu(self) -> DBusBool:
        return False  # so a left click opens the page and not the menu

    @dbus_property(READ)
    def Menu(self) -> DBusObjectPath:
        return MENU_PATH

    @dbus_signal()
    def NewToolTip(self) -> None:
        pass


class Menu(ServiceInterface):
    def __init__(self, actions: dict[int, Callable[[], object]]) -> None:
        super().__init__("com.canonical.dbusmenu")
        self._actions = actions

    @dbus_property(READ)
    def Version(self) -> DBusUInt32:
        return 3

    @dbus_property(READ)
    def TextDirection(self) -> DBusStr:
        return "ltr"

    @dbus_property(READ)
    def Status(self) -> DBusStr:
        return "normal"

    @dbus_property(READ)
    def IconThemePath(self) -> Names:
        return []

    @dbus_method()
    def GetLayout(self, parent: DBusInt32, _depth: DBusInt32, _names: Names) -> Layout:
        items = [Variant("(ia{sv}av)", [n, _properties(n), []]) for n in LABELS]
        return [1, [parent, _properties(parent), [] if parent in LABELS else items]]

    @dbus_method()
    def GetGroupProperties(self, ids: Ids, _names: Names) -> ItemProperties:
        return [[n, _properties(n)] for n in ids or [0, *LABELS]]

    @dbus_method()
    def GetProperty(self, number: DBusInt32, name: DBusStr) -> DBusVariant:
        return _properties(number).get(name, Variant("s", ""))

    @dbus_method()
    def Event(
        self, number: DBusInt32, event: DBusStr, _data: DBusVariant, _time: DBusUInt32
    ) -> None:
        self._happened(number, event)

    @dbus_method()
    def EventGroup(self, events: Events) -> Ids:
        for number, event, _data, _time in events:
            self._happened(number, event)
        return []

    @dbus_method()
    def AboutToShow(self, _number: DBusInt32) -> DBusBool:
        return False  # the menu never changes

    @dbus_method()
    def AboutToShowGroup(self, _ids: Ids) -> TwoIds:
        return [[], []]

    def _happened(self, number: int, event: str) -> None:
        if event == "clicked" and number in self._actions:
            self._actions[number]()


def _properties(number: int) -> dict[str, Variant]:
    if number in LABELS:
        return {"label": Variant("s", LABELS[number])}
    return {"children-display": Variant("s", "submenu")}


async def show_icon(port: int, connected: Callable[[], bool], quit: Callable[[], object]) -> None:
    """Runs until it is cancelled. Without a tray Fifthwheel goes on without the icon."""
    # Only this address: the library would otherwise look for a bus in other places.
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    if not address:
        log.info("No icon in the tray: there is no D-Bus session")
        return
    try:
        item = Item(lambda token: open_window(f"http://127.0.0.1:{port}/", token))
        bus = MessageBus(bus_address=address)
        try:
            await asyncio.wait_for(bus.connect(), CONNECT_SECONDS)
            bus.export(ITEM_PATH, item)
            bus.export(MENU_PATH, Menu({OPEN: item.open, QUIT: quit}))
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(_stay_in_the_tray(bus))
                tasks.create_task(_watch_minilab(item, connected))
                await bus.wait_for_disconnect()  # type: ignore[no-untyped-call]
                raise ConnectionError("the D-Bus session ended")
        finally:
            bus.disconnect()
    except Exception as error:  # noqa: BLE001 - whatever it is, the player plays on
        reason = error.exceptions[0] if isinstance(error, ExceptionGroup) else error
        log.warning("No icon in the tray: %r", reason)


async def _stay_in_the_tray(bus: MessageBus) -> None:
    """Asks for a place in the tray now, and each time a tray appears: after login or a restart."""
    appeared = asyncio.Event()

    def hear(message: Message) -> None:
        if message.member == "NameOwnerChanged" and message.body[0] == WATCHER and message.body[2]:
            appeared.set()

    bus.add_message_handler(hear)
    rule = f"type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',arg0='{WATCHER}'"
    await _call(bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "AddMatch", rule)
    while True:
        refusal = await _call(
            bus, WATCHER, "/StatusNotifierWatcher", "RegisterStatusNotifierItem", bus.unique_name
        )
        if refusal:
            log.info("No icon in the tray yet, it comes when there is a tray: %s", refusal)
        await appeared.wait()
        appeared.clear()


async def _call(bus: MessageBus, name: str, path: str, member: str, text: str | None) -> str | None:
    """Returns what went wrong. Never starts the program that it asks."""
    reply = await bus.call(
        Message(
            destination=name, path=path, interface=name, member=member,
            signature="s", body=[text], flags=MessageFlag.NO_AUTOSTART,
        )
    )  # fmt: skip
    if reply and reply.message_type is MessageType.ERROR:
        return str(reply.body[0] if reply.body else reply.error_name)
    return None


async def _watch_minilab(item: Item, connected: Callable[[], bool]) -> None:
    while True:
        if connected() != item.connected:
            item.connected = not item.connected
            item.NewToolTip()
        await asyncio.sleep(LOOK_SECONDS)
