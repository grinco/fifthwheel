"""Opening the page as an app. The browsers and systemd here are stand-ins that write down their
arguments; the last test uses a headless Chrome with a profile of its own."""

import asyncio

import aiohttp
import pytest
from test_extension import Tab, chrome_command, started_chrome

from fifthwheel import window
from fifthwheel.server import FILES, Display

PAGE = "http://127.0.0.1:1234/"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """Only the programs added here can be found. `opened` waits for what they were given."""

    class Desk:
        order = tmp_path / "order"

        def add(self, name, folder="bin", after=""):
            path = tmp_path / folder / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(
                f'#!/bin/sh\nprintf "%s\\n" "$0" "$@" "$XDG_ACTIVATION_TOKEN" > "{self.order}.new"\n'
                f'/bin/mv "{self.order}.new" "{self.order}"\n{after}'
            )
            path.chmod(0o755)
            return str(path)

        async def opened(self):
            for _ in range(250):
                if self.order.exists():
                    return self.order.read_text().splitlines()
                await asyncio.sleep(0.02)
            raise AssertionError("nothing was opened")

    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setattr(window, "FLATPAKS", (tmp_path / "flatpak",))
    for name in window.PASS_ON:
        monkeypatch.delenv(name, raising=False)
    return Desk()


async def test_systemd_starts_chrome_outside_our_service(desk, monkeypatch):
    systemd, chrome = desk.add("systemd-run"), desk.add("google-chrome")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-7")
    window.open_window(PAGE, "may-focus")
    assert await desk.opened() == [
        systemd, "--user", "--collect", "--quiet", "--property=ExitType=cgroup",
        "--setenv=WAYLAND_DISPLAY", "--setenv=XDG_ACTIVATION_TOKEN", "--",
        chrome, f"--app={PAGE}", "may-focus",
    ]  # fmt: skip


async def test_without_systemd_it_starts_the_browser_itself(desk):
    chrome = desk.add("chromium", after="/bin/sleep 5\n")
    started = asyncio.get_running_loop().time()
    window.open_window(PAGE)
    assert await desk.opened() == [chrome, f"--app={PAGE}", ""]
    assert asyncio.get_running_loop().time() - started < 4  # it does not wait for the browser


async def test_a_meeting_opens_in_the_default_browser_and_stays_out_of_the_logs(desk, monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    link = "https://meet.google.com/abc-defg-hij"
    assert not window.open_link(link)
    systemd, browser = desk.add("systemd-run"), desk.add("xdg-open")
    desk.add("google-chrome")
    assert window.open_link(link)
    assert await desk.opened() == [
        systemd, "--user", "--collect", "--quiet", "--property=ExitType=cgroup",
        # systemd logs the description, which is the whole command if there is none.
        "--description=Fifthwheel opens a meeting",
        "--property=StandardOutput=null", "--property=StandardError=null", "--",
        browser, link, "",
    ]  # fmt: skip


def test_which_browser(desk, caplog):
    assert window.browser(PAGE) is None
    window.open_window(PAGE)
    assert "Found no browser" in caplog.text
    other = desk.add("xdg-open")
    assert window.browser(PAGE) == [other, PAGE]
    chromium = desk.add("chromium")
    assert window.browser(PAGE) == [chromium, f"--app={PAGE}"]
    flatpak = desk.add("com.google.Chrome", "flatpak")
    assert window.browser(PAGE) == [flatpak, f"--app={PAGE}"]
    chrome = desk.add("google-chrome")
    assert window.browser(PAGE) == [chrome, f"--app={PAGE}"]


async def test_nothing_the_server_offers_opens_or_quits(unused_tcp_port):
    """A new address must be added here by hand, after a look at what it can do."""
    display = Display(unused_tcp_port, hear=lambda _report: None)
    routes = {(r.method, r.resource.canonical) for r in display.app().router.routes()}
    files = {(method, path) for method in ("GET", "HEAD") for path in FILES}
    assert routes - files == {("GET", "/state"), ("HEAD", "/state"), ("POST", "/hook")}


async def test_chrome_can_install_the_page(tmp_path, unused_tcp_port):
    command = chrome_command(tmp_path)
    if not command:
        pytest.skip("Chrome is not installed")
    chrome = await started_chrome(command, tmp_path)
    display = Display(unused_tcp_port)
    await display.start()
    address = f"http://127.0.0.1:{unused_tcp_port}"
    try:
        async with aiohttp.ClientSession() as web, web.get(address + "/app.webmanifest") as answer:
            assert answer.content_type == "application/manifest+json"
        target = (await chrome.ask("Target.createTarget", url="about:blank"))["targetId"]
        tab = await chrome.ask("Target.attachToTarget", targetId=target, flatten=True)
        await chrome.ask("Page.navigate", tab["sessionId"], url=address)
        page = Tab(chrome, target, tab["sessionId"])
        for _ in range(300):  # Chrome can lose a question about a page that is still loading
            if await page.run("document.readyState") == "complete":
                break
            await asyncio.sleep(0.05)
        found = await chrome.ask("Page.getAppManifest", tab["sessionId"])
        assert found["url"] == address + "/app.webmanifest"
        assert found["errors"] == []
        assert "Fifthwheel" in found["data"]
        errors = await chrome.ask("Page.getInstallabilityErrors", tab["sessionId"])
        assert errors["installabilityErrors"] == []
    finally:
        await chrome.stop()
        await display.stop()
