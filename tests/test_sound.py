"""Renders sound into memory. Nothing is played."""

import ctypes

import numpy as np
import pytest

from fifthwheel import sound
from fifthwheel.beats import BEATS, DRUMS, LESSONS_BEAT, pattern_number
from fifthwheel.code import Code
from fifthwheel.device import DialAt, Pad
from fifthwheel.instruments import INSTRUMENTS
from fifthwheel.jam import Jam
from fifthwheel.lessons import Lessons

if not sound.SOUNDFONT.exists():
    pytest.skip("the sounds are not downloaded", allow_module_level=True)

RATE = 48000


class Rendered(sound.Synth):
    def render(self, ms: int, pump: bool = True) -> np.ndarray:
        parts = []
        for _ in range(ms // 25):
            if pump:
                self.pump()
            parts.append(np.asarray(self._synth.get_samples(RATE // 40), dtype=float))
        return np.concatenate(parts).reshape(-1, 2).mean(axis=1)


@pytest.fixture
def synth():
    synth = Rendered(driver=None)
    yield synth
    synth.close()


DRIVING, SWING, BRUSHES = pattern_number("Rock", 1, True), pattern_number("Jazz", 0, False), 1


def record_hits(synth):
    """Every drum hit asked for from now on: when, and which. They still sound."""
    hits, original = [], synth._hit
    synth._hit = lambda at, drum, velocity: (hits.append((at, drum)), original(at, drum, velocity))
    return hits


def loudness(samples):
    return float(np.sqrt(np.mean(samples**2)))


def onsets(samples):
    """Times in ms where the sound jumps up."""
    window = RATE // 200
    levels = [loudness(samples[i : i + window]) for i in range(0, len(samples) - window, window)]
    found = []
    for i in range(1, len(levels)):
        jump = levels[i] > 300 and levels[i] > 2 * levels[i - 1]
        if jump and (not found or i * 5 - found[-1] > 60):
            found.append(i * 5)
    return found


def test_starts_silent(synth):
    assert loudness(synth.render(200)) < 1  # only dither


def test_chord_keeps_ringing(synth):
    synth.chord_on([43, 55, 59, 62], 0, 85)
    samples = synth.render(8000)
    assert loudness(samples[-RATE:]) > 0.3 * loudness(samples[:RATE])


def test_chord_stopped_mid_strum_goes_silent(synth):
    synth.chord_on([43, 55, 59, 62], 120, 85)
    synth.render(150)
    synth.chord_off()
    synth.render(6000)  # the pad sound has a long, quiet tail
    assert synth._synth.get_active_voice_count() == 0
    assert loudness(synth.render(500)) < 5


def test_changing_chords_mid_strum_leaves_only_the_new_one(synth):
    synth.chord_on([43, 55, 59, 62], 120, 85)
    synth.render(150)
    synth.chord_on([36, 55, 60, 64], 0, 85)
    synth.render(500)
    synth.chord_off()
    synth.render(6000)  # the pad sound has a long, quiet tail
    assert synth._synth.get_active_voice_count() == 0


@pytest.mark.parametrize("bpm", [60, 92, 160])
def test_beat_keeps_time(synth, bpm):
    synth.level("drums", 1)
    synth._synth.set_reverb_level(0)
    hits = record_hits(synth)
    synth.beat_start(LESSONS_BEAT, bpm)
    assert onsets(synth.render(2000))
    kicks = [at for at, drum in hits if drum == DRUMS["kick"]]
    gaps = np.diff(kicks)
    assert np.allclose(gaps, 120000 / bpm, atol=1)


def test_four_clicks_are_heard_before_the_drums(synth):
    synth.level("drums", 1)
    synth._synth.set_reverb_level(0)
    hits = record_hits(synth)
    synth.beat_start(LESSONS_BEAT, 120, 4)
    heard = onsets(synth.render(1900))
    assert [drum for _, drum in hits][:4] == [sound.CLICK] * 4
    assert np.allclose(heard, [20, 520, 1020, 1520], atol=15)
    synth.render(200)
    assert [at for at, drum in hits if drum == DRUMS["kick"]][:1] == [2020]


@pytest.mark.parametrize("starter", ["count", "listen"])
def test_the_count_of_lessons_stays_with_the_drums_while_the_tempo_turns(synth, starter):
    """Without the correction from the sound card, so that nothing hides an error."""
    assert synth.beat_place() is None  # with no driver
    lessons = Lessons(synth, Jam(synth).dials)
    hits = {}
    synth._hit = lambda at, drum, _velocity: hits.setdefault(synth._step, at)
    now = lambda: synth._sequencer.get_tick() / 1000
    lessons.handle(Pad(10, True, 80), now())
    lessons.handle(DialAt(2, 60), now())
    lessons.handle(Pad(13 if starter == "listen" else 1, True, 80), now())
    shown = {}
    for i in range(2400):  # 12 s: the count-in, then the drums
        synth._synth.get_samples(RATE // 200)
        if i % 5 == 0:
            synth.pump()
        if i % 3 == 0:  # up and down between about 40 and 160 BPM, twice
            place = abs((i / 3 + 200) % 400 - 200)
            lessons.handle(DialAt(2, round(place * 127 / 200)), now())
        if lessons.tick(now()):
            shown[lessons.half] = now() * 1000
    both = [half for half in shown if half in hits]
    assert len(both) > 25 and min(both) < 0
    assert max(abs(shown[half] - hits[half]) for half in both) < 25


def test_the_place_of_the_drums_is_known(synth):
    synth._heard = True
    synth.beat_start(LESSONS_BEAT, 120, 4)
    synth.render(1000)
    assert synth.beat_place() == pytest.approx(-4 + 0.98 * 2, abs=0.02)
    synth.beat_change(LESSONS_BEAT, 60)
    synth.render(1000)
    assert synth.beat_place() == pytest.approx(-4 + 0.98 * 2 + 1, abs=0.02)
    synth.beat_stop()
    assert synth.beat_place() is None


def test_sequencer_time_follows_the_sound(synth):
    before = synth._sequencer.get_tick()
    synth.render(1000)
    assert synth._sequencer.get_tick() - before == pytest.approx(1000, abs=5)


def test_beat_stops_at_once(synth):
    synth.beat_start(pattern_number("Rock", 0, False), 160)
    synth.render(1000)
    synth.beat_stop()
    synth.render(2500)
    assert loudness(synth.render(1000)) < 5


@pytest.mark.parametrize("version", range(1, len(BEATS)))
def test_a_fill_ends_on_the_next_first_beat(synth, version):
    hits = record_hits(synth)
    synth.beat_start(version, 120)
    synth.render(500)
    synth.fill()
    synth.render(3600)
    first, bar = hits[0][0], 2000
    crash = [at - first for at, drum in hits if drum == DRUMS["crash"]]
    assert crash == [bar]
    assert (first + bar, DRUMS["kick"]) in hits  # and the beat goes on from there
    fill = BEATS[version].fill
    toms = [at - first for at, drum in hits if drum == DRUMS["floor"] and at - first < bar]
    row = fill.rows[DRUMS["floor"]]
    assert {round(i * 500 / fill.steps) for i, c in enumerate(row) if c != "."} <= set(toms)


def test_a_fill_asked_for_in_the_last_beat_lasts_a_bar(synth):
    hits = record_hits(synth)
    synth.beat_start(BRUSHES, 120)
    synth.render(1700)
    synth.fill()
    synth.render(4000)
    assert [at - 20 for at, drum in hits if drum == DRUMS["crash"]] == [4000]


def test_a_new_style_goes_on_in_time_and_cuts_nothing_off(synth):
    synth._synth.set_reverb_level(0)
    synth.level("drums", 1)
    channels = []
    original = synth._sequencer.note_on
    synth._sequencer.note_on = lambda at, channel, drum, velocity, **rest: (
        channels.append((at, channel, drum)), original(at, channel, drum, velocity, **rest),
    )  # fmt: skip
    synth.beat_start(DRIVING, 120)
    synth.render(2100)  # an open hi-hat still rings
    synth.beat_change(SWING, 120)
    asked = synth._sequencer.get_tick()
    before = loudness(synth.render(50))
    assert loudness(synth.render(50)) > before / 10
    synth.render(2000)
    old = [hit for hit in channels if hit[1] == sound.DRUM_CHANNELS[16]]
    new = [hit for hit in channels if hit[1] == sound.DRUM_CHANNELS[32]]
    assert len(old) + len(new) == len(channels)
    assert max(old)[0] < asked + sound.AHEAD_MS + 250
    pedal = [at - 20 for at, _, drum in new if drum == DRUMS["pedal"]]
    assert pedal[:2] == [2500, 3500]  # still on 2 and 4 of the bars that began before


def test_lessons_has_the_standard_kit_after_jam_used_another(synth):
    """The same hits, on the same channel and kit, as without Jam before it."""

    def lesson():
        synth.beat_start(LESSONS_BEAT, 120, 4)
        return [synth._synth.channel_info(sound.DRUMS)[1:3]], synth.render(4000)

    hits = []
    note_on = synth._sequencer.note_on
    synth._sequencer.note_on = lambda at, channel, *drum, **rest: (
        hits.append((channel, drum)), note_on(at, channel, *drum, **rest),
    )  # fmt: skip
    kit, _ = lesson()
    first = list(hits)
    synth.silence()
    synth.beat_start(BRUSHES, 120)
    synth.render(1000)
    synth.silence()
    hits.clear()
    assert lesson()[0] == kit == [(128, 0)]
    assert hits == first and {channel for channel, _ in hits} == {sound.DRUMS}


def test_volumes(synth):
    def chord(level):
        synth.level("chords", level)
        synth.chord_on([43, 55, 59, 62], 0, 85)
        samples = synth.render(500)
        synth.chord_off()
        synth.render(3000)
        return loudness(samples)

    quiet, loud = chord(0.3), chord(0.9)
    assert loud > 3 * quiet
    assert chord(0) < 5
    synth.level("master", 0)
    assert chord(0.9) < 5


def clips_from():
    """Ubuntu's older FluidSynth 2.3.4 has peaks up to 1.5 dB higher, and may clip a little."""
    version = sound._lib.fluid_version_str
    version.restype = ctypes.c_char_p
    return 32767 if version() >= b"2.6" else 32767 * 1.2


def loudest_peak(synth, version, instrument, bpm, bass=False):
    """Of the left and the right, with every volume at full, but too low to clip here.

    Four bars and the next 1, with a fill in the third.
    """
    synth.instrument(instrument)
    synth.bass(bass)
    for part in ("keys", "chords", "drums"):
        synth.level(part, 1)
    synth.level("master", 0.5**0.5)  # half of the loudest
    synth.beat_start(version, bpm)
    synth.chord_on([43, 55, 59, 62, 65], 0, 85)
    for note in (67, 71, 74):
        synth.key_on(note, 127)
    peak, blocks = 0, round(40 * 240 / bpm)  # in one bar
    for block in range(4 * blocks + blocks // 4):
        if block == 2 * blocks - blocks // 10:
            synth.fill()
        synth.pump()
        peak = max(peak, np.abs(synth._synth.get_samples(RATE // 40).astype(float)).max())
    return 2 * peak


@pytest.mark.parametrize("number", range(len(INSTRUMENTS)))
def test_no_instrument_clips_at_full_volume(synth, number):
    assert loudest_peak(synth, pattern_number("Rock", 1, True), number, 100) < clips_from()


@pytest.mark.parametrize("version", range(1, len(BEATS)))
@pytest.mark.parametrize(  # without the bass, 120 and 160 had the highest peaks of all tempos
    ("bpm", "bass"), [(120, False), (160, False), (92, True), (160, True)]
)
def test_no_beat_clips_at_full_volume(synth, version, bpm, bass):
    organ = [i.name for i in INSTRUMENTS].index("Organ")  # the one with the highest peaks
    assert loudest_peak(synth, version, organ, bpm, bass) < clips_from()


def test_tone_changes_brightness_while_ringing(synth):
    synth.chord_on([43, 55, 59, 62], 0, 85)
    synth.render(2000)

    def bright_share():
        synth.render(300)
        samples = synth.render(1000)
        power = np.abs(np.fft.rfft(samples)) ** 2
        return power[1000:].sum() / power.sum()

    synth.tone(0)
    dark = bright_share()
    synth.tone(1)
    assert bright_share() > 3 * dark


def test_missing_sounds_are_explained(tmp_path):
    with pytest.raises(FileNotFoundError, match="--setup"):
        sound.Synth(tmp_path / "none.sf2", driver=None)


def test_harder_hits_are_louder(synth):
    heard = []
    for velocity in (70, 95, 120):
        synth.chord_on([43, 55, 59, 62], 0, velocity)
        heard.append(loudness(synth.render(300)))
        synth.chord_off()
        synth.render(5000)
    assert heard[0] * 1.3 < heard[1] and heard[1] * 1.3 < heard[2]


def test_chord_is_soon_quiet_after_letting_go(synth):
    synth.chord_on([43, 55, 59, 62], 0, 85)
    before = loudness(synth.render(400))
    synth.chord_off()
    synth.render(400)
    after = loudness(synth.render(100))
    assert after < before / 4


def test_triplets_and_sixteenths_come_at_the_right_time(synth):
    hits = record_hits(synth)
    synth.beat_start(SWING, 120)
    synth.render(1900)
    ride = [at - 20 for at, drum in hits if drum == DRUMS["ride"]][:6]
    assert np.allclose(ride, [0, 500, 833, 1000, 1500, 1833], atol=1)
    synth.beat_stop()
    hits.clear()
    synth.beat_start(pattern_number("Country", 0, False), 120)
    synth.render(1000)
    snare = [at for at, drum in hits if drum == DRUMS["snare"]][:8]
    assert np.allclose(np.diff(snare), 125, atol=1)


@pytest.mark.parametrize("rising", [True, False])
def test_the_chime_is_soft_ends_by_itself_and_touches_nothing_else(synth, rising):
    Jam(synth)  # its first volumes
    synth.chord_on([43, 55, 59, 62], 0, 85)
    chord = heard_loudness(synth.render(600))
    synth.silence()
    synth.render(6000)
    synth.chime(rising)
    chime = heard_loudness(synth.render(1500))
    assert chord - 9 < chime < chord - 2
    synth.render(6000)
    assert synth._synth.get_active_voice_count() == 0

    synth.instrument(2)
    channels = (sound.KEYS, sound.CHORDS, sound.CHORD_PAD, sound.DRUMS)
    before = [synth._synth.channel_info(c) for c in channels]
    synth.key_on(67, 80)  # the same note as in the chime, on the organ, which does not fade
    synth.chord_on([43, 55], 0, 85)
    synth.beat_start(1, 120)
    synth.render(100)
    synth.chime(rising)
    synth.beat_stop()  # does not end the chime, nor the chime the rest
    synth.render(6000)
    assert [synth._synth.channel_info(c) for c in channels] == before
    synth.chord_off()
    synth.render(6000)
    assert loudness(synth.render(300)) > 5  # the key is still held
    synth.key_off(67)
    synth.render(6000)
    assert synth._synth.get_active_voice_count() == 0


def test_the_needs_you_sound_is_short_soft_and_one_note(synth):
    Jam(synth)  # its first volumes
    synth.chord_on([43, 55, 59, 62], 0, 85)
    chord = heard_loudness(synth.render(600))
    synth.silence()
    synth.render(6000)
    synth.chime(True)
    before = synth._synth.channel_info(sound.CHIME)
    chime = heard_loudness(synth.render(1500))
    synth.render(6000)
    synth.alert(1)
    assert heard_loudness(synth.render(1500)) < chord + 1
    synth.render(6000)
    synth.alert(Code(Jam(synth)).alert.value)  # the volume of the first start
    samples = synth.render(1500)
    assert chime - 5 < heard_loudness(samples) < chime - 1
    assert loudness(samples[RATE:]) < 0.05 * loudness(samples[: RATE // 5])
    assert len(onsets(samples * 20)) == 1
    synth.render(6000)
    assert synth._synth.get_active_voice_count() == 0
    assert synth._synth.channel_info(sound.CHIME) == before
    synth.alert(0)
    assert loudness(synth.render(300)) < 1  # only dither


def heard_loudness(samples):
    """In decibels, weighted for the ear (A-weighting), over the loudest 200 ms."""
    size = RATE // 5
    f = np.fft.rfftfreq(size, 1 / RATE) ** 2
    ear = 12194**2 * f**2 / ((f + 20.6**2) * (f + 12194**2))
    ear /= np.sqrt((f + 107.7**2) * (f + 737.9**2))
    parts = [samples[i : i + size] for i in range(0, len(samples) - size + 1, size // 4)]
    return max(20 * np.log10(np.linalg.norm(np.fft.rfft(part) * ear)) for part in parts)


def test_beats_are_about_equally_loud(synth):
    levels = {}
    size = 4 * 4 * 60 * RATE // 120  # four bars, with the variation at the end
    f = np.fft.rfftfreq(size, 1 / RATE) ** 2
    ear = 12194**2 * f**2 / ((f + 20.6**2) * (f + 12194**2))
    ear /= np.sqrt((f + 107.7**2) * (f + 737.9**2))
    for version in range(len(BEATS)):
        synth.beat_start(version, 120)
        samples = synth.render(8000)[:size]
        synth.beat_stop()
        synth.render(3000)
        levels[version] = float(20 * np.log10(np.linalg.norm(np.fft.rfft(samples) * ear)))
    assert max(levels.values()) - min(levels.values()) < 3, levels


def test_instruments_are_about_equally_loud(synth):
    levels = {}
    for number, instrument in enumerate(INSTRUMENTS):
        synth.instrument(number)
        heard = []
        for velocity in (50, 80, 110):
            for note in (48, 60, 72):
                synth.key_on(note, velocity)
                heard.append(heard_loudness(synth.render(600)))
                synth.key_off(note)
                synth.render(1500)
        levels[instrument.name] = float(np.mean(heard))
    assert max(levels.values()) - min(levels.values()) < 3, levels


@pytest.mark.parametrize("number", range(len(INSTRUMENTS)))
def test_key_held_through_an_instrument_change(synth, number):
    synth.instrument(number)
    synth.key_on(60, 100)
    synth.render(300)
    synth.instrument((number + 1) % len(INSTRUMENTS))
    assert loudness(synth.render(300)) > 50  # still sounding
    synth.key_off(60)
    synth.render(6000)
    assert synth._synth.get_active_voice_count() == 0


def test_instruments_leave_the_chords_and_the_keys_volume_alone(synth):
    def programs():
        channels = (sound.CHORDS, sound.CHORD_PAD, *sound.DRUM_CHANNELS.values())
        return [synth._synth.channel_info(c)[1:] for c in channels]

    before = programs()
    synth.level("keys", 0)
    for number, instrument in enumerate(INSTRUMENTS):
        synth.instrument(number)
        assert synth._synth.channel_info(sound.KEYS)[2] == instrument.program
        assert programs() == before
        synth.key_on(60, 100)
        assert loudness(synth.render(300)) < 5
        synth.key_off(60)
