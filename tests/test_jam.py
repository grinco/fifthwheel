import random
import re
from pathlib import Path

import pytest
from helpers import FakeSound, recording

from fifthwheel import music
from fifthwheel.device import LIGHT_VALUES, Click, DialAt, DialTurn, Key, Pad, decode
from fifthwheel.dial import Dial
from fifthwheel.instruments import INSTRUMENTS
from fifthwheel.jam import Jam, loudness
from fifthwheel.styles import STYLES


@pytest.fixture
def jam():
    jam = Jam(FakeSound())
    jam.sound.take()
    return jam


def turn(jam, steps):
    for _ in range(4 * abs(steps)):
        jam.handle(DialTurn(1, 1 if steps > 0 else -1), 0)


def press(jam, *pads, now=0.0):
    for pad in pads:
        jam.handle(Pad(pad, True), now)
        jam.handle(Pad(pad, False), now)


def test_chord_rings_until_the_next(jam):
    press(jam, 2)
    assert jam.view()["chord"] == "G"
    assert jam.pads()[2].colour == "white"
    press(jam, 3)
    assert jam.view()["chord"] == "D"
    assert [jam.pads()[n].colour for n in (2, 3)] == ["magenta", "white"]
    assert [c[0] for c in jam.sound.take()] == ["chord_on", "chord_on"]


def test_same_pad_stops_the_chord(jam):
    press(jam, 1, 1)
    assert jam.view()["chord"] is None
    assert jam.pads()[1].colour == "yellow"
    assert jam.sound.take()[-1] == ("chord_off",)


def test_wheel_turn_keeps_the_chord_ringing(jam):
    press(jam, 2)
    turn(jam, 1)
    assert jam.view()["home"] == "D"
    assert jam.view()["chord"] == "G"
    assert jam.pads()[1].colour == "white"  # G is now IV
    assert "chord_off" not in [c[0] for c in jam.sound.take()]


def test_ringing_chord_stays_lit_when_the_wheel_wraps(jam):
    turn(jam, 5)
    assert jam.view()["home"] == "F♯"
    press(jam, 2)
    turn(jam, 1)
    assert jam.view()["home"] == "D♭"
    assert jam.pads()[1].label == "G♭"
    assert jam.pads()[1].colour == "white"
    press(jam, 1)
    assert jam.ringing is None


@pytest.mark.parametrize("home", range(-4, 8))
def test_only_safe_notes_sound(jam, home):
    jam.home = home
    for note in range(128):
        jam.handle(Key(note, 90), 0)
        jam.handle(Key(note, 0), 0)
    on = [c[1] for c in jam.sound.take() if c[0] == "key_on"]
    root = music.pitch_class(home)
    assert on == [n for n in range(128) if (n - root) % 12 in (0, 2, 4, 7, 9)]


def test_held_keys_survive_a_wheel_turn(jam):
    jam.handle(Key(67, 90), 0)  # G, safe in G
    jam.handle(Key(66, 90), 0)  # F sharp, silent in G
    turn(jam, 2)  # to A, where F sharp is safe and G is not
    assert jam.sound.take() == [("key_on", 67, 90)]
    jam.handle(Key(66, 0), 0)
    jam.handle(Key(67, 0), 0)
    assert jam.sound.take() == [("key_off", 67)]


def test_beat_pads(jam):
    assert jam.pads()[13].colour == "off"
    press(jam, 13)
    assert jam.sound.take() == []  # no fill while stopped
    press(jam, 14)
    assert [jam.pads()[n].colour for n in (13, 14)] == ["cyan", "red"]
    press(jam, 11, 13, 14)
    assert jam.pads()[14].colour == "green"
    assert [jam.pads()[n].colour for n in (9, 10, 11, 12)] == ["yellow"] * 2 + ["white", "yellow"]
    assert [c[0] for c in jam.sound.take()] == ["beat_start", "beat_change", "fill", "beat_stop"]


def test_tap_tempo(jam):
    for i in range(4):
        press(jam, 15, now=10 + i * 0.5)
    assert jam.bpm == 120
    press(jam, 15, now=30.0)  # a lone tap much later changes nothing
    assert jam.bpm == 120
    press(jam, 15, now=30.75)
    assert jam.bpm == 80


def test_changing_the_tempo_keeps_the_beat(jam):
    press(jam, 8)
    assert jam.style.name == "Rock"
    jam.sound.take()
    press(jam, 9)
    jam.handle(DialAt(2, 60), 0)
    jam.handle(DialAt(2, 70), 0)
    beats = [c[1] for c in jam.sound.take() if c[0] == "beat_change"]
    assert len(beats) >= 2 and set(beats) == {jam.style.pattern(0, busier=True)}


def test_the_pad_of_the_chosen_beat_switches_its_version(jam):
    def shown():
        assert jam.view()["beat"]["version"] in jam.pads()[9 + jam.beat].label
        chosen = [n for n in range(9, 13) if jam.pads()[n].colour == "white"]
        return *chosen, jam.pads()[chosen[0]].label

    assert shown() == (9, "Brushes: simple")
    press(jam, 9)
    assert shown() == (9, "Brushes: busier")
    press(jam, 9)
    assert shown() == (9, "Brushes: simple")
    press(jam, 9, 10)  # another beat begins with its simple version
    assert shown() == (10, "Shaker: simple")
    assert [jam.pads()[n].label for n in (9, 11, 12)] == ["Brushes", "Stomp", "Ballad"]
    asked = [c[1] for c in jam.sound.take()]
    assert asked == [jam.style.pattern(*b) for b in ((0, True), (0, False), (0, True), (1, False))]
    press(jam, 10, 14)
    assert jam.sound.take()[-1] == ("beat_start", jam.style.pattern(1, True), jam.bpm, 0)
    press(jam, 8)
    assert shown() == (9, "Rock: simple")
    assert jam.sound.take() == [("beat_change", jam.style.pattern(0), jam.bpm)]


def test_wheel_dial_needs_several_ticks(jam):
    for _ in range(3):
        jam.handle(DialTurn(1, 1), 0)
    assert jam.home == 2
    jam.handle(DialTurn(1, 1), 0)
    assert jam.home == 3
    for _ in range(3):
        jam.handle(DialTurn(1, 1), 0)
    for _ in range(4):
        jam.handle(DialTurn(1, -1), 0)
    assert jam.home == 2


def test_dial_never_jumps_and_reaches_both_ends():
    dial = Dial("Test", 0.7)
    dial.value = dial.follow(10)
    assert dial.value == 0.7
    before = dial.value
    for position in range(11, 128):
        dial.value = dial.follow(position)
        assert 0 <= dial.value - before < 0.02
        before = dial.value
    assert dial.value == pytest.approx(1)
    for position in range(126, -1, -1):
        dial.value = dial.follow(position)
    assert dial.value == pytest.approx(0)


def test_dials_reach_the_sound(jam):
    for number, part in ((3, "drums"), (4, "chords"), (5, "keys"), (16, "master")):
        jam.handle(DialAt(number, 50), 0)
        jam.sound.take()
        jam.handle(DialAt(number, 127), 0)
        ((call, name, value),) = jam.sound.take()
        assert (call, name) == ("level", part)
        assert value == pytest.approx(1)
    jam.handle(DialAt(8, 0), 0)
    jam.handle(DialAt(8, 127), 0)
    press(jam, 3)
    (_, notes, _strum, _velocity) = jam.sound.take()[-1]
    assert {n % 12 for n in notes} == {2, 6, 9, 0}  # D7
    assert jam.view()["dials"][7]["text"] == "Sevenths"


def test_unused_dials_do_nothing(jam):
    before = jam.view()
    for number in range(10, 16):
        jam.handle(DialAt(number, 5), 0)
        jam.handle(DialAt(number, 90), 0)
    jam.handle(DialTurn(9, 30), 0)
    assert jam.view() == before
    assert jam.sound.take() == []


def test_held_key_shows_in_one_place(jam):
    def held():
        return [i for i, k in enumerate(jam.view()["keys"]) if k["held"]]

    jam.home = 1  # C
    jam.handle(Key(48, 90), 0)
    assert held() == [0]
    jam.handle(Key(48, 0), 0)
    jam.handle(Key(72, 90), 0)
    assert held() == [24]
    jam.handle(Key(72, 0), 0)
    jam.handle(Key(76, 90), 0)  # one octave up
    assert held() == [16]
    jam.handle(Key(76, 0), 0)
    jam.handle(Key(36, 90), 0)
    assert held() == [0]


def test_stop_clears_everything(jam):
    press(jam, 2, 14)
    jam.handle(Key(67, 90), 0)
    jam.stop()
    assert jam.sound.take()[-1] == ("silence",)
    assert (jam.ringing, jam.playing, jam.held) == (None, False, set())


def test_guitar_follows_the_key(jam):
    turn(jam, -3)  # G to B flat
    assert jam.view()["home"] == "B♭"
    assert jam.view()["guitar"] == {
        "ringing": False, "shape": "A", "frets": "x02220", "capo": "Capo 1, A shapes",
    }  # fmt: skip


def test_views_are_always_drawable():
    """Random playing never breaks a view, and every card has a real light."""
    rng = random.Random(5)
    jam = Jam(FakeSound())
    for _ in range(3000):
        event = rng.choice([
            Pad(rng.randint(1, 16), rng.random() < 0.7),
            Key(rng.randint(36, 96), rng.choice([0, 80])),
            DialTurn(1, rng.choice([-3, -1, 1, 3])),
            DialAt(rng.randint(2, 16), rng.randint(0, 127)),
        ])  # fmt: skip
        jam.handle(event, 0)
        view = jam.view()
        pads = jam.pads()
        assert sorted(pads) == list(range(1, 17))
        assert all(p.colour in LIGHT_VALUES for p in pads.values())
        assert len(view["keys"]) == 25
        assert len(view["wheel"]) == 12
        assert all(0 <= d["value"] <= 1 for d in view["dials"])
        lit = [n for n in range(1, 7) if pads[n].colour == "white"]
        assert len(lit) == view["guitar"]["ringing"]


def test_real_recording_plays_through():
    jam = Jam(FakeSound())
    for message in recording("full_pass.log"):
        if event := decode(message):
            jam.handle(event, 0)
    assert jam.held == set()


def test_muting_fifthwheel_keeps_its_volume(jam):
    jam.sound.take()
    jam.toggle_mute()
    jam.handle(DialAt(16, 60), 0)
    jam.handle(DialAt(16, 0), 0)
    jam.dials[16].value = 0.4
    assert {c[2] for c in jam.sound.take()} == {0}
    jam.toggle_mute()
    assert jam.sound.take() == [("level", "master", 0.4)]


def names(jam):
    return [c[0] for c in jam.sound.take()]


def tap_dial_1(jam):
    jam.handle(Click(1, True), 0)
    jam.handle(Click(1, False), 0.1)


def test_sticky_chord_rings_after_letting_go(jam):
    jam.sound.take()
    jam.handle(Pad(1, True), 0)
    jam.handle(Pad(1, False), 0)
    assert names(jam) == ["chord_on"]


def test_held_chord_ends_when_its_pad_is_let_go(jam):
    tap_dial_1(jam)
    jam.sound.take()
    for _ in range(2):  # the same pad plays every time
        jam.handle(Pad(1, True), 0)
        assert jam.pads()[1].colour == "white"
        turn(jam, 1)
        jam.handle(Pad(1, False), 0)
        assert names(jam) == ["chord_on", "chord_off"]
        assert jam.ringing is None


def test_newest_held_chord_wins(jam):
    tap_dial_1(jam)
    jam.sound.take()
    jam.handle(Pad(1, True), 0)
    jam.handle(Pad(2, True), 0)
    jam.handle(Pad(1, False), 0)
    assert names(jam) == ["chord_on", "chord_on"]
    jam.handle(Pad(2, False), 0)
    assert names(jam) == ["chord_off"]


def test_switching_the_chord_mode_never_leaves_one_ringing(jam):
    jam.handle(Pad(1, True), 0)
    jam.handle(Pad(1, False), 0)
    tap_dial_1(jam)
    assert (jam.ringing, jam.view()["chord_mode"]) == (None, "Held chords")
    tap_dial_1(jam)
    assert (jam.sticky, jam.view()["chord_mode"]) == (True, "Sticky chords")
    jam.handle(Pad(1, True), 0)
    tap_dial_1(jam)  # while the pad is still held
    assert jam.ringing
    jam.handle(Pad(1, False), 0)
    assert jam.ringing is None


def test_turning_or_holding_dial_1_does_not_switch(jam):
    jam.handle(Click(1, True), 0)
    jam.handle(DialTurn(1, 1), 0)
    jam.handle(Click(1, False), 0.1)
    jam.handle(Click(1, True), 1)
    jam.handle(Click(1, False), 1.6)
    assert jam.sticky


def test_loudness_follows_the_hit():
    levels = [loudness(hit) for hit in (0, 11, 15, 23, 50, 107, 127)]
    assert levels == sorted(levels)
    assert (levels[0], levels[-1]) == (70, 120)
    assert loudness(23) - loudness(11) >= 10  # soft hits still differ


def test_hit_strength_reaches_the_sound(jam):
    jam.sound.take()
    jam.handle(decode([0x99, 36, 100]), 0)
    (_, _, _, velocity) = jam.sound.take()[-1]
    assert velocity == loudness(100)


def test_pads_7_and_8_change_the_style(jam):
    names = []
    for _ in STYLES:
        names.append(jam.view()["style"])
        assert jam.pads()[7].label == f"← {STYLES[len(names) - 2].name}"
        press(jam, 8)
    assert names == [s.name for s in STYLES]
    assert jam.view()["style"] == "Folk"
    press(jam, 7)
    assert (jam.view()["style"], jam.view()["home"]) == ("Jazz", "G")


def test_a_style_brings_its_beat_and_keeps_the_chord(jam):
    press(jam, 14, 2, 12)
    jam.sound.take()
    press(jam, 8, 8)
    assert jam.view()["beat"]["name"] == "Shuffle"
    assert [c[0] for c in jam.sound.take()] == ["beat_change", "beat_change"]
    assert jam.view()["chord"] == "G"  # still the folk chord, which is not on these pads
    assert "white" not in [jam.pads()[n].colour for n in range(1, 7)]


@pytest.mark.parametrize("style", STYLES, ids=lambda s: s.name)
@pytest.mark.parametrize("home", range(-4, 8))
def test_only_the_notes_of_the_style_sound(jam, style, home):
    jam.style, jam.home = style, home
    for note in range(48, 73):
        jam.handle(Key(note, 90), 0)
        jam.handle(Key(note, 0), 0)
    on = {c[1] % 12 for c in jam.sound.take() if c[0] == "key_on"}
    assert on == {music.pitch_class(home + step) for step in style.scale}
    named = [k for k in jam.view()["keys"][:12] if k["kind"] != "silent"]
    assert len(named) == len(style.scale) and all(k["name"] for k in named)


@pytest.mark.parametrize("style", STYLES, ids=lambda s: s.name)
def test_wheel_shows_the_chords_of_the_style(jam, style):
    jam.style = style
    press(jam, style.home_pad)
    cells = [place[ring] for place in jam.view()["wheel"] for ring in ("major", "minor")]
    lit = [c for c in cells if c["colour"] != "far"]
    assert len(lit) == len({(c.root, c.minor) for c in style.chords(jam.home)})
    assert [c["name"] for c in cells if c["colour"] == "white"] == (
        ["Gm"] if style.name == "Funk" else ["G"]
    )


def test_pad_16_steps_through_the_instruments(jam):
    names = []
    for _ in INSTRUMENTS:
        names.append(jam.pads()[16].label)
        press(jam, 16)
    assert names == [i.name for i in INSTRUMENTS]
    assert jam.pads()[16].label == names[0]
    assert jam.sound.take() == [("instrument", n) for n in (1, 2, 3, 4, 5, 0)]


def test_a_key_held_through_an_instrument_change_is_let_go(jam):
    press(jam, 2)
    jam.handle(Key(67, 90), 0)
    jam.sound.take()
    press(jam, 16)
    jam.handle(Key(67, 0), 0)
    assert jam.sound.take() == [("instrument", 1), ("key_off", 67)]
    assert jam.view()["chord"] == "G"


def test_the_instrument_is_kept_after_a_stop(jam):
    press(jam, 16)
    jam.stop()
    assert jam.pads()[16].label == INSTRUMENTS[1].name


def test_guitar_page_gets_every_value_it_reads(jam):
    script = (Path(__file__).parent.parent / "fifthwheel/static/guitar.js").read_text()
    paths = set(re.findall(r"\b((?:jam|now)(?:\.[a-z]+)+)", script))
    assert {"jam.home", "jam.beat.bpm", "jam.guitar.capo", "now.capo"} <= paths
    view = jam.view()
    for path in paths:
        root, *names = path.split(".")
        value = view if root == "jam" else view["guitarist"]
        for name in names:
            if not isinstance(value, dict):  # such as .length or .map, which JavaScript adds
                break
            assert name in value, path
            value = value[name]
    # What the page draws is the guitarist's part, and what fromJam adds to it.
    added = set(re.findall(r"^    ([a-z]+):", script, re.MULTILINE))
    drawn = set(re.findall(r"\bstand\.([a-z]+)", script))
    assert "notice" in added and "frets" in drawn
    assert drawn - added - {"tab"} <= set(view["guitarist"])


def test_guitarist_keeps_the_last_chord_after_it_stops(jam):
    assert jam.view()["guitarist"]["state"] == "next"  # nothing was played yet: the home chord
    jam.home = -1  # B flat, with a capo
    press(jam, 4)
    playing = jam.view()["guitarist"]
    assert (playing["chord"], playing["state"]) == ("Cm", "playing")
    assert (playing["shape"], playing["capo"]) == ("Bm", "Capo 1, A shapes")
    assert [c["name"] for c in playing["chords"] if c["state"] == "playing"] == ["Cm"]
    press(jam, 4)
    stopped = jam.view()["guitarist"]
    assert stopped["state"] == "last"
    assert [c["name"] for c in stopped["chords"] if c["state"] == "last"] == ["Cm"]
    for same in ("chord", "shape", "frets", "capo", "bass"):
        assert stopped[same] == playing[same]


def test_guitarist_shape_fits_the_chord_when_key_and_style_change(jam):
    press(jam, 7)  # Jazz
    press(jam, 1)
    before = jam.view()["guitarist"]
    assert before["chord"] == "Am7"
    press(jam, 8)  # Folk, which has no such chord
    jam.home = 1
    ringing = jam.view()["guitarist"]
    for same in ("chord", "state", "shape", "frets", "capo", "bass"):
        assert ringing[same] == before[same]
    assert [c["name"] for c in ringing["chords"]] == ["F", "C", "G", "Dm", "Am", "Em"]
    jam.stop()
    after = jam.view()["guitarist"]
    assert (after["chord"], after["state"], after["shape"]) == ("C", "next", "C")
