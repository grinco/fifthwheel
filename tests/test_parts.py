"""Verse, chorus and the song made of both: which plays when, and how it is heard. Sound is
rendered, not played."""

import random

import numpy as np
import pytest
from helpers import FakeSound
from test_loop_sound import held, key, loop_pad, tempo
from test_recorder import Player as Recorded
from test_recorder import assert_same_music
from test_repeat import Rendered, wait
from test_sound import Rendered as Loud
from test_sound import clips_from, loudest_peak

from fifthwheel import reverb, sound
from fifthwheel.beats import BEATS, DRUMS
from fifthwheel.device import DialTurn, Key, Pad
from fifthwheel.jam import Jam
from fifthwheel.loop import Heard, State
from fifthwheel.loop_sound import LOOP_CHANNELS
from fifthwheel.parts import Section, louder
from fifthwheel.repeat import READY_CHORUS
from fifthwheel.styles import STYLES
from fifthwheel.tracks import Tracks


@pytest.fixture
def tracks():
    tracks = Tracks(Jam(FakeSound()))
    tracks.jam.sound.take()
    return tracks


def at(tracks, place):
    tracks.jam.sound.place = place
    tracks.jam.tick()


def press(tracks, number, now=0.0):
    for event in (Pad(number, True, 90), Pad(number, False)):
        if not tracks.handle(event, now):
            tracks.jam.handle(event, now)


def hold(tracks, now=0.0):
    tracks.handle(Pad(15, True, 90), now)
    tracks.tick(now + 0.4)
    assert tracks.jam.parts.place is None
    assert tracks.tick(now + 0.5)
    assert not tracks.tick(now + 0.6)  # only once
    tracks.handle(Pad(15, False), now + 0.7)


def beat_on(tracks, place=0.0):
    press(tracks, 14)
    at(tracks, place)


def verse_round(tracks, count=4):
    """The player's own round, a chord on every bar from beat 0, and it repeats."""
    beat_on(tracks)
    for i in range(count):
        at(tracks, i * 4)
        press(tracks, (2, 1, 3, 5)[i])
    at(tracks, count * 4 - 1)
    press(tracks, 11)


def card(tracks, number=15):
    pad = tracks.pads()[number]
    return pad.label, pad.colour, pad.blink


# Which part plays


def test_ready_made_rounds_of_the_chorus_in_c():
    """As in the sources that the design names."""
    names = {s.name: [s.chords(1)[pad - 1].name for pad in READY_CHORUS[s.name]] for s in STYLES}
    assert {style: " ".join(chords) for style, chords in names.items()} == {
        "Folk": "F C G Am",
        "Rock": "A♭5 B♭5 C5 C5",
        "Blues": "F7 F7 C7 C7 G7 F7 C7 G7",
        "Country": "F C G7 C",
        "Funk": "E♭maj7 B♭ Cm7 Cm7",
        "Jazz": "Cmaj7 Am7 Dm7 G7",
    }


@pytest.mark.parametrize(
    ("place", "change"), [(15.0, 16), (15.4, 16), (15.6, 32), (17, 32), (31.4, 32)]
)
def test_the_chorus_begins_when_the_round_is_over(tracks, place, change):
    verse_round(tracks)
    at(tracks, place)
    press(tracks, 15)
    jam, parts = tracks.jam, tracks.jam.parts
    assert parts.change == change
    assert card(tracks) == ("Chorus: waiting", "white", True)
    assert parts.at(change - 0.1) is parts.verse and parts.at(change) is parts.chorus
    at(tracks, change - 0.01)
    assert parts.now is parts.verse and not jam.busier
    at(tracks, change)
    assert parts.now is parts.chorus and jam.busier and jam.repeat.on
    assert card(tracks) == ("Chorus", "white", False)
    press(tracks, 15)
    assert parts.change == change + 16
    at(tracks, change + 16)
    assert parts.now is parts.verse and not jam.busier
    assert jam.repeat.round.own and jam.repeat.round.start == change + 16
    assert card(tracks) == ("Verse", "cyan", False)


def test_the_fill_is_in_the_last_bar_before_another_part(tracks):
    verse_round(tracks)
    press(tracks, 15)
    halves = [tracks.jam._section(half) for half in range(2 * 10, 2 * 18)]
    fills = [i / 2 + 10 for i, section in enumerate(halves) if section.fill]
    assert fills == [12 + i / 2 for i in range(8)]
    assert {s.start for s in halves[12:]} == {16} and halves[12].chorus and not halves[11].chorus
    assert halves[12].pattern == halves[11].pattern + 1


def test_a_second_press_stays_in_the_part(tracks):
    verse_round(tracks)
    press(tracks, 15)
    press(tracks, 15)
    assert card(tracks) == ("Verse", "cyan", False)
    at(tracks, 40)
    assert tracks.jam.parts.now.name == "Verse" and tracks.jam.repeat.on


@pytest.mark.parametrize("number", [1, 11])
def test_without_a_round_there_is_nothing_to_wait_for(tracks, number):
    """A chord pad, or pad 11, ends the repeating, and with it the song or the change."""
    for start in (lambda: press(tracks, 15), lambda: hold(tracks)):
        verse_round(tracks)
        start()
        press(tracks, number)
        assert tracks.jam.parts.change is None and tracks.jam.parts.place is None
        at(tracks, 60)
        assert tracks.jam.parts.now is tracks.jam.parts.verse
        press(tracks, 14)


def test_pad_15_repeats_the_chords_if_they_do_not_yet(tracks):
    beat_on(tracks, 1)
    press(tracks, 15)
    assert tracks.jam.repeat.on and not tracks.jam.repeat.round.own
    assert tracks.jam.parts.change == 4 + 16  # the ready-made round from the next bar


def test_without_a_beat_pad_15_changes_the_part_at_once(tracks):
    press(tracks, 15)
    assert card(tracks) == ("Chorus", "white", False) and not tracks.jam.playing
    press(tracks, 14)
    press(tracks, 11)
    at(tracks, 0.1)
    assert tracks.jam.repeat.round.pads == {0: 1, 4: 2, 8: 3, 12: 5}


def test_the_whole_song_and_its_end(tracks):
    hold(tracks)
    jam, parts = tracks.jam, tracks.jam.parts
    assert next(c for c in jam.sound.take() if c[0] == "beat_start")[3] == 4  # clicks
    seen, chords = [], []
    for half in range(-8, 2 * 116 + 1):
        if half % 2 == 0 and half >= 0 and jam.playing:  # as the drums ask
            jam._next_chord(half // 2)
        at(tracks, half / 2)
        if half >= 0 and half % 32 == 0:
            seen.append((parts.now.name, jam.part_words()))
            chords.append(jam.ringing and jam.ringing.name)
    names = ["verse", "verse", "chorus", "verse", "verse", "chorus", "chorus"]
    assert seen == [
        *((name.title(), f"Song: {name}, {i} of 7") for i, name in enumerate(names, start=1)),
        ("Chorus", "The song ends"),
    ]
    assert chords == ["G", "G", "C", "G", "G", "C", "C", "G"]  # the last one is home
    assert not jam.playing and jam.ringing is None and parts.now is parts.verse
    calls = [call[0] for call in jam.sound.take()]
    assert calls.count("beat_stop") == 1 and "chord_off" in calls
    jam.sound.place = -4
    hold(tracks, 10)
    assert parts.place == 0


def test_a_press_leaves_the_song_and_stays_in_the_part(tracks):
    verse_round(tracks)
    hold(tracks)
    assert card(tracks) == ("Song: verse", "white", False)
    at(tracks, 32.5)
    assert card(tracks)[0] == "Song: chorus"
    tracks.handle(Pad(15, True, 90), 9)
    assert card(tracks) == ("Chorus", "white", False)
    assert not tracks.tick(9.6)  # the same press does not begin the song again
    tracks.handle(Pad(15, False), 9.7)
    at(tracks, 100)
    assert tracks.jam.parts.now is tracks.jam.parts.chorus and tracks.jam.repeat.on


def test_the_song_from_the_chorus_waits_for_the_verse(tracks):
    press(tracks, 15)
    beat_on(tracks, 1)
    hold(tracks)
    assert card(tracks) == ("Song: waiting", "white", True)
    assert tracks.jam.part_words() == "The song begins in 5 bars"
    at(tracks, 20)
    assert card(tracks) == ("Song: verse", "white", False)


@pytest.mark.parametrize(("steps", "bars"), [(4, 4), (2, 12)])  # Funk has 2 bars, and Blues 12
def test_short_rounds_come_twice_in_the_song(tracks, steps, bars):
    for _ in range(steps):
        press(tracks, 8)
    hold(tracks)
    assert tracks.jam.parts.change == 4 * bars


def test_a_part_of_the_song_is_as_long_as_its_loop(tracks):
    verse_round(tracks)
    at(tracks, 15.9)
    press(tracks, 12)
    for bar in range(4, 9):
        play(tracks, bar * 4 + 1)
    press(tracks, 12)
    at(tracks, 48.5)
    assert tracks.jam.loop.bars == 8
    hold(tracks)
    assert tracks.jam.parts.change == 48 + 32


def test_a_new_style_changes_what_is_ready_made_in_both_parts(tracks):
    hold(tracks)
    at(tracks, 5)
    press(tracks, 8)  # Rock
    press(tracks, 8)  # Blues
    jam = tracks.jam
    assert jam.repeat.round.start == 8 and jam.parts.change == 8 + 48
    at(tracks, 56)
    at(tracks, 104)
    assert jam.parts.now is jam.parts.chorus
    assert jam.repeat.round.pads == {4 * i: pad for i, pad in enumerate(READY_CHORUS["Blues"])}


def test_each_part_keeps_its_own_version_of_the_beat(tracks):
    jam = tracks.jam
    press(tracks, 15)
    jam.handle(Pad(9, True, 90), 0)
    assert not jam.busier
    press(tracks, 15)
    jam.handle(Pad(9, True, 90), 0)
    assert jam.busier
    press(tracks, 15)
    assert not jam.busier
    jam.handle(Pad(10, True, 90), 0)  # another beat: as at the start
    assert jam.busier
    assert jam.settings()["busier"] is False  # a start begins with the verse
    assert not jam.parts.verse.busier


# Loops


def play(tracks, place, note=67):
    at(tracks, place)
    tracks.jam.handle(Key(note, 90), 0)
    at(tracks, place + 0.2)
    tracks.jam.handle(Key(note, 0), 0)


def test_undo_and_clear_touch_only_this_part(tracks):
    jam = tracks.jam
    beat_on(tracks)
    for start in (0, 8):
        at(tracks, start)
        press(tracks, 12)
        play(tracks, start + 5)
        press(tracks, 12)
    at(tracks, 17)
    press(tracks, 15)
    verse, chorus = jam.parts.verse.loop, jam.parts.chorus.loop
    at(tracks, jam.parts.change)
    assert jam.loop is chorus and card(tracks, 16)[0] == "Nothing to undo"
    press(tracks, 16)
    assert len(verse.layers) == 2
    at(tracks, 40.5)
    press(tracks, 12)
    play(tracks, 45)
    press(tracks, 12)
    at(tracks, 48)
    tracks.handle(Pad(16, True, 90), 5)
    tracks.tick(7)
    assert not chorus.layers and len(verse.layers) == 2
    press(tracks, 16)
    assert len(chorus.layers) == 1


@pytest.mark.parametrize("number", [12, 15])
def test_a_pad_in_the_moment_of_the_change_is_for_the_new_part(tracks, number):
    verse_round(tracks)
    press(tracks, 15)
    parts = tracks.jam.parts
    tracks.jam.sound.place = parts.change + 0.01  # the app has not looked yet
    press(tracks, number)
    assert parts.now is parts.chorus
    if number == 12:
        assert parts.chorus.loop.waits and not parts.verse.loop.waits
    else:
        assert parts.next is parts.verse and parts.change == 32


@pytest.mark.parametrize("stops", [False, True])
def test_a_loop_comes_back_over_the_same_chords(tracks, stops):
    """It was recorded from the second bar of the round."""
    jam = tracks.jam
    verse_round(tracks)
    at(tracks, 19)
    press(tracks, 12)
    for bar in range(4):
        play(tracks, 21 + 4 * bar, (62, 64, 67, 69)[bar])
    press(tracks, 12)
    at(tracks, 37)

    def over_the_round(start):
        """The notes of the loop, and in which half beat of the round each begins."""
        halves = range(2 * start, 2 * start + 32)
        return [(half - 2 * start, n.key) for half in halves for n in jam._loop_notes(half)]

    before = over_the_round(48)
    assert [key for _, key in before] == [69, 62, 64, 67]
    if stops:
        press(tracks, 15)
        press(tracks, 14)
        jam.stop()
        at(tracks, None)
        hold(tracks)
        at(tracks, 0)
        assert jam.parts.place == 0
        assert over_the_round(0) == before
        assert jam.loop.bar(0.5) == 4
        at(tracks, 16)
        assert over_the_round(16) == before
        return
    press(tracks, 15)
    at(tracks, 48)
    press(tracks, 15)
    assert jam.parts.change == 64 and over_the_round(64) == before
    at(tracks, 64)
    assert over_the_round(64) == before and jam.loop.bar(64) == 4 and jam.loop.bar(68) == 1


def test_a_loop_begins_with_its_first_bar_when_its_part_comes_back(tracks):
    jam = tracks.jam
    verse_round(tracks)
    at(tracks, 15.9)
    press(tracks, 12)
    for bar in range(4, 9):  # eight bars with the last three empty, from beat 16
        play(tracks, bar * 4 + 1, (62, 64, 67, 69, 71)[bar - 4])
    press(tracks, 12)
    at(tracks, 47)
    press(tracks, 15)
    at(tracks, 48)
    press(tracks, 15)
    assert jam.parts.now is jam.parts.chorus and jam.parts.change == 64
    assert jam._loop_notes(2 * 57) == []
    assert [heard.key for heard in jam._loop_notes(2 * 65)] == [62]  # not from its middle
    at(tracks, 64)
    assert jam.loop.bar(64) == 1 and [heard.key for heard in jam._loop_notes(2 * 69)] == [64]


@pytest.mark.parametrize("seconds", [0.1, 2.5])
def test_pad_16_does_nothing_when_the_part_changes_under_it(tracks, seconds):
    verse_round(tracks)
    at(tracks, 15.9)
    press(tracks, 12)
    play(tracks, 17)
    press(tracks, 12)
    press(tracks, 15)
    jam, change = tracks.jam, tracks.jam.parts.change
    jam.parts.chorus.loop.layers = [list(jam.parts.verse.loop.layers[0] if jam.loop.layers else [])]
    at(tracks, change - 0.1)
    tracks.handle(Pad(16, True, 90), 5)
    at(tracks, change)
    if seconds > 1:
        tracks.tick(5 + seconds)
    tracks.handle(Pad(16, False), 5 + seconds)
    assert len(jam.parts.verse.loop.layers) == len(jam.parts.chorus.loop.layers) == 1


def test_a_recording_ends_with_its_part_and_a_waiting_one_begins_in_the_next(tracks):
    jam = tracks.jam
    verse_round(tracks)
    at(tracks, 19.5)
    press(tracks, 12)
    play(tracks, 21)
    press(tracks, 15)
    at(tracks, 31.9)
    jam.handle(Key(69, 90), 0)
    at(tracks, 32)
    verse, chorus = jam.parts.verse.loop, jam.parts.chorus.loop
    assert verse.state is State.PLAYING and verse.bars == 4 and chorus.state is State.EMPTY
    press(tracks, 12)  # a little late, and meant to end the recording
    assert chorus.state is State.EMPTY
    press(tracks, 15)
    at(tracks, 45)
    press(tracks, 12)
    at(tracks, 47.9)
    jam.handle(Key(71, 90), 0)  # a little early, and meant for the next bar
    at(tracks, 48.1)
    assert jam.loop is verse and verse.state is State.LAYER
    assert [note.key for note in verse._new] == [71] and chorus.state is State.EMPTY


def test_another_mode_keeps_both_parts_and_a_stop_of_the_beat_too(tracks):
    jam = tracks.jam
    verse_round(tracks)
    press(tracks, 15)
    at(tracks, 16)
    press(tracks, 14)
    assert not jam.playing and jam.parts.now is jam.parts.chorus and jam.parts.change is None
    jam.stop()
    hold(tracks)
    assert jam.parts.now is jam.parts.verse
    assert jam.repeat.round.own and jam.repeat.round.start == 0


def test_the_page_shows_both_parts_or_the_whole_song(tracks):
    view = tracks.view()
    assert [(p["name"], p["state"]) for p in view["parts"]] == [("Verse", "now"), ("Chorus", "")]
    assert view["parts"][1]["about"] == "C G D Em, busier beat"
    verse_round(tracks)
    assert tracks.jam.view()["repeat"].startswith("Chords repeat")  # no word of parts yet
    press(tracks, 15)
    view = tracks.view()
    assert view["part"] == "The chorus begins in 1 bar"
    assert [p["state"] for p in view["parts"]] == ["now", "next"]
    assert view["parts"][0]["about"].startswith("G C D Em, simple")
    assert tracks.jam.view()["repeat"].startswith("The chorus begins in 1 bar. Chords repeat")
    hold(tracks)
    at(tracks, 33)
    states = [p["state"] for p in tracks.view()["parts"]]
    assert states == ["done", "done", "now", "next", "", "", ""]


def test_next_names_the_first_chord_of_the_next_part(tracks):
    verse_round(tracks)
    jam = tracks.jam
    press(tracks, 15)
    for beat in (15, 16):
        jam._next_chord(beat)
        at(tracks, beat)
        assert jam._repeat_view().endswith({15: "C", 16: "G"}[beat])


# With real sound

if not sound.SOUNDFONT.exists():
    pytest.skip("the sounds are not downloaded", allow_module_level=True)

HOME = 43  # G, the lowest note of the home chord


@pytest.fixture
def jam():
    jam = Jam(Rendered())
    jam._choose_beat(2)  # Stomp has a kick on every beat, in both versions
    jam.bass = True
    jam.sound.bass(True)
    tempo(jam, 120)
    yield jam
    jam.sound.close()


def tape(synth):
    """A list of all notes as they really begin: when, channel, key and how hard."""
    notes, passed = [], synth.tape._pass

    def note(when, call):
        name, args = call
        if name == "noteon":
            notes.append((when, *args))
        passed(when, call)

    synth.tape._pass = note
    return notes


def pick(notes, channels, key=None):
    return [n for n in notes if n[1] in channels and key in (None, n[2])]


KITS = tuple(sound.DRUM_CHANNELS.values())
BASS = tuple(sound.BASS_CHANNELS.values())
ROOTS = (sound.CHORD_ROOT,)


def two_parts(jam):
    """Both parts with a ready-made round and a loop of one bar: G in the verse, B in the chorus.
    The next change is to the chorus."""
    tracks = Tracks(jam)
    jam.parts.used = True
    press(tracks, 15)
    for note in (71, 67):
        loop_pad(tracks)
        for beat in range(4):
            key(jam, note, beat, 0.9)
        loop_pad(tracks)
        wait(jam, 4.5)
        for played in jam.loop.layers[0]:
            played.at = float(round(played.at))
        press(tracks, 14)
        press(tracks, 15)
    press(tracks, 15)
    assert jam.parts.now is jam.parts.verse
    return tracks


@pytest.mark.parametrize("pump_ms", [25, 170])
@pytest.mark.parametrize("turn", [False, True])
def test_all_of_the_chorus_begins_on_one_millisecond(jam, pump_ms, turn):
    tracks = two_parts(jam)
    notes = tape(jam.sound)
    press(tracks, 14)
    press(tracks, 15)
    change = jam.parts.change
    wait(jam, change - 0.2, 1 if turn else pump_ms)
    if turn:
        tempo(jam, 90)  # what is planned already is planned again
        jam.handle(DialTurn(1, 4), 0)
        jam.handle(DialTurn(1, -4), 0)
    wait(jam, change + 0.9, pump_ms)
    crash = pick(notes, KITS, DRUMS["crash"])
    assert len(crash) == 1
    when = crash[0][0]
    late = 0 if pump_ms == 25 else 1
    loop = [n for n in pick(notes, LOOP_CHANNELS) if n[0] >= when - late]
    assert loop[0][2] == 71 and abs(loop[0][0] - when) <= late
    kick = [n for n in pick(notes, KITS, DRUMS["kick"]) if abs(n[0] - when) <= late]
    assert kick
    chord = pick(notes, ROOTS)[-1]
    assert abs(chord[0] - when) <= late and chord[2] % 12 == 0  # C, the first of the chorus
    bass = [n for n in pick(notes, BASS) if abs(n[0] - when) <= late]
    assert [n[2] % 12 for n in bass] == [0]
    assert {n[2] for n in pick(notes, LOOP_CHANNELS) if n[0] < when - late} == {67}


def test_a_long_note_of_the_loop_ends_with_its_part(jam):
    tracks = two_parts(jam)
    for played in jam.loop.layers[0][:-1]:
        jam.loop.layers[0].remove(played)
    jam.loop.layers[0][0].beats = 3.9  # from the last beat of the bar
    press(tracks, 14)
    press(tracks, 15)
    change = jam.parts.change
    wait(jam, change - 0.1, 1)
    assert {note for _, note in held(jam)} == {67}
    wait(jam, change + 0.1, 1)
    assert {note for _, note in held(jam)} == {71}


def test_the_chorus_is_2_db_louder_and_its_chords_get_more_reverb(jam):
    tracks = two_parts(jam)
    jam.sound.reverb(0.5, 0, 0.5, 0.5)
    settings = jam.sound.tape._settings
    sent = lambda c: settings.get(("cc", c, reverb.SEND), (0, (0, 0, 0)))[1][2]
    notes, before = tape(jam.sound), [sent(c) for c in range(sound.CHANNELS)]
    press(tracks, 14)
    press(tracks, 15)
    change = jam.parts.change
    wait(jam, change + 4)
    when = pick(notes, KITS, DRUMS["crash"])[0][0]
    hits = {
        kind: [{n[3] for n in pick(notes, *what) if (n[0] >= when) == chorus} for chorus in (0, 1)]
        for kind, what in {"chord": (ROOTS,), "bass": (BASS,), "loop": (LOOP_CHANNELS,)}.items()
    }
    (verse,), (chorus,) = hits["chord"]
    assert 40 * np.log10(chorus / verse) == pytest.approx(2, abs=0.1)
    assert hits["bass"][0] == hits["bass"][1] and hits["loop"][0] == hits["loop"][1]
    after = [sent(c) for c in range(sound.CHANNELS)]
    more = {c: after[c] / before[c] for c in range(sound.CHANNELS) if after[c] != before[c]}
    assert more == pytest.approx(dict.fromkeys((sound.CHORDS, sound.CHORD_PAD), 1.4), abs=0.02)
    press(tracks, 14)
    jam.sound._synth.get_samples(4800)
    jam.sound.pump()
    assert [sent(c) for c in range(sound.CHANNELS)] == before


@pytest.mark.parametrize("busier", [False, True])
def test_the_drums_play_the_version_of_each_part_and_the_chorus_louder(jam, busier):
    tracks = two_parts(jam)
    jam.parts.chorus.busier = busier
    notes = tape(jam.sound)
    press(tracks, 14)
    wait(jam, 0.5)
    first = notes[0][0]
    press(tracks, 15)
    change = jam.parts.change
    wait(jam, change + 3.9)

    def bar(beat):
        since = first + beat * 500
        hits = [n for n in pick(notes, KITS) if since <= n[0] < since + 1900]
        return {
            (when - since, drum): hard for when, _, drum, hard in hits if drum != DRUMS["crash"]
        }

    verse, chorus = bar(4), bar(change)
    if busier:
        assert len(chorus) > len(verse)
        return
    chorus.pop((0, DRUMS["kick"])), verse.pop((0, DRUMS["kick"]))  # the fill lands on it too
    assert verse.keys() == chorus.keys()
    more = [40 * np.log10(chorus[hit] / verse[hit]) for hit in verse]
    assert more and more == pytest.approx([2] * len(more), abs=0.3)


def test_a_stop_just_before_the_chorus_leaves_no_reverb_of_it(jam):
    tracks = two_parts(jam)
    jam.sound.reverb(0.5, 0, 0.5, 0.5)
    settings = jam.sound.tape._settings
    before = settings["cc", sound.CHORDS, reverb.SEND]
    press(tracks, 14)
    press(tracks, 15)
    wait(jam, jam.parts.change - 0.1, 1)
    assert jam.sound._in_chorus  # it is planned
    jam.stop()
    for _ in range(12):
        jam.sound._synth.get_samples(1200)
        jam.sound.pump()
    assert settings["cc", sound.CHORDS, reverb.SEND] == before
    assert not jam.playing and jam.parts.change is None and not jam.sound.tape._sounding


def test_a_whole_song_ends_with_one_home_chord_and_then_silence(jam):
    tracks = two_parts(jam)
    notes = tape(jam.sound)
    hold(tracks)
    wait(jam, 7 * 16 + 3.9)
    crashes = pick(notes, KITS, DRUMS["crash"])
    assert len(crashes) == 4  # verse to chorus twice, back once, and the end
    end = crashes[-1][0]
    after = [n for n in notes if n[0] >= end]
    assert {n[2] for n in pick(after, KITS)} <= {DRUMS["crash"], DRUMS["kick"]}
    assert not pick(after, LOOP_CHANNELS)
    assert [n[2] % 12 for n in pick(after, ROOTS)] == [HOME % 12]
    assert [n[2] % 12 for n in pick(after, BASS)] == [HOME % 12]
    first = pick(notes, ROOTS)[0][0]
    assert end - first == 7 * 16 * 500
    for _ in range(1200):  # one beat is left, and 5 s for the sounds to fade
        jam.sound._synth.get_samples(240)
        jam.sound.pump()
        jam.tick()
    assert not jam.playing and not jam.sound.tape._sounding
    assert np.abs(np.asarray(jam.sound._synth.get_samples(4800))).max() < 30


def test_parts_stay_in_time_for_ten_minutes(jam):
    """Nothing but parts that change, with every part of the music against the kick."""
    tracks = two_parts(jam)
    notes = tape(jam.sound)
    press(tracks, 14)
    for _ in range(75):  # 4 bars of 2 s each
        press(tracks, 15)
        change = jam.parts.change
        wait(jam, change + 1, 25)
    kicks = [n[0] for n in pick(notes, KITS, DRUMS["kick"])]
    others = [n[0] for n in pick(notes, (*LOOP_CHANNELS, *ROOTS))]
    assert others[-1] - kicks[0] >= 600_000 and len(others) > 1400
    assert {(when - kicks[0]) % 500 for when in others} == {0}  # every one on its beat
    crashes = [n[0] for n in pick(notes, KITS, DRUMS["crash"])]
    assert set(np.diff(crashes)) == {8000}


@pytest.mark.parametrize("seed", range(6))
def test_whatever_is_pressed_no_note_is_left(jam, seed):
    dice = random.Random(seed)
    tracks = two_parts(jam)
    press(tracks, 14)
    seen, down, now = set(), set(), 0.0
    for _ in range(150):
        now += 3
        what = dice.randrange(10)
        if what < 3:
            press(tracks, 15, now)
        elif what == 3 and jam.parts.place is None:
            hold(tracks, now)
        elif what == 4:
            press(tracks, dice.choice((7, 8, 9, 10, 11, 12, 14, 16)), now)
        elif what == 5:
            press(tracks, dice.randrange(1, 7), now)
        elif what == 6:
            tempo(jam, dice.randrange(60, 161))
            jam.handle(DialTurn(1, dice.choice((-4, 4))), now)
        elif what == 7:
            note = dice.choice((62, 67, 69, 71))
            jam.handle(Key(note, 0 if note in down else 90), now)
            down ^= {note}
        until = jam.sound._sequencer.get_tick() + dice.randrange(5000)
        while jam.sound._sequencer.get_tick() < until:
            for _ in range(dice.choice((3, 25, 60))):
                jam.sound._synth.get_samples(48)
            jam.sound.pump()
            jam.tick()
        seen.add(jam.parts.now.name)
        tick = jam.sound._sequencer.get_tick()
        known = {
            (s.channel, s.key) for s in jam.sound._loop._sounds
            if s.starts <= tick and (s.off is None or s.off >= tick - 2)
        }  # fmt: skip
        assert held(jam) <= known and (jam.playing or not held(jam))
        # At most one bass note, and only the notes of one chord.
        sounding = jam.sound.tape._sounding
        assert len([c for c, _ in sounding if c in BASS]) <= 1
        assert {n for c, n in sounding if c in sound.CHORD_CHANNELS} <= {
            *jam.sound._chord, *(jam.sound._coming[1] if jam.sound._coming else ()),
        }  # fmt: skip
    assert seen == {"Verse", "Chorus"}
    jam.stop()
    jam.sound._synth.get_samples(4800)
    jam.sound.pump()
    assert not jam.sound.tape._sounding


def test_a_recording_has_the_change_of_part_as_it_was_heard(tmp_path):
    player = Recorded(tmp_path)
    jam, player.synth._heard = player.jam, True
    jam.sound.reverb(0.6, 0, 0.5, 0.5)
    tempo(jam, 160)
    tracks = two_parts(jam)
    jam.sound.level(
        "loop", 0
    )  # its low notes last longer than a look. The tape has them, see above
    jam.press_menu(7)
    heard = [player.play(200)]
    press(tracks, 14)
    press(tracks, 15)
    change = jam.parts.change
    while jam.sound.beat_place() < change + 6:
        heard.append(player.play(200))
        jam.tick()
    assert jam.parts.now is jam.parts.chorus
    # One wave of a low note lasts up to 25 ms.
    assert_same_music(np.concatenate(heard), player.file(), 0.98, 25)
    player.recorder.close()
    player.synth.close()


@pytest.mark.parametrize(("version", "bpm"), [(10, 120), (12, 160), (34, 160)])
def test_a_chorus_with_eight_layers_at_full_volume_does_not_clip(version, bpm):
    synth = Loud(driver=None)
    synth.arrange(lambda half: Section(version, 0, True, False, False, 1e9))
    chord_on = synth.chord_on
    synth.chord_on = lambda notes, strum, hit: chord_on(notes, strum, louder(hit))
    notes = [
        Heard(0, i % 6, key, 127, 3.9) for i, key in enumerate((62, 64, 67, 69, 71, 74, 76, 79))
    ]
    synth.level("loop", 1)
    synth.loop(lambda half: [] if half % 8 else notes)
    assert loudest_peak(synth, version, 2, bpm, bass=True) < clips_from()
    synth.close()


def test_jam_without_parts_asks_nothing_new(tracks):
    """Until the first press of pad 15, not one call to the sound differs."""
    verse_round(tracks)
    assert "arrange" not in {call[0] for call in tracks.jam.sound.take()}
    assert BEATS  # the patterns that the numbers above name
