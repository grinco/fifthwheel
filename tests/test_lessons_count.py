"""The counter of Lessons, and Listen."""

import dataclasses

import pytest
from helpers import FakeSound
from test_lessons import cards, here, press, start_beat

from fifthwheel.device import DialAt, Key
from fifthwheel.jam import Jam
from fifthwheel.lessons import Lessons
from fifthwheel.songs import Song

SONG = Song("Made up", "Nobody", "G", 60, "G D D C")  # one beat is one second


def learn(song, monkeypatch):
    monkeypatch.setattr("fifthwheel.lessons.SONGS", (song,))
    sound = FakeSound()
    lessons = Lessons(sound, Jam(sound).dials)
    sound.take()
    return lessons


@pytest.fixture
def lessons(monkeypatch):
    return learn(SONG, monkeypatch)


def count(lessons, now):
    """The page at this time: the beat, and the next chord with the beats left."""
    lessons.tick(now)
    shown = lessons.view()["count"]
    return shown and (shown["beat"], shown["next"], shown["left"])


def beat_step(lessons):
    press(lessons, 10)
    start_beat(lessons, 10)
    lessons.sound.take()


def test_the_count_leads_to_the_first_chord(lessons):
    beat_step(lessons)
    assert lessons.view()["count"]["label"] == "Count in"
    assert [count(lessons, t + 0.01) for t in (6, 7, 8, 9, 10)] == [
        (1, "G", 4), (2, "G", 3), (3, "G", 2), (4, "G", 1), (1, "G", 0),
    ]  # fmt: skip
    assert lessons.pads()[1].role == "Press now"


def test_the_count_says_when_the_next_chord_comes(lessons):
    beat_step(lessons)
    count(lessons, 10)
    press(lessons, 1, 10.1)
    assert count(lessons, 10.1) == (1, "D", 4)
    assert [count(lessons, t + 0.01) for t in (11, 12, 13, 14)] == [
        (2, "D", 3), (3, "D", 2), (4, "D", 1), (1, "D", 0),
    ]  # fmt: skip


def test_the_count_after_a_missed_and_an_early_chord(lessons):
    beat_step(lessons)
    assert count(lessons, 10.4) == (1, "G", 0)
    assert count(lessons, 10.6) == (1, "G", 4)  # a press is late now, so it no longer says "now"
    assert count(lessons, 11.01) == (2, "G", 3)  # missed, so take the next change
    press(lessons, 1, 13.8)  # that one, a little early but right
    assert cards(lessons) == ["On the beat"]
    assert count(lessons, 13.9) == (4, "D", 5)  # not the change that was just played
    assert count(lessons, 14.01) == (1, "D", 4)


@pytest.mark.parametrize("beats", [1, 2, 3, 8])
def test_chords_of_any_length_are_counted(monkeypatch, beats):
    lessons = learn(dataclasses.replace(SONG, beats=beats), monkeypatch)
    beat_step(lessons)
    count(lessons, 10)
    press(lessons, 1, 10)
    shown = [count(lessons, 10.01 + t) for t in range(beats + 1)]
    assert shown == [(t + 1, "D", beats - t) for t in range(beats)] + [(1, "D", 0)]


def test_a_press_during_the_count_in_is_no_mistake(lessons):
    beat_step(lessons)
    press(lessons, 1, 8)
    assert cards(lessons) == [] and lessons.clean
    assert "Wait for the 1" in lessons.view()["feedback"]
    press(lessons, 1, 9.7)
    assert cards(lessons) == ["On the beat"]


def test_the_pad_to_press_flashes_on_the_beat(lessons):
    beat_step(lessons)
    lit = []
    for quarter in range(8):
        lessons.tick(8.01 + quarter / 4)
        lit.append(lessons.pads()[1].colour != "off")
    assert lit == [True, True, False, False] * 2


@pytest.mark.parametrize("start", [beat_step, lambda lessons: press(lessons, 13, 5.98)])
def test_a_new_tempo_keeps_the_place(lessons, start):
    start(lessons)
    assert count(lessons, 8.5) == (3, "G", 2)
    lessons.handle(DialAt(2, 0), 8.5)
    lessons.dials[2].position = 0
    lessons.handle(DialAt(2, 127), 8.5)
    assert lessons.bpm == 160
    assert count(lessons, 8.5) == (3, "G", 2)
    assert count(lessons, 8.5 + 0.49 * 60 / 160) == (3, "G", 2)
    assert count(lessons, 8.5 + 0.51 * 60 / 160) == (4, "G", 1)
    assert count(lessons, 8.5 + 1.51 * 60 / 160) == (1, "G", 0)


def test_the_count_follows_the_drums_that_are_heard(lessons):
    beat_step(lessons)
    lessons.sound.place = 0.98  # the sound card is 20 ms behind, too little to matter
    assert count(lessons, 11) == (2, "G", 3)
    lessons.sound.place = 0.9
    assert count(lessons, 11) == (1, "G", 4)
    lessons.sound.place = None
    assert count(lessons, 11.11) == (2, "G", 3)


def test_it_says_when_to_look_again(lessons):
    assert lessons.due == float("inf")
    assert lessons.tick(5) is False
    beat_step(lessons)
    assert lessons.tick(6.01) is False
    assert lessons.due == pytest.approx(6.5)
    assert lessons.tick(6.51) is True
    press(lessons, 14)
    assert lessons.due == float("inf")


@pytest.mark.parametrize("step", [9, 10, 11, 12])
def test_listen_plays_one_round_in_time(lessons, step):
    press(lessons, step)
    name = here(lessons)
    lessons.sound.take()
    press(lessons, 13, 5.98)  # the first bar begins at 10
    changes = {}
    for i in range(3000):
        now = 5.98 + i / 100
        lessons.tick(now)
        for call in lessons.sound.take():
            if call[0] == "chord_on":
                shown = lessons.view()["count"]
                changes[round(now, 1)] = lessons.ringing.name
                assert shown["left"] == 0
                assert shown["next"] == lessons.ringing.name
                (pad,) = [n for n in range(1, 7) if lessons.pads()[n].colour == "white"]
                assert lessons.pads()[pad].label == lessons.ringing.name
            elif call[0] == "beat_stop":
                ended = now
    assert changes == {10: "G", 14: "D", 18: "D", 22: "C"}
    assert 25.8 < ended < 26  # before the drums begin another bar
    assert (lessons.listening, lessons.ringing, lessons.view()["count"]) == (False, None, None)
    assert (here(lessons), cards(lessons), lessons.clean) == (name, [], True)
    assert lessons.done == set()


def test_listen_counts_to_the_next_chord_and_the_end(lessons):
    press(lessons, 13, 5.98)
    assert count(lessons, 9.01) == (4, "G", 1)
    assert [count(lessons, t + 0.01) for t in (10, 11, 13, 14, 23)] == [
        (1, "G", 0), (2, "D", 3), (4, "D", 1), (1, "D", 0), (2, "End", 3),
    ]  # fmt: skip


STOPPERS = {
    "chord": lambda lessons: press(lessons, 3, 12),
    "listen": lambda lessons: press(lessons, 13, 12),
    "stop": lambda lessons: press(lessons, 14, 12),
    "step": lambda lessons: press(lessons, 11, 12),
    "song": lambda lessons: press(lessons, 8, 12),
    "key": lambda lessons: lessons.handle(Key(50, 80), 12),
    "mode": lambda lessons: lessons.stop(),
}


@pytest.mark.parametrize("stopper", STOPPERS)
def test_listen_stops_at_once(lessons, stopper):
    press(lessons, 12)
    press(lessons, 13, 5.98)
    lessons.tick(10.1)
    lessons.sound.take()
    STOPPERS[stopper](lessons)
    calls = [c[0] for c in lessons.sound.take()]
    assert calls[:2] == ["beat_stop", "chord_off"]
    assert not {"chord_on", "key_on", "beat_start"} & set(calls)
    assert (lessons.listening, lessons.beat_from, lessons.ringing) == (False, None, None)
    assert (cards(lessons), lessons.clean, lessons.view()["feedback"]) == ([], True, "")
