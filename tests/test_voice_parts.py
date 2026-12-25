"""The sung take in a song with a verse and a chorus: it stays with its part, chords and loop."""

import asyncio
import time

import numpy as np
import pytest
from test_app import SHIFT_UP, open_menu_and_press, shift_twice, until
from test_loop_sound import tempo
from test_parts import at, beat_on, hold, press, tracks, verse_round  # noqa: F401 - a fixture
from test_repeat import Rendered, wait
from test_tuning import Silent
from test_voice import choose, recorders, sing, singing, state, studio, tone  # noqa: F401

from fifthwheel import sound
from fifthwheel.device import Pad
from fifthwheel.effects import Effects
from fifthwheel.jam import Jam
from fifthwheel.take import RATE, write_font
from fifthwheel.tracks import Tracks
from fifthwheel.voice import Take, Voice
from fifthwheel.voice_sound import VOICE


def with_take(jam, synth, folder, begins, bars, file="b", part=None):
    """A voice that has a finished take, which was sung from this bar on."""
    voice = Voice(jam, synth, Silent(), Effects(), folder)
    voice.take = take = Take("", begins, bars, jam.bpm, jam.home, jam.runs, waits=False)
    take.sung = take.finished = file
    take.part, take.start = part or jam.parts.now, 4 * begins
    take.made = voice._wanted()
    voice._tell_parts()
    return voice


@pytest.mark.parametrize("loop_bars", [0, 1, 4, 8])
@pytest.mark.parametrize(("begins", "bars"), [(5, 1), (6, 2), (4, 8), (9, 7), (11, 3)])
@pytest.mark.parametrize("how", ["turn", "song", "stop"])
def test_a_take_comes_back_over_the_same_chords_and_notes(
    tracks, tmp_path, loop_bars, begins, bars, how  # noqa: F811
):  # fmt: skip
    """The round has four bars, so a take may be longer than it, or begin anywhere in it."""
    jam = tracks.jam
    verse_round(tracks)
    if loop_bars:
        at(tracks, 19)
        press(tracks, 12)
        for bar in range(loop_bars):
            at(tracks, 21 + 4 * bar)
            jam.loop.key_on(60 + bar, 90, 21 + 4 * bar, 0, 0, 2)
            jam.loop.key_off(60 + bar, 22 + 4 * bar)
        press(tracks, 12)
    at(tracks, 81)
    assert len(jam.loop.layers) == bool(loop_bars)
    voice = with_take(jam, jam.sound, tmp_path / "voice", begins, bars)

    def over(first):
        """For each bar of the take: the chord and the notes that sound with it."""
        found = set()
        for bar in range(first, first + 16):
            if part := voice._part(bar):
                halves = range(8 * bar, 8 * bar + 8)
                notes = [n.key for half in halves for n in jam._loop_notes(half)]
                chord = jam.parts.at(4 * bar).repeat.round.sounding(4 * bar)
                found.add((part.skip_ms, chord, *notes))
        return found

    before = over(20)
    assert len(before) >= bars  # one of one bar comes over each chord
    if how == "stop":
        jam.parts.used = True
        press(tracks, 14)
        press(tracks, 14)
        jam.sound.place = 1
        assert over(0) == before
        return
    if how == "song":
        hold(tracks)
    else:
        press(tracks, 15)
    for _ in range(4):
        if jam.parts.now is not jam.parts.verse:
            break
        at(tracks, jam.parts.change)
    chorus = int(jam.place) // 4
    assert jam.parts.now is jam.parts.chorus
    assert voice._part(chorus - 1) and not voice._part(chorus)
    assert voice.pad_state().label == "Voice: in the verse"
    if how == "turn":
        press(tracks, 15)
    verse = jam.parts.change // 4
    assert not voice._part(verse - 1) and voice._part(verse) is not None or bars % 4
    at(tracks, 4 * verse)
    assert over(verse) == before


def test_a_verse_of_the_song_is_long_enough_for_the_voice(tracks, tmp_path):  # noqa: F811
    verse_round(tracks)
    at(tracks, 17)
    voice = with_take(tracks.jam, tracks.jam.sound, tmp_path / "voice", 4, 7)
    hold(tracks)
    assert tracks.jam.parts.change == 16 + 32
    tracks.jam.leave_song()
    voice.clear()  # and it does not count any more
    hold(tracks)
    assert tracks.jam.parts.change == 32


def test_pad_16_clears_the_voice_only_in_its_part(tracks, tmp_path):  # noqa: F811
    jam = tracks.jam
    beat_on(tracks)
    voice = tracks.voice = with_take(jam, jam.sound, tmp_path / "voice", 0, 1)
    jam.parts.used, take = True, voice.take
    jam.parts.now = jam.parts.chorus
    for _ in range(2):
        tracks.handle(Pad(16, True, 90), 0)
        tracks.tick(1)
        tracks.tick(2.1)
        tracks.handle(Pad(16, False), 2.2)
        assert (voice.take is take) == (jam.parts.now is jam.parts.chorus)
        jam.parts.now = jam.parts.verse
    assert voice.can_bring_back
    jam.parts.now = jam.parts.chorus
    assert not voice.can_bring_back
    press(tracks, 16)
    assert voice.take is None


def test_a_take_ends_with_its_part(tracks, tmp_path):  # noqa: F811
    jam = tracks.jam
    verse_round(tracks)
    voice = Voice(jam, jam.sound, Silent(), Effects(), tmp_path / "voice")
    new = Take("", 6, 0, jam.bpm, jam.home, jam.runs, part=jam.parts.verse)
    voice._ends = 20
    at(tracks, 25)
    assert voice._last_bar(new) == 20
    press(tracks, 15)
    assert voice._last_bar(new) == 8
    press(tracks, 15)  # stay
    assert voice._last_bar(new) == 20
    press(tracks, 15)
    at(tracks, 32)
    assert jam.parts.now is jam.parts.chorus and voice._last_bar(new) == 8
    new.begins = 8  # one that waited for this bar is of the chorus
    assert jam.parts.at(32) is jam.parts.chorus and voice._last_bar(new) == 20


@pytest.fixture
def song(tmp_path):
    """The synth without a sound card, a take of 4 bars in the verse, and all it is asked to do."""
    jam = Jam(Rendered())
    tempo(jam, 120)
    synth, file = jam.sound, tmp_path / "take.sf2"
    write_font(file, 0.3 * np.sin(2 * np.pi * 440 * np.arange(round(8.2 * RATE)) / RATE))
    press(Tracks(jam), 15)
    press(Tracks(jam), 15)
    calls, passed = [], synth.tape._pass

    def call(when, what):
        calls.append((when, *what))
        passed(when, what)

    synth.tape._pass = call
    voice = with_take(jam, synth, tmp_path / "voice", 0, 4, str(file))
    voice.take.places = [
        (6.0, 8.5)
    ]  # sung over the end of the round, which is where the chorus begins
    voice.tick(0, None)
    press(Tracks(jam), 11)  # the chords, and with them the beat
    yield jam, voice, calls
    synth.close()


def play_until(jam, voice, beat):
    for _ in range(4000):
        if (jam.sound.beat_place() or 0) >= beat:
            return
        jam.tick()
        voice.tick(0, None)
        wait(jam, jam.sound.beat_place() + 0.05, 10)
    raise AssertionError("the beat does not go on")


def room(calls, since):
    return [args[2] for when, name, args in calls
            if name == "cc" and args[:2] == (sound.CHORDS, sound.EXPRESSION) and when >= since]  # fmt: skip


def test_the_voice_and_its_room_end_when_the_chorus_begins(song):
    jam, voice, calls = song
    play_until(jam, voice, 1)
    assert jam.sound.voice_sounds
    press(Tracks(jam), 15)
    change = jam.parts.change
    play_until(jam, voice, change - 1)
    assert room(calls, 0)[-1] < 127 and jam.sound.voice_sounds
    play_until(jam, voice, change + 2)
    assert jam.parts.now is jam.parts.chorus and not jam.sound.voice_sounds
    begins, over = jam.sound.bar_at(0), change * 500 + sound.ROOM_UP_MS
    assert room(calls, begins + over - 2)[0] == 127  # not only where the singing would have ended
    starts = [when for when, name, args in calls if name == "noteon" and args[0] == VOICE]
    assert starts[0] - begins == pytest.approx(0, abs=2)  # with the very first bar
    ends = [when for when, name, args in calls if name == "noteoff" and args[0] == VOICE]
    assert ends[-1] - begins == pytest.approx(change * 500, abs=2)


def test_a_change_called_off_at_the_last_moment_does_not_let_the_voice_in(song):
    """A bar is planned a little ahead, and here it was one of the verse."""
    jam, voice, calls = song
    press(Tracks(jam), 15)
    play_until(jam, voice, jam.parts.change + 1)
    press(Tracks(jam), 15)
    change = jam.parts.change
    calls.clear()
    while jam.sound.beat_place() < change - 0.15:
        jam.tick()
        voice.tick(0, None)
        wait(jam, jam.sound.beat_place() + 0.01, 10)
    assert voice._asked == (change // 4, jam.parts.verse)
    press(Tracks(jam), 15)  # stay in the chorus
    play_until(jam, voice, change + 6)
    assert jam.parts.now is jam.parts.chorus
    assert not [c for c in calls if c[1] == "noteon" and c[2][0] == VOICE]


async def test_a_voice_in_a_song_and_shift_twice(studio, unused_tcp_port, tmp_path):  # noqa: F811
    """In the running app: the take ends with the verse, is silent in the chorus and comes back.
    Then Shift twice ends a new take, but not the recording of the jam."""
    async with singing(unused_tcp_port, studio, tmp_path) as (app, fake):
        await choose(app)
        jam, voice, player = app.jam, app.voice, app.synth
        await open_menu_and_press(app, fake, 7)
        await until(lambda: app.recorder.on)
        await open_menu_and_press(app, fake, 1)
        fake.pad(11)
        fake.pad(11, down=False)
        await until(lambda: jam.repeat.on and (player.beat_place() or 0) > 0)
        sing(studio, tmp_path, [tone(57, 60)])
        voice.pad(True, time.monotonic())
        await state(app, "RECORDING")
        fake.pad(15)
        fake.pad(15, down=False)
        await until(lambda: jam.parts.change)
        change, begins = jam.parts.change, voice._new.begins
        assert "ends with this part" in voice.next()
        await until(lambda: voice.take or voice.why, 15)
        take = voice.take
        assert take, voice.why
        assert (take.part, take.begins, take.bars) == (
            jam.parts.verse,
            begins,
            change // 4 - begins,
        )
        assert not voice.microphone.is_open and jam.parts.now is jam.parts.chorus
        assert len({tuple(tones) for _, tones in take.chords}) > 1 or take.bars == 1
        fake.pad(15)
        fake.pad(15, down=False)
        await until(lambda: jam.parts.change)
        await asyncio.sleep(1)
        assert not player.voice_sounds
        await until(lambda: jam.parts.now is jam.parts.verse, 15)
        assert (take.start - change) % 4 == 0 and take.start >= change
        await until(lambda: player.voice_sounds, 10)

        voice.pad(True, time.monotonic() - 1)  # held: a new take
        await state(app, "RECORDING")
        assert recorders(studio)
        await shift_twice(app, fake)
        fake.keys.send_message(SHIFT_UP)
        assert voice.why.short == "stopped"  # and not only because the beat ended
        assert voice.state.name == "NONE" and not voice.microphone.is_open
        assert not player.voice_sounds and not jam.playing
        await until(lambda: not recorders(studio))
        await asyncio.sleep(2.5)
        assert app.recorder.on and voice.take is take and not player.voice_sounds
