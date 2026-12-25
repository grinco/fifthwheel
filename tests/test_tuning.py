"""The tuner on made-up voices whose pitch is known, and a take in the synth and in a recording."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from test_recorder import RATE, player  # noqa: F401 - a fixture

from fifthwheel import music, sound
from fifthwheel.device import DialAt, DialTurn, Pad
from fifthwheel.effects import PAD_ALL, Effects
from fifthwheel.inputs import Input, delay_ms, inputs, linked, others
from fifthwheel.jam import Jam
from fifthwheel.memory import Saved
from fifthwheel.microphone import clock_of
from fifthwheel.styles import STYLES
from fifthwheel.take import levels, make, read_wav, write_font
from fifthwheel.tune import EVERY, pitches, tune
from fifthwheel.tuning import CHORD, KEY, MELODY, ONE, Tuning, key_notes
from fifthwheel.voice import FOR_EVER, Take, Voice, joined
from fifthwheel.voice_sound import VOICE, Part

ALL = [(0.0, range(36, 90))]


def voice(notes, seconds=0.6, vibrato=0.0):
    """Sings these MIDI numbers, with parts, one after another, with the overtones of an "ah"."""
    each = round(seconds * RATE)
    midi = np.repeat(np.array(notes, float), each)
    t = np.arange(len(midi)) / RATE
    midi += vibrato * np.sin(2 * np.pi * 5.5 * t)
    phase = np.cumsum(440 * 2 ** ((midi - 69) / 12)) / RATE
    hertz = 440 * 2 ** ((midi - 69) / 12)
    sung = np.zeros(len(midi))
    for k in range(1, 20):
        at = k * hertz
        loud = np.exp(-(((at - 700) / 300) ** 2)) + 0.4 * np.exp(-(((at - 1200) / 300) ** 2)) + 0.05
        sung += loud / k * np.sin(2 * np.pi * k * phase)
    return 0.2 * sung / np.abs(sung).max()


def middles(sung, count, seconds=0.6):
    """The pitch in the middle of each note."""
    each = round(seconds * RATE / EVERY)
    pitch = pitches(sung)
    return np.array(
        [np.nanmedian(pitch[i * each + 40 : (i + 1) * each - 30]) for i in range(count)]
    )


def test_a_note_goes_to_the_nearest_allowed_one():
    notes = [57.3, 59.4, 60.7, 63.6, 64.8]
    allowed = [(0.0, [57, 59, 60, 62, 64, 65])]
    assert np.abs(middles(voice(notes), 5) - notes).max() < 0.03  # it hears what was sung
    tuned = tune(voice(notes), allowed, robot=0.3)
    assert np.abs(middles(tuned, 5) - [57, 59, 60, 64, 65]).max() < 0.05
    louder = levels(tuned).max() - levels(voice(notes)).max()
    assert abs(louder) < 1


def test_the_notes_may_change_in_the_middle_and_the_key_may_be_another():
    sung = voice([57.2] * 4)
    tuned = tune(sung, [(0.0, [57]), (1.2, [59, 54])], robot=1.0)
    assert np.abs(middles(tuned, 4) - [57, 57, 59, 59]).max() < 0.05
    assert np.abs(middles(tune(sung, ALL, by=3), 4) - 60).max() < 0.05
    assert np.abs(middles(tune(sung, [], 0, by=-2), 4) - 55.2).max() < 0.05  # moved, not tuned
    assert np.abs(middles(tune(sung, []), 4) - 57.2).max() < 0.03


def test_natural_keeps_the_vibrato_and_robot_does_not():
    def swing(sung):
        return np.nanstd(pitches(sung)[60:-60])

    sung = voice([57.3] * 4, vibrato=0.3)
    assert swing(tune(sung, ALL, robot=0.0)) > 0.8 * swing(sung)
    assert swing(tune(sung, ALL, robot=1.0)) < 0.3 * swing(sung)


def test_silence_noise_and_very_short_takes():
    assert not tune(np.zeros(RATE), ALL).any()
    noise = np.random.default_rng(1).normal(size=RATE) * 0.05
    assert np.isfinite(tune(noise, ALL)).all()
    assert len(tune(voice([60], 0.01), ALL)) == RATE // 100


def test_every_style_has_seven_notes_for_a_voice():
    for style in STYLES:
        for home in range(music.HOME_MIN, music.HOME_MAX + 1):
            notes = key_notes(style, home)
            assert len(notes) == 7 and music.pitch_class(style.tonic(home)) in notes
            safe = {music.pitch_class(n) for n in style.scale_notes(home)}
            assert len(safe - notes) == (style.name in ("Blues", "Country"))  # one blue note


# What a take is tuned to


class Silent:
    """A synth and a microphone that do nothing."""

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *_: None


def a_voice(tmp_path):
    jam = Jam(Silent())
    return Voice(jam, Silent(), Silent(), Effects(), tmp_path / "voice")


def spans(voice, take, choice, note=None):
    voice.tuning.dials[2].set((KEY, CHORD, MELODY, ONE).index(choice))
    voice.tuning.note = note
    found = voice._spans(take)
    return [(round(at, 2), {n % 12 for n in notes}) for at, notes in found]


def test_which_notes_each_choice_gives(tmp_path):
    voice = a_voice(tmp_path)
    voice.jam.home = 1  # C
    take = Take("", 0, 2, 120, 1, 0)
    take.chords = [(0.0, {0, 4, 7}), (2.0, set())]
    take.melody = [(0.5, 1.0, 64), (0.75, 1.25, 67)]
    key = {0, 2, 4, 5, 7, 9, 11}
    assert spans(voice, take, KEY) == [(0.0, key)]
    assert spans(voice, take, CHORD) == [(0.0, key), (0.0, {0, 4, 7}), (2.1, key)]
    assert spans(voice, take, MELODY) == [
        (0.0, key), (0.6, {4}), (0.85, {4, 7}), (1.1, {7}), (1.35, key),
    ]  # fmt: skip
    assert spans(voice, take, ONE) == [(0.0, key)]  # no key was pressed yet
    assert spans(voice, take, ONE, 62) == [(0.0, {2})]
    voice.jam.home = 3  # D: the chords move along
    assert spans(voice, take, CHORD)[1] == (0.0, {2, 6, 9})


def test_a_take_is_silent_too_far_from_its_key_and_at_another_tempo(tmp_path):
    voice = a_voice(tmp_path)
    jam = voice.jam
    voice.take = take = Take("", 0, 2, jam.bpm, jam.home, 0, sung="a", finished="b", waits=False)
    take.part = jam.parts.now
    jam.playing = True
    take.made = voice._wanted()
    assert voice._part(4).file == "b" and voice._part(4).begins
    assert voice.pad_state().label == "Voice: on"
    jam.home += 3  # 21 semitones up is 3 down
    assert voice._part(4) is None and voice.pad_state().label == "Voice: on"  # soon
    take.made = voice._wanted()
    assert voice._part(4)
    jam.home += 1
    assert voice._part(4) is None and voice.pad_state().label == "Sung in G"
    jam.home -= 4
    take.made = voice._wanted()
    before, jam.dials[2].value = jam.bpm, 1.0
    assert voice._part(4) is None and voice.pad_state().label == f"Sung at {before} BPM"


def test_the_round_of_a_take(tmp_path):
    voice = a_voice(tmp_path)
    jam = voice.jam
    voice.take = take = Take("", 5, 3, 120, jam.home, 1, sung="a", finished="b")
    take.part, take.start = jam.parts.now, 20
    voice._tell_parts()
    jam.dials[2].set(120)
    jam.playing, jam.runs = True, 1
    take.made = voice._wanted()
    # It waits for its round, and three bars come round every four.
    parts = [voice._part(bar) for bar in range(7, 14)]
    assert [p and (p.skip_ms, p.begins) for p in parts] == [
        None, None, (100, True), (2100, False), (4100, False), None, (100, True),
    ]  # fmt: skip
    voice.tuning.dials[4].set(-60)  # earlier
    assert voice._part(13).skip_ms == 160
    voice.effects.all_on = False
    assert voice._part(13).file == "a"  # as it was sung
    jam.stop_playing()
    jam.start_beat()
    assert voice._part(0).begins and voice._part(3) is None


def test_the_melody_of_the_loop_is_kept_with_the_take(tmp_path):
    voice = a_voice(tmp_path)
    jam = voice.jam
    loop = jam.loop
    loop.press(0)
    loop.tick(4)
    loop.key_on(67, 90, 5, 0, music.pitch_class(jam.home), 2)
    loop.key_off(67, 6)
    loop.press(7)
    loop.tick(8)
    take = Take("", 3, 1, 120, jam.home, 0, part=jam.parts.now)
    voice._note_loop(take, 400)
    assert take.melody == []  # not yet
    voice._note_loop(take, 900)
    jam.parts.now.begin(40, jam.style.name)  # its part is over, and the loop waits for the next
    voice._note_loop(take, 2000)
    assert take.melody == [(0.5, 1.0, 67)]


# The view


def test_the_input_is_off_at_the_start_and_never_remembered():
    tuning = Tuning()
    one, two = (Input(name, name, i, ("MONO",), False) for i, name in enumerate(("Mic", "Desk")))
    tuning.found([one, two])
    assert (tuning.input, tuning.on, tuning.dial_view()[0]["text"]) == (None, False, "Off")
    tuning.handle(DialTurn(1, 8), 0)
    assert (tuning.input, tuning.on) == (two, True)
    assert "headphones" in tuning.view()["next"]
    tuning.handle(Pad(11, True), 0)
    tuning.handle(DialAt(4, 0), 0)
    tuning.handle(DialAt(4, 127), 0)
    text = json.dumps(tuning.settings())
    again = Tuning()
    again.restore(Saved(json.loads(text), []))
    assert (again.choice, again.robot, again.later_ms) == (KEY, 1.0, 100)
    assert "Desk" not in text and not again.on and again.input is None
    tuning.found([one])  # unplugged, and it comes back
    tuning.found([one, two])
    assert tuning.input is None


SOURCES = {
    "clients": [{"index": 7, "properties": {"application.name": "Phone"}}],
    "sources": [
        {"name": "speakers.monitor", "index": 1, "monitor_source": "speakers", "mute": False,
         "channel_map": "front-left", "properties": {"device.id": "1"}},
        {"name": "effect", "index": 2, "monitor_source": "", "mute": False,
         "channel_map": "mono", "properties": {}},
        *({"name": f"usb{i}", "description": "USB", "index": i, "monitor_source": "", "mute": False,
           "channel_map": "front-left,aux3", "properties": {"device.id": "3"}} for i in (3, 4)),
    ],
    "source_outputs": [],
}  # fmt: skip


def test_which_inputs_there_are_and_who_listens():
    found = inputs(SOURCES)
    assert [(i.name, i.source, i.channels) for i in found] == [
        ("USB", "usb3", ("FL", "AUX3")), ("USB (2)", "usb4", ("FL", "AUX3")),
    ]  # fmt: skip
    for properties, source, names in (
        ({}, 3, ["Phone"]),
        ({"node.name": "fifthwheel-voice"}, 3, []),
        ({"stream.monitor": "true"}, 3, []),
        ({}, 1, []),  # it records what the speakers play
    ):
        stream = {"client": "7", "source": source, "properties": properties}
        assert others({**SOURCES, "source_outputs": [stream]}) == names
    own = {"client": "7", "source": 0xFFFFFFFF, "properties": {"node.name": "fifthwheel-voice"}}
    assert linked({**SOURCES, "source_outputs": [own]}) is None  # not yet
    assert linked({**SOURCES, "source_outputs": [{**own, "source": 3}]}) == 3


TOP = """S   ID  QUANT   RATE    WAIT    BUSY   W/Q   B/Q  ERR FORMAT           NAME
R   36    512  96000  15.2us   2.5us  0.00  0.00    0     F32P 2 96000 speakers
R   65    256  48000  10.9us  37.5us  0.00  0.01    0    F32LE 2 48000  = fluidsynth
R   40    128  44100  15.2us   2.5us  0.00  0.00    0     F32P 2 44100 mic
R   71    256  48000   8.9us  10.7us  0.00  0.00    0    F32LE 1 48000  + fifthwheel-voice
"""


def test_the_delay_of_the_devices():
    assert clock_of(TOP, "fluidsynth") == ("speakers", 512, 96000)
    assert clock_of(TOP, "fifthwheel-voice") == ("mic", 128, 44100)
    assert clock_of(TOP.replace("fluidsynth", "FluidSynth"), "fluidsynth")  # as FluidSynth 2.3 says
    assert clock_of(TOP, "other") is None
    late = {"direction": "Input", "minQuantum": 1.5, "minRate": 96, "minNs": 2_000_000}
    node = {"info": {"props": {"node.name": "speakers"}, "params": {"Latency": [late]}}}
    assert delay_ms([node], "speakers", "Input", 5.0, 48000) == pytest.approx(7.5 + 2 + 2)
    assert delay_ms([node], "speakers", "Output", 5.0, 48000) == 0


# In the synth


def match(where, part):
    """How well this part fits at each place there. numpy's own way takes seconds for this."""
    size = len(where) + len(part)
    return np.fft.irfft(np.fft.rfft(where, size) * np.fft.rfft(part, size).conj(), size)[
        : len(where) - len(part) + 1
    ]


@pytest.fixture
def take(tmp_path):
    """Two bars at 120 BPM: a voice that is loud in some places."""
    sung = voice([57, 60, 62, 64, 60, 57, 55], 0.6)
    whole = np.zeros(round(4.2 * RATE))
    whole[4800 : 4800 + len(sung)] = sung[: len(whole) - 4800]
    whole *= 1 + np.sin(2 * np.pi * 0.7 * np.arange(len(whole)) / RATE)
    file = tmp_path / "take.sf2"
    write_font(file, whole / np.abs(whole).max() / 2)
    return str(file), whole


def playing(player, file):  # noqa: F811
    player.jam.dials[2].set(120)
    player.jam.handle(Pad(9, True, 100), 0)
    player.synth.level("drums", 0)
    player.synth.voice(lambda bar: Part(file, 100 + 2000 * (bar % 2), bar % 2 == 0))


@pytest.mark.parametrize("begins", [0, 2900])
def test_a_recording_has_the_voice_also_from_its_middle(player, tmp_path, begins):  # noqa: F811
    noise = np.random.default_rng(1).normal(size=round(4.2 * RATE)) * 0.05  # no two places alike
    write_font(tmp_path / "noise.sf2", noise)
    playing(player, str(tmp_path / "noise.sf2"))
    player.jam.handle(Pad(14, True, 100), 0)
    if begins:
        player.play(begins)
    player.jam.press_menu(7)
    heard = player.play(6000)
    assert np.abs(heard).max() > 500
    file = player.file()[: len(heard), 0].astype(float)
    for second in (0.5, 2.2, 4.8):  # the same in each place, and nothing is missing before
        at = round(second * RATE)
        like = match(file[at - 960 : at + 8960], heard[at : at + 8000, 0].astype(float))
        assert abs(like.argmax() - 960) <= 96, "2 ms"


def test_a_take_is_in_time_after_many_rounds(player, take):  # noqa: F811
    file, whole = take
    playing(player, file)
    player.jam.handle(Pad(14, True, 100), 0)
    heard = player.play(200 + 40000)[:, 0].astype(float)
    starts = round(player.synth.bar_at(0) * RATE / 1000)
    for at in (0, 2, 9):  # rounds of 4 s
        here = heard[starts + at * 4 * RATE - 480 :][: 2 * RATE]
        like = match(here, whole[4800 : 4800 + RATE])
        assert abs(like.argmax() - 480) <= 96, "2 ms"


def test_the_voice_ends_with_the_beat(player, take):  # noqa: F811
    playing(player, take[0])
    player.jam.handle(Pad(14, True, 100), 0)
    player.play(1500)
    assert player.synth.voice_sounds
    player.jam.handle(Pad(14, True, 100), 0)
    player.play(500)
    assert not player.synth.voice_sounds and not np.abs(player.play(200)).max() > 2


def test_the_original_is_kept_with_24_bits_and_both_sounds_are_as_loud(tmp_path):
    sung = np.concatenate([np.zeros(4800), voice([57.4] * 3, 1.0) * 0.05])  # softly
    names = {k: str(tmp_path / k) for k in ("original", "sung", "finished")}
    cut = {"channels": 1, "first": 0, "frames": len(sung)}
    made = make({**names, "cut": cut, "by": 0, "spans": ALL}, sung.astype("<f4").tobytes())
    assert made["heard"] and made["places"] == [
        (pytest.approx(0.1, abs=0.02), pytest.approx(3.1, abs=0.05))
    ]
    assert np.abs(read_wav(tmp_path / "original") - sung).max() < 2**-22
    loud = []
    for name in ("sung", "finished"):
        synth = sound.Player(1.0)
        synth.voice(0, names[name], 100)
        synth.cc(0, 7, 127)
        synth.noteon(0, 60, 127)
        heard = synth.get_samples(2 * RATE).reshape(-1, 2)[:, 0] / 32768
        synth.delete()
        loud.append(levels(heard).max())
    assert loud[0] == pytest.approx(loud[1], abs=1) and loud[0] > levels(sung).max() + 6


# The other effects


def test_only_what_changes_the_sound_makes_the_tuner_work_again(tmp_path):
    voice = a_voice(tmp_path)
    effects, before = voice.effects, voice._wanted()
    effects.handle(Pad(5, True), 0)
    assert voice._wanted() == before  # it was only chosen
    effects.handle(Pad(5, True), 0)
    evened = voice._wanted()
    assert dict(evened.polish)["even"] > 0 and before != evened
    effects.handle(Pad(PAD_ALL, True), 0)
    assert voice._wanted() == evened  # both sounds are ready
    effects.warmth.on = True  # also what is changed meanwhile
    assert dict(voice._wanted().polish)["warm"] > 0
    effects.warmth.on = False
    effects.handle(Pad(PAD_ALL, True), 0)
    effects.echo.dials[3].set(2)  # while the echo is off
    assert voice._wanted() == evened


def test_places_that_touch_across_the_round_are_one():
    spare = 0.1
    assert joined([(0.5, 1.0), (2.0, 3.0)], 4) == [(0.4, 0.9), (1.9, 2.9)]
    assert joined([(spare, 1.0), (2.0, 4.1)], 4) == [(1.9, 4.9)]
    assert joined([(0.0, 4.2)], 4) == [(0.0, FOR_EVER)]


@pytest.mark.parametrize("later", [-100, 0, 100])
def test_the_music_makes_room_once_for_each_place(tmp_path, later):
    voice = a_voice(tmp_path)
    jam = voice.jam
    jam.dials[2].set(120)
    jam.playing, jam.runs = True, 1
    voice.tuning.dials[4].set(later)
    voice.take = take = Take("", 0, 2, 120, jam.home, 1, sung="a", finished="b")
    late = later / 1000

    def rooms(places, bars, fresh=0):
        """When the music gets softer and louder, from the first bar on."""
        take.places = places
        return [(round(bar * 2 + a, 3), round(bar * 2 + b, 3))
                for bar in bars for a, b in voice._room(bar, bar == fresh)]  # fmt: skip

    first = round(max(0, 0.05 + late), 3)
    assert rooms([(0.05, 1), (2.5, 3)], range(4)) == [
        (first, 1 + late), (2.5 + late, 3 + late), (4 + first, 5 + late), (6.5 + late, 7 + late),
    ]  # fmt: skip
    # Across the round: at first only its end, and then once in each round.
    assert rooms([(3, 5)], range(4)) == [
        (0.08, 1 + late), (3 + late, 5 + late), (7 + late, 9 + late),
    ]  # fmt: skip
    assert rooms([(0.0, FOR_EVER)], range(1, 6), fresh=1) == [(2, FOR_EVER + 2)]
    ended = []
    voice.synth = SimpleNamespace(end_room=lambda: ended.append(1))
    voice.effects.all_on = False
    assert rooms([(0.5, 3.5)], range(3)) == [] and ended == [1]
    voice.effects.all_on = True
    assert rooms([(0.5, 3.5)], range(1, 3), fresh=9)[0] == (2.08, 3.5 + late)
    # It comes in again in the middle of a round.
    assert rooms([(0.5, 3.5)], range(1, 3), fresh=1)[0] == (2.08, 3.5 + late)


@pytest.mark.parametrize("bars", [2, 3])
def test_an_echo_goes_on_over_the_next_round(player, take, bars):  # noqa: F811
    """Two keys in turn, and never a third one or one that stays."""
    file, _ = take
    playing(player, file)

    def ask(bar):
        place = bar % (2 if bars == 2 else 4)
        return Part(file, 100 + 2000 * place, not place, place == 1) if place < 2 else None

    player.synth.voice(ask)
    player.jam.handle(Pad(14, True, 100), 0)
    held = []
    for _ in range(18):
        player.play(1000)
        held.append(sum(channel == VOICE for channel, _ in player.synth.tape._sounding))
    assert max(held) == (2 if bars == 2 else 1)
    assert bars == 2 or 0 in held
    player.jam.handle(Pad(14, True, 100), 0)
    player.play(500)
    assert not [c for c, _ in player.synth.tape._sounding if c == VOICE]
    assert not np.abs(player.play(200)).max() > 2


def test_a_recording_that_starts_over_an_echo(player, tmp_path):  # noqa: F811
    noise = np.random.default_rng(1).normal(size=round(5.2 * RATE)) * 0.05
    write_font(tmp_path / "noise.sf2", noise * (np.arange(len(noise)) < 4.1 * RATE))
    file = str(tmp_path / "noise.sf2")
    playing(player, file)
    player.synth.voice(lambda bar: Part(file, 100 + 2000 * (bar % 2), bar % 2 == 0, bar % 2 == 1))
    player.jam.handle(Pad(14, True, 100), 0)
    player.play(6500)
    assert sum(channel == VOICE for channel, _ in player.synth.tape._sounding) == 2
    player.jam.press_menu(7)
    heard = player.play(3000)
    written = player.file()[: len(heard), 0].astype(float)
    at = RATE
    like = match(written[at - 960 : at + 8960], heard[at : at + 8000, 0].astype(float))
    assert abs(like.argmax() - 960) <= 96, "2 ms"
    ratio = np.sqrt(np.mean(written[at:] ** 2) / np.mean(heard[at:, 0].astype(float) ** 2))
    usual = sound.FILE_GAIN / (sound.TOP_GAIN * player.jam.dials[16].value ** 2)
    assert ratio == pytest.approx(usual, rel=0.1)  # the voice once, not twice
