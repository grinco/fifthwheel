"""The loop as it is heard: on time, in every key, and with no note left over. Sound is rendered,
not played."""

import random

import numpy as np
import pytest
from test_recorder import Player as Recorded
from test_recorder import assert_same_music
from test_repeat import Rendered, press, wait
from test_sound import Rendered as Loud
from test_sound import clips_from, loudest_peak

from fifthwheel import reverb, sound
from fifthwheel.beats import DRUMS, LESSONS_BEAT
from fifthwheel.device import DialTurn, Key, Pad
from fifthwheel.jam import Jam
from fifthwheel.loop import Heard, State
from fifthwheel.loop_sound import LOOP_CHANNELS
from fifthwheel.tracks import Tracks

if not sound.SOUNDFONT.exists():
    pytest.skip("the sounds are not downloaded", allow_module_level=True)

G_KEY, A_KEY, B_KEY, D_KEY = 67, 69, 71, 74  # the first style is Folk in G


def keep(synth):
    """Fills lists with when each note of the loop and each kick really began, from the tape."""
    loop, kicks, passed = [], [], synth.tape._pass

    def note(at, call):
        name, args = call
        if name == "noteon" and args[0] in LOOP_CHANNELS:
            loop.append((at, args[1]))
        if (
            name == "noteon"
            and args[0] in sound.DRUM_CHANNELS.values()
            and args[1] == DRUMS["kick"]
        ):
            kicks.append(at)
        passed(at, call)

    synth.tape._pass = note
    return loop, kicks


@pytest.fixture
def jam():
    jam = Jam(Rendered())
    jam._choose_beat(2)  # Stomp has a kick on every beat
    tempo(jam, 120)
    yield jam
    jam.sound.close()


@pytest.fixture
def tracks(jam):
    return Tracks(jam)


def tempo(jam, bpm):
    jam.dials[2].set(bpm)
    jam._apply(2)


def key(jam, note, beat, length=0.4):
    wait(jam, beat, 1)
    jam.handle(Key(note, 90), 0)
    wait(jam, beat + length, 1)
    jam.handle(Key(note, 0), 0)


def loop_pad(tracks):
    tracks.handle(Pad(12, True, 90), 0)
    tracks.handle(Pad(12, False), 0)


def two_layers(tracks):
    """A loop of one bar: G on every beat, and a longer A on another instrument."""
    jam = tracks.jam
    loop_pad(tracks)
    for beat in range(4):
        key(jam, G_KEY, beat)
    loop_pad(tracks)
    wait(jam, 5)
    loop_pad(tracks)
    press(jam, 16)
    key(jam, A_KEY, 8, 1.5)
    loop_pad(tracks)
    assert len(jam.loop.layers) == 2


def held(jam):
    """The notes of the loop that are held now."""
    voices = (sound.ctypes.c_void_p * 256)()
    jam.sound.sounding()  # it tells ctypes about the functions below
    sound._lib.fluid_synth_get_voicelist(jam.sound._synth.synth, voices, 256, -1)
    return {
        (sound._lib.fluid_voice_get_channel(v), sound._lib.fluid_voice_get_key(v))
        for v in voices
        if v
        and sound._lib.fluid_voice_is_on(v)
        and sound._lib.fluid_voice_get_channel(v) in LOOP_CHANNELS
    }


def exact(jam):
    """So that every note of the loop belongs to a beat, and the kick is there to compare with."""
    for note in [note for layer in jam.loop.layers for note in layer]:
        note.at = float(round(note.at))


@pytest.mark.parametrize("pump_ms", [25, 170])
def test_two_layers_stay_with_the_kick_through_every_tempo(jam, tracks, pump_ms):
    two_layers(tracks)
    exact(jam)
    jam.play_loop()
    wait(jam, 11)
    loop, kicks = keep(jam.sound)
    for bar in range(3, 43):
        tempo(jam, (120, 60, 160, 90)[bar % 4])
        wait(jam, bar * 4 + 2.6, pump_ms)
    kicks = np.array(kicks)
    late = [min(abs(kicks - at)) for at, _ in loop]
    assert len(late) >= 190
    assert max(late) <= (0 if pump_ms == 25 else 1)


@pytest.mark.parametrize("often", [1, 0.1])
def test_no_note_is_lost_or_doubled_while_the_tempo_turns(jam, tracks, often):
    two_layers(tracks)
    jam.loop.layers.pop()
    for i, note in enumerate(jam.loop.layers[0]):
        note.at, note.key = i + (0, 0.2, 0.45, 0.8)[i], (62, 64, 67, 69)[i]
    jam.play_loop()
    wait(jam, 11.95, 1)
    loop, _ = keep(jam.sound)
    dice = random.Random(1)
    while jam.sound.beat_place() < 172 - 0.05:
        if dice.random() < often:
            tempo(jam, dice.choice((60, 90, 160)))
        jam.sound._synth.get_samples(48 * dice.randrange(1, 60))
        jam.sound.pump()
    keys = [key for _, key in loop]
    assert len(keys) in (160, 161)  # the next one may have come a little early
    assert keys[:160] == [62, 64, 67, 69] * 40


def test_the_loop_and_the_kick_are_heard_together_after_ten_minutes(jam, tracks):
    """In the sound itself: each alone, from the same start, 900 beats of 90 BPM later."""
    first = []
    for mute in ("loop", "drums"):
        jam.sound._synth.set_reverb_level(0)
        jam.loop.__init__()
        two_layers(tracks)
        exact(jam)
        jam.loop.layers.pop()  # the piano is left, which sounds at once
        jam.play_loop()
        for part in ("chords", "keys", mute):
            jam.sound.level(part, 0)
        jam.sound.level("loop" if mute == "drums" else "drums", 1)
        tempo(jam, 90)
        wait(jam, 20)
        began = jam.sound._last_beat
        wait(jam, 919)
        wait(jam, 919.9, 1)
        beat, at = jam.sound._last_beat
        assert abs((at - began[1]) - (beat - began[0]) * 60000 / 90) <= 1
        samples = []
        for i in range(200):
            samples.append(np.abs(np.asarray(jam.sound._synth.get_samples(48), dtype=float)).max())
            if i % 20 == 0:
                jam.sound.pump()
        before = max(samples[:20])
        first.append(next(i for i, loud in enumerate(samples) if loud > 3 * before + 30))
        press(jam, 16)
        jam.stop()
        tempo(jam, 120)
        jam.sound.level("keys", 1)
        jam.instrument = 0
        jam.sound.instrument(0)
        for _ in range(3000):
            jam.sound._synth.get_samples(48)
    assert abs(first[0] - first[1]) <= 6, first


def test_a_new_key_is_heard_at_once_and_what_sounds_goes_on(jam, tracks):
    two_layers(tracks)
    loop, _ = keep(jam.sound)
    wait(jam, 11.95, 1)  # the notes of beat 12 are planned already
    loop.clear()
    jam.handle(DialTurn(1, 4), 0)  # from G to D
    wait(jam, 15.9)
    assert {note % 12 for _, note in loop} == {2, 4}  # D and E
    wait(jam, 16.5)
    assert {note % 12 for _, note in held(jam)} == {4}
    jam.handle(DialTurn(1, -4), 0)
    assert {note % 12 for _, note in held(jam)} == {4}
    wait(jam, 18)
    assert not {note for _, note in held(jam)} & {76, 64}


@pytest.mark.parametrize("press_at", [10.5, 11.95, 12.02])
def test_the_first_layer_is_heard_again_only_after_the_press(jam, tracks, press_at):
    loop, _ = keep(jam.sound)
    loop_pad(tracks)
    for beat in range(9):
        key(jam, G_KEY if beat % 4 else A_KEY, beat)
    wait(jam, press_at, 1)
    assert not loop
    loop_pad(tracks)
    wait(jam, 15.9, 1)
    assert not loop  # three bars were played, so the fourth is empty
    wait(jam, 24.9, 1)
    assert [note for _, note in loop] == [A_KEY, G_KEY, G_KEY, G_KEY] * 2 + [A_KEY]


def test_undo_in_another_key_leaves_the_notes_of_the_other_layers(jam, tracks):
    two_layers(tracks)
    jam.loop.layers.reverse()
    wait(jam, 12.6, 1)
    before = held(jam)
    assert {note for _, note in before} == {A_KEY}
    jam.handle(DialTurn(1, 4), 0)
    tracks.handle(Pad(16, True, 90), 0)
    tracks.handle(Pad(16, False), 0.1)
    assert held(jam) == before


def test_undo_ends_only_the_notes_of_that_layer(jam, tracks):
    two_layers(tracks)
    wait(jam, 12.3, 1)
    assert {note for _, note in held(jam)} == {G_KEY, A_KEY}
    tracks.handle(Pad(16, True, 90), 0)
    tracks.handle(Pad(16, False), 0.1)
    assert {note for _, note in held(jam)} == {G_KEY}
    loop, _ = keep(jam.sound)
    wait(jam, 16)
    assert {note for _, note in loop} == {G_KEY}
    tracks.handle(Pad(16, True, 90), 2)
    tracks.tick(4)
    assert jam.loop.state is State.EMPTY and not held(jam)


def test_a_note_is_not_cut_by_the_end_of_the_same_one_in_another_layer(jam, tracks):
    loop_pad(tracks)
    key(jam, G_KEY, 0, 1.25)
    loop_pad(tracks)
    wait(jam, 5)
    loop_pad(tracks)
    key(jam, G_KEY, 8.75, 1.5)
    loop_pad(tracks)
    wait(jam, 14, 1)  # the first one would end at beat 13.25
    assert {note for _, note in held(jam)} == {G_KEY}
    wait(jam, 14.5, 1)
    assert not held(jam)


def test_the_player_hears_a_key_once_and_can_play_over_the_same_note(jam, tracks):
    two_layers(tracks)
    loop, _ = keep(jam.sound)
    wait(jam, 11.7)
    loop_pad(tracks)
    key(jam, B_KEY, 13.05)
    wait(jam, 15.5)
    assert B_KEY not in {note for _, note in loop}  # not again right after it was played
    wait(jam, 15.9)
    jam.handle(Key(G_KEY, 90), 0)
    wait(jam, 16.2, 1)
    jam.handle(Key(G_KEY, 0), 0)
    assert G_KEY in {note for _, note in held(jam)}  # the loop's own one goes on
    wait(jam, 18)
    assert B_KEY in {note for _, note in loop}


def test_the_clicks_are_heard_without_drums_and_then_the_drums_are_silent(jam, tracks):
    tracks.handle(Pad(9, True, 90), 0)
    loop_pad(tracks)
    assert jam.playing and jam.loop.state is State.WAITING

    def loudest(until):
        peak = 0
        while jam.sound.beat_place() < until:
            peak = max(peak, np.abs(np.asarray(jam.sound._synth.get_samples(1200))).max())
            jam.sound.pump()
        return peak

    clicks = [loudest(beat) for beat in (-3.1, -2.1, -1.1, -0.4)]
    assert min(clicks) > 300
    loudest(1)
    assert loudest(4) < 30
    tracks.handle(Pad(9, True, 90), 0)
    assert loudest(6) > 300


def test_neither_the_loop_nor_silent_drums_go_on_in_lessons(jam, tracks):
    two_layers(tracks)
    tracks.handle(Pad(9, True, 90), 0)
    jam.stop()
    assert not held(jam)
    loop, kicks = keep(jam.sound)
    jam.sound.beat_start(LESSONS_BEAT, 120)
    wait(jam, 8)
    assert kicks and not loop
    assert jam.sound._volumes["drums"] and jam.sound._drums_are_on
    jam.sound.beat_stop()
    press(jam, 14)  # and in Jam it is still there
    wait(jam, 3.5)
    assert {note for _, note in loop} == {G_KEY, A_KEY}


@pytest.mark.parametrize("seed", range(8))
def test_whatever_is_pressed_no_note_is_left(jam, tracks, seed):
    """Every held note is one that the loop still knows, and all end with the beat."""
    dice = random.Random(seed)
    two_layers(tracks)
    down = set()
    for _ in range(120):
        what = dice.randrange(9)
        if what < 3:
            note = dice.choice((60, 62, 64, 65, 67, 69, 70, 72))
            jam.handle(Key(note, 0 if note in down else 90), 0)
            down ^= {note}
        elif what == 3:
            loop_pad(tracks)
        elif what == 4:
            tracks.handle(Pad(16, True, 90), 0)
            if dice.random() < 0.2:
                tracks.tick(2)
            tracks.handle(Pad(16, False), 0.1)
        elif what == 5:
            jam.handle(DialTurn(1, dice.choice((-4, 4, 12))), 0)
        elif what == 6:
            press(jam, dice.choice((7, 8, 14, 16)))
        elif what == 7:
            tempo(jam, dice.randrange(60, 161))
        else:
            tracks.handle(Pad(9, True, 90), 0)
        until = jam.sound._sequencer.get_tick() + dice.randrange(400)
        while jam.sound._sequencer.get_tick() < until:
            for _ in range(dice.choice((3, 25, 60))):
                jam.sound._synth.get_samples(48)
            jam.sound.pump()
            jam.tick()
        now = jam.sound._sequencer.get_tick()
        known = {
            (s.channel, s.key) for s in jam.sound._loop._sounds
            if s.starts <= now and (s.off is None or s.off >= now - 2)
        }  # fmt: skip
        assert held(jam) <= known
        assert jam.playing or not held(jam)
    jam.stop()
    for _ in range(20):
        jam.sound._synth.get_samples(48)
    assert not held(jam)


def test_the_loop_is_in_a_recording(tmp_path):
    player = Recorded(tmp_path)
    jam, tracks = player.jam, Tracks(player.jam)
    player.synth._heard = True
    tempo(jam, 120)
    two_layers(tracks)
    wait(jam, 15.9)  # the loop goes on already, and is between two notes
    for part in ("drums", "keys", "chords"):
        player.synth.level(part, 0)
    jam.press_menu(7)
    music = [player.play(1500)]
    tracks.handle(Pad(16, True, 90), 0)
    tracks.handle(Pad(16, False), 0.1)
    music.append(player.play(1500))
    jam.handle(DialTurn(1, 8), 0)
    tracks.dials[7].value = 0.4
    tracks._apply(7)
    music.append(player.play(2000))
    heard = np.concatenate(music)
    assert np.abs(heard).max() > 300
    assert_same_music(heard, player.file())
    player.recorder.close()
    player.synth.close()


@pytest.mark.parametrize(
    ("version", "bpm", "size"),
    [(9, 92, None), (11, 120, None), (34, 160, None), (9, 160, 0), (13, 160, 1), (29, 160, 1)],
)
def test_eight_layers_at_full_volume_do_not_clip(version, bpm, size):
    """Above the beat, the bass, a chord and three organ keys: a note of every instrument, at once."""
    synth = Loud(driver=None)
    if size is not None:
        synth.reverb(1, 1, size, 1)
    notes = [
        Heard(0, i % 6, key, 127, 3.9) for i, key in enumerate((62, 64, 67, 69, 71, 74, 76, 79))
    ]
    synth.level("loop", 1)
    synth.loop(lambda half: [] if half % 8 else notes)
    assert loudest_peak(synth, version, 2, bpm, bass=True) < clips_from()
    synth.close()


def test_the_loop_gets_the_reverb_of_the_keys_and_no_echo(jam, tracks):
    two_layers(tracks)
    volume = lambda: jam.sound.tape._settings["cc", LOOP_CHANNELS[0], 7][1][2]
    before = volume()
    jam.sound.reverb(1, 0, 1, 1)
    sent = {jam.sound.tape._settings["cc", c, reverb.SEND][1][2] for c in LOOP_CHANNELS}
    assert sent == {127} and 0.9 < volume() / before < 0.95
    jam.sound.echo(1)
    loop, _ = keep(jam.sound)
    wait(jam, 20)
    assert loop and not {c for c, _ in jam.sound.tape._sounding} & {*sound.ECHO_CHANNELS}
    assert volume() / before > 0.9  # the echo adds nothing to it


def test_every_instrument_has_its_own_channel_and_the_drums_keep_theirs():
    synth = sound.Synth(driver=None)
    count = sound._lib.fluid_synth_count_midi_channels
    count.argtypes = [sound.ctypes.c_void_p]
    assert count(synth._synth.synth) == sound.CHANNELS > max(*LOOP_CHANNELS, *sound.ECHO_CHANNELS)
    others = {*sound.DRUM_CHANNELS.values(), *sound.BASS_CHANNELS.values(), *sound.CHORD_CHANNELS}
    assert not {*LOOP_CHANNELS} & (
        others | {sound.KEYS, sound.ALERT, sound.CHIME, 18, *sound.ECHO_CHANNELS}
    )
    for kit, channel in sound.DRUM_CHANNELS.items():
        assert synth._synth.channel_info(channel)[1:3] == (128, kit)
    synth.close()
