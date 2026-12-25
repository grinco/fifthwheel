"""Renders sound into memory. Nothing is played."""

import numpy as np
import pytest

from fifthwheel import sound
from fifthwheel.beats import BEATS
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
    hits = []
    original = synth._hit
    synth._hit = lambda at, drum, velocity: (hits.append((at, drum)), original(at, drum, velocity))
    synth.beat_start(1, bpm)
    assert onsets(synth.render(2000))
    kicks = [at for at, drum in hits if drum == sound.KICK]
    gaps = np.diff(kicks)
    assert np.allclose(gaps, 120000 / bpm, atol=1)


def test_four_clicks_are_heard_before_the_drums(synth):
    synth.level("drums", 1)
    synth._synth.set_reverb_level(0)
    hits = []
    original = synth._hit
    synth._hit = lambda at, drum, velocity: (hits.append((at, drum)), original(at, drum, velocity))
    synth.beat_start(1, 120, 4)
    heard = onsets(synth.render(1900))
    assert [drum for _, drum in hits][:4] == [sound.CLICK] * 4
    assert np.allclose(heard, [20, 520, 1020, 1520], atol=15)
    synth.render(200)
    assert [at for at, drum in hits if drum == sound.KICK][:1] == [2020]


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
    synth.beat_start(1, 120, 4)
    synth.render(1000)
    assert synth.beat_place() == pytest.approx(-4 + 0.98 * 2, abs=0.02)
    synth.beat_change(1, 60)
    synth.render(1000)
    assert synth.beat_place() == pytest.approx(-4 + 0.98 * 2 + 1, abs=0.02)
    synth.beat_stop()
    assert synth.beat_place() is None


def test_sequencer_time_follows_the_sound(synth):
    before = synth._sequencer.get_tick()
    synth.render(1000)
    assert synth._sequencer.get_tick() - before == pytest.approx(1000, abs=5)


def test_beat_stops_at_once(synth):
    synth.beat_start(3, 160)
    synth.render(1000)
    synth.beat_stop()
    synth.render(2500)
    assert loudness(synth.render(1000)) < 5


def test_fill_then_back_to_the_beat(synth):
    hits = []
    synth._hit = lambda at, drum, velocity: hits.append(drum)
    synth.beat_start(1, 120)
    synth.render(500)
    synth.fill()
    synth.render(3000)
    start = hits.index(sound.TOMS[0])
    assert tuple(hits[start : start + 4]) == sound.TOMS
    assert hits[start + 4] == sound.CRASH
    assert hits.count(sound.CRASH) == 1
    assert sound.KICK in hits[start + 5 :]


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


@pytest.mark.parametrize("number", range(len(INSTRUMENTS)))
def test_nothing_clips_at_full_volume(synth, number):
    synth.instrument(number)
    for part in ("master", "keys", "chords", "drums"):
        synth.level(part, 1)
    synth.beat_start(3, 100)
    synth.chord_on([43, 55, 59, 62, 65], 0, 85)
    for note in (67, 71, 74):
        synth.key_on(note, 127)
    assert np.abs(synth.render(3000)).max() < 32000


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


def test_every_beat_can_be_played_and_swing_comes_late(synth):
    for number, beat in enumerate(BEATS):
        hits = []
        synth._hit = lambda at, drum, velocity, hits=hits: hits.append((at, drum))
        synth.beat_start(number, 120)
        synth.render(2100)
        synth.beat_stop()
        assert len(beat.drums) in (8, 16) and len(beat.ride) in (0, 8)
        assert {sound.KICK, sound.RIDE if beat.ride else sound.HAT} <= {d for _, d in hits}
        times = sorted({at - hits[0][0] for at, d in hits if d in (sound.HAT, sound.RIDE)})
        assert (333 if beat.swing else 250) - 2 <= times[1 if not beat.ride else 2] % 500 <= 335


def heard_loudness(samples):
    """In decibels, weighted for the ear (A-weighting), over the loudest 200 ms."""
    size = RATE // 5
    f = np.fft.rfftfreq(size, 1 / RATE) ** 2
    ear = 12194**2 * f**2 / ((f + 20.6**2) * (f + 12194**2))
    ear /= np.sqrt((f + 107.7**2) * (f + 737.9**2))
    parts = [samples[i : i + size] for i in range(0, len(samples) - size + 1, size // 4)]
    return max(20 * np.log10(np.linalg.norm(np.fft.rfft(part) * ear)) for part in parts)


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
        channels = (sound.CHORDS, sound.CHORD_PAD, sound.DRUMS)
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
