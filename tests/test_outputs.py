"""Dial 1 in Call, against a made-up `pactl`. No real or private audio system is used."""

import json
import os
import shutil
import sys
from pathlib import Path

import aiohttp
import pytest
from test_app import DIAL_1_DOWN, DIAL_1_UP, open_page, running, until

from fifthwheel import audio as audio_module
from fifthwheel import system
from fifthwheel.audio import SPEAKERS, Audio, Outputs, Target
from fifthwheel.device import DialAt, DialTurn
from fifthwheel.meet import ORIGIN
from fifthwheel.meeting import WARN
from fifthwheel.mixer import Mixer
from fifthwheel.modes import HOLD_SECONDS, Modes
from fifthwheel.outputs import REST_SECONDS, TURN_TICKS, OutputChoice

STEP = [0xB0, 112, 64 + TURN_TICKS]  # dial 1, one device further


def sink(index, name, percent=50, real=True, ports=None):
    return {
        "index": index, "name": name, "description": f"The {name}", "mute": False,
        "volume": {"front-left": {"value": round(65536 * percent / 100)}},
        "properties": {"device.id": "1"} if real else {}, "ports": ports or [], "active_port": ports and ports[0]["name"],
    }  # fmt: skip


def stream(index, on, app="some app", **properties):
    return {
        "index": index, "client": "1", "sink": on, "mute": False,
        "volume": {"front-left": {"value": 65536}},
        "properties": {"application.name": app, **properties},
    }  # fmt: skip


HDMI = [{"name": "hdmi", "availability": "not available"}]
JACK = [{"name": "jack", "availability": "availability unknown"}]


class Desk:
    def __init__(self, folder):
        self.folder = folder
        shutil.copy(Path(__file__).with_name("fake_pactl.py"), folder / "fake_pactl.py")
        script = folder / "pactl"
        script.write_text(
            f"#!/bin/sh\nexec '{sys.executable}' -S '{folder}/fake_pactl.py' \"$@\"\n"
        )
        script.chmod(0o755)
        self.state = {
            "info": {"default_sink_name": "speakers", "default_source_name": "mic"},
            "list": {
                "sinks": [
                    sink(1, "speakers", 30, ports=JACK), sink(2, "screen", ports=HDMI),
                    sink(3, "virtual", real=False), sink(4, "headset", 80), sink(5, "dock", 60),
                ],
                "sources": [{**sink(9, "mic"), "monitor_source": ""}],
                "source_outputs": [], "sink_inputs": [], "clients": [],
            },
            "ignores": [],  # devices that never become the default
            "refuses": [],  # devices that give an error instead
            "loses": 0,  # so many moves are reported as done and are not
            "taken_over": ["", ""],  # when another device becomes the default, and which
            "put_there": [],  # streams that do not follow the default
            "stuck": [],  # streams that cannot be moved
            "volumes": False,  # whether the volume of a stream may be changed
        }  # fmt: skip
        self.save()

    def save(self):
        new = self.folder / "new"
        new.write_text(json.dumps(self.state))
        new.replace(self.folder / "state.json")

    def play(self, *streams, put_there=(), stuck=()):
        self.state["list"]["sink_inputs"] = list(streams)
        self.state["put_there"], self.state["stuck"] = list(put_there), list(stuck)
        self.save()

    def now(self):
        return json.loads((self.folder / "state.json").read_text())

    def default(self):
        return self.now()["info"]["default_sink_name"]

    def places(self):
        return {s["index"]: s["sink"] for s in self.now()["list"]["sink_inputs"]}

    def commands(self):
        file = self.folder / "commands"
        return file.read_text().splitlines() if file.exists() else []


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setattr(audio_module, "LOOK_SECONDS", 0.01)
    desk = Desk(tmp_path)
    assert shutil.which("pactl") == str(tmp_path / "pactl")  # never the real one
    return desk


# What pactl is asked


async def test_only_real_devices_with_something_plugged_in(desk):
    audio = Audio()
    await audio.read()
    assert [d.id for d in audio.outputs.devices] == ["speakers", "headset", "dock"]
    assert audio.outputs.current.id == "speakers"


async def test_what_plays_moves_along_and_nothing_else_changes(desk):
    own = {"application.process.id": str(os.getpid())}
    desk.play(
        stream(10, 1), stream(11, 1), stream(12, 5), stream(13, 1, "Fifthwheel", **own),
        stream(14, 1, **{"node.dont-reconnect": "true"}),
        put_there=[11, 12, 14],
    )  # fmt: skip
    assert await Audio().use_output("headset") == ""
    assert desk.places() == {10: 4, 11: 4, 12: 5, 13: 4, 14: 1}
    # No volume, no mute, no microphone, and only the one stream that did not follow by itself.
    assert desk.commands() == ["set-default-sink headset", "move-sink-input 11 headset"]


async def test_a_stream_that_stays_behind_is_reported(desk, caplog):
    desk.play(stream(10, 1), put_there=[10], stuck=[10])
    assert "some sound stayed" in await Audio().use_output("headset")
    assert desk.default() == "headset"
    assert "1 stream(s) did not move" in caplog.text


async def test_a_refused_switch_leaves_the_old_device(desk):
    desk.state["ignores"] = ["headset"]
    desk.play(stream(10, 1), put_there=[10])
    assert "could not be changed" in await Audio().use_output("headset")
    assert (desk.default(), desk.places()) == ("speakers", {10: 1})
    assert desk.commands() == ["set-default-sink headset", "set-default-sink speakers"]


@pytest.mark.parametrize("when", ["before the move", "after the move"])
async def test_streams_come_back_when_the_switch_is_given_up(desk, when, caplog):
    """Another device takes over, just when the stream that did not follow is moved."""
    desk.state["taken_over"] = [when, "dock"]
    desk.play(stream(10, 1), stream(11, 1), stream(12, 5), put_there=[11, 12])
    assert await Audio().use_output("headset") == "The sound device could not be changed."
    assert (desk.default(), desk.places()) == ("speakers", {10: 1, 11: 1, 12: 5})
    back = ["move-sink-input 11 speakers"] if when == "before the move" else []
    assert desk.commands() == [
        "set-default-sink headset", "move-sink-input 11 headset", "set-default-sink speakers", *back,
    ]  # fmt: skip
    assert desk.now()["put_there"] == [12]
    assert "The headset did not take over, so the device before was set back" in caplog.text


async def test_a_lost_move_is_asked_for_again(desk):
    desk.state["loses"] = 2
    desk.play(stream(10, 1), put_there=[10])
    assert await Audio().use_output("headset") == ""
    assert desk.places() == {10: 4}
    assert desk.commands().count("move-sink-input 10 headset") == 3


async def test_a_lost_move_back_is_asked_for_again(desk):
    desk.state["taken_over"] = ["before the move", "dock"]
    desk.play(stream(10, 1), put_there=[10])
    audio, ask = Audio(), Audio()._pactl

    async def lose_the_first(*command):
        if command == ("set-default-sink", "speakers"):
            desk.state = desk.now()
            desk.state["loses"] = 1
            desk.save()
        return await ask(*command)

    audio._pactl = lose_the_first
    assert await audio.use_output("headset") == "The sound device could not be changed."
    assert (desk.default(), desk.places()) == ("speakers", {10: 1})
    assert desk.commands().count("move-sink-input 10 speakers") == 2


async def test_the_page_says_so_when_sound_does_not_come_back(desk, caplog):
    desk.state["taken_over"] = ["before the move", "dock"]
    desk.play(stream(10, 1), put_there=[10])
    audio, ask = Audio(), Audio()._pactl

    async def refuse_the_way_back(*command):
        return None if command[::2] == ("move-sink-input", "speakers") else await ask(*command)

    audio._pactl = refuse_the_way_back
    problem = await audio.use_output("headset")
    assert problem == "The sound device could not be changed, but some sound stayed on The headset."
    assert "1 stream(s) stayed on it" in caplog.text


async def test_the_page_says_so_when_going_back_fails_too(desk, caplog):
    desk.state["taken_over"], desk.state["refuses"] = ["after the move", "dock"], ["speakers"]
    desk.play(stream(10, 1), put_there=[10])
    problem = await Audio().use_output("headset")
    assert problem == "The switch failed, and so did going back. The list shows what is in use."
    assert desk.default() == "dock"
    assert "could not be set back" in caplog.text


async def test_a_refusal_changes_nothing(desk, caplog):
    desk.state["refuses"] = ["headset"]
    desk.save()
    assert "could not be changed" in await Audio().use_output("headset")
    assert desk.commands() == ["set-default-sink headset"]
    assert "to The headset was refused" in caplog.text


async def test_the_log_has_one_line_for_a_switch(desk, caplog):
    caplog.set_level("INFO", logger="fifthwheel")
    await Audio().use_output("headset")
    assert caplog.messages == ["The sound device is now The headset"]
    await Audio().use_output("unplugged")
    assert caplog.messages[1:] == [
        "The chosen sound device is not there now, so nothing was changed"
    ]


@pytest.mark.parametrize("name", ["unplugged", "screen", "virtual"])
async def test_a_device_that_is_not_there_is_never_asked_for(desk, name):
    assert "not there" in await Audio().use_output(name)
    assert desk.commands() == []


async def test_a_silent_audio_system_changes_nothing(desk, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    assert "not there" in await Audio().use_output("headset")


# The dial


def device(name, level=0.5):
    return Target("sink", name, level, False, f"The {name}")


def there(current, *names):
    return Outputs(device(current), [device(n) for n in names])


@pytest.fixture
def output(monkeypatch):
    monkeypatch.setattr(system, "MAC", False)
    output = OutputChoice()
    output.update(there("a", "a", "b", "c"))
    return output


def test_passing_over_a_device_does_not_switch_to_it(output):
    output.turn(TURN_TICKS - 1, 0)
    assert output.choice is None
    output.turn(1, 0)
    assert (output.choice, output.due(REST_SECONDS - 0.01)) == ("b", None)
    output.turn(TURN_TICKS, 0.4)
    assert output.due(0.4 + REST_SECONDS - 0.01) is None
    assert output.due(0.4 + REST_SECONDS) == "c"
    assert output.due(9) is None  # one switch at a time
    output.finish("")


def test_turning_back_switches_nothing(output):
    output.turn(TURN_TICKS, 0)
    output.turn(-TURN_TICKS, 0.1)
    assert output.due(5) is None
    assert output.choice is None


def test_the_choice_goes_by_name_when_the_list_changes(output):
    output.turn(TURN_TICKS, 0)
    output.update(there("a", "new", "a", "c", "b"))
    assert output.due(1) == "b"


def test_a_chosen_device_that_disappears_is_not_switched_to(output):
    output.turn(TURN_TICKS, 0)
    output.update(there("a", "a", "c"))
    assert output.due(1) is None
    assert output.view()["message"] == "The b is gone. The sound did not move to it."


def test_one_missed_answer_keeps_the_choice(output):
    output.turn(TURN_TICKS, 0)
    output.update(None)
    output.update(there("a", "a", "b"))
    assert output.due(1) == "b"


def test_leaving_call_before_the_dial_rests_switches_nothing(output):
    output.turn(TURN_TICKS, 0)
    output.stop()
    assert output.due(1) is None


def test_turning_on_during_a_switch_starts_from_the_new_device(output):
    output.turn(TURN_TICKS, 0)
    assert output.due(1) == "b"
    output.turn(TURN_TICKS, 1.1)
    assert output.choice == "c"
    assert output.due(2) is None
    output.update(there("b", "a", "b", "c"))
    output.finish("")
    assert output.due(2) == "c"


@pytest.mark.parametrize(("ticks", "first"), [(TURN_TICKS, "a"), (-TURN_TICKS, "c")])
def test_from_a_device_that_is_not_in_the_list(output, ticks, first):
    output.update(there("virtual", "a", "b", "c"))
    assert output.view()["text"] == "In use now: The virtual, volume 50%"
    output.turn(ticks, 0)
    assert output.due(1) == first


def test_a_mac_says_it_is_not_there(monkeypatch):
    monkeypatch.setattr(system, "MAC", True)
    assert "not available on a Mac" in OutputChoice().view()["text"]


def test_a_turn_of_dial_10_is_not_given_to_the_new_device():
    class Own:
        muted = False

    mixer = Mixer(Own())
    empty = {number: [] for number in mixer.channels}
    mixer.update({**empty, SPEAKERS: [device("a", 0.9)]})
    mixer.handle(DialAt(10, 60), 0)
    mixer.handle(DialAt(10, 61), 0)
    assert mixer.pending
    mixer.update({**empty, SPEAKERS: [device("b", 0.2)]})
    assert mixer.pending == {}
    assert mixer.channels[SPEAKERS].dial.number == 20


# The whole app


@pytest.fixture(autouse=True)
def no_desktop_notifications(monkeypatch):
    async def quiet(_call): ...

    monkeypatch.setattr("fifthwheel.app.watch_camera", quiet)


def devices(state):
    return [(d["name"], d["volume"], d["state"]) for d in state["view"]["output"]["devices"]]


def in_use(name):
    """For `Page.shows`: Call mode is on the page, with this device in use."""
    return lambda state: (
        state["mode"] == "Call"
        and (name, "In use") in [(found, now) for found, _, now in devices(state)]
    )


async def test_dial_1_in_the_running_app(desk, unused_tcp_port):
    desk.play(stream(10, 1))
    async with (
        running(unused_tcp_port, Audio()) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        await until(lambda: app.audio.outputs)
        page = await open_page(session, app.display.port)
        key = app.jam.settings()
        fake.keys.send_message(STEP)  # in Jam it turns the wheel, and only that
        await until(lambda: app.jam.settings() != key)
        assert app.call.output.choice is None
        app.modes.change(app.call)
        await page.shows(in_use("The speakers"))
        assert devices(page.state) == [
            ("The speakers", "30%", "In use"),
            ("The headset", "80%", ""),
            ("The dock", "60%", ""),
        ]
        fake.keys.send_message(STEP)
        await until(lambda: app.call.output.choice == "headset")
        assert desk.commands() == []
        await until(lambda: desk.places() == {10: 4})
        await until(lambda: app.mixer.channels[SPEAKERS].dial.number == 80)  # dial 10 follows
        await page.shows(in_use("The headset"))
        assert devices(page.state)[1] == ("The headset", "80%", "In use")
        assert desk.commands() == ["set-default-sink headset"]

        # Turned while pressed: a device, never the menu. Held still: the menu.
        fake.keys.send_message(DIAL_1_DOWN)
        fake.keys.send_message(STEP)
        await until(lambda: desk.default() == "dock")
        assert not app.modes.open
        fake.keys.send_message(DIAL_1_UP)
        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        fake.keys.send_message([0xB0, 112, 64 - TURN_TICKS])
        fake.keys.send_message(DIAL_1_UP)
        await until(lambda: not app.modes.open)
        assert app.call.output.choice is None


async def test_dials_1_2_and_3_together_in_a_call(desk, unused_tcp_port):
    async with (
        running(unused_tcp_port, Audio()) as (app, fake),
        aiohttp.ClientSession() as session,
        session.ws_connect(f"http://127.0.0.1:{unused_tcp_port}/extension", origin=ORIGIN) as meet,
    ):
        page = await open_page(session, app.display.port)
        await until(lambda: app.audio.outputs)
        await meet.send_json({"calls": [{"mic": "off", "camera": "off", "hand": "off"}]})
        await until(lambda: app.modes.current is app.call and app.call.timer.running)
        for position in (10, 40, 60):  # dials 2 and 3, with one step of dial 1 in between
            fake.keys.send_message([0xB0, 74, position])
            fake.keys.send_message([0xB0, 71, position])
            if position == 40:
                fake.keys.send_message(STEP)
        await until(lambda: desk.default() == "headset")
        await page.shows(in_use("The headset"))
        view = page.state["view"]
        assert [d["number"] for d in view["meeting"]["dials"]] == [2, 3]
        assert app.call.timer.minutes > 0
        assert app.call.timer.warn.number > WARN
        assert desk.commands() == ["set-default-sink headset"]


async def test_music_stays_turned_down_when_the_device_changes(desk, unused_tcp_port, monkeypatch):
    monkeypatch.setattr("fifthwheel.quiet.GRACE_SECONDS", 0.5)
    desk.state["volumes"] = True
    desk.play(stream(10, 1, "Spotify"), stream(11, 1, "Spotify"), put_there=[11])
    full, low = 65536, round(65536 * 0.2)

    def volumes():
        streams = desk.now()["list"]["sink_inputs"]
        return [s["volume"]["front-left"]["value"] for s in streams]

    async with (
        running(unused_tcp_port, Audio()) as (app, fake),
        aiohttp.ClientSession() as session,
        session.ws_connect(f"http://127.0.0.1:{unused_tcp_port}/extension", origin=ORIGIN) as meet,
    ):
        await until(lambda: app.audio.outputs)
        await meet.send_json({"calls": [{"mic": "off", "camera": "off", "hand": "off"}]})
        await until(lambda: volumes() == [low, low])
        fake.keys.send_message(STEP)
        await until(lambda: desk.places() == {10: 4, 11: 4})
        await until(lambda: app.call.output.switching is None)
        assert volumes() == [low, low]
        assert app.view()["quiet"] == "Turned down for the call: Spotify."
        await meet.send_json({"calls": []})
        await until(lambda: volumes() == [full, full])
        changes = [c for c in desk.commands() if "volume" in c]
        assert len(changes) == 4  # each stream once down and once up


def test_turning_never_opens_the_menu(tmp_path):
    from fifthwheel.call import Call

    class Own:
        muted = False

    call = Call(Mixer(Own()), data=tmp_path)
    modes = Modes([call])
    for step in range(20):
        modes.handle(DialTurn(1, 1), step * HOLD_SECONDS)
        assert not modes.open
