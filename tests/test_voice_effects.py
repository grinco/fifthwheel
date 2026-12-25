"""Effects on a made-up voice. No microphone, and nothing is played."""

import numpy as np
import pytest

from fifthwheel import voice_effects as effects

RATES = [44100, 48000, 96000]


def level(samples):
    return 10 * np.log10(np.mean(np.square(samples)) + 1e-20)


def tone(rate, hertz, seconds=1.0, loud=0.3):
    return loud * np.sin(2 * np.pi * hertz * np.arange(round(rate * seconds)) / rate)


def voice(rate):
    """A loud word, a gap with a little noise, a word that is 12 dB softer, and a loud one."""
    words = []
    for loud in (0.3, 0, 0.075, 0, 0.3):
        word = sum(tone(rate, 220 * k, 0.5) / k for k in range(1, 9)) / 2
        words.append(word * loud / 0.3)
    noise = np.random.default_rng(1).normal(0, 0.0003, sum(map(len, words)))
    return np.concatenate(words) + noise


def spectrum(samples, rate):
    middle = samples[len(samples) // 4 : -len(samples) // 4]
    power = np.abs(np.fft.rfft(middle * np.hanning(len(middle)))) ** 2
    return np.fft.rfftfreq(len(middle), 1 / rate), power


@pytest.mark.parametrize("rate", RATES)
def test_rumble_goes_and_the_voice_stays(rate):
    def change(hertz):
        middle = slice(rate // 4, -rate // 4)
        before = tone(rate, hertz)
        return level(effects.without_rumble(before, rate)[middle]) - level(before[middle])

    assert change(30) < -30
    assert change(50) < -15
    assert change(110) > -1
    assert change(1000) == pytest.approx(0, abs=0.01)


@pytest.mark.parametrize("rate", RATES)
def test_a_sharp_s_gets_softer_and_a_vowel_does_not_change(rate):
    vowel = voice(rate)
    hiss = np.random.default_rng(2).normal(0, 0.15, rate // 4)
    hiss -= effects._low(hiss, rate, 5500)
    sung = np.concatenate([vowel, hiss, vowel])
    softer = effects.softer_s(sung, rate)
    assert np.abs(softer - sung)[: len(vowel) - rate // 50].max() < 0.01
    at = slice(len(vowel) + rate // 50, len(vowel) + len(hiss) - rate // 50)
    assert -9 < level(softer[at]) - level(sung[at]) < -4


@pytest.mark.parametrize("rate", RATES)
def test_evening_out_brings_words_together_and_leaves_noise_alone(rate):
    take, half = voice(rate), rate // 2
    evened = effects.even_out(take, rate, 1)
    words = [level(evened[i * half + rate // 5 : (i + 1) * half - rate // 50]) for i in range(5)]
    assert words[0] - words[2] < 7  # 12 before
    assert words[1] < words[0] - 45  # the gap
    before = level(take[half + rate // 5 : 2 * half - rate // 50])
    assert words[1] - before < 3
    less = effects.even_out(take, rate, 0.5)
    assert level(less[2 * half + rate // 5 : 3 * half]) < words[2]


@pytest.mark.parametrize("rate", RATES)
def test_warmth_adds_overtones_and_nothing_harsh(rate):
    hertz = 5001
    before = tone(rate, hertz, 2)
    warm = effects.warmth(before, rate, 1)
    at, power = spectrum(warm, rate)
    overtone = np.abs(at / hertz - np.round(at / hertz)) * hertz < 10
    assert 10 * np.log10(power[overtone & (at > 6000)].sum() / power.sum()) > -30
    assert 10 * np.log10(power[~overtone].sum() / power.sum()) < -80
    click = np.zeros(rate)
    click[1000] = 0.5
    assert np.argmax(np.abs(effects.warmth(click, rate, 0.1))) == 1000  # not moved in time


def test_the_echo_is_on_time_and_goes_on_after_the_take():
    take = np.zeros(48000)
    take[0] = 1
    heard = effects.echo(take, 48000, 1, 3, 0.75 * 60 / 90)
    assert list(np.flatnonzero(heard)) == [0, 24000, 48000, 72000]
    assert len(heard) == 48000 + 72000
    repeats = heard[::24000]
    assert np.all(repeats[1:] < 0.6 * repeats[:-1])


def test_off_changes_nothing():
    take = voice(48000)
    assert effects.even_out(take, 48000, 0) is take
    assert effects.warmth(take, 48000, 0) is take
    assert effects.echo(take, 48000, 0, 4, 0.5) is take


@pytest.mark.parametrize("name", ["even", "warm", "repeat"])
@pytest.mark.parametrize("amount", [0.3, 1])
def test_an_effect_keeps_the_loudness(name, amount):
    take, plain = voice(48000), effects.polish(voice(48000), 48000)
    polished = effects.polish(take, 48000, **{name: amount})
    change = 10 * np.log10(np.sum(polished**2) / np.sum(plain**2))
    assert abs(change) < 1
    assert take.tolist() == voice(48000).tolist()  # the original is as it was


@pytest.mark.parametrize("amounts", [{}, {"even": 1, "warm": 1, "repeat": 1, "times": 4}])
def test_nothing_clips(amounts):
    polished = effects.polish(tone(48000, 220, loud=1), 48000, **amounts, delay=0.2)
    assert 0.5 < np.abs(polished).max() <= effects.LOUDEST + 1e-9


@pytest.mark.parametrize("take", [np.zeros(0), np.zeros(1), np.zeros(5000), np.ones(3) * 0.1])
def test_an_empty_or_silent_take(take):
    polished = effects.polish(take, 48000, even=1, warm=1, repeat=1)
    assert np.all(np.isfinite(polished))
    assert effects.singing(np.zeros(len(take)), 48000) == []


@pytest.mark.parametrize("rate", RATES)
def test_where_there_is_a_voice(rate):
    word, gap = voice(rate)[: rate // 2], np.zeros(rate)
    take = np.concatenate([gap, word, gap[: rate // 5], word, gap, word])
    places = effects.singing(take, rate)
    assert np.allclose(places, [(1, 2.2), (3.2, 3.7)], atol=0.03)
    assert effects.singing(np.random.default_rng(1).normal(0, 0.0003, rate), rate) == []
