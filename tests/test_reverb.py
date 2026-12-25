"""Reverb and echo of Fifthwheel's own music, rendered into memory. Nothing is played."""

import ctypes
import random
from itertools import pairwise

import numpy as np
import pytest
from test_recorder import Player, assert_same_music, envelope
from test_sound import Rendered, clips_from, loudest_peak

from fifthwheel import sound
from fifthwheel.beats import pattern_number
from fifthwheel.device import Key, Pad
from fifthwheel.echo import MOST_TIMES, Echo
from fifthwheel.instruments import INSTRUMENTS
from fifthwheel.jam import Jam

RATE = 48000
ROCK = pattern_number("Rock", 0, False)
NAMES = [instrument.name for instrument in INSTRUMENTS]


class Exact(sound.Synth):
    """Gives both channels as they are, without the noise that 16 bits need."""

    def play(self, ms):
        parts = []
        for _ in range(ms // 25):
            self.pump()
            block = (ctypes.c_float * (2 * RATE // 40))()
            sound._lib.fluid_synth_write_float(
                self._synth.synth, RATE // 40, block, 0, 2, block, 1, 2
            )
            parts.append(np.frombuffer(block, np.float32).copy())
        return np.concatenate(parts).reshape(-1, 2)

    def voices(self):
        return self._synth.get_active_voice_count()


@pytest.fixture
def synth():
    synth = Exact(driver=None)
    yield synth
    synth.close()


@pytest.fixture
def player(tmp_path):
    player = Player(tmp_path)
    yield player
    player.recorder.close()
    player.synth.close()


def everything(synth):
    synth.reverb(1, 1, 1, 1)
    synth.echo(1, MOST_TIMES, 0.5)


def nothing(synth):
    synth.echo(0)
    synth.reverb_off()


def decibels(samples):
    return 10 * np.log10(np.mean(samples.astype(float) ** 2) + 1e-20)


def jam(play, jam):
    parts = []
    for events in ([Pad(14, True, 90)], [Pad(1, True, 60), Key(67, 90)], [Key(67, 0), Key(71, 80)],
                   [Pad(2, True, 60)], [Pad(16, True, 60)], [Key(71, 0), Key(74, 90)],
                   [Key(74, 0)]):  # fmt: skip
        for event in events:
            jam.handle(event, 0)
        parts.append(play(600))
    return np.concatenate(parts)


# Off


def test_off_is_exactly_the_sound_without_effects():
    heard = []
    for effects in ((), (everything,), (everything, nothing)):
        synth = Exact(driver=None)
        for effect in effects:
            effect(synth)
        heard.append(jam(synth.play, Jam(synth)))
        synth.close()
    never, on, off = heard
    assert np.array_equal(never, off)
    assert not np.array_equal(never, on)


def test_off_is_exact_in_a_recording_too(tmp_path):
    files = []
    for name in ("never", "off"):
        player = Player(tmp_path / name)
        if name == "off":
            everything(player.synth)
            nothing(player.synth)
        player.jam.press_menu(7)
        jam(player.play, player.jam)
        files.append(player.file())
        player.recorder.close()
        player.synth.close()
    assert files[0].any() and np.array_equal(*files)


# In a recording


@pytest.mark.parametrize("when", ["never", "before", "during"])
def test_a_recording_has_the_reverb_and_the_echo(player, when):
    if when == "before":
        everything(player.synth)
    player.jam.press_menu(7)
    if when == "during":
        everything(player.synth)
    heard = [player.play(300)]
    player.jam.handle(Key(74, 110), 0)
    heard.append(player.play(200))
    player.jam.handle(Key(74, 0), 0)
    heard.append(player.play(3000))
    heard = np.concatenate(heard)
    file = player.file()
    assert_same_music(heard, file)
    loud = envelope(file, 100) / envelope(file, 100).max()
    # The last repeat, at 1.6 s, and the tail after it.
    if when == "never":
        assert loud[16:18].max() < 0.005 and loud[20:30].max() < 0.001
    else:
        assert loud[16:18].max() > 0.02 and loud[20:30].min() > 0.002


def test_a_later_recording_starts_with_the_newest_room(synth):
    for size in (0.2, 0.9, 0.2):
        synth.reverb(1, 0, size, 0.5)
    _, calls, _ = synth.tape.start()
    rooms = [args for name, args in calls if name == "reverb"]
    assert len(rooms) == 1
    assert rooms[0][0] == pytest.approx(0.2 + 0.2 * 0.6)


# The reverb


def test_the_keys_ring_on_and_a_bigger_room_rings_longer(synth):
    left = []
    for size in (None, 0, 1):
        if size is not None:
            synth.reverb(1, 0, size, 0.5)
        synth.key_on(72, 100)
        synth.play(300)
        synth.key_off(72)
        synth.play(400)
        left.append(decibels(synth.play(200)))
        synth.play(8000)
    assert left[1] > left[0] + 3 and left[2] > left[1] + 10


def test_bass_and_drums_get_little_reverb(synth):
    sent, done = {}, synth.tape.done

    def watch(name, *args):
        if name == "cc" and args[1] == 91:
            sent[args[0]] = args[2]
        done(name, *args)

    synth.tape.done = watch
    synth.reverb(1, 0.5, 0.5, 0.5)
    assert sent[sound.KEYS] == sent[sound.CHORDS] == 127
    assert all(sent[channel] <= 26 for channel in sound.DRUM_CHANNELS.values())
    assert not sent.keys() & {*sound.BASS_CHANNELS.values(), sound.CHIME, sound.ALERT}
    assert sent[sound.VOICE] == 64


# The echo


def struck(synth):
    """The notes that are planned from now on: when, channel, key and strength."""
    notes, note_on = [], synth._sequencer.note_on
    synth._sequencer.note_on = lambda *args, **rest: (notes.append(args), note_on(*args, **rest))
    return notes


@pytest.mark.parametrize(
    ("bpm", "beats", "delay"), [(60, 0.5, 500), (92, 1, 652), (160, 0.75, 281)]
)
def test_repeats_follow_the_tempo_and_get_softer(synth, bpm, beats, delay):
    synth.beat_change(ROCK, bpm)
    synth.echo(1, 3, beats)
    synth.play(500)
    notes, began = struck(synth), synth._sequencer.get_tick()
    synth.key_on(72, 100)
    assert [at - began for at, *_ in notes] == pytest.approx([delay, 2 * delay, 3 * delay], abs=1)
    strengths = [100, *(velocity for *_, velocity in notes)]
    assert all(b < 0.8 * a for a, b in pairwise(strengths))


def test_a_repeat_is_heard_on_time_and_as_long_as_its_key(synth):
    synth.instrument(NAMES.index("Organ"))
    synth.beat_change(ROCK, 60)
    synth.echo(1, 1, 1)
    synth.key_on(72, 110)
    parts = [synth.play(400)]
    synth.key_off(72)
    parts.append(synth.play(1600))
    loud = envelope(np.concatenate(parts), 25)
    on = np.flatnonzero(loud > 0.1 * loud[2:12].max()) * 25
    assert on[on < 700].max() < 500  # the key itself
    assert 975 <= on[on > 700].min() <= 1025 and 1375 <= on.max() <= 1475


def heard_until(sound):
    """When the last sound ends, in ms."""
    loud = envelope(sound, 25)
    return np.flatnonzero(loud > 0.03 * loud.max()).max() * 25


@pytest.mark.parametrize("times", range(1, MOST_TIMES + 1))
@pytest.mark.parametrize("again", [False, True])
def test_a_repeat_of_a_long_key_is_not_cut_off_by_another_one(synth, times, again):
    """The key is held for almost three repeats. Then, maybe, it is pressed once more."""
    synth.instrument(NAMES.index("Organ"))
    synth.beat_change(ROCK, 60)
    synth.echo(1, times, 0.5)
    synth.key_on(72, 110)
    parts = [synth.play(1400)]
    synth.key_off(72)
    ends = 1400
    if again:
        parts.append(synth.play(100))
        synth.key_on(72, 110)
        parts.append(synth.play(200))
        synth.key_off(72)
        ends = 1700
    parts.append(synth.play(3000))
    assert heard_until(np.concatenate(parts)) == pytest.approx(ends + 500 * times, abs=75)


@pytest.mark.parametrize("end", ["silence", "off", "instrument"])
def test_the_echo_ends_at_once(synth, end):
    synth.echo(1, MOST_TIMES, 1)
    synth.key_on(72, 100)
    synth.play(700)  # the first repeat sounds
    if end == "silence":
        synth.silence()
    elif end == "off":
        synth.echo(0)
    else:
        synth.instrument(1)
    synth.key_off(72)
    synth.play(1500)
    assert decibels(synth.play(3000)) < -80


def test_no_repeat_is_left_sounding(synth):
    """Also when a dial turns, a key comes twice, or it is let go in the same moment."""
    synth.instrument(NAMES.index("Organ"))  # its notes never end by themselves
    dice = random.Random(3)
    for _ in range(400):
        key = dice.randrange(60, 66)
        synth.echo(dice.choice((0.5, 1)), dice.randint(1, MOST_TIMES), dice.choice((0.5, 1)))
        synth.beat_change(ROCK, dice.randint(60, 160))
        synth.key_on(key, 100)
        if dice.random() < 0.5:
            synth.key_off(key)
        synth.play(25 * dice.randint(1, 4))
    for key in range(60, 66):
        synth.key_off(key)
    synth.play(8000)
    assert decibels(synth.play(500)) < -80


def test_very_fast_playing_does_not_run_out_of_voices(synth, capfd):
    synth.instrument(NAMES.index("Strings"))  # they fade slowly
    synth.beat_change(ROCK, 160)
    everything(synth)
    dice, most, held = random.Random(1), 0, []
    for _ in range(160):  # 20 keys a second, ten of them held
        held.append(48 + dice.randrange(25))
        synth.key_on(held[-1], 110)
        if len(held) > 10:
            synth.key_off(held.pop(0))
        synth.play(50)
        most = max(most, synth.voices())
    synth.silence()
    synth.play(8000)
    assert 256 < most < sound.VOICES
    assert decibels(synth.play(500)) < -80
    assert "fluidsynth" not in capfd.readouterr().err


def test_too_many_keys_get_no_repeats():
    echo = Echo(1, 4, 1)
    given = [bool(echo.press(key, key, 100, 60)) for key in range(30)]
    assert given == [True] * 20 + [False] * 10
    assert echo.press(1, 9000, 100, 60)  # later there is room again


# Loudness


@pytest.mark.parametrize("effects", ["reverb", "large reverb", "echo", "all"])
@pytest.mark.parametrize("instrument", range(len(INSTRUMENTS)))
def test_the_loudness_stays_within_1_db(effects, instrument):
    """Keys and chords, also when left and right are heard as one."""
    heard = []
    for on in (False, True):
        synth = Exact(driver=None)
        synth.instrument(instrument)
        for part in ("keys", "chords"):
            synth.level(part, 0.7)
        if on and "reverb" in effects:
            synth.reverb(1, 0, float("large" in effects), 0.5)
        elif on:
            synth.echo(1, MOST_TIMES, 0.5)
            if effects == "all":
                synth.reverb(1, 0, 1, 1)
        parts = []
        for i, key in enumerate((67, 71, 74, 71, 72, 76, 72, 67)):
            if i % 4 == 0:
                synth.chord_on([43, 55, 59, 62] if i == 0 else [36, 55, 60, 64], 20, 85)
            synth.key_on(key, 90)
            parts.append(synth.play(500))
            synth.key_off(key)
            parts.append(synth.play(150))
        synth.chord_off()
        heard.append(np.concatenate([*parts, synth.play(3000)]))
        synth.close()
    plain, with_effects = heard
    assert abs(decibels(with_effects) - decibels(plain)) < 1
    assert abs(decibels(with_effects.mean(axis=1)) - decibels(plain.mean(axis=1))) < 1


@pytest.mark.parametrize("beats", [0.5, 1])
@pytest.mark.parametrize("instrument", range(len(INSTRUMENTS)))
def test_long_keys_and_their_repeats_stay_within_1_db(instrument, beats):
    """They sound together, so more of them add up. Many keys, because each adds up differently."""
    heard = []
    for amount in (0, 1):
        synth = Exact(driver=None)
        synth.instrument(instrument)
        synth.level("keys", 0.7)
        synth.echo(amount, MOST_TIMES, beats)
        parts = []
        for key in range(55, 79, 2):
            synth.key_on(key, 90)
            parts.append(synth.play(1400))
            synth.key_off(key)
            parts.append(synth.play(100))
        heard.append(np.concatenate([*parts, synth.play(4000)]))
        synth.close()
    assert abs(decibels(heard[1]) - decibels(heard[0])) < 1


@pytest.mark.parametrize(  # the highest peaks of all beats and four tempos
    ("version", "bpm", "bass", "size", "repeats"),
    [(28, 120, False, 1, 0), (16, 160, True, 0, 0), (16, 92, True, None, 1), (14, 92, True, 1, 1)],
)
def test_nothing_clips_with_effects_and_every_volume_at_full(version, bpm, bass, size, repeats):
    synth = Rendered(driver=None)
    if size is not None:
        synth.reverb(1, 1, size, 1)
    synth.echo(repeats, MOST_TIMES, 0.5)
    peak = loudest_peak(synth, version, NAMES.index("Organ"), bpm, bass)
    synth.close()
    assert peak < clips_from()


# Room for the voice


def test_the_music_makes_room_for_the_voice_also_in_a_recording(player):
    player.synth.instrument(NAMES.index("Organ"))
    player.synth.chord_on([55, 59, 62], 0, 90)
    for channel in (sound.CHORDS, sound.CHORD_ROOT):  # a sound that stays as loud as it is
        player.synth._synth.program_select(channel, player.synth._font, 0, 19)
    player.synth.level("chords", 1)
    player.synth.chord_on([55, 59, 62], 0, 90)
    player.play(3000)
    player.jam.press_menu(7)
    player.synth.make_room(player.synth._sequencer.get_tick(), [(1, 2)])
    heard = player.play(4000)
    for samples in (heard, player.file()):
        loud = [decibels(samples[int(a * RATE) : int(b * RATE)]) for a, b in
                ((0.1, 0.9), (1.05, 1.95), (2.4, 3.9))]  # fmt: skip
        assert loud[1] - loud[0] == pytest.approx(-2, abs=0.5)
        assert loud[2] - loud[0] == pytest.approx(0, abs=0.8)  # an organ is not quite steady


def test_the_room_ends_with_the_music(synth):
    synth.make_room(synth._sequencer.get_tick(), [(0.2, 60)])
    synth.play(500)
    controls = lambda: synth.tape._settings["cc", sound.CHORDS, sound.EXPRESSION][1][2]
    assert controls() == 113
    synth.silence()
    synth.play(6000)
    assert controls() == 127
