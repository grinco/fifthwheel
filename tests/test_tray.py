"""The tray icon on a private D-Bus, with a made-up panel. The user's own bus is never used."""

import asyncio
import contextlib

import pytest
from dbus_fast import Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.annotations import DBusStr
from dbus_fast.service import ServiceInterface, dbus_method

from fifthwheel import tray

ITEM = "org.kde.StatusNotifierItem"
MENU = "com.canonical.dbusmenu"


async def until(check):
    for _ in range(250):
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out")


class Panel(ServiceInterface):
    """The part of a panel that knows the icons."""

    def __init__(self):
        super().__init__(tray.WATCHER)
        self.icons = []

    @dbus_method()
    def RegisterStatusNotifierItem(self, name: DBusStr) -> None:
        self.icons.append(name)

    async def start(self, address):
        self.bus = await MessageBus(bus_address=address).connect()
        self.bus.export("/StatusNotifierWatcher", self)
        await self.bus.request_name(tray.WATCHER)
        return self

    async def stop(self):
        self.bus.disconnect()
        # A test may have ended the bus already.
        with contextlib.suppress(EOFError, ConnectionError):
            await self.bus.wait_for_disconnect()

    async def ask(self, member, signature="", *body, interface=ITEM):
        path = tray.MENU_PATH if interface == MENU else tray.ITEM_PATH
        if interface == "org.freedesktop.DBus.Properties":
            path = tray.MENU_PATH if body[0] == MENU else tray.ITEM_PATH
        message = Message(destination=self.icons[-1], path=path, interface=interface,
                          member=member, signature=signature, body=list(body))  # fmt: skip
        reply = await self.bus.call(message)
        assert reply.message_type is MessageType.METHOD_RETURN, reply.body
        return reply.body

    async def properties(self, interface):
        (found,) = await self.ask(
            "GetAll", "s", interface, interface="org.freedesktop.DBus.Properties"
        )
        return {name: variant.value for name, variant in found.items()}


class Icon:
    def __init__(self):
        self.connected, self.quits, self.opened = False, 0, []
        self.task = asyncio.create_task(tray.show_icon(1234, lambda: self.connected, self.quit))

    def quit(self):
        self.quits += 1


@pytest.fixture
async def icon(bus, monkeypatch):
    monkeypatch.setattr(tray, "LOOK_SECONDS", 0.02)
    icon = Icon()
    monkeypatch.setattr(tray, "open_window", lambda *args: icon.opened.append(args))
    yield icon
    icon.task.cancel()
    await asyncio.gather(icon.task, return_exceptions=True)


@pytest.fixture
async def panel(bus, icon):
    panel = await Panel().start(bus.address)
    await until(lambda: panel.icons)
    yield panel
    await panel.stop()


async def test_a_click_opens_the_page(panel, icon):
    await panel.ask("ProvideXdgActivationToken", "s", "may-focus")
    await panel.ask("Activate", "ii", 5, 5)
    await panel.ask("Activate", "ii", 5, 5)
    page = "http://127.0.0.1:1234/"
    assert icon.opened == [(page, "may-focus"), (page, "")]  # a token is good for one window
    assert icon.quits == 0


async def test_what_the_panel_shows(panel, icon):
    shown = await panel.properties(ITEM)
    assert shown["Status"] == "Active"
    assert shown["ItemIsMenu"] is False
    assert shown["Menu"] == tray.MENU_PATH
    assert [(w, h, len(data)) for w, h, data in shown["IconPixmap"]] == [
        (22, 22, 22 * 22 * 4),
        (44, 44, 44 * 44 * 4),
    ]
    assert tuple(shown["ToolTip"][2:]) == ("Fifthwheel", "MiniLab not connected")


async def test_the_tooltip_follows_the_minilab(panel, icon):
    heard = []
    panel.bus.add_message_handler(lambda m: heard.append(m.member))
    await panel.bus.call(Message(
        destination="org.freedesktop.DBus", path="/org/freedesktop/DBus", member="AddMatch",
        interface="org.freedesktop.DBus", signature="s", body=[f"interface='{ITEM}'"],
    ))  # fmt: skip
    icon.connected = True
    await until(lambda: "NewToolTip" in heard)
    assert (await panel.properties(ITEM))["ToolTip"][3] == "MiniLab connected"


async def test_the_menu_opens_and_quits(panel, icon):
    _, (root, _, children) = await panel.ask("GetLayout", "iias", 0, -1, [], interface=MENU)
    items = {v.value[1]["label"].value: v.value[0] for v in children}
    assert root == 0
    assert list(items) == ["Open Fifthwheel", "Quit Fifthwheel"]
    (listed,) = await panel.ask("GetGroupProperties", "aias", [1, 2], [], interface=MENU)
    assert [p["label"].value for _, p in listed] == list(items)
    assert await panel.ask("AboutToShow", "i", 0, interface=MENU) == [False]

    async def event(label, what):
        body = (items[label], what, Variant("s", ""), 0)
        await panel.ask("Event", "isvu", *body, interface=MENU)

    await event("Quit Fifthwheel", "hovered")
    assert (len(icon.opened), icon.quits) == (0, 0)
    await event("Open Fifthwheel", "clicked")
    assert (len(icon.opened), icon.quits) == (1, 0)
    clicked = [[items["Quit Fifthwheel"], "clicked", Variant("s", ""), 0]]
    await panel.ask("EventGroup", "a(isvu)", clicked, interface=MENU)
    assert (len(icon.opened), icon.quits) == (1, 1)


async def test_it_waits_for_a_panel_and_returns_after_a_restart(bus, icon, caplog):
    caplog.set_level("INFO")
    await until(lambda: "No icon in the tray yet" in caplog.text)
    for _ in range(2):
        panel = await Panel().start(bus.address)
        await until(lambda panel=panel: panel.icons)
        assert (await panel.properties(ITEM))["Id"] == "fifthwheel"
        await panel.stop()
    assert len(caplog.records) == 1
    assert not icon.task.done()


async def test_the_end_of_the_bus_only_ends_the_icon(bus, panel, icon, caplog):
    bus.kill()
    await asyncio.wait_for(icon.task, 5)  # no exception
    assert caplog.text.count("No icon in the tray") == 1


@pytest.mark.parametrize("address", [None, "unix:path=/nonexistent", "nonsense"])
async def test_without_a_bus_it_says_so_and_ends(monkeypatch, caplog, address):
    caplog.set_level("INFO")
    if address:
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    else:
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS")
    await asyncio.wait_for(tray.show_icon(1234, lambda: False, lambda: None), 5)
    assert [r.message.split(":")[0] for r in caplog.records] == ["No icon in the tray"]


async def test_without_its_pictures_it_says_so_and_ends(monkeypatch, caplog, tmp_path):
    monkeypatch.setattr(tray, "STATIC", tmp_path)
    await asyncio.wait_for(tray.show_icon(1234, lambda: False, lambda: None), 5)
    assert [r.message.split(":")[0] for r in caplog.records] == ["No icon in the tray"]
