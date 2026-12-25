"""Reverb, Echo, Even out and Warmth in the view Effects."""

import json

import aiohttp
import numpy as np
import pytest
from helpers import FakeSound
from test_app import cards, open_page, running, until
from test_effects import menu, press
from test_recorder import Player
from test_reverb import Exact, jam

from fifthwheel import voice_effects
from fifthwheel.device import DialAt, DialTurn, Pad
from fifthwheel.effects import Effects
from fifthwheel.jam import Jam
from fifthwheel.memory import Saved


def push(effects, *pads):
    for pad in pads:
        effects.handle(Pad(pad, True), 0)
        effects.handle(Pad(pad, False), 0)


@pytest.fixture
def sound():
    return FakeSound()


def test_the_first_press_chooses_and_the_next_ones_turn_it_on_and_off(sound):
    effects = Effects(sound)
    push(effects, 3)
    assert (effects.view()["effect"], effects.words(), sound.take()) == ("Reverb", "", [])
    push(effects, 3)
    assert effects.words() == "Reverb on"
    assert sound.take() == [("reverb", 0.5, 0.5, 0.0, 0.6)]
    push(effects, 4)
    assert effects.words() == "Reverb on" and sound.take() == []
    assert (effects.pads()[3].role, effects.pads()[3].label) == ("Is on", "Reverb")
    push(effects, 3, 3)
    assert sound.take() == [("reverb_off",)]


def test_ready_made_settings_and_the_dials(sound):
    effects = Effects(sound)
    push(effects, 4, 4, 11)
    assert sound.take() == [("echo", 0.7, 1, 0.5), ("echo", 0.9, 3, 0.75)]
    assert effects.view()["curve_name"] == "Galloping"
    assert [n for n, pad in effects.pads().items() if pad.role == "Chosen"] == [11]
    assert [d["text"] for d in effects.view()["dials"]][:5] == [
        "90%", "50%", "3 times", "Three quarters", "",
    ]  # fmt: skip
    effects.handle(DialAt(3, 40), 0)  # only shows where it is
    effects.handle(DialTurn(1, 0), 0)
    assert sound.take() == []
    effects.handle(DialAt(3, 0), 0)
    assert sound.take() == [("echo", 0.9, 1, 0.75)]
    assert effects.view()["curve_name"] == "Your own"
    effects.handle(DialTurn(1, -100), 0)
    assert sound.take() == [("echo", 0.0, 1, 0.75)]
    assert len(effects.view()["dials"]) == 8


def test_every_ready_made_setting_can_be_reached_and_has_its_own_name():
    effects = Effects()
    for pad in (3, 4, 5, 6):
        push(effects, pad)
        ready = effects._effects[pad].ready
        for number, (name, _) in ready.items():
            push(effects, number)
            assert effects.view()["curve_name"] == name


def test_a_dial_does_not_jump_after_another_effect(sound):
    effects = Effects(sound)
    push(effects, 3)
    effects.handle(DialAt(2, 100), 0)
    push(effects, 4, 3)
    before = effects.reverb.amounts
    effects.handle(DialAt(2, 10), 0)
    assert effects.reverb.amounts == before


def test_all_effects_off_is_exactly_the_sound_without_them(tmp_path):
    """Heard and recorded, and with every setting kept."""
    heard, files = [], []
    for name in ("never", "off"):
        player = Player(tmp_path / name)
        exact = Exact(driver=None)
        if name == "off":
            for synth in (player.synth, exact):
                effects = Effects(synth)
                push(effects, 3, 3, 12, 4, 4, 12)
                before = effects.settings()
                push(effects, 7)
                assert effects.settings() == {**before, "all": False}
        heard.append(jam(exact.play, Jam(exact)))
        exact.close()
        player.jam.press_menu(7)
        jam(player.play, player.jam)
        files.append(player.file())
        player.recorder.close()
        player.synth.close()
    assert heard[0].any() and np.array_equal(*heard)
    assert files[0].any() and np.array_equal(*files)


def test_all_effects_on_again_brings_them_back(sound):
    effects = Effects(sound)
    push(effects, 3, 3, 4, 4)
    on = sound.take()
    push(effects, 7)
    assert [name for name, *_ in sound.take()] == ["reverb_off", "echo"]
    assert effects.pads()[3].role == "All are off"
    push(effects, 7)
    assert sound.take() == on
    assert effects.pads()[3].role == "Is on"


def test_what_is_remembered(sound):
    effects, wrong = Effects(), []
    push(effects, 3, 3, 11, 4, 5, 5, 6, 12)
    saved = json.loads(json.dumps(effects.settings()))
    again = Effects(sound)
    again.restore(Saved(saved, wrong))
    assert (again.settings(), wrong) == (saved, [])
    assert sound.take() == [("reverb", 0.6, 0.6, 0.85, 0.5)]
    for bad in ("x", {"on": 1, "dials": {"Music": 2, "Size": True}}, {"dials": 3}):
        fresh = Effects(sound)
        fresh.restore(Saved({"reverb": bad}, wrong))
        assert fresh.settings() == Effects().settings()
    assert sound.take() == [] and "Music" in wrong


def test_what_a_take_gets():
    effects = Effects()
    take = 0.2 * np.sin(np.arange(48000) / 20)
    assert effects.for_voice(120)["even"] == 0
    push(effects, 5, 5, 6, 6, 4, 4, 12)
    chosen = effects.for_voice(120)
    assert chosen == {"even": 0.3, "warm": 0.25, "repeat": 0.8, "times": 4, "delay": 0.5}
    assert len(voice_effects.polish(take, 48000, **chosen)) == 48000 + 4 * 24000
    push(effects, 7)
    assert (
        effects.for_voice(120) == chosen
    )  # it waits for that, and the take is heard as it was sung


async def test_the_page_and_the_lights_and_a_new_start(unused_tcp_port, tmp_path):
    async with (
        running(unused_tcp_port, data=tmp_path) as (app, fake),
        aiohttp.ClientSession() as session,
    ):
        page = await open_page(session, unused_tcp_port)
        press(fake, 14)
        await menu(app, fake, 8)
        press(fake, 3, 3, 11)
        state = await page.settle()
        assert (state["over"]["effect"], state["over"]["curve_name"]) == ("Reverb", "Big hall")
        assert state["effects"] == "Reverb on"
        assert state["dials"][0]["label"] == "Music" and state["dials"][5]["label"] == "Not used"
        await until(lambda: fake.lights == cards(state))
        assert app.jam.playing
        press(fake, 5)
        state = await page.settle()
        assert "only the voice" in state["over"]["path"]
    async with running(unused_tcp_port, data=tmp_path) as (app, _):
        assert app.effects.words() == "Reverb on"
        assert app.effects.reverb.chosen == "Big hall"
