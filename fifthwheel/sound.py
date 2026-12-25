"""Sound, made by FluidSynth. Its own sequencer times the beat and the strum."""

import contextlib
import ctypes
import ctypes.util
import os
import time
from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from . import reverb, system
from .bass import BASSES, LINES, PAUSES, REST, tones
from .beats import BEATS, KITS, LEAD_SECONDS
from .echo import LOUDER_DB as LOUDER_ECHO
from .echo import Echo
from .instruments import INSTRUMENTS
from .loop_sound import LOOP_CHANNELS, LoopPlayer
from .loop_sound import Ask as AskLoop
from .parts import Section, louder
from .setup import SOUNDFONT
from .tape import Call, Tape
from .voice_sound import VOICE, AskRoom, VoicePlayer
from .voice_sound import Ask as AskVoice
from .waker import Waker, passive, works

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
_lib.fluid_version_str.restype = ctypes.c_char_p
_lib.fluid_synth_set_gen.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_float,
]  # fmt: skip
_lib.fluid_synth_write_float.argtypes = [
    ctypes.c_void_p, ctypes.c_int, *[ctypes.c_void_p, ctypes.c_int, ctypes.c_int] * 2,
]  # fmt: skip
_lib.fluid_event_control_change.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_short, ctypes.c_int,
]  # fmt: skip

KEYS, CHORDS, CHORD_PAD, DRUMS, ALERT, CHIME = 0, 1, 2, 9, 14, 15
ELECTRIC_PIANO, WARM_PAD, VIBRAPHONE, MARIMBA = 4, 89, 11, 12
WARMTH = 0.65  # how loud the warm pad is below the electric piano
FILTER = 8  # SoundFont generator number for the filter cutoff
START, FAR_START, FAR = 0, 4, 32768  # generators: where a sound begins, in samples and in FARs
VOICES_KEPT = 3  # sounds of sung takes, because the one before may still be heard
TONE_DOWN, TONE_UP = 3000, 2400  # cents at either end of the tone dial

# Each drum kit has its own channel, so that a change of kit cuts no drum off.
DRUM_CHANNELS = {kit: DRUMS + i for i, kit in enumerate(KITS)}
# The lowest note of a chord has channels of its own, to be silent while the bass plays it.
CHORD_ROOT, CHORD_PAD_ROOT = 5, 6
CHORD_CHANNELS = CHORDS, CHORD_PAD, CHORD_ROOT, CHORD_PAD_ROOT
BASS_CHANNELS = {program: 3 + i for i, program in enumerate(BASSES)}
ECHO_CHANNELS = 19, 20, 25, 26  # one for each repeat of a key, so that none ends another
EXPRESSION = 11  # a second MIDI volume, for what must not touch the dials
ROOM_DB, ROOM_DOWN_MS, ROOM_UP_MS = 2, 80, 250  # chords and loop make room for the voice
BASS_HIT = 90  # how hard every bass note is played
# of the volume of the drums, at the middle of its own dial. Never louder than this
BASS_SHARE = 0.9
LOOP_SHARE = 0.8  # of what its dial says, to leave room for the rest
CHANNELS = 32  # the first 16 are for Jam, Lessons and Code. LOOP_CHANNELS names the others
CLICK = 37  # the side of a drum stick, for counting in
TOP_GAIN = 0.38  # with every volume at full, the loudest beat, chord, keys and loop do not clip
CHIME_NOTES, CHIME_MS, CHIME_HIT = (67, 72), 350, 40  # each note, and how hard it is hit
ALERT_NOTE, ALERT_MS, ALERT_HIT = 76, 200, 50
AHEAD_MS = 150
RATE = 48000
# Very fast playing on Strings with an echo needs more than the usual 256, and then some voices
# never ended.
VOICES = 512
FILE_GAIN = 1.02  # of a recording, so that a usual jam is as loud as other music files
TOO_LATE_MS = 5  # before it sounds, a chord can no longer be taken back safely
ANY = ALL = -1  # event types, and channels
REST_SECONDS = 5.0  # of silence, and then the sound card may change its rate
EARLY_MS = 100  # a chord played this little before a beat or bass note was meant for it

# Says which chord starts on a beat, if any: its notes, strum in ms and velocity.
NextChord = Callable[[int], tuple[list[int], int, int] | None]


class Player(fluidsynth.Synth):  # type: ignore[misc]
    """Also writes down on the tape what it plays. The sound is made as without a tape."""

    def __init__(self, gain: float) -> None:
        most = {"synth.polyphony": VOICES}
        super().__init__(gain=gain, samplerate=float(RATE), channels=CHANNELS, **most)
        self.tape = Tape(DRUM_CHANNELS.values())
        self._voices: dict[str, int] = {}  # the fonts of sung takes, by file

    def noteon(self, channel: int, note: int, velocity: int) -> None:
        super().noteon(channel, note, velocity)
        self.tape.done("noteon", channel, note, velocity)

    def noteoff(self, channel: int, note: int) -> None:
        super().noteoff(channel, note)
        self.tape.done("noteoff", channel, note)

    def all_notes_off(self, channel: int) -> None:
        super().all_notes_off(channel)
        self.tape.done("all_notes_off", channel)

    def cc(self, channel: int, control: int, value: int) -> None:
        super().cc(channel, control, value)
        self.tape.done("cc", channel, control, value)

    def program_select(self, channel: int, font: int, bank: int, program: int) -> None:
        super().program_select(channel, font, bank, program)
        self.tape.done("program_select", channel, font, bank, program)

    def filter(self, channel: int, cents: float) -> None:
        _lib.fluid_synth_set_gen(self.synth, channel, FILTER, cents)
        self.tape.done("filter", channel, cents)

    def voice(self, channel: int, file: str, skip_ms: float) -> None:
        """The next note there is this sung take, from this far into it. One that sounds goes on."""
        font = self._voices.pop(file, None)
        if font is None:
            font = self.sfload(file)
        self._voices[file] = font
        super().program_select(channel, font, 0, 0)
        far, near = divmod(round(skip_ms * RATE / 1000), FAR)
        _lib.fluid_synth_set_gen(self.synth, channel, FAR_START, far)
        _lib.fluid_synth_set_gen(self.synth, channel, START, near)
        while len(self._voices) > VOICES_KEPT:
            self.sfunload(self._voices.pop(next(iter(self._voices))))
        self.tape.done("voice", channel, file, skip_ms)

    def reverb(self, size: float, damping: float, level: float) -> None:
        """One for all channels. The width stays as it is."""
        self.set_reverb(size, damping, fluidsynth.fluid_synth_get_reverb_width(self.synth), level)
        self.tape.done("reverb", size, damping, level)


class Sequencer(fluidsynth.Sequencer):  # type: ignore[misc]
    """Also writes down its plans. `note`, of the chime and the alert, is left out: no music."""

    def __init__(self, tape: Tape) -> None:
        super().__init__(use_system_timer=False)
        self.tape = tape
        tape.clock = self.get_tick

    def note_on(
        self, at: int, channel: int, note: int, velocity: int, *, source: int, dest: int
    ) -> None:
        super().note_on(at, channel, note, velocity, source=source, dest=dest)
        self.tape.plan(at, source, "noteon", channel, note, velocity)

    def note_off(self, at: int, channel: int, note: int, *, source: int, dest: int) -> None:
        super().note_off(at, channel, note, source=source, dest=dest)
        self.tape.plan(at, source, "noteoff", channel, note)

    def cc(
        self, at: int, channel: int, control: int, value: int, *, source: int, dest: int
    ) -> None:
        event = self._create_event(source, dest)
        _lib.fluid_event_control_change(event, channel, control, value)
        self._schedule_event(event, at)
        fluidsynth.delete_fluid_event(event)
        self.tape.plan(at, source, "cc", channel, control, value)

    def cancel(self, source: int, dest: int) -> None:
        _lib.fluid_sequencer_remove_events(self.sequencer, source, dest, ANY)
        self.tape.cancel(source)


class Copy:
    """A second synth without a sound card. It plays a tape into memory, at one fixed volume."""

    def __init__(self, soundfont: Path) -> None:
        self._synth = Player(FILE_GAIN)
        self._font = self._synth.sfload(str(soundfont))

    def play(self, call: Call) -> None:
        name, args = call
        if name == "program_select":  # the sounds may have another number here
            args = args[0], self._font, *args[2:]
        getattr(self._synth, name)(*args)

    def let_go(self) -> None:
        self._synth.all_notes_off(ALL)

    def render(self, frames: int) -> array[float]:
        """The next piece of sound: left and right in turn. It may be louder than 1."""
        sound = (ctypes.c_float * (2 * frames))()
        _lib.fluid_synth_write_float(self._synth.synth, frames, sound, 0, 2, sound, 1, 2)
        return array("f", bytes(sound))

    def close(self) -> None:
        self._synth.delete()


@dataclass
class Step:
    """One step of the bass line, planned a little ahead."""

    at: int
    letter: str
    channel: int
    beat: bool  # the first step of a beat
    root: bool = False  # the first note of a new chord, or a pause after it
    ends: tuple[int, int] | None = None  # channel and note
    starts: tuple[int, int] | None = None
    sounds: tuple[int, int] | None = None  # from here on


@contextlib.contextmanager
def _stream_settings(settings: str | None) -> Iterator[None]:
    """PipeWire reads them when FluidSynth opens its stream. FluidSynth has no way to pass them."""
    if settings is None:
        yield
        return
    before = os.environ.get("PIPEWIRE_PROPS")
    os.environ["PIPEWIRE_PROPS"] = settings
    try:
        yield
    finally:
        del os.environ["PIPEWIRE_PROPS"]
        if before is not None:
            os.environ["PIPEWIRE_PROPS"] = before


class Synth:
    def __init__(self, soundfont: Path = SOUNDFONT, driver: str | None = DRIVER) -> None:
        if not soundfont.exists():
            raise FileNotFoundError(f"No sounds at {soundfont}. Run `fifthwheel --setup`.")
        self._heard = driver is not None
        self._waker: Waker | None = None
        self.may_rest = False  # whether the sound card is ready at once after a rest
        self._last_sound = time.monotonic()
        self._synth = Player(gain=0.4)
        self.tape = self._synth.tape
        self.soundfont = soundfont
        if driver == "pipewire":
            # FluidSynth expects its caller to have started the PipeWire library. By this name,
            # it is the copy that came with FluidSynth, from Homebrew or from the system.
            ctypes.CDLL("libpipewire-0.3.so.0").pw_init(None, None)
            with contextlib.suppress(OSError):  # then the stream is always open
                self._waker = Waker() if works() else None
        if driver:
            # On a Mac their product is only the most that CoreAudio may ask for at once. It asks
            # for 512 or more, and when that is over the limit there is no sound at all.
            size, count = (512, 8) if driver == "coreaudio" else (128, 2)
            self._synth.setting("audio.period-size", size)
            self._synth.setting("audio.periods", count)
            version = [int(part) for part in _lib.fluid_version_str().split(b".")[:2]]
            buffer = size * count if version >= [2, 6] else size  # what FluidSynth itself asks for
            with _stream_settings(passive(buffer) if self._waker else None):
                self._synth.start(driver=driver)
        self._font = self._synth.sfload(str(soundfont))
        for channel, program in (
            (CHORDS, ELECTRIC_PIANO), (CHORD_PAD, WARM_PAD), (CHIME, VIBRAPHONE),
            (ALERT, MARIMBA),
            (CHORD_ROOT, ELECTRIC_PIANO), (CHORD_PAD_ROOT, WARM_PAD),
            *((channel, program) for program, channel in BASS_CHANNELS.items()),
        ):  # fmt: skip
            self._synth.program_select(channel, self._font, 0, program)
        for kit, channel in DRUM_CHANNELS.items():
            self._synth.program_select(channel, self._font, 128, kit)
        for channel, instrument in zip(LOOP_CHANNELS, INSTRUMENTS, strict=True):
            self._synth.program_select(channel, self._font, 0, instrument.program)

        self._sequencer = Sequencer(self.tape)
        self._to_synth = self._sequencer.register_fluidsynth(self._synth)
        self._strum = self._sequencer.register_client("strum", lambda *_: None)
        self._beat = self._sequencer.register_client("beat", lambda *_: None)
        self._bass = self._sequencer.register_client("bass", lambda *_: None)
        self._voice = VoicePlayer(
            self._synth, self._sequencer, self._to_synth, self.make_room, self.end_room
        )
        self._loop = LoopPlayer(self._synth, self._sequencer, self._to_synth)
        self._room = self._sequencer.register_client("room", lambda *_: None)
        self._room_until = 0.0  # when the last place that is planned ends
        self._repeats = self._sequencer.register_client("echo", lambda *_: None)
        self._echo = Echo()
        self._part = self._sequencer.register_client("part", lambda *_: None)
        self._arranged: Callable[[int], Section] | None = None
        self._in_chorus = False
        self._room_for_music = 0.0  # how much reverb the music gets
        self._no_reverb = self._reverb_now()  # the sounds have a little of their own
        self._louder = {"reverb": 0.0, "echo": 0.0}  # dB that each effect adds to the keys
        self._bass_is_on = False
        self._bass_song: Callable[[int], list[int]] | None = None  # see bass_song
        self._drums_are_on = True
        self._volumes = {"drums": 0.7, "chords": 0.6, "keys": 0.8, "bass": 0.5, "loop": 0.8}
        self._tones: dict[str, int] | None = None  # of the chord, for the bass
        self._steps: list[Step] = []  # of the bass: the one that sounds, and all after it
        self._chord: list[int] = []
        self._strum_ends = 0
        self._chords: NextChord | None = None
        self._coming: tuple[int, list[int]] | None = None  # when it starts, and its notes
        self._last_beat: tuple[int, int] | None = None  # number and time, maybe still to come
        self._pattern, self._bpm = 0, 92
        self._next_step: float | None = None  # sequencer time, None when stopped
        self._step = 0  # half beats since the first bar; below 0 is the count-in
        self._fill_asked = False
        self._filling = False
        self.instrument(0)
        self._mix()

    # The sound card

    def _wake(self) -> None:
        """Before every sound."""
        self._last_sound = time.monotonic()
        if self._waker:
            self._waker.set(True)

    def _rest(self) -> None:
        """Lets the card go after some silence. While it rests, the sequencer's clock may stand."""
        busy = self._next_step is not None or self.tape.running
        if busy or not self.may_rest or self._synth.get_active_voice_count():
            self._wake()
        elif self._waker and time.monotonic() - self._last_sound > REST_SECONDS:
            self._waker.set(False)

    # Keys

    def key_on(self, note: int, velocity: int) -> None:
        self._wake()
        velocity = max(1, round(velocity * self._balance))
        self._synth.noteon(KEYS, note, velocity)
        now = self._sequencer.get_tick()
        self._end_repeats(note, now)
        for at, i, softer in self._echo.press(note, now, velocity, self._bpm):
            self._sequencer.note_on(
                at, ECHO_CHANNELS[i], note, softer, source=self._repeats, dest=self._to_synth
            )

    def key_off(self, note: int) -> None:
        self._synth.noteoff(KEYS, note)
        self._end_repeats(note, self._sequencer.get_tick())

    def _end_repeats(self, note: int, now: int) -> None:
        for at, i in self._echo.let_go(note, now):
            self._sequencer.note_off(
                at, ECHO_CHANNELS[i], note, source=self._repeats, dest=self._to_synth
            )

    def instrument(self, number: int) -> None:
        """Changes the keys' instrument. Keys already held keep the old one until let go."""
        chosen = INSTRUMENTS[number]
        self.end_echo()
        for channel in (KEYS, *ECHO_CHANNELS):
            self._synth.program_select(channel, self._font, 0, chosen.program)
        self._balance = chosen.balance

    # Effects

    def echo(self, amount: float, times: int = 3, beats: float = 0.5) -> None:
        """Of the keys pressed from now on, at the tempo of that moment. 0 is off, at once."""
        self._echo.amount, self._echo.times, self._echo.beats = amount, times, beats
        self._louder["echo"] = amount**2 * LOUDER_ECHO
        if not amount:
            self.end_echo()
        self._level_music()

    def end_echo(self) -> None:
        self._cancel(self._repeats)
        self._echo.forget()
        for channel in ECHO_CHANNELS:
            self._synth.all_notes_off(channel)

    def make_room(self, start: int, places: list[tuple[float, float]]) -> None:
        """For a take that starts at this time of the sequencer: chords and loop go down by 2 dB
        where it has a voice. The places are in seconds, from `voice_effects.singing`."""
        for begins, ends in places:
            for i in range(1, 5):  # in four steps, which nobody hears
                self._lower(start + round(1000 * begins - ROOM_DOWN_MS * (4 - i) / 4), i)
            self._louder_again(start + round(1000 * ends))

    def _louder_again(self, at: int) -> None:
        self._room_until = max(self._room_until, at + ROOM_UP_MS)
        for i in range(1, 5):
            self._lower(at + round(ROOM_UP_MS * i / 4), 4 - i)

    def _lower(self, at: int, quarters: int) -> None:
        value = round(127 * reverb.lower(ROOM_DB * quarters / 4))
        for channel in (*CHORD_CHANNELS, *LOOP_CHANNELS):
            self._sequencer.cc(
                at, channel, EXPRESSION, value, source=self._room, dest=self._to_synth
            )

    def end_room(self, at: int | None = None) -> None:
        """Also for a take that falls silent. `at` is for one that will, at that time."""
        if at is not None:
            if at < self._room_until:
                self._cancel(self._room)
                self._room_until = 0.0
                self._louder_again(at)
            return
        self._room_until = 0.0
        self._cancel(self._room)
        for channel in (*CHORD_CHANNELS, *LOOP_CHANNELS):
            self._synth.cc(channel, EXPRESSION, 127)

    def reverb(self, music: float, voice: float, size: float, brightness: float) -> None:
        shares = {
            **dict.fromkeys((KEYS, *ECHO_CHANNELS, *LOOP_CHANNELS), 1.0),
            **dict.fromkeys((CHORDS, CHORD_PAD), self._chords_share),
            **dict.fromkeys((CHORD_ROOT, CHORD_PAD_ROOT), reverb.ROOT_SHARE),
            **dict.fromkeys(DRUM_CHANNELS.values(), reverb.DRUMS_SHARE),
        }
        self._room_for_music = music
        self._cancel(self._part)
        for channel, share in shares.items():
            self._synth.cc(channel, reverb.SEND, reverb.send(music, share))
        self._synth.cc(VOICE, reverb.SEND, reverb.send(voice))
        self._synth.reverb(*reverb.room(size, brightness))
        self._louder["reverb"] = reverb.louder(music, size)
        self._level_music()

    @property
    def _chords_share(self) -> float:
        return reverb.CHORUS_SHARE if self._in_chorus else reverb.CHORDS_SHARE

    def _chorus(self, on: bool, at: int) -> None:
        """The chords of a chorus get more reverb from this time on."""
        if on == self._in_chorus:
            return
        self._in_chorus = on
        amount = reverb.send(self._room_for_music, self._chords_share)
        for channel in (CHORDS, CHORD_PAD):
            self._sequencer.cc(
                at, channel, reverb.SEND, amount, source=self._part, dest=self._to_synth
            )

    def reverb_off(self) -> None:
        """Back to the sound without the effect, in which each sound has a little of its own."""
        self.reverb(0, 0, 0, 0)
        self._synth.reverb(*self._no_reverb)

    def _reverb_now(self) -> tuple[float, float, float]:
        synth = self._synth.synth
        return (
            fluidsynth.fluid_synth_get_reverb_roomsize(synth),
            fluidsynth.fluid_synth_get_reverb_damp(synth),
            fluidsynth.fluid_synth_get_reverb_level(synth),
        )

    # Chords

    def chord_on(self, notes: list[int], strum_ms: int, velocity: int) -> None:
        self._wake()
        self.chord_off()
        self._chord = list(notes)
        start = self._sequencer.get_tick()
        self._strum_ends = start + strum_ms * (len(notes) - 1)
        for i, note in enumerate(notes):
            for channel, loud in self._voices(i, velocity):
                if strum_ms == 0 or i == 0:
                    self._synth.noteon(channel, note, loud)
                else:
                    self._sequencer.note_on(
                        start + i * strum_ms, channel, note, loud,
                        source=self._strum, dest=self._to_synth,
                    )  # fmt: skip
        self._bass_chord(start, notes)

    def _voices(self, place: int, velocity: int) -> Iterator[tuple[int, int]]:
        """The two channels for a note at this place in a chord, and how loud it is on each."""
        yield CHORDS if place else CHORD_ROOT, velocity
        yield CHORD_PAD if place else CHORD_PAD_ROOT, round(velocity * WARMTH)

    def chord_off(self) -> None:
        # Notes of an unfinished strum must never start after this.
        self._cancel(self._strum)
        for note in {*self._chord, *(self._coming[1] if self._coming else ())}:
            for channel in CHORD_CHANNELS:
                self._synth.noteoff(channel, note)
        self._chord, self._coming = [], None
        self._bass_chord(self._sequencer.get_tick(), [])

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
            self._bass_chord(self._coming[0], self._chord)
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
        for note in self._chord:  # 1 ms before, because the new chord may have the same note
            for channel in CHORD_CHANNELS:
                self._sequencer.note_off(
                    at - 1, channel, note, source=self._strum, dest=self._to_synth
                )
        for i, note in enumerate(notes):
            for channel, loud in self._voices(i, velocity):
                self._sequencer.note_on(
                    at + i * strum_ms, channel, note, loud,
                    source=self._strum, dest=self._to_synth,
                )  # fmt: skip
        self._coming = at, list(notes)
        self._bass_chord(at, notes)

    # Levels

    def level(self, part: str, value: float) -> None:
        if part == "master":
            self._synth.setting("synth.gain", TOP_GAIN * value * value)
            return
        if part == "voice":
            self._synth.cc(VOICE, 7, round(127 * value))
            return
        self._volumes[part] = value
        self._level_music()

    def _mix(self) -> None:
        """The bass follows the volume of the drums. While it plays, chords leave out their lowest note.

        Drums that are off still count, and the clicks before the first bar are always heard.
        """
        counts_in = self._next_step is not None and self._step < 0
        drums = self._volumes["drums"] if self._drums_are_on or counts_in else 0
        for channel in DRUM_CHANNELS.values():
            self._synth.cc(channel, 7, round(127 * drums))
        bass_on = self._bass_is_on or self._bass_song is not None
        plays = self._bass_is_on and self._next_step is not None and LINES[self._pattern]
        bass = min(1, self._volumes["drums"] * self._volumes["bass"] * 2) * BASS_SHARE
        bass = bass if bass_on else 0
        for channel in BASS_CHANNELS.values():
            self._synth.cc(channel, 7, round(127 * bass))
        for channel in (CHORD_ROOT, CHORD_PAD_ROOT):
            self._synth.cc(channel, 7, 0 if plays else self._chord_volume())

    def _chord_volume(self) -> int:
        return round(127 * self._volumes["chords"] * reverb.lower(self._louder["reverb"]))

    def _level_music(self) -> None:
        """An effect adds sound, so what it is on is turned down by as much."""
        keys = self._volumes["keys"] * reverb.lower(sum(self._louder.values()))
        for channel in (KEYS, *ECHO_CHANNELS):
            self._synth.cc(channel, 7, round(127 * keys))
        for channel in (CHORDS, CHORD_PAD):
            self._synth.cc(channel, 7, self._chord_volume())
        loop = self._volumes["loop"] * LOOP_SHARE * reverb.lower(self._louder["reverb"])
        for channel in LOOP_CHANNELS:
            self._synth.cc(channel, 7, round(127 * loop))
        self._mix()

    def tone(self, value: float) -> None:
        offset = (value - 0.5) * 2
        cents = offset * (TONE_UP if offset > 0 else TONE_DOWN)
        for channel in CHORD_CHANNELS:
            self._synth.filter(channel, cents)

    # Beat

    def beat_start(self, pattern: int, bpm: int, count_in: int = 0) -> None:
        """Starts the drums, after this many beats of clicks."""
        self._wake()
        self._pattern, self._bpm = pattern, bpm
        self._step, self._fill_asked, self._filling = -2 * count_in, False, False
        self._next_step = self._sequencer.get_tick() + LEAD_SECONDS * 1000
        self._last_beat = None
        self._bass_stop()
        self._voice.stop()
        self._loop.stop()
        self._mix()
        self.pump()

    def beat_change(self, pattern: int, bpm: int) -> None:
        if self._next_step is not None:
            # The new tempo counts from now, not from the next step, or a turned dial adds up.
            now = self._sequencer.get_tick()
            self._next_step = now + (self._next_step - now) * self._bpm / bpm
        self._pattern, self._bpm = pattern, bpm
        self._mix()

    def beat_place(self) -> float | None:
        """Beats since the first bar began, by the clock of the sound card; below 0 counts in."""
        if self._next_step is None or not self._heard:
            return None
        ahead = (self._next_step - self._sequencer.get_tick()) * self._bpm / 30000
        return float(self._step - ahead) / 2

    def beat_stop(self) -> None:
        self._next_step = None
        self.arrange(None)
        self.bass_song(None)
        self._cancel(self._part)  # or a chorus that is planned would still get its reverb
        self._chorus(False, self._sequencer.get_tick())
        self._cancel(self._beat)
        self._bass_stop()
        self._voice.stop()
        self._loop.stop()
        self._mix()

    def drums(self, on: bool) -> None:
        self._drums_are_on = on
        self._mix()

    def arrange(self, ask: Callable[[int], Section] | None) -> None:
        """Asks this before each half beat, for a song with more than one part. Until the beat ends."""
        self._arranged = ask
        self._loop.until = (lambda half: ask(half).ends) if ask else None

    def loop(self, ask: AskLoop | None, removed: bool = False) -> None:
        """Plays the notes that this names for each half beat. Call it again when they change.

        With `removed`, a note that sounds but is not named any more ends now.
        """
        self._loop.follow(ask, removed)

    # The sung take

    def voice(self, ask: AskVoice | None, room: AskRoom | None = None) -> None:
        """Plays the take that this names for each bar, and the music makes room where `room` says
        that somebody sings. None ends it now."""
        self._voice.follow(ask, room)

    @property
    def voice_sounds(self) -> bool:
        return self._voice.sounds

    def bar_at(self, bar: int) -> float | None:
        """When this bar of the drums begins, or began, in ms of the tape's clock."""
        if self._next_step is None:
            return None
        return self._next_step + (8 * bar - self._step) * 30000 / self._bpm

    def fill(self) -> None:
        """Plays a fill from the next beat to the end of the bar, or a whole bar from beat 1."""
        self._fill_asked = True

    def pump(self) -> None:
        """Schedules the beat a little ahead. Call it every 25 ms or so."""
        self._rest()
        self.tape.beat()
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
                if self._bass_song:
                    self._bass_plays(self._last_beat[1], self._bass_song(self._step // 2))
                # Also when it was missed, because a chord lasts. The newest one counts.
                chord = (self._chords and self._chords(self._last_beat[0])) or chord
            self._next_step += half_beat
            self._step += 1
        if chord and self._last_beat:
            self._chord_at(self._last_beat[1], chord)
        while len(self._steps) > 1 and self._steps[1].at < now - 2:  # see _bass_rewind
            self._steps.pop(0)

    def _schedule_step(self, at: int, half_beat: float) -> None:
        if self._step < 0:
            if self._step % 2 == 0:
                self._hit(at, CLICK, 120)
            return
        if self._step % 8 == 0:
            self._voice.bar(self._step // 8, at)
        if self._step == 0:
            self._mix()  # the last click has sounded
        part = self._arranged(self._step) if self._arranged else None
        place = self._step
        if part:
            self._pattern = part.pattern
            place -= 2 * part.start
            self._chorus(part.chorus, at)
        self._loop.step(self._step, at, half_beat)
        landing = self._filling and self._step % 8 == 0
        if landing:
            self._filling = False
        if (self._fill_asked or (part and part.fill)) and self._step % 2 == 0:
            self._fill_asked, self._filling = False, True
        beat, last = BEATS[self._pattern], bool(part and part.last)
        for when, drum, velocity in beat.hits(place, self._filling, landing, last):
            hit = louder(velocity) if part and part.chorus else velocity
            self._hit(at + round(when * half_beat), drum, hit)
        line = LINES[self._pattern]
        if not line:
            return
        if self._steps and self._steps[-1].at >= at - 1:  # the tempo went up
            self._bass_rewind(at)
        letters = line.half(place)
        if last:  # one long note
            letters = [(0, "1")] if place == 0 else []
        for when, letter in letters:
            on_beat = self._step % 2 == 0 and when == 0
            channel = BASS_CHANNELS[line.program]
            self._bass_step(Step(at + round(when * half_beat), letter, channel, on_beat))

    def _hit(self, at: int, drum: int, velocity: int) -> None:
        channel = DRUM_CHANNELS[BEATS[self._pattern].kit]
        self._sequencer.note_on(at, channel, drum, velocity, source=self._beat, dest=self._to_synth)

    # Bass

    def bass(self, on: bool) -> None:
        """Whether the bass is heard. Its line always goes on with the drums, so that it can
        come in at any moment, in the right place."""
        self._bass_is_on = on
        self._mix()

    def bass_song(self, chords: Callable[[int], list[int]] | None) -> None:
        """The bass is heard and plays the chord that this names for each beat, whatever chord the
        player plays. Until the beat ends, or None."""
        if self._bass_song and not chords:
            self._tones = None
        self._bass_song = chords
        self._mix()

    def _bass_chord(self, at: int, chord: list[int]) -> None:
        """The chord that sounds from this time on, for the bass, unless a song leads it."""
        if not self._bass_song:
            self._bass_plays(at, chord)

    def _bass_plays(self, at: int, chord: list[int]) -> None:
        """From this time on, the bass plays this chord, or nothing when it is empty."""
        new = tones(chord) if chord else None
        if new == self._tones:
            return
        self._tones = new
        line = LINES[self._pattern]
        if self._next_step is None or not line:
            return
        at = max(at, self._sequencer.get_tick())
        later = self._bass_rewind(at)
        # The root comes with the chord, or a moment later with the beat it was meant for.
        soon = (s for s in later if s.at <= at + EARLY_MS and (s.beat or s.letter not in PAUSES))
        first = next(soon, None) if chord else None
        if first:
            first.letter, first.root = "1", True
        else:
            letter = "1" if chord else REST
            channel = BASS_CHANNELS[line.program]
            later.insert(0, Step(at, letter, channel, beat=False, root=bool(chord)))
        for step in later:
            self._bass_step(step)

    def _bass_rewind(self, at: int) -> list[Step]:
        """Takes back what was planned from this time on."""
        now = self._sequencer.get_tick()
        self._cancel(self._bass)
        at -= 2  # a note ends 1 ms before the next, so two steps are never closer than that
        later = [step for step in self._steps if step.at >= at]
        self._steps = [step for step in self._steps if step.at < at]
        started = self._sequencer.get_tick()  # the sound goes on while this runs
        for step in later:
            if step.starts and step.at <= started:
                self._synth.noteoff(*step.starts)
        if not self._steps:
            self._bass_quiet()  # what sounded before is not known any more
        for step in self._steps:
            if step.at > now:
                self._bass_send(step)
        return later

    def _bass_step(self, step: Step) -> None:
        """Plans one more step, after all the others."""
        step.starts = None
        before = self._steps[-1] if self._steps else None
        sounding = before.sounds if before else None
        if self._tones and step.letter not in PAUSES:
            step.starts = step.channel, self._tones[step.letter]
        rests = step.letter == REST and not (before and before.root)
        step.ends = sounding if step.starts or rests else None
        step.sounds = step.starts or (None if step.ends else sounding)
        if before and before.root and not step.starts:
            step.root = True  # a new root sounds until the next note, also over a rest
        self._steps.append(step)
        self._bass_send(step)

    def _bass_send(self, step: Step) -> None:
        if step.ends:  # 1 ms before, because the next note may be the same
            self._sequencer.note_off(
                step.at - 1, *step.ends, source=self._bass, dest=self._to_synth
            )
        if step.starts:
            self._sequencer.note_on(
                step.at, *step.starts, BASS_HIT, source=self._bass, dest=self._to_synth
            )

    def _bass_stop(self) -> None:
        self._cancel(self._bass)
        self._steps.clear()
        self._bass_quiet()

    def _bass_quiet(self) -> None:
        for channel in BASS_CHANNELS.values():
            self._synth.all_notes_off(channel)

    # Focus timer

    def chime(self, rising: bool) -> None:
        """Two soft notes on a channel of their own, so they touch nothing that sounds."""
        self._wake()
        start = self._sequencer.get_tick()
        for i, note in enumerate(sorted(CHIME_NOTES, reverse=not rising)):
            self._sequencer.note(
                start + i * CHIME_MS, CHIME, note, CHIME_HIT, 3 * CHIME_MS, dest=self._to_synth
            )

    # A Claude session needs the player

    def alert(self, volume: float) -> None:
        """One short note of wood, unlike the two of the focus timer, on its own channel."""
        self._wake()
        self._synth.cc(ALERT, 7, round(127 * volume))
        now = self._sequencer.get_tick()
        self._sequencer.note(now, ALERT, ALERT_NOTE, ALERT_HIT, ALERT_MS, dest=self._to_synth)

    # Ending

    def silence(self) -> None:
        self.beat_stop()
        self.chord_off()
        self.end_echo()
        self.end_room()
        for channel in (KEYS, *CHORD_CHANNELS, *DRUM_CHANNELS.values()):
            self._synth.all_notes_off(channel)

    def close(self) -> None:
        self.silence()
        self._sequencer.delete()  # must go before the synth it plays
        self._synth.delete()
        if self._waker:
            self._waker.close()

    def _cancel(self, source: int) -> None:
        self._sequencer.cancel(source, self._to_synth)
