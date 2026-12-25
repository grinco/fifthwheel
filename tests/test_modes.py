import pytest
from helpers import FakeMode, FakeSound

from fifthwheel.device import Click, DialAt, DialTurn, Key, Pad
from fifthwheel.jam import Jam
from fifthwheel.modes import Modes


@pytest.fixture
def modes():
    return Modes([FakeMode("One"), FakeMode("Two"), FakeMode("Three")])


def open_menu(modes, now=0.0):
    modes.handle(Click(1, True), now)
    assert not modes.tick(now + 0.49)
    assert modes.tick(now + 0.5)
    assert modes.open


def test_time_opens_and_closes_the_menu_once(modes):
    open_menu(modes)
    assert not modes.tick(2.49)
    assert modes.tick(2.5)
    assert not modes.open
    assert not modes.tick(9)  # dial 1 is still held


def test_menu_shows_the_modes_in_both_banks(modes):
    open_menu(modes)
    pads = modes.pads()
    assert sorted(pads) == list(range(1, 17))
    assert [pads[n].label for n in range(1, 9)] == ["One", "Two", "Three", "", "", "", "", ""]
    assert [pads[n].colour for n in range(1, 5)] == ["white", "blue", "blue", "off"]
    assert all(pads[n] == pads[n + 8] for n in range(1, 9))
    assert [(p["number"], p["label"]) for p in modes.menu()] == [
        (1, "One"),
        (2, "Two"),
        (3, "Three"),
    ]


@pytest.mark.parametrize("pad", [6, 14])
def test_jam_adds_bass_and_repeat_to_the_menu(pad):
    jam, other = Jam(FakeSound()), FakeMode()
    modes = Modes([jam, other])
    modes.handle(Pad(2, True), 0)
    open_menu(modes)
    assert [modes.pads()[n].label for n in (5, 6, 7, 14)] == ["Bass: off", "Repeat", "", "Repeat"]
    assert [p["label"] for p in modes.menu()] == ["Jam", "Other", "Bass: off", "Repeat"]
    jam.sound.take()
    modes.handle(Pad(pad, True), 1)
    modes.handle(Pad(pad, False), 1.1)
    assert (modes.open, modes.current, jam.repeat.on) == (False, jam, True)
    assert [c[0] for c in jam.sound.take()] == ["follow", "beat_start"]
    open_menu(modes, 5)
    assert modes.pads()[pad].label == "Stop repeating"
    modes.handle(Pad(pad, True), 6)
    assert (jam.repeat.on, jam.playing, jam.ringing.name) == (False, True, "G")
    modes.change(other)
    open_menu(modes, 10)
    assert modes.pads()[pad].colour == "off"
    modes.handle(Pad(pad, True), 11)
    assert modes.open and not jam.repeat.on


@pytest.mark.parametrize("pad", [3, 11])
def test_choosing_a_mode_stops_the_old_one(modes, pad):
    one, _, three = modes.modes
    open_menu(modes)
    modes.handle(Pad(pad, True), 1)
    assert (modes.current, modes.open, one.stops) == (three, False, 1)
    modes.handle(Pad(pad, False), 1.1)
    modes.handle(Click(1, False), 1.2)
    assert three.events == []  # it never saw them go down
    modes.handle(Pad(pad, True), 2)
    assert three.events == [Pad(pad, True)]


def test_choosing_the_current_mode_leaves_it_playing(modes):
    open_menu(modes)
    modes.handle(Pad(1, True), 1)
    assert (modes.current.name, modes.open, modes.current.stops) == ("One", False, 0)


def test_dark_pad_and_dial_1_do_nothing_in_the_menu(modes):
    open_menu(modes)
    seen = list(modes.current.events)
    for event in (Pad(4, True), Pad(4, False), DialTurn(1, 1)):
        modes.handle(event, 1)
    assert modes.open and modes.current.events == seen


def test_turning_or_letting_go_early_does_not_open_the_menu(modes):
    modes.handle(Click(1, True), 0)
    modes.handle(DialTurn(1, 1), 0.1)
    assert not modes.tick(1)
    modes.handle(Click(1, False), 1)
    modes.handle(Click(1, True), 2)
    modes.handle(Click(1, False), 2.4)
    assert not modes.tick(3)
    assert len(modes.current.events) == 5


def test_opening_the_menu_lets_go_of_the_pads(modes):
    modes.handle(Pad(2, True), 0)
    modes.handle(Key(60, 90), 0)
    open_menu(modes)
    assert modes.current.events[-1] == Pad(2, False)
    modes.handle(Pad(2, False), 1)
    modes.handle(Key(60, 0), 1)  # keys go on
    assert modes.current.events[-2:] == [Pad(2, False), Key(60, 0)]


def test_lost_device_closes_the_menu(modes):
    open_menu(modes)
    modes.stop()
    assert (modes.open, modes.current.stops) == (False, 1)
    modes.handle(Click(1, True), 1)
    modes.stop()
    assert not modes.tick(9)


@pytest.mark.parametrize(("let_go", "sticky"), [(0.49, False), (0.5, True), (1, True)])
def test_only_a_tap_switches_the_chords_of_jam(let_go, sticky):
    jam = Jam(FakeSound())
    modes = Modes([jam])
    modes.handle(Click(1, True), 0)
    modes.handle(Click(1, False), let_go)  # with no tick in between
    assert (jam.sticky, modes.open) == (sticky, sticky)


def test_dial_moved_in_another_mode_does_not_jump_in_jam():
    jam = Jam(FakeSound())
    modes = Modes([jam, FakeMode()])
    modes.handle(DialAt(2, 10), 0)
    before = jam.bpm
    modes.change(modes.modes[1])
    modes.handle(DialAt(2, 120), 1)
    modes.change(jam)
    modes.handle(DialAt(2, 121), 2)
    assert jam.bpm == before


def test_a_call_opens_its_mode_and_goes_back_after_it(modes):
    one, two, _ = modes.modes
    assert not modes.follow_call(False, two, 0)
    assert modes.follow_call(True, two, 1)
    assert (modes.current, one.stops) == (two, 1)
    assert not modes.follow_call(True, two, 2)
    modes.stop()  # the MiniLab was unplugged
    assert modes.follow_call(False, two, 3)
    assert (modes.current, two.stops) == (one, 2)
    assert not modes.follow_call(False, two, 4)


def test_after_a_call_the_mode_the_player_chose_stays(modes):
    one, two, three = modes.modes
    for chosen in ([three], [one], [three, two]):
        modes.change(one)
        modes.follow_call(True, two, 0)
        for mode in chosen:
            modes.change(mode)
        assert not modes.follow_call(True, two, 1)
        assert not modes.follow_call(False, two, 2)
        assert modes.current is chosen[-1]


def test_a_call_that_starts_in_its_own_mode_changes_nothing(modes):
    one = modes.current
    open_menu(modes)
    assert not modes.follow_call(True, one, 1)
    assert modes.open
    assert not modes.follow_call(False, one, 1.1)
    modes.handle(Pad(2, True), 1.2)  # not ignored
    assert modes.current.name == "Two"


@pytest.mark.parametrize("ends", [False, True])
def test_pads_ignore_presses_just_after_a_call_changed_the_mode(modes, ends):
    _, two, _ = modes.modes
    if ends:
        modes.follow_call(True, two, 0)
    modes.handle(Pad(1, True), 9)
    open_menu(modes, 9.1)
    modes.follow_call(not ends, two, 10)
    assert not modes.open
    seen = list(modes.current.events)
    modes.handle(Pad(1, False), 10.1)  # held since before the change
    modes.handle(Pad(3, True), 10.49)  # meant for the menu
    modes.handle(Pad(3, False), 10.6)
    assert modes.current.events == seen
    modes.handle(Pad(3, True), 10.61)
    assert modes.current.events == [*seen, Pad(3, True)]
