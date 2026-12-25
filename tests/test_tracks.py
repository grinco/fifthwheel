"""The view Tracks: its pads, their words, and its dials."""

import pytest
from helpers import FakeMode, FakeSound

from fifthwheel.device import Click, DialAt, Key, Pad
from fifthwheel.jam import Jam
from fifthwheel.memory import Saved
from fifthwheel.modes import Modes
from fifthwheel.tracks import Tracks

DARK = {13, 15}  # the voice needs PipeWire, and the chorus is built later


@pytest.fixture
def tracks():
    tracks = Tracks(Jam(FakeSound()))
    tracks.jam.sound.take()
    return tracks


def at(tracks, place):
    tracks.jam.sound.place = place
    tracks.jam.tick()


def press(tracks, number, now=0.0, seconds=0.1):
    if not tracks.handle(Pad(number, True, 90), now):
        tracks.jam.handle(Pad(number, True, 90), now)
        return
    tracks.handle(Pad(number, False), now + seconds)


def play(tracks, place, note=67):
    at(tracks, place)
    tracks.jam.handle(Key(note, 90), 0)
    at(tracks, place + 0.2)
    tracks.jam.handle(Key(note, 0), 0)


def looped(tracks, layers=1):
    """A loop of one bar, with the drums at beat 100."""
    press(tracks, 14)
    for i in range(layers):
        at(tracks, 8 * i)
        press(tracks, 12)
        play(tracks, 8 * i + 4.5)
        press(tracks, 12)
    at(tracks, 100)
    tracks.jam.sound.take()
    return tracks


def card(tracks, number):
    pad = tracks.pads()[number]
    return pad.label, pad.colour, pad.blink


def test_the_words_and_lights_of_the_loop_pad(tracks):
    seen = [card(tracks, 12)]
    press(tracks, 12)
    for place in (-3, 0.1):
        at(tracks, place)
        seen.append(card(tracks, 12))
    play(tracks, 1)
    press(tracks, 12)
    seen.append(card(tracks, 12))
    at(tracks, 4)
    seen.append(card(tracks, 12))
    press(tracks, 12)
    seen.append(card(tracks, 12))
    at(tracks, 8)
    seen.append(card(tracks, 12))
    press(tracks, 12)
    press(tracks, 14)
    seen.append(card(tracks, 12))
    assert seen == [
        ("Loop: empty", "cyan", False),
        ("Loop: waiting", "red", True),
        ("Loop: recording", "red", False),
        ("Loop: finishing", "white", False),
        ("Loop: playing", "white", False),
        ("Layer 2: waiting", "red", True),
        ("Layer 2: recording", "red", False),
        ("Loop: silent", "cyan", False),
    ]
    assert len({label for label, *_ in seen}) == len(seen)


def test_the_first_press_starts_the_drums_with_a_bar_of_clicks(tracks):
    press(tracks, 12)
    asked = [call for call in tracks.jam.sound.take() if call[0] == "beat_start"]
    assert [call[3] for call in asked] == [4]
    at(tracks, -0.1)
    assert tracks.jam.loop.waits
    at(tracks, 0)
    assert not tracks.jam.loop.waits


def test_eight_layers_say_how_to_go_on(tracks):
    looped(tracks, 8)
    assert card(tracks, 12)[0] == "Full: undo with pad 16"
    press(tracks, 12)
    assert not tracks.jam.loop.waits
    assert card(tracks, 16)[0] == "Undo layer 8"
    press(tracks, 14)
    press(tracks, 12)
    assert not tracks.jam.playing


@pytest.mark.parametrize("number", [9, 10, 11, 12])
def test_pads_that_need_no_hold_act_at_once(tracks, number):
    before = tracks.pads()[number]
    tracks.handle(Pad(number, True, 90), 0)
    assert tracks.pads()[number].label != before.label


def test_pad_16_undoes_when_it_is_let_go_and_brings_back(tracks):
    looped(tracks, 2)
    tracks.handle(Pad(16, True, 90), 10)
    assert not tracks.tick(10.4) and len(tracks.jam.loop.layers) == 2
    tracks.handle(Pad(16, False), 10.4)
    assert len(tracks.jam.loop.layers) == 1
    assert tracks.jam.sound.take()[-1][0] == "loop"
    assert card(tracks, 16)[0] == "Bring back"
    press(tracks, 16, 11)
    assert len(tracks.jam.loop.layers) == 2 and card(tracks, 16)[0] == "Undo layer 2"


def test_holding_pad_16_counts_and_clears_at_once_and_never_undoes(tracks):
    looped(tracks, 2)
    tracks.handle(Pad(16, True, 90), 10)
    seen = []
    for i in range(1, 9):
        tracks.tick(10 + i / 4)
        seen.append(card(tracks, 16)[0])
    counts = ["Clear loop in 2"] * 2 + ["Clear loop in 1"] * 4
    assert seen == ["Undo layer 2", *counts, "Bring back"]
    assert tracks.jam.loop.layers == []
    tracks.handle(Pad(16, False), 12.5)
    assert card(tracks, 12)[0] == "Loop: empty"  # the release did nothing more
    press(tracks, 16, 13)
    assert len(tracks.jam.loop.layers) == 2


@pytest.mark.parametrize("closes", [False, True])
def test_a_hold_that_is_given_up_does_nothing(tracks, closes):
    looped(tracks, 2)
    tracks.handle(Pad(16, True, 90), 10)
    tracks.tick(11.9)
    if closes:
        tracks.close()
        tracks.tick(13)
    tracks.handle(Pad(16, False), 11.95)
    tracks.tick(13)
    assert len(tracks.jam.loop.layers) == 2 and not tracks.jam.loop.can_bring_back
    assert card(tracks, 16)[0] == "Undo layer 2"


def test_drums_can_be_silent_and_come_back_from_jam_too(tracks):
    jam = tracks.jam
    press(tracks, 9)
    assert card(tracks, 9)[0] == "Drums: off" and not jam.view()["drums"]
    assert jam.sound.take() == [("drums", False)]
    jam.handle(Pad(10, True, 90), 0)  # another beat, in Jam without the view
    assert jam.drums and ("drums", True) in jam.sound.take()
    press(tracks, 9)
    jam.stop()
    assert jam.drums


def test_repeat_is_the_same_as_in_the_menu(tracks):
    assert tracks.pads()[11] == tracks.jam.menu_pads()[6]
    press(tracks, 11)
    assert tracks.jam.repeat.on and card(tracks, 11)[0] == "Stop repeating"
    press(tracks, 11)
    assert not tracks.jam.repeat.on


def test_pads_that_are_not_built_are_dark_and_say_so(tracks):
    for number in DARK:
        press(tracks, number)
        assert tracks.jam.sound.take() == []
        assert card(tracks, number)[1] == "off" and "yet" in card(tracks, number)[0]


def test_jam_keeps_the_rest(tracks):
    for event in (
        *(Pad(n, True) for n in (*range(1, 9), 14)),
        Key(60, 9),
        DialAt(5, 9),
        DialAt(16, 9),
    ):
        assert not tracks.handle(event, 0)
    assert not tracks.handle(Click(1, True), 0) and not tracks.handle(Click(1, False), 0.1)
    assert set(tracks.pads()) == {9, 10, 11, 12, 13, 15, 16}


def test_its_dials_are_the_bass_and_the_loop(tracks):
    for number, part in ((6, "bass"), (7, "loop")):
        tracks.handle(DialAt(number, 60), 0)
        assert tracks.jam.sound.take()[-1][:2] == ("level", part)
        tracks.handle(DialAt(number, 127), 0)
        assert tracks.jam.sound.take() == [("level", part, 1.0)]
    assert tracks.handle(DialAt(8, 60), 0) and tracks.jam.sound.take() == []
    dials = {dial["number"]: dial for dial in tracks.view()["dials"]}
    assert [dials[n]["text"] for n in (6, 7, 8)] == ["200%", "100%", "Not used"]
    again = Tracks(Jam(FakeSound()))
    again.restore(Saved(tracks.settings(), []))
    assert again.settings() == {"Bass": 1.0, "Loop": 1.0}
    wrong = []
    again.restore(Saved({"Bass": "loud", "Loop": 0}, wrong))
    assert wrong == ["Bass"] and again.dials[7].value == 0.2  # nobody starts in silence


def test_only_jam_has_it_and_another_mode_keeps_the_loop(tracks):
    jam, other = tracks.jam, FakeMode()
    modes = Modes([jam, other], [tracks])
    modes._show(tracks)
    looped(tracks)
    modes.change(other)
    assert modes.over is None and ("loop", None, False) in jam.sound.take()
    modes.handle(Click(1, True), 0)
    modes.tick(1)
    assert 5 not in {pad["number"] for pad in modes.menu()}
    modes.change(jam)
    assert len(jam.loop.layers) == 1 and not jam.playing


def test_every_state_has_something_to_say(tracks):
    seen = [tracks.view()["next"]]
    press(tracks, 14)
    for place in (1, 1.5, 4):
        at(tracks, place)
        seen.append(tracks.view()["next"])
        if place == 1.5:
            press(tracks, 12)
            seen.append(tracks.view()["next"])
    play(tracks, 5)
    press(tracks, 12)
    seen.append(tracks.view()["next"])
    at(tracks, 8)
    view = tracks.view()
    seen.append(view["next"])
    assert view["loop"]["size"] == "1 layer, 1 bar" and view["loop"]["bar"] == 1
    assert view["loop"]["notes"][0]["at"] == pytest.approx(0.25)
    press(tracks, 12)
    seen.append(tracks.view()["next"])
    at(tracks, 12)
    seen.append(tracks.view()["next"])
    press(tracks, 14)
    seen.append(tracks.view()["next"])
    assert all(seen) and len(set(seen)) == len(seen) - 1  # the beat plays: twice the same


def test_the_pages_of_jam_say_what_the_loop_does_without_the_view(tracks):
    looped(tracks)
    assert tracks.jam.view()["repeat"] == "Loop: playing"
    press(tracks, 11)
    assert tracks.jam.view()["repeat"].endswith(". Loop: playing")
