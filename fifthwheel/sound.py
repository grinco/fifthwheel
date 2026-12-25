"""Sound, made by FluidSynth. Its own sequencer times the beat and the strum."""

import ctypes
import ctypes.util
import os
from collections.abc import Callable
from pathlib import Path

from . import system
from .beats import BEATS, LEAD_SECONDS
from .instruments import INSTRUMENTS
from .setup import SOUNDFONT

USUAL_BREW = "/home/linuxbrew/.linuxbrew"
if system.MAC:  # Apple's own chips, or Intel
    USUAL_BREW = "/opt/homebrew" if Path("/opt/homebrew/opt").exists() else "/usr/local"
BREW = Path(os.environ.get("HOMEBREW_PREFIX", USUAL_BREW)) / "opt"
LIBRARY = "libfluidsynth.dylib" if system.MAC else "libfluidsynth.so"
DRIVER = "coreaudio" if system.MAC else "pipewire"

# pyfluidsynth looks for the library once, on import, and does not know about Homebrew.
_find_library = ctypes.util.find_library


def _find(name: str) -> str | None:
    brewed = BREW / "fluid-synth/lib" / LIBRARY
    return str(brewed) if "fluidsynth" in name and brewed.exists() else _find_library(name)


ctypes.util.find_library = _find
try:
    import fluidsynth
finally:
    ctypes.util.find_library = _find_library

_lib = fluidsynth._fl
_lib.fluid_sequencer_remove_events.argtypes = [
    ctypes.c_void_p, ctypes.c_short, ctypes.c_short, ctypes.c_int,
]  # fmt: skip
_lib.fluid_sequencer_remove_events.restype = None
_lib.fluid_synth_set_gen.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_float,
]  # fmt: skip

KEYS, CHORDS, CHORD_PAD, DRUMS = 0, 1, 2, 9
ELECTRIC_PIANO, WARM_PAD = 4, 89
WARMTH = 0.65  # how loud the warm pad is below the electric piano
FILTER = 8  # SoundFont generator number for the filter cutoff
TONE_DOWN, TONE_UP = 3000, 2400  # cents at either end of the tone dial

KICK, SNARE, HAT, CRASH, RIDE = 36, 38, 42, 49, 51
CLICK = 37  # the side of a drum stick, for counting in
# Drum and loudness for each letter of a beat.
HITS = {
    "k": ((KICK, 105),), "s": ((SNARE, 105),), "g": ((SNARE, 45),),
    "b": ((KICK, 105), (SNARE, 105)), "-": (),
}  # fmt: skip
TOMS = (50, 47, 45, 43)
AHEAD_MS = 150
TOO_LATE_MS = 5  # before it sounds, a chord can no longer be taken back safely
ANY = -1

# Says which chord starts on a beat, if any: its notes, strum in ms and velocity.
NextChord = Callable[[int], tuple[list[int], int, int] | None]


class Synth:
    def __init__(self, soundfont: Path = SOUNDFONT, driver: str | None = DRIVER) -> None:
        if not soundfont.exists():
            raise FileNotFoundError(f"No sounds at {soundfont}. Run `fifthwheel --setup`.")
        self._heard = driver is not None
        self._synth = fluidsynth.Synth(gain=0.4, samplerate=48000.0)
        if driver == "pipewire":
            # FluidSynth expects its caller to have started the PipeWire library. By this name,
            # it is the copy that came with FluidSynth, from Homebrew or from the system.
            ctypes.CDLL("libpipewire-0.3.so.0").pw_init(None, None)
        if driver:
            # On a Mac their product is only the most that CoreAudio may ask for at once. It asks
            # for 512 or more, and when that is over the limit there is no sound at all.
            size, count = (512, 8) if driver == "coreaudio" else (128, 2)
            self._synth.setting("audio.period-size", size)
            self._synth.setting("audio.periods", count)
            self._synth.start(driver=driver)
        self._font = self._synth.sfload(str(soundfont))
        for channel, program in ((CHORDS, ELECTRIC_PIANO), (CHORD_PAD, WARM_PAD)):
            self._synth.program_select(channel, self._font, 0, program)
        self._synth.program_select(DRUMS, self._font, 128, 0)
        self.instrument(0)

        self._sequencer = fluidsynth.Sequencer(use_system_timer=False)
        self._to_synth = self._sequencer.register_fluidsynth(self._synth)
        self._strum = self._sequencer.register_client("strum", lambda *_: None)
        self._beat = self._sequencer.register_client("beat", lambda *_: None)
        self._chord: list[int] = []
        self._strum_ends = 0
        self._chords: NextChord | None = None
        self._coming: tuple[int, list[int]] | None = None  # when it starts, and its notes
        self._last_beat: tuple[int, int] | None = None  # number and time, maybe still to come
        self._pattern, self._bpm = 0, 92
        self._next_step: float | None = None  # sequencer time, None when stopped
        self._step = 0  # half beats since the first bar; below 0 is the count-in
        self._fill_asked = False
        self._fill_from: int | None = None

    # Keys

    def key_on(self, note: int, velocity: int) -> None:
        self._synth.noteon(KEYS, note, max(1, round(velocity * self._balance)))

    def key_off(self, note: int) -> None:
        self._synth.noteoff(KEYS, note)

    def instrument(self, number: int) -> None:
        """Changes the keys' instrument. Keys already held keep the old one until let go."""
        chosen = INSTRUMENTS[number]
        self._synth.program_select(KEYS, self._font, 0, chosen.program)
        self._balance = chosen.balance

    # Chords

    def chord_on(self, notes: list[int], strum_ms: int, velocity: int) -> None:
        self.chord_off()
        self._chord = list(notes)
        start = self._sequencer.get_tick()
        self._strum_ends = start + strum_ms * (len(notes) - 1)
        for i, note in enumerate(notes):
            for channel, loud in ((CHORDS, velocity), (CHORD_PAD, round(velocity * WARMTH))):
                if strum_ms == 0 or i == 0:
                    self._synth.noteon(channel, note, loud)
                else:
                    self._sequencer.note_on(
                        start + i * strum_ms, channel, note, loud,
                        source=self._strum, dest=self._to_synth,
                    )  # fmt: skip

    def chord_off(self) -> None:
        # Notes of an unfinished strum must never start after this.
        self._cancel(self._strum)
        for note in {*self._chord, *(self._coming[1] if self._coming else ())}:
            self._synth.noteoff(CHORDS, note)
            self._synth.noteoff(CHORD_PAD, note)
        self._chord, self._coming = [], None

    # Chords on the beat

    def follow(self, chords: NextChord | None) -> bool:
        """Plays the chords that this names, on the very beat, until it is None.

        It is asked a little before each beat, and again now for a beat that is still to come.
        True when a chord named before sounds anyway, because its beat is here.
        """
        self._chords = chords
        soon = self._sequencer.get_tick() + TOO_LATE_MS
        if self._coming and self._coming[0] > soon:
            self._cancel(self._strum)
            self._coming = None
        sounds = self._coming is not None
        if self._next_step is not None and self._last_beat and self._last_beat[1] > soon:
            beat, at = self._last_beat
            self._chord_at(at, chords and chords(beat))
        return sounds

    def _chord_at(self, at: int, chord: tuple[list[int], int, int] | None) -> None:
        """Replaces the chord at this time, or at once if that is over."""
        if not chord:
            return
        notes, strum_ms, velocity = chord
        at = max(at, self._sequencer.get_tick())
        if self._coming:
            self._chord = self._coming[1]
        if self._strum_ends >= at - 1:
            self._cancel(self._strum)  # or its last notes would start after their end
        # The strum is over before the next chord is planned.
        strum_ms = min(strum_ms, int((60000 / self._bpm - AHEAD_MS) / max(1, len(notes) - 1)))
        self._strum_ends = at + strum_ms * (len(notes) - 1)
        for channel, share in ((CHORDS, 1), (CHORD_PAD, WARMTH)):
            for note in self._chord:  # 1 ms before, because the new chord may have the same note
                self._sequencer.note_off(
                    at - 1, channel, note, source=self._strum, dest=self._to_synth
                )
            for i, note in enumerate(notes):
                self._sequencer.note_on(
                    at + i * strum_ms, channel, note, round(velocity * share),
                    source=self._strum, dest=self._to_synth,
                )  # fmt: skip
        self._coming = at, list(notes)

    # Levels

    def level(self, part: str, value: float) -> None:
        if part == "master":
            self._synth.setting("synth.gain", 0.7 * value * value)
            return
        channels = {"keys": (KEYS,), "chords": (CHORDS, CHORD_PAD), "drums": (DRUMS,)}
        for channel in channels[part]:
            self._synth.cc(channel, 7, round(127 * value))

    def tone(self, value: float) -> None:
        offset = (value - 0.5) * 2
        cents = offset * (TONE_UP if offset > 0 else TONE_DOWN)
        for channel in (CHORDS, CHORD_PAD):
            _lib.fluid_synth_set_gen(self._synth.synth, channel, FILTER, cents)

    # Beat

    def beat_start(self, pattern: int, bpm: int, count_in: int = 0) -> None:
        """Starts the drums, after this many beats of clicks."""
        self._pattern, self._bpm = pattern, bpm
        self._step, self._fill_asked, self._fill_from = -2 * count_in, False, None
        self._next_step = self._sequencer.get_tick() + LEAD_SECONDS * 1000
        self._last_beat = None
        self.pump()

    def beat_change(self, pattern: int, bpm: int) -> None:
        if self._next_step is not None:
            # The new tempo counts from now, not from the next step, or a turned dial adds up.
            now = self._sequencer.get_tick()
            self._next_step = now + (self._next_step - now) * self._bpm / bpm
        self._pattern, self._bpm = pattern, bpm

    def beat_place(self) -> float | None:
        """Beats since the first bar began, by the clock of the sound card; below 0 counts in."""
        if self._next_step is None or not self._heard:
            return None
        ahead = (self._next_step - self._sequencer.get_tick()) * self._bpm / 30000
        return float(self._step - ahead) / 2

    def beat_stop(self) -> None:
        self._next_step = None
        self._cancel(self._beat)

    def fill(self) -> None:
        self._fill_asked = True

    def pump(self) -> None:
        """Schedules the beat a little ahead. Call it every 25 ms or so."""
        if self._next_step is None:
            return
        now = self._sequencer.get_tick()
        half_beat = 30000 / self._bpm
        chord = None
        while self._next_step < now + AHEAD_MS:
            if self._next_step >= now - half_beat:  # after a stall, skip what was missed
                self._schedule_step(round(self._next_step), half_beat)
            if self._step >= 0 and self._step % 2 == 0:
                self._last_beat = self._step // 2, round(self._next_step)
                # Also when it was missed, because a chord lasts. The newest one counts.
                chord = (self._chords and self._chords(self._last_beat[0])) or chord
            self._next_step += half_beat
            self._step += 1
        if chord and self._last_beat:
            self._chord_at(self._last_beat[1], chord)

    def _schedule_step(self, at: int, half_beat: float) -> None:
        if self._step < 0:
            if self._step % 2 == 0:
                self._hit(at, CLICK, 120)
            return
        if self._fill_from is not None and self._step >= self._fill_from + 2:
            self._hit(at, CRASH, 100)
            self._fill_from = None
        if self._fill_asked and self._step % 2 == 0:
            self._fill_asked, self._fill_from = False, self._step
        if self._fill_from is not None:
            first = (self._step - self._fill_from) * 2
            self._hit(at, TOMS[first], 110)
            self._hit(at + round(half_beat / 2), TOMS[first + 1], 110)
            return
        beat = BEATS[self._pattern]
        step = self._step % 8
        if beat.swing and step % 2:
            at += round(half_beat / 3)
        if not beat.ride:
            self._hit(at, HAT, 70 if step % 2 == 0 else 50)
        elif beat.ride[step] == "x":
            self._hit(at, RIDE, 80 if step % 2 == 0 else 60)
        parts = len(beat.drums) // 8
        for part in range(parts):
            for drum, velocity in HITS[beat.drums[step * parts + part]]:
                self._hit(at + round(part * half_beat / parts), drum, velocity)

    def _hit(self, at: int, drum: int, velocity: int) -> None:
        self._sequencer.note_on(at, DRUMS, drum, velocity, source=self._beat, dest=self._to_synth)

    # Ending

    def silence(self) -> None:
        self.beat_stop()
        self.chord_off()
        for channel in (KEYS, CHORDS, CHORD_PAD, DRUMS):
            self._synth.all_notes_off(channel)

    def close(self) -> None:
        self.silence()
        self._sequencer.delete()  # must go before the synth it plays
        self._synth.delete()

    def _cancel(self, source: int) -> None:
        _lib.fluid_sequencer_remove_events(self._sequencer.sequencer, source, self._to_synth, ANY)
