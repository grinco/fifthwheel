"""Pulls a sung take into tune. Pure functions: samples in, new samples out.

Written after the usual published ways: YIN for the pitch (de Cheveigne and Kawahara, 2002), and
TD-PSOLA to move it (Moulines and Charpentier, 1990), which copies each wave of the voice as it is,
nearer together or further apart. So the vowel stays the same.

Only the process of take.py needs this file, because numpy is slow to load and this work is long.
"""

from bisect import bisect_right
from collections.abc import Sequence
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

Sound = NDArray[np.float64]
Span = tuple[float, Sequence[int]]  # from this second on, the voice may have these MIDI notes

RATE = 48000
EVERY = 240  # one pitch each 5 ms
LOWEST, HIGHEST = 70, 900  # Hz
DOWN = 3  # the pitch is looked for at 16 kHz
LAGS = RATE // DOWN // LOWEST + 2
FRAME, SIZE = 2 * LAGS, 1024
LOWPASS = np.sinc((np.arange(33) - 16) / DOWN * 0.9) * np.hamming(33)
LOWPASS /= LOWPASS.sum()
QUIET = 1e-5  # -50 dB
STAY = 0.3  # semitones by which another note must be nearer before the voice changes to it
SHORTEST = 16  # pitches: a note under 80 ms belongs to the one before


def tune(sound: Sound, spans: Sequence[Span], robot: float = 0.3, by: int = 0) -> Sound:
    """`robot` is 0 for natural, where vibrato and slides stay, to 1. The voice moves by `by`
    semitones first, for a song in another key, and then to the nearest note of its span.
    Without notes there, or before the first span, it is only moved."""
    pitch = pitches(sound)
    move = corrections(pitch + by, spans, robot) + np.where(np.isnan(pitch), 0, by)
    return shift(sound, marks(sound, pitch), 2 ** (move / 12))


def pitches(sound: Sound) -> Sound:
    """A MIDI number, with parts, for each 5 ms. nan where nothing is sung."""
    low = np.convolve(sound, LOWPASS, "same")[::DOWN]
    low = np.concatenate([np.zeros(FRAME // 2), low, np.zeros(FRAME)])
    starts = np.arange(0, len(sound), EVERY) // DOWN
    return np.concatenate([_yin(low[at[:, None] + np.arange(FRAME)])
                           for at in np.array_split(starts, len(starts) // 400 + 1)])  # fmt: skip


def _yin(x: Sound) -> Sound:
    lags, rows = np.arange(LAGS), np.arange(len(x))
    both = np.fft.rfft(x, SIZE) * np.fft.rfft(x[:, :LAGS], SIZE).conj()
    power = np.pad(np.cumsum(x * x, axis=1), ((0, 0), (1, 0)))
    energy = power[:, lags + LAGS] - power[:, lags]
    d = np.maximum(energy[:, :1] + energy - 2 * np.fft.irfft(both, SIZE)[:, :LAGS], 0)
    c = np.ones_like(d)
    c[:, 1:] = d[:, 1:] * lags[1:] / np.maximum(np.cumsum(d[:, 1:], axis=1), 1e-12)
    least = RATE // DOWN // HIGHEST
    inner = c[:, 1:-1]
    dips = (inner <= c[:, :-2]) & (inner < c[:, 2:]) & (lags[1:-1] >= least)
    good = dips & (inner < 0.15)
    best = np.where(dips, inner, 9).argmin(axis=1)
    at = np.where(good.any(axis=1), good.argmax(axis=1), best) + 1
    a, b, g = d[rows, at - 1], d[rows, at], d[rows, at + 1]
    bend = a - 2 * b + g
    lag = at + np.where(bend > 0, 0.5 * (a - g) / np.maximum(bend, 1e-12), 0)
    sung = (c[rows, at] < 0.35) & (power[:, -1] / FRAME > QUIET)
    return np.where(sung, 69 + 12 * np.log2(RATE / DOWN / np.maximum(lag, 1) / 440), np.nan)


def runs(sung: NDArray[np.bool_]) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate([[0], sung.astype(int), [0]])))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


def smooth(x: Sound, reach: int) -> Sound:
    """The average of this many values on both sides, fewer at the ends."""
    weights = np.hanning(2 * reach + 3)[1:-1]
    near = np.convolve(np.ones(len(x)), weights)[reach : reach + len(x)]
    return np.convolve(x, weights)[reach : reach + len(x)] / near


def corrections(pitch: Sound, spans: Sequence[Span], robot: float) -> Sound:
    """How many semitones to move the voice, for each 5 ms."""
    begins_at = [span[0] for span in spans]

    def allowed(at: int) -> Sequence[int]:
        place = bisect_right(begins_at, at * EVERY / RATE) - 1
        return spans[place][1] if place >= 0 else ()

    move = np.zeros(len(pitch))
    for start, end in runs(~np.isnan(pitch)):
        p = pitch[start:end]
        if end - start < 6:
            continue
        # Without vibrato (some 5.5 a second), this is the note that was meant.
        centre = smooth(p, 18)
        notes = np.zeros(len(p))
        now: int | None = None
        for i, middle in enumerate(centre):
            choice = allowed(start + i)
            if not choice:
                now, notes[i] = None, np.nan
                continue
            near = min(choice, key=lambda n: abs(n - middle))
            if now not in choice or abs(near - middle) + STAY < abs(now - middle):
                now = near
            notes[i] = now
        begins = [0, *(np.flatnonzero(np.diff(notes)) + 1).tolist(), len(p)]
        for a, b in pairwise(begins[1:]):
            if b - a < SHORTEST and notes[a - 1] in allowed(start + a):
                notes[a:b] = notes[a - 1]
        # Natural: each note moves as a whole, so its vibrato and slides stay.
        middle = np.concatenate([smooth(p[a:b], 36) for a, b in pairwise(begins) if b > a])
        wanted = notes - robot * p - (1 - robot) * middle
        move[start:end] = smooth(np.nan_to_num(wanted), 1 + round(6 * (1 - robot)))
    return move


def marks(sound: Sound, pitch: Sound) -> list[tuple[int, float, bool]]:
    """One place in each wave of the voice, how long that wave is, and whether it is sung."""
    found: list[tuple[int, float, bool]] = []
    at, sung = 0, False
    while at < len(sound):
        p = pitch[min(at // EVERY, len(pitch) - 1)]
        if np.isnan(p):
            wave, step, sung = float(EVERY), EVERY, False
        else:
            wave = RATE / (440 * 2 ** ((p - 69) / 12))
            half, reach = int(wave / 2), int(wave / (5 if sung else 2))
            step = round(wave)
            first = at + step - reach
            if first - half >= 0 and at + step + reach + half < len(sound):
                if sung:  # where the sound is most like the wave before
                    here = sound[first - half : first + 2 * reach + half]
                    step += int(np.correlate(here, sound[at - half : at + half], "valid").argmax())
                else:
                    step += int(np.abs(sound[first : first + 2 * reach]).argmax())
                step -= reach
            sung = True
        at += max(step, 20)
        found.append((at, wave, sung))
    return found


def shift(sound: Sound, places: list[tuple[int, float, bool]], ratio: Sound) -> Sound:
    """Copies each wave as it is, nearer together or further apart, so the vowel stays the same."""
    edge = RATE // LOWEST + 8
    padded = np.concatenate([np.zeros(edge), sound, np.zeros(3 * edge)])
    out = np.zeros(len(padded))
    at, i, last = 0.0, 0, len(places) - 1
    while at < len(sound):
        while i < last and abs(places[i + 1][0] - at) <= abs(places[i][0] - at):
            i += 1
        mark, wave, sung = places[i]
        r = ratio[min(mark // EVERY, len(ratio) - 1)]
        as_sung = not sung or r == 1
        if as_sung:
            at = float(mark)  # nothing to do, so exactly as it was
        if mark >= len(sound) + edge:
            break
        half = int(wave)
        whole = int(at)
        part = at - whole
        k = np.arange(-half, half + 2)
        piece = padded[edge + mark - half - 1 : edge + mark + half + 2]
        if part:
            piece = piece[1:] * (1 - part) + piece[:-1] * part
        else:
            piece = piece[1:]
        window = 0.5 + 0.5 * np.cos(np.pi * np.clip((k - part) / half, -1, 1))
        out[edge + whole - half : edge + whole + half + 2] += piece * window
        if not as_sung:
            at += wave / r
        elif i < last:
            i += 1
            at = float(places[i][0])
        else:
            break
    return out[edge : edge + len(sound)]
