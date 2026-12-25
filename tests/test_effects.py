"""The view Effects and the equaliser in it. No sound is changed here."""

import json

import aiohttp
import pytest
from test_app import DIAL_1_DOWN, DIAL_1_UP, cards, open_page, running, until

from fifthwheel import system
from fifthwheel.audio import EQUALISER, Audio
from fifthwheel.chain import NEEDS
from fifthwheel.device import Click, DialAt, DialTurn, Key, Pad
from fifthwheel.effects import Effects
from fifthwheel.equaliser import (
    BANDS,
    CURVES,
    MOST,
    Equaliser,
    gain_at,
    lowered,
    place_of,
    response,
)
from fifthwheel.memory import Saved


def curve(equaliser, gains):
    for dial, gain in zip(equaliser.dials, gains, strict=True):
        dial.value = place_of(gain)


def test_the_middle_of_a_dial_catches():
    gains = [gain_at(position / 127) for position in range(128)]
    assert gains == sorted(gains)
    assert (gains[0], gains[-1]) == (-MOST, MOST)
    assert gains.count(0) >= 15  # places where it means no change
    assert all(gain_at(place_of(g)) == g for g in gains)


def test_the_dials_turn_their_bands_without_a_jump():
    equaliser = Equaliser()
    equaliser.handle(DialAt(5, 100), 0)  # only shows where it is
    assert equaliser.gains == [0] * 8
    equaliser.handle(DialAt(5, 127), 0)
    for _ in range(30):
        equaliser.handle(DialTurn(1, -1), 0)
    assert equaliser.gains == [-MOST, 0, 0, 0, MOST, 0, 0, 0]
    assert [d["text"] for d in equaliser.dial_view()[:2]] == ["-12", "Flat"]


def test_neighbours_add_up_and_nothing_gets_louder():
    high = [-6] * 7 + [12]  # its top band is wider at a high sample rate
    for gains in ([12] + [0] * 7, [12] * 8, [-12] * 8, [12, -12] * 4, CURVES[10][1], high):
        down = lowered(gains)
        for rate in (44100, 96000, 768000):
            loudest = max(response(gains, hertz, rate) for hertz in range(20, 20000, 23))
            assert loudest - down <= 0.07, (gains, rate)
    assert lowered([12] * 8) > 16  # more than one band
    assert lowered([0] * 8) == lowered([-6] * 8) == 0


def test_ready_made_and_own_curves():
    equaliser = Equaliser()
    equaliser.handle(Pad(10, True), 0)
    assert (equaliser.curve, equaliser.gains, equaliser.on) == ("More bass", CURVES[10][1], False)
    assert [n for n, pad in equaliser.pads().items() if pad.role == "Chosen"] == [10]
    equaliser.handle(DialTurn(1, 5), 0)
    assert equaliser.curve == "Your own"
    mine = equaliser.gains
    equaliser.handle(Pad(16, True), 1)
    equaliser.handle(Pad(16, False), 1.2)  # a tap on an empty one
    assert "Nothing is in My curve 2" in equaliser.message and equaliser.gains == mine
    equaliser.handle(Pad(16, True), 2)
    assert not equaliser.tick(2.4) and equaliser.tick(2.5)
    equaliser.handle(Pad(9, True), 3)
    assert equaliser.gains == [0] * 8
    equaliser.handle(Pad(16, False), 3.1)  # let go of after the save: does nothing more
    assert equaliser.gains == [0] * 8
    equaliser.handle(Pad(16, True), 4)
    equaliser.handle(Pad(16, False), 4.1)
    assert (equaliser.gains, equaliser.curve) == (mine, "My curve 2")


def test_closing_the_view_drops_a_half_done_save():
    effects = Effects()
    effects.handle(Pad(15, True), 0)
    effects.close()
    assert not effects.tick(9) and not effects.equaliser.own


def test_effects_leaves_the_keys_and_the_second_row_to_others():
    effects = Effects()
    assert not any(effects.handle(e, 0) for e in (Key(60, 90), DialAt(16, 9), Click(9, True)))
    assert all(effects.handle(e, 0) for e in (Pad(3, True), Click(1, True), DialAt(8, 9)))


def test_what_is_remembered_and_a_wrong_file():
    effects, wrong = Effects(), []
    effects.handle(Pad(1, True), 0)
    effects.handle(Pad(13, True), 0)
    effects.handle(Pad(15, True), 0)
    effects.tick(1)
    saved = json.loads(json.dumps(effects.settings()))
    again = Effects()
    again.restore(Saved(saved, wrong))
    assert (again.settings(), wrong) == (saved, [])
    for bands in ([0] * 7, [0] * 7 + [13], [0] * 7 + ["1"], [0] * 7 + [True], "flat"):
        fresh = Effects()
        fresh.restore(Saved({"equaliser": {"on": 1, "bands": bands, "own": 3}}, wrong))
        assert fresh.settings() == Effects().settings()
    assert "bands" in wrong


def press(fake, *pads):
    for pad in pads:
        fake.pad(pad)
        fake.pad(pad, down=False)


async def menu(app, fake, pad):
    fake.keys.send_message(DIAL_1_DOWN)
    await until(lambda: app.modes.open)
    press(fake, pad)
    fake.keys.send_message(DIAL_1_UP)
    await until(lambda: not app.modes.open)


async def test_effects_over_a_jam_that_goes_on(unused_tcp_port, tmp_path):
    async with (
        running(unused_tcp_port, data=tmp_path) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        press(fake, 14, 2)
        await menu(app, fake, 7)
        assert app.recorder.on
        await menu(app, fake, 8)
        press(fake, 1, 10)
        state = await page.settle()
        assert (state["mode"], state["over"]["name"]) == ("Jam", "Effects")
        assert (state["over"]["on"], state["over"]["curve_name"]) == (True, "More bass")
        assert state["effects"] == "Equaliser on"
        assert [d["number"] for d in state["dials"]] == [*range(1, 9), 16]
        assert state["dials"][0]["label"] == BANDS[0][0]
        await until(lambda: fake.lights == cards(state))
        assert (fake.lights[1], fake.lights[2]) == ("white", "blue")  # and Tuning
        assert app.jam.playing and app.jam.ringing and app.recorder.on
        app.link.calls = 1
        state = await page.settle()
        assert state["over"] is None and state["mode"] == "Call"
        app.link.calls = 0
    async with running(unused_tcp_port, data=tmp_path) as (app, _):
        assert app.effects.equaliser.on and app.modes.over is None


async def test_a_call_closes_effects_also_when_it_does_not_change_the_mode(unused_tcp_port):
    async with running(unused_tcp_port) as (app, fake):
        app.auto_call = False
        await menu(app, fake, 8)
        app.link.calls = 1
        await until(lambda: app.modes.over is None)
        assert app.modes.current is app.jam
        app.link.calls = 0


@pytest.mark.parametrize("mac", [False, True])
async def test_a_mac_has_only_the_effects_that_need_nothing_from_linux(
    unused_tcp_port, monkeypatch, mac
):
    monkeypatch.setattr(system, "MAC", mac)
    async with running(unused_tcp_port) as (app, _):
        effects = app.effects
        assert app.modes.views == [app.tracks, effects]
        choices = [n for n in range(1, 7) if effects.pads()[n].label]
        assert choices == ([3, 4] if mac else [1, 2, 3, 4, 5, 6])
        assert effects.view()["effect"] == ("Reverb" if mac else "Equaliser")


def test_the_master_switch_keeps_every_setting():
    effects = Effects()
    assert effects.all_on and not effects.active("Equaliser") and effects.words() == ""
    effects.handle(Pad(1, True), 0)
    assert effects.active("Equaliser") and effects.words() == "Equaliser on"
    before = effects.equaliser.settings()
    effects.handle(Pad(7, True), 0)
    effects.handle(Pad(7, False), 0)
    assert not effects.active("Equaliser") and effects.words() == ""
    assert effects.equaliser.settings() == before
    assert (effects.pads()[7].label, effects.pads()[1].label) == ("Off", "On, but all are off")
    saved = json.loads(json.dumps(effects.settings()))
    again = Effects()
    again.restore(Saved(saved, []))
    assert not again.all_on and again.equaliser.on
    again.handle(Pad(1, True), 0)  # only that effect, and the rest stays off
    assert not again.equaliser.on and not again.all_on


async def test_what_cannot_work_is_named_and_the_sound_stays(desktop, unused_tcp_port, monkeypatch):
    """This private audio system has no WirePlumber that knows filters."""
    monkeypatch.setenv("PIPEWIRE_RUNTIME_DIR", desktop.env["PIPEWIRE_RUNTIME_DIR"])
    async with (
        running(unused_tcp_port, Audio(desktop.server)) as (app, _),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, app.display.port)
        app.effects.handle(Pad(1, True), 0)
        await page.shows(lambda state: state["effects"] == "Equaliser does not work")
        assert app.effects.equaliser.state == NEEDS
        assert app.effects.pads()[1].label == "Does not work"
        app.effects.handle(Pad(3, True), 0)  # also while another effect is chosen
        assert app.effects.pads()[1].role == "Does not work"
        app.effects.handle(Pad(1, True), 0)
        assert EQUALISER not in desktop.run("pw-link", "-o", "-i")
        app.effects.handle(Pad(1, True), 0)
        await page.shows(lambda state: state["effects"] == "")


async def test_an_equaliser_that_fails_does_not_stop_the_app(unused_tcp_port, monkeypatch, caplog):
    tries = []

    async def missing(_audio, _device):
        tries.append(1)
        raise OSError("no more processes")

    monkeypatch.setattr("fifthwheel.chain._missing", missing)
    monkeypatch.setattr("fifthwheel.chain.RETRY_SECONDS", 0.2)
    audio = Audio("unix:/nonexistent")
    async with running(unused_tcp_port, audio) as (app, fake):
        app.effects.handle(Pad(1, True), 0)
        states = []
        audio.speakers = ("speakers", ["mono"])
        await until(lambda: states.append(app.effects.words()) or len(tries) > 2)
        await menu(app, fake, 8)  # the app goes on
        assert app.modes.over is app.effects
        failed = states.index("Equaliser does not work")
        assert set(states[failed:]) == {"Equaliser does not work"}  # also during the next tries
    assert caplog.text.count("The equaliser does not work") == 1
