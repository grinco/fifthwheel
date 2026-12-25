"""The loop as pure logic: what is in it, and which notes it gives for each half beat."""

import pytest

from fifthwheel.loop import MOST_LAYERS, Loop, State, fitted, tidied
from fifthwheel.music import pitch_class
from fifthwheel.styles import STYLES

C, G, F_SHARP = 0, 7, 6
ALL = range(12)


def play(loop, *beats, key=60, length=0.5, steps=4, instrument=0, home=C):
    for beat in beats:
        loop.key_on(key, 90, beat, instrument, home, steps)
        loop.key_off(key, beat + length)


def heard(loop, first, last, home=C, safe=ALL):
    """The beats and keys of the notes in these beats."""
    return [
        ((half + note.when) / 2, note.key)
        for half in range(first * 2, last * 2)
        for note in sorted(loop.notes(half, home, safe))
    ]


def recorded(*beats, ends, **how):
    """A loop that began on beat 4, with these beats counted from there."""
    loop = Loop()
    loop.press(1.5)
    play(loop, *(4 + beat for beat in beats), **how)
    loop.press(4 + ends)
    return loop


def layered(count):
    loop = recorded(0, 1, 2, 3, ends=3.5)
    for i in range(1, count):
        loop.press(8 * i + 1)
        play(loop, 8 * i + 4.5, key=60 + i)
        loop.press(8 * i + 7)
    return loop


# The states


def test_the_states_of_a_loop_and_a_layer():
    loop, seen, place = Loop(), [], 0.5
    for step in ("press", 3.9, 4, "note", "press", 7.9, 8, "press", 12, "note", "press", "press"):
        place = place if isinstance(step, str) else step
        if step == "press":
            loop.press(place)
        elif step == "note":
            play(loop, place + 0.1, length=0.1)
        else:
            loop.tick(step)
        seen.append(loop.state.name)
    assert seen == [
        "WAITING", "WAITING", "RECORDING", "RECORDING", "CLOSING", "CLOSING", "PLAYING",
        "LAYER_WAITING", "LAYER", "LAYER", "PLAYING", "LAYER_WAITING",
    ]  # fmt: skip
    assert len(loop.layers) == 2
    loop.press(12.5)
    assert loop.state is State.PLAYING  # it no longer waits


def test_a_second_press_before_the_bar_takes_the_first_back():
    loop = Loop()
    loop.press(1)
    loop.press(2)
    play(loop, 4, 5)
    assert loop.state is State.EMPTY and not heard(loop, 0, 40)


@pytest.mark.parametrize("ends", [2, 65])
def test_nothing_played_is_no_loop(ends):
    loop = Loop()
    loop.press(0)
    loop.tick(5)
    if ends < 64:
        loop.press(4 + ends)
    loop.tick(4 + ends)
    assert loop.state is State.EMPTY and loop.bars == 0


@pytest.mark.parametrize(
    ("beats", "ends", "bars"),
    [
        ((0,), 1, 1),
        ((0, 3.9), 3.95, 1),
        ((0, 5), 6, 2),
        ((0, 4, 8), 9, 4),  # three bars, and the fourth stays empty
        ((0, 12), 16.4, 4),  # the bar of the press has no note, so it does not count
        ((0, 12, 16), 16.4, 4),  # a late press: the first beat was for the next round
        ((0, 12, 16), 16.99, 4),
        ((0, 12, 16), 17.0, 8),  # later in the bar, its notes count
        ((0, 4, 8), 8.5, 2),
        ((0,), 0.5, 1),  # there is no bar before it
        ((0, 60), 63, 16),
        ((0, 9), 63, 4),
    ],
)
def test_the_length_is_the_smallest_that_holds_what_was_played(beats, ends, bars):
    loop = recorded(*beats, ends=ends)
    assert loop.bars == bars
    begins = 4 + bars * 4
    late = 4 + ends >= begins
    assert loop.state is (State.PLAYING if late else State.CLOSING)
    loop.tick(begins)
    assert loop.state is State.PLAYING


def test_sixteen_full_bars_close_by_themselves():
    loop = Loop()
    loop.press(0)
    play(loop, *range(4, 68))
    assert loop.notes(136, C, ALL)  # planned before the last bar is over
    loop.tick(67.9)
    assert loop.state is State.RECORDING
    play(loop, 68.1)  # after the end
    assert (loop.state, loop.bars, len(loop.layers[0])) == (State.PLAYING, 16, 64)


def test_nothing_is_heard_again_while_the_first_layer_is_recorded():
    loop = Loop()
    loop.press(0)
    for beat in range(4, 40):
        play(loop, beat)
        assert not heard(loop, beat, 68), beat  # until it closes by itself, after 16 bars
    loop.press(43.9)
    assert not heard(loop, 44, 68) and len(heard(loop, 68, 132)) == 36


def test_a_late_press_leaves_out_what_was_struck_since_the_bar():
    loop = Loop()
    loop.press(0)
    play(loop, 4, 5)
    loop.key_on(62, 90, 7, 0, C, 4)  # held over the bar
    loop.key_on(67, 90, 8.02, 0, C, 4)  # the first note of the next round
    loop.press(8.3)
    assert (loop.state, loop.bars) == (State.PLAYING, 1)
    for key in (62, 67):
        loop.key_off(key, 10)
    assert heard(loop, 12, 16) == [(12, 60), (13, 60), (15, 62)]
    assert [note.beats for note in loop.notes(30, C, ALL)] == [1]  # until the bar, and no longer


def test_a_late_press_after_sixteen_bars_only_closes():
    for late, state in ((68.4, State.PLAYING), (69.1, State.LAYER_WAITING)):
        loop = Loop()
        loop.press(0)
        play(loop, *range(4, 68))
        loop.tick(68.01)  # closed by itself
        play(loop, 68.05)
        loop.press(late)
        assert (loop.state, loop.bars, len(loop.layers[0])) == (state, 16, 64)
    loop = Loop()
    loop.press(0)
    play(loop, *range(4, 68))
    loop.press(68.2)
    loop.press(68.6)  # a second press is meant
    assert loop.state is State.LAYER_WAITING


def test_after_the_press_only_a_bar_that_counts_still_takes_notes():
    loop = recorded(0, ends=1)
    play(loop, 6, key=64)
    assert heard(loop, 8, 12) == [(8, 60), (10, 64)]
    loop = recorded(0, 4, 8, ends=12.5)  # bar 4 is empty when the press comes
    play(loop, 17, key=64)
    assert heard(loop, 20, 36) == [(20, 60), (24, 60), (28, 60)]


def test_a_layer_goes_on_round_after_round_and_never_changes_the_length():
    loop = recorded(0, ends=3)
    loop.press(8.5)
    play(loop, 12.5, key=62)
    assert heard(loop, 16, 20) == [(16, 60), (16.5, 62)]  # while it is still recorded
    play(loop, 17.5, 22, key=64)
    loop.press(22.7)
    assert (loop.bars, len(loop.layers)) == (1, 2)
    assert heard(loop, 24, 28) == [(24, 60), (24.5, 62), (25.5, 64), (26, 64)]


def test_eight_layers_are_the_most():
    loop = layered(MOST_LAYERS)
    assert loop.full and len(loop.layers) == 8
    loop.press(100)
    assert loop.state is State.PLAYING
    loop.undo(100)
    loop.press(100)
    assert loop.state is State.LAYER_WAITING


# Undo and clear


def test_undo_takes_the_last_layer_and_then_brings_it_back():
    loop = layered(3)
    all_three = heard(loop, 40, 44)
    loop.undo(30)
    assert heard(loop, 40, 44) == [note for note in all_three if note[1] != 62]
    assert loop.can_bring_back
    loop.undo(30)
    assert heard(loop, 40, 44) == all_three
    assert not loop.can_bring_back


def test_undo_of_the_only_layer_and_clear_can_both_be_taken_back():
    for loop, away in ((layered(1), Loop.undo), (layered(3), Loop.clear)):
        before = heard(loop, 40, 44)
        away(loop, 30)
        assert loop.state is State.EMPTY and not heard(loop, 40, 44)
        loop.undo(33)
        assert loop.state is State.PLAYING and heard(loop, 40, 44) == before


def test_what_is_gone_comes_back_only_until_something_new_is_played():
    loop = layered(3)
    loop.undo(30)
    loop.press(30)
    assert loop.can_bring_back
    play(loop, 32.5, key=70)
    assert not loop.can_bring_back
    loop.press(35)
    loop.undo(35)
    assert len(loop.layers) == 2  # the new one is gone, and the old one stays gone


def test_undo_while_recording():
    loop = Loop()
    loop.press(0)
    play(loop, 4, 5)
    loop.undo(6)
    assert loop.state is State.EMPTY and loop.can_bring_back
    loop.undo(6.5)
    assert loop.state is State.PLAYING and heard(loop, 8, 12) == [(8, 60), (9, 60)]
    loop.press(9)
    loop.tick(12)
    loop.undo(13)  # a layer in which nothing was played: only that ends
    assert loop.state is State.PLAYING and len(loop.layers) == 1


def test_undo_while_waiting_goes_on_waiting():
    loop = layered(2)
    loop.press(30)
    loop.undo(30.5)
    assert loop.state is State.LAYER_WAITING and len(loop.layers) == 1
    loop.undo(30.6)
    assert loop.state is State.LAYER_WAITING and len(loop.layers) == 2
    loop.undo(30.7)
    loop.tick(32)
    assert loop.state is State.LAYER


# The beat


@pytest.mark.parametrize("moment", ["first", "layer", "undone"])
def test_the_loop_ends_with_the_beat_and_begins_with_the_next_one(moment):
    loop = Loop()
    loop.press(1)
    play(loop, 4, 9, 13)
    if moment != "first":
        loop.press(13)
        loop.tick(21)
        loop.press(23)
        play(loop, 24.5, key=65)
    if moment == "undone":
        loop.undo(26)
    loop.beat_ends(26)
    loop.beat_starts()
    layer = [(4.5, 65)] if moment == "layer" else []
    assert loop.state is State.PLAYING
    assert heard(loop, 0, 16) == sorted([(0, 60), (5, 60), (9, 60), *layer])
    assert heard(loop, 16, 32) == [(at + 16, key) for at, key in heard(loop, 0, 16)]
    if moment == "undone":
        loop.undo(1)
        assert (4.5, 65) in heard(loop, 0, 16)


def test_waiting_ends_with_the_beat():
    loop = Loop()
    loop.press(1)
    loop.beat_ends(2)
    assert loop.state is State.EMPTY


# The notes


def test_timing_moves_half_way_to_the_nearest_step():
    assert tidied(1.1, 4) == pytest.approx(1.05, abs=0.001)
    assert tidied(1.2, 4) == pytest.approx(1.225, abs=0.001)
    assert tidied(1.3, 3) == pytest.approx((1.3 + 4 / 3) / 2, abs=0.001)
    assert tidied(1.25, 2) == 1.25  # a sixteenth over a beat in eighths stays


def test_an_early_first_note_belongs_to_the_first_beat():
    loop = Loop()
    loop.press(1)
    play(loop, 3.6, key=50)  # too early to be meant for the bar
    play(loop, 3.9, 5)
    loop.press(7)
    assert heard(loop, 8, 12) == [(8, 60), (9, 60)]


def test_a_note_just_before_the_end_is_not_heard_twice():
    loop = Loop()
    loop.press(1)
    play(loop, 4, 7.96, length=0.2)
    loop.press(7.97)
    second = loop.layers[0][1] if loop.layers else loop._new[1]
    second.at = 8  # tidied all the way
    assert heard(loop, 8, 12) == [(8, 60)]
    assert heard(loop, 12, 16) == [(12, 60), (12, 60)]


def test_a_key_still_down_at_the_end_lasts_until_there():
    loop = Loop()
    loop.press(1)
    loop.key_on(60, 90, 6, 0, C, 4)
    loop.press(7)
    ahead = loop.notes(20, C, ALL)
    loop.tick(8)
    assert ahead == loop.notes(20, C, ALL)
    assert ahead[0].beats == 2
    loop.key_off(60, 11)
    assert loop.notes(20, C, ALL) == ahead


def test_every_note_comes_exactly_once_in_every_round():
    loop = recorded(*(i * 0.337 for i in range(47)), ends=15.9, steps=3)
    count = len(loop._new)
    for round_ in range(1, 400, 57):
        begins = 4 + round_ * 16
        assert len(heard(loop, begins, begins + 16)) == count


def test_it_moves_with_the_wheel_the_shorter_way():
    loop = recorded(0, ends=1)
    moved = {home: heard(loop, 8, 12, home)[0][1] - 60 for home in range(12)}
    assert moved == {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: -6, 7: -5, 8: -4, 9: -3, 10: -2, 11: -1}


def test_layers_from_two_keys_meet_in_one():
    loop = recorded(0, ends=1, key=64)  # E in C
    loop.press(9)
    play(loop, 13, key=71, home=G)  # B in G, which is the same note of the key
    assert [key % 12 for _, key in heard(loop, 16, 20, G)] == [11, 11]
    assert [key % 12 for _, key in heard(loop, 16, 20, C)] == [4, 4]


def test_every_note_is_safe_in_every_style_and_the_original_stays():
    for old in STYLES:
        scale = [pitch_class(note) for note in old.scale_notes(1)]
        keys = [60 + step for step in range(24) if step % 12 in scale]
        loop = Loop()
        loop.press(0)
        for i, key in enumerate(keys):
            play(loop, 4 + i * 0.25, key=key)
        loop.press(7.9)
        original = [key for _, key in heard(loop, 8, 12, C, scale)]
        assert original == keys
        for new in STYLES:
            for home in range(-4, 8):
                safe = [pitch_class(note) for note in new.scale_notes(home)]
                found = [key for _, key in heard(loop, 8, 12, pitch_class(home), safe)]
                assert {key % 12 for key in found} <= set(safe)
                by = (pitch_class(home) + 6) % 12 - 6
                assert all(abs(a + by - b) <= 2 for a, b in zip(keys, found, strict=True))
        assert [key for _, key in heard(loop, 8, 12, C, scale)] == keys


def test_the_highest_and_lowest_keys_stay_in_range():
    for key in (0, 1, 126, 127):
        for by in (-6, 6):
            assert 0 <= fitted(key, by, [0, 2, 4, 7, 9]) <= 127
