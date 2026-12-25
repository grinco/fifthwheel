import pytest
from helpers import FakeMode, FakeSound

from fifthwheel.device import Click, DialAt, DialTurn, Key, Pad, Shift
from fifthwheel.jam import Jam
from fifthwheel.modes import Modes
from fifthwheel.pads import PadState
from fifthwheel.tracks import Tracks


@pytest.fixture
def modes():
    return Modes([FakeMode("One"), FakeMode("Two"), FakeMode("Three")])


def open_menu(modes, now=0.0):
    modes.handle(Click(1, True), now)
    assert not modes.tick(now + 0.49)
    assert modes.tick(now + 0.5)
    assert modes.open


def tap_shift(modes, now=0.0):
    modes.handle(Shift(True), now)
    modes.handle(Shift(False), now + 0.7)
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
def test_jam_adds_repeat_to_the_menu(pad):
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


@pytest.mark.parametrize("pad", [5, 13])
def test_the_menu_turns_the_bass_of_jam_on_and_off(pad):
    jam = Jam(FakeSound())
    modes = Modes([jam, FakeMode()])
    for on in (True, False):
        tap_shift(modes)
        modes.handle(Pad(pad, True), 1)
        assert (jam.bass, modes.open) == (on, False)
        assert ("bass", on) in jam.sound.take()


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


@pytest.mark.parametrize("held", [0.1, 0.7, 60])
def test_shift_opens_the_menu_when_it_is_let_go(modes, held):
    modes.handle(Shift(True), 0)
    modes.tick(held)
    assert not modes.open
    modes.handle(Shift(False), held)
    assert modes.open and modes.pads()[2] == modes.pads()[10] == PadState("blue", "Mode", "Two")
    assert not modes.tick(held + 4.9) and modes.tick(held + 5)
    assert not modes.open
    assert modes.current.events == []


@pytest.mark.parametrize("how", ["shift", "dial"])
def test_shift_again_stops_what_plays_at_the_press(modes, how):
    if how == "shift":
        tap_shift(modes)
    else:
        open_menu(modes)
    modes.handle(Shift(True), 1)
    one = modes.current
    assert (modes.open, one.silenced, one.stops) == (False, 1, 0)
    modes.handle(Shift(False), 1.7)
    assert not modes.open and one.silenced == 1
    tap_shift(modes, 2)  # and the next one is a first one again
    assert one.silenced == 1


def test_shift_lets_go_of_the_pads_at_the_press(modes):
    modes.handle(Pad(2, True), 0)
    modes.handle(Key(60, 90), 0)
    modes.handle(Shift(True), 1)
    assert modes.current.events == [Pad(2, True), Key(60, 90), Pad(2, False)]


@pytest.mark.parametrize("what", ["lost", "mode", "call"])
def test_nothing_opens_when_something_came_between_press_and_release(modes, what):
    modes.handle(Shift(True), 0)
    if what == "lost":
        modes.stop()
    elif what == "mode":
        modes.change(modes.modes[1])
    else:
        modes.follow_call(True, modes.modes[2], 0.1)
    modes.handle(Shift(False), 0.7)
    assert not modes.open


def test_a_missing_release_of_shift_changes_nothing(modes):
    modes.handle(Shift(True), 0)
    modes.handle(Pad(3, True), 9)
    assert not modes.open and modes.current.events == [Pad(3, True)]
    tap_shift(modes, 10)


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


class FakeView:
    """Made up: pad 9, dial 7 and the click of dial 1 are its own."""

    name, menu_pad = "Over", 8

    def __init__(self, only=None):
        self.only, self.events, self.closed = only, [], 0

    def fits(self, mode):
        return self.only in (None, mode.name)

    def handle(self, event, _now):
        mine = event in (Pad(9, True), Pad(9, False)) or isinstance(event, Click)
        mine = mine or getattr(event, "number", 0) == 7
        if mine:
            self.events.append(event)
        return mine

    def tick(self, _now):
        return False

    def close(self):
        self.closed += 1

    def pads(self):
        return {9: PadState("cyan", "", "Mine")}

    def view(self):
        return {"dials": []}


def over_jam(*held):
    """A view over a jam in which all goes on, after holding these."""
    jam, view = Jam(FakeSound()), FakeView()
    modes = Modes([jam, FakeMode()], [view])
    modes.handle(Pad(14, True), 0)
    modes.handle(Pad(1, True), 0)
    for event in held:
        modes.handle(event, 0)
    jam.sound.take()
    open_menu(modes, 1)
    modes.handle(Pad(8, True), 2)
    modes.handle(Click(1, False), 2.1)
    assert modes.over is view and not modes.open
    return modes, jam, view


def test_a_view_stops_nothing_when_it_opens_and_closes():
    modes, jam, view = over_jam(Key(67, 90))
    assert modes.current is jam
    open_menu(modes, 3)
    modes.handle(Pad(16, True), 4)
    assert (modes.over, view.closed, modes.open) == (None, 1, False)
    assert jam.sound.take() == []
    assert (jam.playing, jam.ringing.name, jam.held, jam.sticky) == (True, "C", {67}, True)


def test_a_view_takes_only_its_own_controls():
    modes, jam, view = over_jam(Key(67, 90))
    jam.sound.take()
    modes.handle(Pad(9, True), 3)
    modes.handle(Pad(9, False), 3)
    modes.handle(Click(1, True), 3)
    modes.handle(Click(1, False), 3.1)
    assert view.events == [Pad(9, True), Pad(9, False), Click(1, True), Click(1, False)]
    assert jam.sticky and not jam.sound.take()  # a tap that the mode did not see
    modes.handle(Pad(2, True), 4)
    modes.handle(Key(67, 0), 4)  # pressed before the view opened
    assert [name for name, *_ in jam.sound.take()] == ["chord_on", "key_off"]
    assert modes.pads()[9].label == "Mine" and modes.pads()[2] == jam.pads()[2]


def test_whoever_saw_a_pad_go_down_sees_it_let_go():
    modes, _, view = over_jam()
    modes.handle(Pad(9, True), 3)
    open_menu(modes, 4)
    assert view.events == [Pad(9, True), Click(1, True), Pad(9, False)]


@pytest.mark.parametrize("dial", [2, 7])
def test_no_dial_jumps_after_a_view(dial):
    jam, view = Jam(FakeSound()), FakeView()
    modes = Modes([jam], [view])
    modes.handle(DialAt(dial, 60), 0)
    modes.handle(DialAt(dial, 10), 0)
    before = jam.dials[dial].value
    for turned in (100, 20):  # as it opens, and as it closes
        open_menu(modes, 1)
        modes.handle(Pad(8, True), 2)
        modes.handle(Click(1, False), 2)
        modes.handle(DialAt(dial, turned), 3)
        assert jam.dials[dial].value == before
    assert view.closed == 1


def test_the_menu_offers_a_view_where_it_fits_and_the_way_back():
    one, two, view = FakeMode("One"), FakeMode("Two"), FakeView(only="One")
    modes = Modes([one, two], [view])
    open_menu(modes)
    assert modes.pads()[8] == modes.pads()[16] == PadState("cyan", "View", "Over")
    modes.handle(Pad(8, True), 1)
    open_menu(modes, 2)
    assert modes.pads()[8].label == "Back to One"
    assert modes.pads()[1].role == "Go back"
    modes.handle(Pad(1, True), 3)
    assert (modes.over, one.stops) == (None, 0)
    open_menu(modes, 4)
    modes.handle(Pad(2, True), 5)
    open_menu(modes, 6)
    modes.handle(Pad(8, True), 7)
    assert modes.open and modes.over is None and modes.pads()[8].label == ""


@pytest.mark.parametrize("how", ["mode", "lost"])
def test_a_mode_change_and_a_lost_device_close_the_view(how):
    modes, _, view = over_jam()
    if how == "mode":
        modes.change(modes.modes[1])
    else:
        modes.stop()
    assert (modes.over, view.closed) == (None, 1)


def test_a_call_closes_the_view_and_none_opens_during_it():
    modes, _, view = over_jam()
    assert modes.block_views(True, 10)
    assert (modes.over, view.closed) == (None, 1)
    modes.handle(Pad(9, True), 10.4)  # meant for the view, and not for the mode below
    assert modes.current.beat == 0 and not modes.current.busier
    assert not modes.block_views(True, 10.5)
    open_menu(modes, 11)
    assert modes.pads()[8] == PadState("off", "Not during a call", "Over")
    modes.handle(Pad(8, True), 12)
    assert modes.over is None
    modes.block_views(False, 12.1)
    modes.handle(Pad(8, True), 12.2)
    assert modes.over is view


def test_the_pad_of_jam_goes_to_tracks_and_back_while_all_plays_on():
    jam, lessons = Jam(FakeSound()), FakeMode("Lessons")
    tracks, effects = Tracks(jam), FakeView()
    modes = Modes([jam, lessons], [tracks, effects])
    for event in (Pad(14, True), Pad(1, True), Key(67, 90)):
        modes.handle(event, 0)
    jam.sound.take()

    def choose(pad, card):
        tap_shift(modes, 1)
        assert modes.pads()[pad] == modes.pads()[pad + 8] == card
        assert [vars(card) | {"number": pad}] == [p for p in modes.menu() if p["number"] == pad]
        modes.handle(Pad(pad, True), 2)
        assert not modes.open

    to_tracks, back = PadState("cyan", "View", "Tracks"), PadState("white", "Go back", "Jam")
    for _ in range(2):
        choose(1, to_tracks)
        assert modes.over is tracks
        choose(1, back)
        assert modes.over is None
    choose(8, PadState("cyan", "View", "Over"))
    choose(1, back)  # from any view
    assert modes.over is None
    assert (jam.playing, jam.ringing.name, jam.held) == (True, "C", {67})
    assert jam.sound.take() == []
    choose(2, PadState("blue", "Mode", "Lessons"))
    choose(2, PadState("white", "Now", "Lessons"))  # only Jam has a view on its pad
    choose(1, PadState("blue", "Mode", "Jam"))
    assert (modes.current, modes.over) == (jam, None)


def test_a_call_keeps_tracks_closed_and_its_pad_says_so():
    jam = Jam(FakeSound())
    modes = Modes([jam], [Tracks(jam)])
    modes.block_views(True, 0)
    tap_shift(modes, 1)
    assert modes.pads()[1] == PadState("off", "Not during a call", "Tracks")
    modes.handle(Pad(1, True), 2)
    assert (modes.over, modes.current) == (None, jam)


def test_shift_twice_leaves_the_view_open():
    modes, jam, view = over_jam()
    tap_shift(modes, 3)
    modes.handle(Shift(True), 4)
    assert modes.over is view and not jam.playing


def test_shift_twice_in_jam_stops_all_but_the_recording_and_the_choices():
    class Recording:
        on = True

        def toggle(self, _now):
            raise AssertionError

        stop = toggle

    jam = Jam(FakeSound(), Recording())
    modes = Modes([jam], [Tracks(jam)])
    jam.choose_drums(False)
    jam.toggle_bass()
    for event in (Pad(14, True), Pad(1, True), Key(67, 90)):
        modes.handle(event, 0)
    jam.toggle_repeat()
    assert jam.repeat.round
    before = jam.settings()
    jam.sound.take()
    tap_shift(modes, 1)
    modes.handle(Shift(True), 2)
    calls = jam.sound.take()
    assert ("silence",) in calls and not [c for c in calls if c[0] in ("level", "drums", "bass")]
    assert (jam.playing, jam.ringing, jam.repeat.on, jam.held) == (False, None, False, set())
    assert (jam.settings(), jam.drums) == (before, False)
    assert jam.repeat.round is None  # as after pad 14, so the next start is a fresh one
    modes.handle(Key(67, 0), 3)  # the key was still down
    assert jam.sound.take() == []


@pytest.mark.parametrize("how", ["same key", "shift twice"])
def test_a_key_whose_release_was_lost_during_shift_can_be_ended(how):
    jam = Jam(FakeSound())
    modes = Modes([jam])
    modes.handle(Key(67, 90), 0)
    tap_shift(modes, 1)  # and the key is let go meanwhile, but the MiniLab does not say so
    assert jam.held == {67}  # it is not cut off
    jam.sound.take()
    if how == "same key":
        modes.handle(Key(67, 90), 2)
        modes.handle(Key(67, 0), 3)
        assert jam.sound.take()[-1] == ("key_off", 67)
    else:
        modes.handle(Shift(True), 2)
        assert ("silence",) in jam.sound.take()
    assert not jam.held
