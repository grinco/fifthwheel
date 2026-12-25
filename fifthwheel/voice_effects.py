"""Effects on a recorded voice. Pure functions: samples in, new samples out, no sound here.

A take is one channel of numbers from -1 to 1, at any sample rate. Only the process that tunes a
take needs this file, because numpy is slow to load.
"""

import numpy as np
from numpy.typing import NDArray

from .echo import FIRST, NEXT

Sound = NDArray[np.float64]

RUMBLE_HZ = 70  # below the lowest note of nearly every singer: steps, wind and the desk
HISS_HZ = 5000  # an "s" is above this, and hardly anything else of a voice
HISS_DB = -16  # louder than this, compared with the voice, it is turned down
HISS_LEAST = -8.0
BLOCK_SECONDS = 0.005
QUIETER_DB, LOUDER_DB = -12.0, 6.0  # the most that evening out changes
BREATH_DB = -18  # below the voice. What is softer still is raised less, and noise not at all
SILENCE_DB = -36
FINER = 4  # times the sample rate inside warmth, and
TAPS = 48  # how many samples each of those is made from
UNEVEN = 0.25  # a curve that bends up and down differently, which sounds warmer
LOUDEST = 0.95


def polish(
    take: Sound, rate: int, *, even: float = 0, warm: float = 0,
    repeat: float = 0, times: int = 3, delay: float = 0.5,
) -> Sound:  # fmt: skip
    """All effects of section 4.4 that come after the tuning, in their order. Amounts are 0 to 1.

    `delay` is in seconds. With an echo the result is longer than the take. Not for a take that
    is to be heard as it was sung: rumble and a sharp "s" always go.
    """
    if not len(take):
        return take
    polished = softer_s(without_rumble(take, rate), rate)
    polished = warmth(even_out(polished, rate, even), rate, warm)
    polished = echo(polished, rate, repeat, times, delay)
    return polished * min(1.0, LOUDEST / max(LOUDEST, float(np.abs(polished).max(initial=0))))


def without_rumble(take: Sound, rate: int, hertz: float = RUMBLE_HZ) -> Sound:
    return take - _low(take, rate, hertz)


def _low(take: Sound, rate: int, hertz: float) -> Sound:
    """What is below this frequency, not moved in time. Together with the rest it is the take."""
    size = _fast_size(len(take) + rate // 4)  # the end must not run into the start
    waves = np.fft.rfft(take, size)
    waves *= 1 / (1 + (np.fft.rfftfreq(size, 1 / rate) / hertz) ** 6)
    return np.fft.irfft(waves, size)[: len(take)]


def _fast_size(least: int) -> int:
    """At least this many samples, of which the transform is quick."""
    power = 1 << max(0, (least - 1).bit_length() - 3)
    return -(-least // power) * power


def softer_s(take: Sound, rate: int) -> Sound:
    """Turns down only the hiss, and only while it is loud."""
    low = _low(take, rate, HISS_HZ)
    hiss = take - low
    too_loud = _levels(hiss, rate) - (_usual(_levels(take, rate)) + HISS_DB)
    change = np.clip(-0.7 * too_loud, HISS_LEAST, 0)
    return low + hiss * _curve(_smooth(change, down=0.8, up=0.2), rate, len(take))


def even_out(take: Sound, rate: int, amount: float) -> Sound:
    """Loud places down and quiet ones up, but not the noise between the words."""
    if not amount or not take.any():
        return take
    levels = _levels(take, rate)
    above = levels - _usual(levels)
    change = np.clip(-0.8 * amount * above, QUIETER_DB, LOUDER_DB)
    # From a breath down to silence, it is raised less and less.
    change *= np.clip((above - SILENCE_DB) / (BREATH_DB - SILENCE_DB), 0, 1)
    evened = take * _curve(_smooth(change, down=0.5, up=0.05), rate, len(take))
    return _as_loud(evened, take)


def warmth(take: Sound, rate: int, amount: float) -> Sound:
    """Soft overdrive. The new overtones that would be too high for the sample rate are left out."""
    usual = 10 ** (_usual(_levels(take, rate)) / 20)
    if not amount or not usual:
        return take
    drive = 1.5 * amount / usual / np.sqrt(2)
    phase = np.arange(-FINER * TAPS // 2, FINER * TAPS // 2 + 1)
    lowpass = np.sinc(0.92 * phase / FINER) * np.kaiser(len(phase), 9)
    lowpass /= lowpass.sum()
    bent = np.zeros(len(take))
    for place in range(FINER):  # each of the finer samples by itself, to save memory
        fine = _filter(take, FINER * lowpass[place::FINER], TAPS // 2)
        fine = np.tanh(drive * fine + UNEVEN) - np.tanh(UNEVEN)
        bent += _filter(fine, np.append(np.zeros(place), lowpass)[::FINER], TAPS // 2)
    return _as_loud(without_rumble(bent, rate, 20), take)


def echo(take: Sound, rate: int, amount: float, times: int, delay: float) -> Sound:
    """The same echo as the keys have, but of sound. It goes on after the end of the take."""
    if not amount or not times:
        return take
    step = round(delay * rate)
    heard = np.zeros(len(take) + times * step)
    heard[: len(take)] = take
    for i in range(times):
        # A key that is struck half as hard is a quarter as loud.
        softer = (amount * FIRST * NEXT**i) ** 2
        heard[(i + 1) * step :][: len(take)] += softer * take
    return _as_loud(heard, take)


def singing(take: Sound, rate: int) -> list[tuple[float, float]]:
    """From when to when there is a voice, in seconds. Short gaps between words count as voice."""
    if not take.any():
        return []
    levels = _levels(take, rate)
    if levels.max() < -60:  # only noise
        return []
    places: list[tuple[float, float]] = []
    loud = np.flatnonzero(levels > _usual(levels) - 20) * BLOCK_SECONDS
    for start in loud:
        if places and start - places[-1][1] < 0.4:
            places[-1] = places[-1][0], float(start + BLOCK_SECONDS)
        else:
            places.append((float(start), float(start + BLOCK_SECONDS)))
    return [place for place in places if place[1] - place[0] >= 0.05]  # a click is no voice


def _levels(take: Sound, rate: int) -> Sound:
    """How loud each block of 5 ms is, in dB, measured over 20 ms."""
    size = round(rate * BLOCK_SECONDS)
    power = np.append(take, np.zeros(-len(take) % size)).reshape(-1, size) ** 2
    around = np.convolve(power.mean(axis=1), np.ones(4) / 4)[2:][: len(power)]
    return np.asarray(10 * np.log10(around + 1e-12))


def _usual(levels: Sound) -> float:
    """How loud the voice is while there is one."""
    power = 10 ** (levels / 10)
    return float(10 * np.log10(power[power >= 0.01 * power.max()].mean()))


def _smooth(change: Sound, down: float, up: float) -> Sound:
    """In dB for each block: quick when it gets softer, slow when it gets louder."""
    smooth, now = np.zeros(len(change)), 0.0
    for i, wanted in enumerate(change):
        now += (wanted - now) * (down if wanted < now else up)
        smooth[i] = now
    return smooth


def _curve(change: Sound, rate: int, length: int) -> Sound:
    """The change of each block as a factor for each sample, without steps."""
    middle = (np.arange(len(change)) + 0.5) * round(rate * BLOCK_SECONDS)
    if not length:
        return np.zeros(0)
    return np.asarray(np.interp(np.arange(length), middle, 10 ** (change / 20)))


def _as_loud(changed: Sound, take: Sound) -> Sound:
    power = float(np.sum(changed**2))
    return changed * np.sqrt(float(np.sum(take**2)) / power) if power else changed


def _filter(samples: Sound, taps: Sound, start: int) -> Sound:
    return np.convolve(samples, taps)[start:][: len(samples)]
