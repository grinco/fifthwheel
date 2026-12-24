import random

import pytest

from fifthwheel.audio import CHROME, GAMES, MIC, OTHERS, SPEAKERS, SPOTIFY, Target
from fifthwheel.device import LIGHT_VALUES, Click, DialAt, DialTurn, Key, Pad, decode
from fifthwheel.mixer import Mixer


class Own:
    muted = False

    def toggle_mute(self):
        self.muted = not self.muted


def snapshot(**changes):
    found = {n: [] for n in range(MIC, OTHERS + 1)}
    found[MIC] = [Target("source", "mic", 0.8, False)]
    found[SPEAKERS] = [Target("sink", "speakers", 0.5, False)]
    found[SPOTIFY] = [Target("sink-input", "7", 1.0, False)]
    return {**found, **{globals()[k]: v for k, v in changes.items()}}


@pytest.fixture
def mixer():
    mixer = Mixer(Own())
    mixer.update(snapshot())
    return mixer


def take(mixer):
    pending = dict(mixer.pending)
    mixer.pending.clear()
    return pending


def tap(mixer, now=0.0):
    mixer.handle(Click(9, True), now)
    mixer.handle(Click(9, False), now + 0.1)


def test_click_messages():
    assert decode([0xB0, 115, 127]) == Click(9, True)
    assert decode([0xB0, 113, 0]) == Click(1, False)


def test_tap_toggles_the_mic_on_release(mixer):
    mixer.handle(Click(9, True), 0)
    assert take(mixer) == {}
    mixer.handle(Click(9, False), 0.1)
    assert take(mixer) == {(MIC, "mute"): True}
    mixer.update(snapshot(MIC=[Target("source", "mic", 0.8, True)]))
    assert mixer.mic == "muted"
    tap(mixer)
    assert take(mixer) == {(MIC, "mute"): False}


def test_fast_double_tap_ends_where_it_began(mixer):
    tap(mixer)
    take(mixer)  # already on its way, and not confirmed
    tap(mixer, 0.2)
    assert take(mixer) == {(MIC, "mute"): False}


def test_unknown_mic_can_only_be_muted(mixer):
    mixer.update(None)
    assert mixer.mic == "unknown"
    tap(mixer)
    assert take(mixer) == {(MIC, "mute"): True}


def test_muting_an_unknown_mic_mutes_every_mic_in_use(mixer):
    mixer.update(None)
    tap(mixer)
    take(mixer)  # this can only reach the default microphone
    default, call = Target("source", "mic", 0.8, True), Target("source", "headset", 0.8, False)
    mixer.update(snapshot(MIC=[default, call]))
    assert mixer.mic == "live"
    assert take(mixer) == {(MIC, "mute"): True}


def test_news_is_taken_in_while_a_dial_turns(mixer):
    mixer.update(snapshot(MIC=[Target("source", "mic", 0.8, True)]))
    mixer.handle(DialAt(10, 60), 0)
    mixer.handle(DialAt(10, 50), 0)
    turned = mixer.channels[SPEAKERS].dial.value
    mixer.update(snapshot())  # unmuted elsewhere, and still with the old speaker level
    assert mixer.mic == "live"
    assert mixer.channels[SPEAKERS].dial.value == turned != 0.5


def test_newer_press_wins_over_news(mixer):
    tap(mixer)
    mixer.update(snapshot())
    tap(mixer, 0.2)
    assert take(mixer) == {(MIC, "mute"): False}


def test_state_is_shown_only_once_confirmed(mixer):
    tap(mixer)
    assert mixer.mic == "live"


@pytest.mark.parametrize("event", [Pad(16, True), DialTurn(9, 1)])
def test_press_used_for_something_else_leaves_the_mic(mixer, event):
    mixer.handle(Click(9, True), 0)
    mixer.handle(event, 0.05)
    mixer.handle(Click(9, False), 0.1)
    assert (MIC, "mute") not in take(mixer)


def test_long_press_leaves_the_mic(mixer):
    mixer.handle(Click(9, True), 0)
    mixer.handle(Click(9, False), 0.6)
    assert take(mixer) == {}


def test_pads_mute_while_dial_9_is_held(mixer):
    assert not mixer.handle(Pad(4, True), 0)  # Jam's
    mixer.handle(Click(9, True), 0)
    for pad in (4, 12):  # the same channel in either bank
        assert mixer.handle(Pad(pad, True), 0)
        assert (SPOTIFY, "mute") in take(mixer)
    mixer.handle(Pad(3, True), 0)  # Chrome is not playing
    assert take(mixer) == {}
    mixer.handle(Pad(8, True), 0)
    assert mixer.own.muted
    pads = mixer.pads()
    assert sorted(pads) == list(range(1, 17))
    assert (pads[4].colour, pads[3].colour, pads[8].colour) == ("green", "off", "red")
    mixer.handle(Click(9, False), 1)
    assert not mixer.handle(Pad(4, True), 1)


def test_lost_device_lets_go_of_dial_9(mixer):
    mixer.handle(Click(9, True), 0)
    mixer.release()
    assert not mixer.held
    mixer.handle(Click(9, False), 0.1)
    assert take(mixer) == {}


def test_dials_turn_without_jumping(mixer):
    mixer.handle(DialAt(10, 100), 0)
    assert take(mixer) == {}
    mixer.handle(DialAt(10, 50), 0)
    assert take(mixer) == {(SPEAKERS, "level"): 0.25}
    mixer.handle(DialAt(10, 127), 0)
    assert take(mixer) == {(SPEAKERS, "level"): 1.0}


def test_mic_never_goes_silent_and_stays_muted(mixer):
    mixer.update(snapshot(MIC=[Target("source", "mic", 0.1, True)]))
    for _ in range(20):
        mixer.handle(DialTurn(9, -1), 0)
    assert take(mixer) == {(MIC, "level"): 0.05}
    mixer.update(snapshot(MIC=[Target("source", "mic", 0.01, True)]))
    mixer.handle(DialTurn(9, -1), 0)
    assert take(mixer) == {}  # turning down never turns up
    mixer.handle(DialTurn(9, 5), 0)
    assert list(take(mixer)) == [(MIC, "level")]


def test_volume_above_full_is_left_until_turned_down(mixer):
    mixer.update(snapshot(SPEAKERS=[Target("sink", "speakers", 1.5, False)]))
    for position in (60, 90, 127):
        mixer.handle(DialAt(10, position), 0)
    assert take(mixer) == {}
    mixer.handle(DialAt(10, 100), 0)
    assert 0 < take(mixer)[SPEAKERS, "level"] < 1


def test_dial_of_an_app_that_is_not_playing_does_nothing(mixer):
    mixer.handle(DialAt(11, 100), 0)
    mixer.handle(DialAt(11, 50), 0)
    assert take(mixer) == {}
    text = {d["number"]: d["text"] for d in mixer.dial_view()}
    assert (text[CHROME], text[GAMES], text[SPOTIFY]) == ("Idle", "Idle", "100%")


def test_new_mic_is_muted_when_the_old_one_was(mixer):
    old, new = Target("source", "mic", 0.8, True), Target("source", "headset", 0.8, False)
    mixer.update(snapshot(MIC=[old]))
    mixer.update(snapshot(MIC=[]))
    mixer.update(snapshot(MIC=[new]))
    assert mixer.mic == "live"  # and never shown as muted before it is
    assert take(mixer) == {(MIC, "mute"): True}


def test_muted_mic_that_comes_back_live_is_muted_again(mixer):
    mixer.update(snapshot(MIC=[Target("source", "mic", 0.8, True)]))
    mixer.update(snapshot(MIC=[]))
    mixer.update(snapshot())
    assert mixer.mic == "live"
    assert take(mixer) == {(MIC, "mute"): True}


def test_unmuting_in_the_desktop_is_respected(mixer):
    mixer.update(snapshot(MIC=[Target("source", "mic", 0.8, True)]))
    mixer.update(snapshot())
    assert take(mixer) == {}
    mixer.update(snapshot(MIC=[Target("source", "headset", 0.8, False)]))
    assert take(mixer) == {}


def test_one_live_mic_means_live(mixer):
    both = [Target("source", "mic", 0.8, True), Target("source", "headset", 0.8, False)]
    mixer.update(snapshot(MIC=both))
    assert mixer.mic == "live"


def test_anything_else_is_not_for_the_mixer(mixer):
    for event in (Key(60, 90), DialAt(16, 5), DialAt(3, 5), DialTurn(1, 1), Pad(9, True)):
        assert not mixer.handle(event, 0)


def test_views_are_always_drawable(mixer):
    rng = random.Random(3)
    for _ in range(3000):
        mixer.handle(rng.choice([
            Click(9, rng.random() < 0.5), Pad(rng.randint(1, 16), True),
            DialTurn(9, rng.choice([-3, 3])), DialAt(rng.randint(10, 15), rng.randint(0, 127)),
        ]), rng.random())  # fmt: skip
        assert all(0 <= d["value"] <= 1 for d in mixer.dial_view())
        assert all(p.colour in LIGHT_VALUES for p in mixer.pads().values())
        assert all(0 <= v <= 1 for v in take(mixer).values())
