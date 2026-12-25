import random
import re
from pathlib import Path

import pytest
from helpers import FakeSound

from fifthwheel.bass import LINES, PAUSES
from fifthwheel.bass import tones as bass_tones
from fifthwheel.beats import LEAD_SECONDS
from fifthwheel.device import LIGHT_VALUES, DialAt, DialTurn, Key, Pad
from fifthwheel.jam import Jam
from fifthwheel.lessons import PRACTICE_BEAT, STEPS, Lessons, tones
from fifthwheel.music import KINDS
from fifthwheel.songs import SONGS, chord


@pytest.fixture
def lessons():
    sound = FakeSound()
    lessons = Lessons(sound, Jam(sound).dials)
    sound.take()
    return lessons


def choose(lessons, title, step=1):
    while lessons.song.title != title:
        press(lessons, 8)
    press(lessons, 8 + step)
    lessons.sound.take()


def press(lessons, pad, now=0.0):
    lessons.handle(Pad(pad, True, 50), now)
    lessons.handle(Pad(pad, False, 0), now)


def to_press(lessons):
    """The one pad that the cards say to press, now or in some beats."""
    roles = {n: p.role for n, p in lessons.pads().items()}
    (pad,) = [n for n, r in roles.items() if r in ("Start", "Press now") or r.startswith("In ")]
    return pad


def play_pads(lessons, start=0.0, seconds=0.0):
    """One round, pressing the pad that is asked for. `start` is the first beat."""
    if here(lessons) == "Beat" and lessons.beat_from is None:
        start_beat(lessons, start)
    for i in range(len(lessons.song.round)):
        press(lessons, to_press(lessons), start + i * seconds)


def start_beat(lessons, first_beat):
    """Starts the count-in so that the first bar begins then."""
    press(lessons, to_press(lessons), first_beat - LEAD_SECONDS - 4 * 60 / lessons.bpm)


def play(lessons, *notes):
    for note in notes:
        lessons.handle(Key(note, 80), 0)
    for note in notes:
        lessons.handle(Key(note, 0), 0)


def marked(lessons):
    """The keys the page marks, as notes."""
    return [48 + i for i, k in enumerate(lessons.view()["keys"]) if k["kind"] == "press"]


def here(lessons):
    (name,) = [s["name"] for s in lessons.view()["steps"] if s["state"] == "You are here"]
    return name


def cards(lessons):
    return [c["note"] for c in lessons.view()["chords"] if c["state"] == "done"]


@pytest.mark.parametrize("song", SONGS, ids=lambda s: s.title)
def test_every_song_can_be_learned_by_following_the_page(lessons, song):
    choose(lessons, song.title)
    play_pads(lessons)
    assert here(lessons) == "Beat"
    play_pads(lessons, 100, song.beats * 60 / song.bpm)
    for step in ("Root", "Chords"):
        assert here(lessons) == step
        for _ in song.round:
            play(lessons, *marked(lessons))
    assert "You can play" in lessons.view()["feedback"]
    assert [lessons.pads()[n].label for n in range(9, 13)] == [f"✓ {name}" for name in STEPS]


def test_songs_fit_the_pads():
    for song in SONGS:
        assert 2 <= len(song.chords) <= 6
        assert song.home in {c.root for c in song.chords}
        assert len(song.round) * song.beats % 16 == 0  # whole lines of four bars
        assert 40 <= song.bpm <= 160


def test_a_wrong_pad_sounds_and_the_song_waits(lessons):
    choose(lessons, "Knockin' on Heaven's Door")
    press(lessons, 1)
    press(lessons, 3)
    assert [c[0] for c in lessons.sound.take()] == ["chord_on", "chord_on"]
    assert lessons.view()["feedback"] == "That was Am. Now find D, pad 2."
    assert lessons.view()["say"] == "Press D, pad 2"
    assert (lessons.pads()[2].role, lessons.pads()[2].blink) == ("Press now", True)
    press(lessons, 2)
    assert cards(lessons) == ["Right", "Found it"]


def test_a_round_with_a_mistake_is_played_again(lessons):
    choose(lessons, "Riptide")
    press(lessons, 3)
    play_pads(lessons)
    assert here(lessons) == "Pads"
    assert "once more" in lessons.view()["feedback"]
    play_pads(lessons)
    assert here(lessons) == "Beat"


def test_pads_without_a_chord_do_nothing(lessons):
    choose(lessons, "Riptide")
    for pad in (4, 5, 6):
        press(lessons, pad)
    assert lessons.sound.take() == []
    assert lessons.clean


def test_the_blinking_pad_starts_the_count_in(lessons):
    choose(lessons, "Knockin' on Heaven's Door", 2)
    assert (lessons.pads()[1].role, lessons.pads()[1].blink) == ("Start", True)
    press(lessons, 2)  # another chord, only to hear it
    assert [c[0] for c in lessons.sound.take()] == ["chord_on"]
    assert lessons.clean
    press(lessons, 1)
    assert [(c[0], *c[2:]) for c in lessons.sound.take()] == [
        ("chord_off",), ("beat_start", lessons.bpm, 4),
    ]  # fmt: skip
    assert cards(lessons) == []
    press(lessons, 14)
    assert [c[0] for c in lessons.sound.take()] == ["beat_stop"]
    assert lessons.pads()[14].colour == "off"


@pytest.mark.parametrize(
    "beats, note",
    [
        (4, "On the beat"),
        (4.3, "On the beat"),
        (3.7, "On the beat"),
        (8, "On the beat"),  # missed one, took the next
        (5, "A little late"),
        (3, "A little early"),
        (0.1, "A little early"),  # twice at once
    ],
)
def test_timing_is_told_in_words(lessons, beats, note):
    choose(lessons, "Knockin' on Heaven's Door", 2)
    beat = 60 / lessons.bpm
    start_beat(lessons, 10)
    press(lessons, 1, 10)
    press(lessons, 2, 10 + beats * beat)
    assert cards(lessons) == ["On the beat", note]
    press(lessons, 3, 10 + 12 * beat)  # one early or late chord does not spoil the next
    assert cards(lessons)[-1] == "On the beat"


def test_a_round_out_of_time_is_played_again(lessons):
    choose(lessons, "Riptide", 2)
    play_pads(lessons, 10, 1.3 * 4 * 60 / lessons.bpm)
    assert here(lessons) == "Beat"
    assert "once more" in lessons.view()["feedback"]


def test_a_new_tempo_keeps_the_count(lessons):
    choose(lessons, "Knockin' on Heaven's Door", 2)
    lessons.handle(DialAt(2, 0), 0)
    lessons.dials[2].set(60)
    start_beat(lessons, 10)
    press(lessons, 1, 10)
    lessons.handle(DialAt(2, 127), 12)  # after two beats, to 160 BPM
    assert lessons.bpm == 160
    (call, _, bpm) = lessons.sound.take()[-1]
    assert (call, bpm) == ("beat_change", 160)
    press(lessons, 2, 12 + 2 * 60 / 160)
    assert cards(lessons)[-1] == "On the beat"


def test_only_the_root_sounds_in_any_octave(lessons):
    choose(lessons, "Knockin' on Heaven's Door", 3)
    play(lessons, 50)  # D, but G is wanted
    assert lessons.sound.take() == []
    assert lessons.view()["feedback"] == "Not that key. Look for G."
    play(lessons, 79)
    calls = [c[:2] for c in lessons.sound.take()]
    assert ("key_on", 79) in calls and calls[-1] == ("key_off", 79)
    assert lessons.view()["say"] == "Play D on the keys"


def test_a_chord_counts_when_all_its_keys_are_held(lessons):
    choose(lessons, "Knockin' on Heaven's Door", 4)
    assert lessons.view()["say"] == "Play G, B and D together"
    for note in (55, 59, 62):
        play(lessons, note)
    assert cards(lessons) == []  # one after the other, not together
    for note in (59, 62, 67):  # another inversion
        lessons.handle(Key(note, 80), 0)
    assert cards(lessons) == ["Right"]
    # D is part of the next chord as well, so it may stay down.
    lessons.handle(Key(59, 0), 0)
    lessons.handle(Key(67, 0), 0)
    assert lessons.view()["hint"] == "You hold D. Add F♯ and A."
    lessons.handle(Key(66, 80), 0)
    lessons.handle(Key(69, 80), 0)
    assert cards(lessons) == ["Right", "Right"]


def test_the_same_chord_twice_needs_a_new_press(lessons):
    choose(lessons, "Stand by Me", 4)
    for note in (55, 59, 62):
        lessons.handle(Key(note, 80), 0)
    assert len(cards(lessons)) == 1
    assert "Lift your fingers" in lessons.view()["hint"]
    lessons.handle(Key(55, 0), 0)
    lessons.handle(Key(55, 80), 0)
    assert len(cards(lessons)) == 2


def test_every_key_that_sounds_is_let_go(lessons):
    choose(lessons, "Knockin' on Heaven's Door", 4)
    lessons.handle(Key(55, 80), 0)
    press(lessons, 8)  # another song, with the key still down
    lessons.handle(Key(55, 0), 0)
    assert lessons.sound.take() == [("key_on", 55, 80), ("key_off", 55)]


def test_a_chord_from_a_pad_ends_when_the_keys_take_over(lessons):
    choose(lessons, "Knockin' on Heaven's Door", 4)
    press(lessons, 1)  # to hear it
    assert cards(lessons) == []
    lessons.handle(Key(55, 80), 0)
    assert [c[0] for c in lessons.sound.take()] == ["chord_on", "key_on", "chord_off"]


def test_stop_ends_every_sound_and_keeps_the_place(lessons):
    choose(lessons, "Riptide")
    lessons.handle(DialAt(2, 20), 0)
    play_pads(lessons)
    press(lessons, 1)
    lessons.stop()
    assert lessons.sound.take()[-1] == ("silence",)
    assert (lessons.ringing, lessons.beat_from, lessons.held) == (None, None, set())
    assert (here(lessons), lessons.view()["steps"][0]["state"]) == ("Beat", "Done")
    before = lessons.bpm
    lessons.handle(DialAt(2, 100), 0)  # turned meanwhile, so it only shows where it is
    assert lessons.bpm == before


def test_a_dial_never_passes_its_end(lessons):
    lessons.dials[2].set(80)
    lessons.handle(DialAt(2, 100), 0)
    lessons.handle(DialAt(2, 127), 0)
    assert lessons.view()["dials"][0]["value"] == 1


def test_volumes_are_shared_with_jam():
    sound = FakeSound()
    jam = Jam(sound)
    lessons = Lessons(sound, jam.dials)
    lessons.handle(DialAt(4, 127), 0)
    lessons.handle(DialAt(4, 0), 0)
    assert sound.take()[-1] == ("level", "chords", 0)
    assert jam.dials[4].value == 0
    assert [d["number"] for d in lessons.view()["dials"]] == [2, 3, 4, 5]


def test_chord_tones_are_spelled_right():
    spelled = {s.title: [" ".join(tones(c).values()) for c in s.chords] for s in SONGS}
    expected = {
        "With or Without You": ["D F♯ A", "A C♯ E", "B D F♯", "G B D"],
        "Let It Be": ["C E G", "G B D", "A C E", "F A C"],
        "Three Little Birds": ["A C♯ E", "E G♯ B", "D F♯ A"],
        "Creep": ["G B D", "B D♯ F♯", "C E G", "C E♭ G"],
        "Enter Sandman": ["F♯ C♯", "B F♯", "E B"],
        "Smells Like Teen Spirit": ["F C", "B♭ F", "A♭ E♭", "D♭ A♭"],
    }
    assert {title: spelled[title] for title in expected} == expected
    for song in SONGS:
        for c in song.chords:
            assert list(tones(c)) == c.pitch_classes()


def test_chord_names_are_read_with_sharps_and_flats():
    names = ["G", "Am", "F#5", "Bb5", "Bbm7", "C#"]
    assert [chord(n).name for n in names] == ["G", "Am", "F♯5", "B♭5", "B♭m7", "C♯"]
    assert all(c.kind in KINDS for s in SONGS for c in s.round)


def test_a_power_chord_is_two_keys(lessons):
    choose(lessons, "Smells Like Teen Spirit", 4)
    view = lessons.view()
    assert view["say"] == "Play F and C together"
    assert view["hint"].startswith("A power chord has only two notes. Hold both.")
    assert [k["name"] for k in view["keys"] if k["name"]] == ["F", "C"]
    lessons.handle(Key(57, 80), 0)  # the third
    assert lessons.view()["feedback"] == "Not that key. Look for F and C."
    lessons.handle(Key(53, 80), 0)
    assert lessons.view()["hint"] == "You hold F. Add C."
    lessons.handle(Key(60, 80), 0)
    assert cards(lessons) == ["Found it"]
    assert lessons.view()["say"] == "Play B♭ and F together"


def test_power_chords_have_their_own_word_and_a_home(lessons):
    choose(lessons, "Smells Like Teen Spirit")
    pads = lessons.pads()
    assert [(pads[n].label, pads[n].colour) for n in range(1, 5)] == [
        ("F5", "magenta"),
        ("B♭5", "yellow"),
        ("A♭5", "yellow"),
        ("D♭5", "yellow"),
    ]
    assert (pads[1].role, pads[2].role) == ("Press now", "Power")


def test_the_page_says_which_song_it_is(lessons):
    places = []
    for _ in SONGS:
        places.append(lessons.view()["song"]["place"])
        press(lessons, 8)
    assert places == [f"{n} of {len(SONGS)}" for n in range(1, len(SONGS) + 1)]
    assert lessons.song is SONGS[0]  # round again


@pytest.mark.parametrize("song", SONGS, ids=lambda s: s.title)
def test_every_song_has_a_whole_page_at_every_step(lessons, song):
    for step in range(1, 5):
        choose(lessons, song.title, step)
        view = lessons.view()
        assert (view["song"]["title"], view["song"]["key"]) == (song.title, song.key)
        assert [c["name"] for c in view["chords"]] == [c.name for c in song.round]
        assert view["say"] and view["hint"]
        marks = {k["name"] for k in view["keys"] if k["kind"] == "press"}
        names = list(tones(song.round[0]).values())
        assert marks == {1: set(), 2: set(), 3: {names[0]}, 4: set(names)}[step]
        labels = [lessons.pads()[n].label for n in range(1, 7)]
        assert [label for label in labels if label] == [c.name for c in song.chords]


def test_views_are_always_drawable(lessons):
    rng = random.Random(14)
    for i in range(5000):
        event = rng.choice([
            Pad(rng.randint(1, 16), rng.random() < 0.7),
            Pad(rng.randint(1, 4), True),
            Key(rng.randint(36, 96), rng.choice([0, 80])),
            DialTurn(1, 1),
            DialAt(rng.randint(2, 8), rng.randint(0, 127)),
        ])  # fmt: skip
        lessons.handle(event, i / 3)
        lessons.tick(i / 3 + 0.1)
        pads, view = lessons.pads(), lessons.view()
        assert sorted(pads) == list(range(1, 17))
        assert all(p.colour in LIGHT_VALUES for p in pads.values())
        counting = lessons.beat_from is not None
        asked = here(lessons) in ("Pads", "Beat") and not counting
        assert sum(p.blink for p in pads.values()) == asked
        assert (view["count"] is not None) == counting
        if counting:
            assert 1 <= view["count"]["beat"] <= view["count"]["beats"]
            assert view["count"]["left"] >= 0
        assert len([c for c in view["chords"] if c["state"] == "now"]) == 1
        assert len(view["keys"]) == 25
        assert all(0 <= d["value"] <= 1 for d in view["dials"])


def practise(lessons):
    """Presses Practice so that the first bar begins at 0."""
    press(lessons, 15, -LEAD_SECONDS - 4 * 60 / lessons.bpm)


def beats_later(lessons, beats):
    """Follows the count up to just after this beat."""
    for half in range(-8, 2 * beats + 1):
        lessons.tick(half * 30 / lessons.bpm + 0.001)


@pytest.mark.parametrize("step", range(1, 5))
def test_practice_plays_drums_and_bass_and_leaves_the_chords_to_the_player(lessons, step):
    choose(lessons, "Riptide", step)  # Am G C C Am G C C
    practise(lessons)
    calls = lessons.sound.take()
    (bass,) = [call[1] for call in calls if call[0] == "bass_song" and call[1]]
    roots = [bass(beat)[0] % 12 for beat in range(0, 40, 4)]
    assert roots == [9, 7, 0, 0, 9, 7, 0, 0, 9, 7]  # and round again
    beats_later(lessons, 100)  # three rounds
    assert not [c for c in lessons.sound.take() if c[0] in ("chord_on", "key_on", "beat_stop")]
    assert lessons.practising and lessons.pads()[15].colour == "white"


def test_practice_counts_to_each_chord_also_into_the_next_round(lessons):
    choose(lessons, "Riptide")
    practise(lessons)
    beats_later(lessons, -3)
    assert (lessons.view()["count"]["next"], lessons.view()["count"]["left"]) == ("Am", 3)
    beats_later(lessons, 31)  # the last beat of the round
    assert (lessons.view()["count"]["next"], lessons.view()["count"]["left"]) == ("Am", 1)
    assert [c["state"] for c in lessons.view()["chords"]] == ["done"] * 7 + ["now"]
    beats_later(lessons, 32)
    assert lessons.view()["count"]["left"] == 0
    assert [c["state"] for c in lessons.view()["chords"]] == ["now"] + ["later"] * 7


def test_in_practice_nothing_is_a_mistake_and_nothing_is_done(lessons):
    choose(lessons, "Riptide")
    practise(lessons)
    beats_later(lessons, 1)
    lessons.sound.take()
    for pad in (3, 2, 1) * 8:
        press(lessons, pad, 1.0)
    assert len([c for c in lessons.sound.take() if c[0] == "chord_on"]) == 24
    assert lessons.practising and not lessons.done and lessons.feedback == ""
    assert here(lessons) == "Pads"


def test_in_practice_every_key_sounds_and_the_chord_is_only_marked(lessons):
    for step in (3, 4):  # where the other keys are silent without Practice
        choose(lessons, "Riptide", step)
        practise(lessons)
        beats_later(lessons, 1)  # Am, and G comes
        lessons.sound.take()
        for note in range(48, 73):
            lessons.handle(Key(note, 80), 0)
            lessons.handle(Key(note, 0), 0)
        calls = lessons.sound.take()
        assert [c[1] for c in calls if c[0] == "key_on"] == list(range(48, 73))
        assert [c[1] for c in calls if c[0] == "key_off"] == list(range(48, 73))
        assert {note % 12 for note in marked(lessons)} == {7, 11, 2}
        assert lessons.feedback == "" and lessons.view()["practising"]


@pytest.mark.parametrize("pad", [15, 14, 13, 9, 8])
def test_practice_ends_with_its_pad_stop_listen_a_step_or_a_song(lessons, pad):
    choose(lessons, "Riptide")
    practise(lessons)
    lessons.sound.take()
    press(lessons, pad, 1.0)
    assert not lessons.practising
    assert ("beat_stop",) in lessons.sound.take()


def test_the_tempo_of_practice_keeps_its_beat(lessons):
    choose(lessons, "Riptide")
    practise(lessons)
    start = next(c for c in lessons.sound.take() if c[0] == "beat_start")
    lessons.handle(DialAt(2, 10), 1.0)
    lessons.handle(DialAt(2, 60), 1.0)
    changes = [c for c in lessons.sound.take() if c[0] == "beat_change"]
    assert changes and {c[1] for c in changes} == {start[1]}


# The page for a guitar and a bass


def test_the_guitar_page_gets_every_value_it_reads(lessons):
    script = (Path(__file__).parent.parent / "fifthwheel/static/guitar.js").read_text()
    names = set(re.findall(r"\bstand\.([a-z]+)", script)) - {"notice"}
    assert {"key", "chord", "frets", "tab", "chords"} <= names
    for step in range(1, 5):
        choose(lessons, "Riptide", step)
        assert names <= set(lessons.view()["stand"])


def test_the_guitar_page_follows_practice(lessons):
    choose(lessons, "Riptide")  # Am G C C
    practise(lessons)
    seen = []
    for beats in (-3, 0, 3, 4, 31, 32):
        beats_later(lessons, beats)
        stand = lessons.view()["stand"]
        seen.append((stand["title"], stand["chord"], stand["frets"], stand["after"]))
    assert seen == [
        ("Get ready", "Am", "x02210", "Starts in 3"),
        ("Play now", "Am", "x02210", "Then G in 4"),
        ("Play now", "Am", "x02210", "Then G in 1"),
        ("Play now", "G", "320003", "Then C in 4"),
        ("Play now", "C", "x32010", "Then Am in 1"),
        ("Play now", "Am", "x02210", "Then G in 4"),
    ]


@pytest.mark.parametrize("song", SONGS, ids=lambda s: s.title)
def test_the_tab_is_what_the_bass_of_practice_plays(lessons, song):
    choose(lessons, song.title)
    practise(lessons)
    (plays,) = [c[1] for c in lessons.sound.take() if c[0] == "bass_song" and c[1]]
    line = LINES[PRACTICE_BEAT]
    opens = {"G": 43, "D": 38, "A": 33, "E": 28}
    beats_later(lessons, -2)
    early = lessons.view()["stand"]
    beats_later(lessons, 0)
    assert early["tab"] == lessons.view()["stand"]["tab"]  # in the count-in it is the first chord
    for i in [*range(len(song.round)), len(song.round)]:  # and once more from the start
        beats_later(lessons, i * song.beats)
        tab = lessons.view()["stand"]["tab"]
        assert [row["string"] for row in tab] == list(opens)
        for half in range(2 * song.beats):
            place = 2 * i * song.beats + half
            notes = bass_tones(plays(place // 2))
            wanted = [notes[x] for when, x in line.half(place) if x not in PAUSES]
            assert all(when == 0 for when, _ in line.half(place) if _ not in PAUSES)
            shown = [opens[r["string"]] + int(r["frets"][half]) for r in tab if r["frets"][half]]
            assert shown == wanted


def test_the_bass_of_practice_can_be_off_for_a_real_one(lessons):
    choose(lessons, "Riptide")
    practise(lessons)
    (plays,) = [c[1] for c in lessons.sound.take() if c[0] == "bass_song" and c[1]]
    assert plays(0)
    press(lessons, 16)
    assert plays(0) == [] and lessons.practising
    assert (lessons.pads()[16].label, lessons.view()["stand"]["beat"][:12]) == (
        "Bass: off",
        "Without bass",
    )
    press(lessons, 16)
    assert plays(0)
    practise(lessons)  # ends it, so there is no bass to speak of
    assert lessons.view()["stand"]["beat"] == f"{lessons.bpm} BPM"
