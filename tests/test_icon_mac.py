"""The app's side of the icon in a Mac's menu bar, with a made-up helper, so also on Linux.
The real one is in test_mac.py."""

import asyncio
import os
import sys
from functools import partial

import pytest

from fifthwheel import icon_mac, sound, system
from fifthwheel.app import Fifthwheel, serve

START = "import os, sys, time\nlog = open(sys.argv[1], 'a', buffering=1)\n"
HEARS = "for line in sys.stdin: log.write(line)\nlog.write('ended\\n')\n"


async def until(check):
    for _ in range(250):
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out")


@pytest.fixture
def helper(tmp_path, monkeypatch):
    """Gives the helper a made-up program, and returns what that has written down."""
    log = tmp_path / "log"
    log.touch()

    def use(code):
        monkeypatch.setattr(icon_mac, "HELPER", (sys.executable, "-c", START + code, str(log)))
        return log.read_text

    monkeypatch.setattr(icon_mac, "LOOK_SECONDS", 0.02)
    monkeypatch.setattr(icon_mac, "END_SECONDS", 0.5)
    return use


async def test_it_opens_quits_and_tells_about_the_minilab(helper, monkeypatch):
    heard = helper("print('open', flush=True)\nprint('quit', flush=True)\n" + HEARS)
    opened, quits, minilab = [], [], []
    monkeypatch.setattr(icon_mac, "open_window", opened.append)
    task = asyncio.create_task(
        icon_mac.show_icon(1234, lambda: bool(minilab), lambda: quits.append(1))
    )
    await until(lambda: quits and heard())
    assert opened == ["http://127.0.0.1:1234/"]
    minilab.append("plugged in")
    await until(lambda: "\nconnected" in heard())
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert heard() == "not connected\nconnected\nended\n"


async def test_a_helper_that_hangs_is_ended(helper):
    heard = helper("log.write(f'{os.getpid()}\\n')\ntime.sleep(60)")
    task = asyncio.create_task(icon_mac.show_icon(1234, lambda: False, lambda: None))
    await until(heard)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    def gone():
        try:
            os.kill(int(heard()), 0)
        except ProcessLookupError:
            return True

    await until(gone)


async def test_quit_in_the_menu_stops_the_app(helper, monkeypatch, tmp_path, unused_tcp_port):
    helper("print('quit', flush=True)\n" + HEARS)
    program = started(monkeypatch, tmp_path, unused_tcp_port)
    await asyncio.wait_for(program, 10)
    assert program.exception() is None


@pytest.mark.parametrize("command", [("/no/such/program",), (sys.executable, "-c", "")])
async def test_without_the_icon_the_app_runs_on(
    command, monkeypatch, tmp_path, unused_tcp_port, caplog
):
    monkeypatch.setattr(icon_mac, "HELPER", command)
    program = started(monkeypatch, tmp_path, unused_tcp_port)
    await until(lambda: "No icon in the menu bar" in caplog.text)
    await asyncio.sleep(0.2)
    assert not program.done()
    assert caplog.text.count("No icon in the menu bar") == 1
    program.cancel()
    await asyncio.gather(program, return_exceptions=True)


def started(monkeypatch, tmp_path, port, minilab="No such MiniLab"):
    """The app as on a Mac, but silent, and without the real MiniLab, microphone or notification."""
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")

    async def quiet(_call): ...

    monkeypatch.setattr("fifthwheel.app.watch_camera", quiet)
    monkeypatch.setattr(system, "MAC", True)
    monkeypatch.setattr(sound, "Synth", partial(sound.Synth, driver=None))
    monkeypatch.setattr("fifthwheel.app.desktop_audio", lambda _apps: None)
    made_up = partial(Fifthwheel, device_name=minilab, data=tmp_path)
    monkeypatch.setattr("fifthwheel.app.Fifthwheel", made_up)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return asyncio.create_task(serve(port))
