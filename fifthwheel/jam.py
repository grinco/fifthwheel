"""Jam mode. Pure logic: device events in, sound commands and pad state out."""

import math
import time
from collections.abc import Callable
from typing import NamedTuple, Protocol

from . import music
from .beats import BAR, BEATS
from .device import Click, DialAt, DialTurn, Event, Key, Pad
from .dial import Dial, Press
from .instruments import INSTRUMENTS
from .loop import Heard, Loop, State
from .memory import QUIET, Saved, is_number
from .music import Chord
from .pads import PadState
from .parts import SONG, Part, Parts, Section, louder
from .recorder import Recorder
from .repeat import Repeat
from .styles import STYLES, Style


class Sound(Protocol):
    def key_on(self, note: int, velocity: int) -> None: ...
    def key_off(self, note: int) -> None: ...
    def instrument(self, number: int) -> None: ...
    def chord_on(self, notes: list[int], strum_ms: int, velocity: int) -> None: ...
    def chord_off(self) -> None: ...
    def level(self, part: str, value: float) -> None: ...
    def tone(self, value: float) -> None: ...
    def beat_start(self, pattern: int, bpm: int, count_in: int = 0) -> None: ...
    def beat_change(self, pattern: int, bpm: int) -> None: ...
    def beat_stop(self) -> None: ...
    def beat_place(self) -> float | None: ...
    def fill(self) -> None: ...
    def bass(self, on: bool) -> None: ...
    def bass_song(self, chords: Callable[[int], list[int]] | None) -> None: ...
    def drums(self, on: bool) -> None: ...
    def arrange(self, ask: Callable[[int], Section] | None) -> None: ...
    def loop(self, ask: Callable[[int], list[Heard]] | None, removed: bool = False) -> None: ...
    def follow(self, chords: Callable[[int], tuple[list[int], int, int] | None] | None) -> bool: ...
    def end_echo(self) -> None: ...
    def silence(self) -> None: ...


RICHNESS = ("Bare", "Full", "Sevenths")
PAD_FILL, PAD_START, PAD_TAP, PAD_INSTRUMENT = 13, 14, 15, 16
# Half of the hits on real pads read 15 or less and the hardest 107, so soft ones are raised.
HIT_SOFTEST, HIT_HARDEST = 11, 107
LOUD_SOFTEST, LOUD_HARDEST = 70, 120
WHEEL_TICKS = 4  # dial 1 ticks for one step of the wheel
TAP_LONGEST, TAP_SHORTEST = 1.0, 0.375  # seconds: 60 to 160 BPM
TAPS_KEPT = 4
KEY_COUNT = 25
KEY_NAMES = [music.name(home) for home in range(music.HOME_MIN, music.HOME_MAX + 1)]
VOLUMES = (3, 4, 5, 16)
MENU_BASS, MENU_REPEAT, MENU_RECORD = 5, 6, 7  # the pads in the menu
REPEAT_HIT = 25  # how hard repeated chords are played, softer than most melodies


def loudness(hit: int) -> int:
    """The strength to play a chord with, from how hard the pad was hit."""
    hit = min(HIT_HARDEST, max(HIT_SOFTEST, hit))
    share = math.log(hit / HIT_SOFTEST) / math.log(HIT_HARDEST / HIT_SOFTEST)
    return round(LOUD_SOFTEST + share * (LOUD_HARDEST - LOUD_SOFTEST))


class Sounding(NamedTuple):
    """A chord as it was when it was played."""

    chord: Chord
    voiced: list[int]
    shapes: dict[str, object]
    key: tuple[int, Style]
    beat: int = 0


class Jam:
    name = "Jam"

    def __init__(self, sound: Sound, recorder: Recorder | None = None) -> None:
        self.sound = sound
        self.recorder = recorder
        self.home = 2  # G
        self.style = STYLES[0]
        self.ringing: Chord | None = None
        self.last: Chord | None = None  # the chord ringing now or before
        self.last_shapes: dict[str, object] = {}  # as they were when it was played
        self.last_key = (self.home, self.style)
        self.sticky = True  # chords ring until stopped; otherwise only while the pad is held
        self.chord_pad: int | None = None  # the pad that started the chord, while held
        self._press = Press()  # of dial 1
        self.voiced: list[int] = []
        self.instrument = 0  # the one the keys play, a place in INSTRUMENTS
        self.held: set[int] = set()
        self.lowest_key = 48  # moves with the octave buttons, which only show in the notes
        self.beat = 0
        self.playing = False
        self.runs = 0  # how often the beat was started
        self.bass = False  # whether a bass line goes with the beat
        self.drums = True  # whether they are heard. They count in any case
        self.muted = False
        self.taps: list[float] = []
        self.parts = Parts()  # verse and chorus, each with its own round of chords and loop
        self.stop_voice: Callable[[], None] = lambda: None  # the sung take sets it
        self._loop_was = self.loop.state
        self._loop_plays = False
        self._coming: Sounding | None = None  # asked for by the drums, but not heard yet
        self.ticks = 0
        self.dials = {
            2: Dial("Tempo", 0.32, 60, 160),
            3: Dial("Drums", 0.7),
            4: Dial("Chords", 0.6),
            5: Dial("Keys", 0.8),
            6: Dial("Tone", 0.5),
            7: Dial("Strum", 0.17, 0, 120),
            8: Dial("Colour", 0.5, 0, 2),
            16: Dial("Fifthwheel", 0.7),
        }
        for number in (2, 3, 4, 5, 6, 16):
            self._apply(number)

    # Events

    def handle(self, event: Event, now: float) -> None:
        """`now` is in seconds from any fixed start."""
        self.keep_up()
        match event:
            case Pad(number, True, velocity) if number <= 6:
                self._press_chord(number, velocity)
            case Pad(number, False) if number == self.chord_pad:
                self.chord_pad = None
                if not self.sticky:
                    self._end_chord()
            case Click(1, True):
                self._press.down(now)
            case Click(1, False):
                if self._press.up(now):
                    self._toggle_sticky()
            case Pad(7, True):
                self._change_style(-1)
            case Pad(8, True):
                self._change_style(1)
            case Pad(number, True):
                self._press_beat_pad(number, now)
            case Key(note, velocity):
                self._press_key(note, velocity)
            case DialTurn(1, ticks):
                self._press.used()
                self._turn_wheel(ticks)
            case DialAt(number, position) if number in self.dials:
                dial = self.dials[number]
                dial.value = dial.follow(position)
                self._apply(number)

    def start(self) -> None: ...

    def stop(self) -> None:
        """Ends every sound, for a mode change, a lost device or shutdown."""
        if self.recorder:
            self.recorder.stop(time.monotonic())
        self.stop_playing()
        if not self.drums:
            self.choose_drums(True)
        self._press.release()
        self.taps.clear()
        self.forget_dials()

    def stop_playing(self) -> None:
        """Ends every sound, and nothing else: a recording goes on, and the loop keeps its layers.

        Whatever is added to Jam and can sound must end here.
        """
        self.keep_up()
        self.stop_voice()
        self._stop_repeating()
        self.loop.beat_ends(self.place)
        self._forget_rounds()
        self.sound.silence()
        self.ringing, self.playing = None, False
        self.play_loop()
        self.held.clear()
        self.chord_pad = None

    def forget_dials(self) -> None:
        """They may be turned while Jam does not see it."""
        for dial in self.dials.values():
            dial.position = None

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        self._apply(16)

    def _press_chord(self, number: int, velocity: int) -> None:
        self._stop_repeating()
        chord = self.chords()[number - 1]
        self.chord_pad = number
        if self.sticky and chord.same_sound(self.ringing):
            self._end_chord()
            return
        new = self._chord(number)
        self.sound.chord_on(new.voiced, self.dials[7].number, self._hit(velocity, self.parts.now))
        self._sounds(new)
        place = self.sound.beat_place()
        if self.playing and place is not None:
            self.repeat.note(number, place)

    def _hit(self, velocity: int, part: Part | None) -> int:
        """How hard a chord is played. The chorus is louder, and so is the end of the song."""
        hit = loudness(velocity)
        return hit if part is self.parts.verse else louder(hit)

    def _chord(self, number: int, beat: int = 0) -> Sounding:
        chord = self.chords()[number - 1]
        voiced = music.voicing(chord.notes(self.dials[8].number, self.tonic), self.voiced)
        return Sounding(chord, voiced, self._shapes(chord), (self.home, self.style), beat)

    def _sounds(self, new: Sounding) -> None:
        self.ringing = self.last = new.chord
        self.voiced, self.last_shapes, self.last_key = new.voiced, new.shapes, new.key

    def _end_chord(self) -> None:
        self.sound.chord_off()
        self.ringing = None

    def _toggle_sticky(self) -> None:
        self.sticky = not self.sticky
        if not self.sticky and self.chord_pad is None and self.ringing and not self.repeat.on:
            self._end_chord()  # no pad is left to let go of

    # The menu, and repeating

    def menu_pads(self) -> dict[int, PadState]:
        """What Jam adds to the menu."""
        on = self.repeat.on
        label = "Stop repeating" if on else "Repeat"
        pads = {
            MENU_BASS: PadState(
                "white" if self.bass else "cyan", "Beat", f"Bass: {'on' if self.bass else 'off'}"
            ),
            MENU_REPEAT: PadState("white" if on else "cyan", "Chords", label),
        }
        if self.recorder:
            on = self.recorder.on
            label = "Stop recording" if on else "Record"
            pads[MENU_RECORD] = PadState("white" if on else "cyan", "Sound file", label)
        return pads

    def press_menu(self, number: int) -> None:
        if number == MENU_RECORD and self.recorder:
            self.recorder.toggle(time.monotonic())
        if number == MENU_BASS:
            self.toggle_bass()
        if number == MENU_REPEAT:
            self.toggle_repeat()

    def toggle_bass(self) -> None:
        self.bass = not self.bass
        self.sound.bass(self.bass)

    def toggle_repeat(self) -> None:
        if self.repeat.on:
            self._stop_repeating()
            if not self.sticky:
                self._end_chord()  # no pad is held
            return
        self._start_repeating()
        if not self.playing:
            self.start_beat()

    def _start_repeating(self) -> None:
        place = (self.sound.beat_place() or 0) if self.playing else -1
        pads = [i for i, c in enumerate(self.chords(), start=1) if c.same_sound(self.ringing)]
        self.repeat.start(place, self.style.name, pads[0] if pads else None)
        self.sound.follow(self._next_chord)

    def _next_chord(self, beat: int) -> tuple[list[int], int, int] | None:
        """For the drums, which ask a little before each beat, and again after a change."""
        if self._coming and self._coming.beat < beat:
            self._hear_coming()
        self._coming = None
        part = self.parts.at(beat)
        if part:
            pad = part.repeat.pad(beat)
        else:  # the song ends with one chord
            pad = self.style.home_pad if beat == self.parts.change else None
        if pad is None:
            return None
        self._coming = self._chord(pad, beat)
        return self._coming.voiced, self.dials[7].number, self._hit(REPEAT_HIT, part)

    def _hear_coming(self) -> None:
        if self._coming:
            self._sounds(self._coming)
            if part := self.parts.at(self._coming.beat):
                part.repeat.heard(self._coming.beat)
        self._coming = None

    def tick(self) -> bool:
        """Follows the drums. True when a repeated chord began to sound, or the loop goes on."""
        looped = self.keep_up()
        place = self.sound.beat_place()
        if self.playing and place is not None:
            self.loop.tick(place)
            looped |= self.loop.state is not self._loop_was
        if looped:
            self.play_loop()
        if not self._coming or place is None or place < self._coming.beat:
            return looped
        self._hear_coming()
        return True

    def _stop_repeating(self) -> None:
        """The chord that sounds goes on. Without a round, no part has an end."""
        if self.parts.change is not None:
            self.parts.leave()
            self.play_loop()
        if not self.repeat.on:
            return
        if self.sound.follow(None):
            self._hear_coming()
        self._coming = None
        self.repeat.stop()

    def _repeat_view(self) -> str:
        if not self.repeat.on:
            return ""
        pad = self.parts.coming(self.style.home_pad)
        return "Chords repeat" + (f". Next: {self.chords()[pad - 1].name}" if pad else "")

    def part_words(self) -> str:
        """Which part this is, for the pages. Empty before the first press of pad 15."""
        parts = self.parts
        if not parts.used:
            return ""
        name = parts.now.name
        if parts.change is None:
            return name
        bars = math.ceil((parts.change - self.place) / BAR)
        if parts.ending(self.place):
            return "The song ends"
        if parts.place is not None and parts.place >= 0:
            return f"Song: {name.lower()}, {parts.place + 1} of {len(SONG)}"
        then = "The song" if parts.place is not None else f"The {parts.other.name.lower()}"
        return f"{then} begins in {bars} bar{'' if bars == 1 else 's'}"

    def _loop_view(self) -> str:
        shown = self.playing and self.loop.state is not State.EMPTY
        return self.loop.words if shown else ""

    @property
    def tonic(self) -> int:
        return self.style.tonic(self.home)

    def chords(self) -> list[Chord]:
        return self.style.chords(self.home)

    def _neighbour(self, step: int) -> Style:
        return STYLES[(STYLES.index(self.style) + step) % len(STYLES)]

    def _change_style(self, step: int) -> None:
        self.style = self._neighbour(step)
        self._choose_beat(0)
        self.play_loop()
        if self.repeat.on:
            if self.repeat.round and not self.repeat.round.own:
                self.repeat.start_ready(self.sound.beat_place() or 0, self.style.name)
            self.parts.new_style(self.place, self.style.name)
            self.play_loop()
            self.sound.follow(self._next_chord)

    @property
    def busier(self) -> bool:
        """Whether this part has the second version of the beat."""
        return self.parts.now.busier

    @busier.setter
    def busier(self, busier: bool) -> None:
        self.parts.now.busier = busier

    def _choose_beat(self, beat: int, busier: bool | None = None) -> None:
        """Without a version, each part begins with its own: the chorus with the busier one."""
        self.beat = beat
        if busier is None:
            for part in self.parts.both:
                part.busier = part.first_busier
        else:
            self.busier = busier
        self.sound.beat_change(self._pattern, self.bpm)

    @property
    def _pattern(self) -> int:
        return self.style.pattern(self.beat, self.busier)

    def _press_beat_pad(self, number: int, now: float) -> None:
        if number <= 12:
            beat = number - 9
            if not self.drums:
                self.choose_drums(True)
            self._choose_beat(beat, not self.busier if beat == self.beat else None)
        elif number == PAD_FILL and self.playing:
            self.sound.fill()
        elif number == PAD_START:
            if self.repeat.on:  # what plays by itself also ends with the beat
                self._stop_repeating()
                self._end_chord()
            if self.playing:
                self._stop_beat()
                self._forget_rounds()
            else:
                self._forget_rounds()
                self.start_beat()
        elif number == PAD_TAP:
            self._tap(now)
        elif number == PAD_INSTRUMENT:
            self.instrument = (self.instrument + 1) % len(INSTRUMENTS)
            self.sound.instrument(self.instrument)

    def start_beat(self, count_in: int = 0) -> None:
        """Also starts the loop, if there is one. The clicks are for playing a new one in time."""
        self.playing = True
        self.runs += 1
        if self.parts.used:
            self.parts.beat_starts(self.style.name)
            self.sound.arrange(self._section)
        else:
            self.parts.now.restart()
        self.play_loop()
        self.sound.beat_start(self._pattern, self.bpm, count_in)

    def _stop_beat(self) -> None:
        self.loop.beat_ends(self.place)
        self.playing = False
        self.sound.beat_stop()

    def _forget_rounds(self) -> None:
        """The next beat has other bars. A song of two parts keeps its chords all the same."""
        for part in self.parts.both:
            part.repeat.forget(keep=self.parts.used)
            if self.parts.used:  # now, while the loop still knows where the round was
                part.begin(0, self.style.name)

    def choose_drums(self, on: bool) -> None:
        self.drums = on
        self.sound.drums(on)

    # Verse and chorus. Their pad is in tracks.py

    @property
    def repeat(self) -> Repeat:
        """The chords of the part that is heard."""
        return self.parts.now.repeat

    @property
    def loop(self) -> Loop:
        return self.parts.now.loop

    def turn_part(self) -> None:
        """To the other part: at once while nothing plays, or when the round is over."""
        self._use_parts()
        if not self.playing:
            self.parts.choose(self.parts.other)
            self.sound.beat_change(self._pattern, self.bpm)
            return
        if not self.repeat.on:
            self._start_repeating()
        self.parts.turn(self.place, self.style.name)
        self._parts_changed()

    def play_song(self) -> None:
        """Verse, verse, chorus and so on. It stops by itself."""
        self._use_parts()
        if not self.playing:
            self.parts.choose(self.parts.verse)
            self._start_repeating()
            self.start_beat(count_in=BAR)
            self.parts.play(-1, self.style.name)
        else:
            if not self.repeat.on:
                self._start_repeating()
            self.parts.play(self.place, self.style.name)
        self._parts_changed()

    def _use_parts(self) -> None:
        if not self.parts.used:
            self.parts.used = True
            if not self.playing:
                self._forget_rounds()

    def leave_song(self) -> None:
        self.parts.leave()
        self._parts_changed()

    def _parts_changed(self) -> None:
        """What is planned already may be of the wrong part."""
        self.sound.arrange(self._section)
        self.play_loop()
        self.sound.follow(self._next_chord)

    def keep_up(self) -> bool:
        """Goes to the part that is heard now, and ends the song. True when that changed anything.

        Before anything else looks at the part, or a key would be in the loop of the last one.
        """
        place = self.sound.beat_place()
        if not self.playing or place is None:
            return False
        changed = self.parts.follow(place, self.style.name)
        if changed:
            self.play_loop()
        if self.parts.over(place):
            self._stop_repeating()
            self._end_chord()
            self._stop_beat()
            self._forget_rounds()
            self.parts.choose(self.parts.verse)
            self.play_loop()
            changed = True
        return changed

    def _section(self, half: int) -> Section:
        part = self.parts.at(half / 2) or self.parts.now
        return self.parts.section(half / 2, self.style.pattern(self.beat, part.busier))

    # The loop. Its pads are in tracks.py

    @property
    def place(self) -> float:
        """Beats since the first bar of the drums."""
        return self.sound.beat_place() or 0

    def play_loop(self, removed: bool = False) -> None:
        """Tells the sound that the notes of the loop may be others now.

        Notes that sound go on, but not those of a layer that was removed.
        """
        self._loop_was = self.loop.state
        plays = self.playing and any(part.loop.can_undo for part in self.parts.both)
        if plays or self._loop_plays:
            self.sound.loop(self._loop_notes if plays else None, removed)
        self._loop_plays = plays

    def _loop_notes(self, half: int) -> list[Heard]:
        part = self.parts.at(half / 2)
        home = music.pitch_class(self.home)
        return part.loop.notes(half, home, self._safe_notes()) if part else []

    def _tap(self, now: float) -> None:
        if self.taps and not TAP_SHORTEST <= now - self.taps[-1] <= TAP_LONGEST:
            self.taps.clear()
        self.taps = [*self.taps, now][-TAPS_KEPT:]
        if len(self.taps) > 1:
            average = (self.taps[-1] - self.taps[0]) / (len(self.taps) - 1)
            self.dials[2].set(round(60 / average))
            self._apply(2)

    def _press_key(self, note: int, velocity: int) -> None:
        while note < self.lowest_key:
            self.lowest_key -= 12
        while note >= self.lowest_key + KEY_COUNT:
            self.lowest_key += 12
        # A key keeps the choice made when it was pressed, even if the wheel turns meanwhile.
        if velocity and note % 12 in self._safe_notes():
            self.held.add(note)
            self.sound.key_on(note, velocity)
            if self.playing:
                home, steps = music.pitch_class(self.home), BEATS[self._pattern].bars.steps
                self.loop.key_on(note, velocity, self.place, self.instrument, home, steps)
                if not self._loop_plays:
                    self.play_loop()
        elif not velocity and note in self.held:
            self.held.remove(note)
            self.sound.key_off(note)
            self.loop.key_off(note, self.place)

    def _turn_wheel(self, ticks: int) -> None:
        if ticks * self.ticks < 0:
            self.ticks = 0  # a change of direction starts afresh
        self.ticks += ticks
        steps = int(self.ticks / WHEEL_TICKS)
        self.ticks -= steps * WHEEL_TICKS
        self.home = music.wrap(self.home + steps)
        if steps and self.repeat.on:
            self.sound.follow(self._next_chord)  # the next chord may be planned already
        if steps:
            self.play_loop()

    def _apply(self, number: int) -> None:
        dial = self.dials[number]
        if number == 2:
            self.sound.beat_change(self._pattern, self.bpm)
        elif number == 6:
            self.sound.tone(dial.value)
        elif number in (3, 4, 5):
            self.sound.level(dial.label.lower(), dial.value)
        elif number == 16:
            self.sound.level("master", 0 if self.muted else dial.value)

    # Between two starts

    def settings(self) -> dict[str, object]:
        """What the next start brings back. Never that something plays, nor the mute."""
        return {
            "key": music.name(self.home),
            "style": self.style.name,
            "beat": self.style.beats[self.beat],
            "busier": self.parts.verse.busier,
            "instrument": INSTRUMENTS[self.instrument].name,
            "sticky": self.sticky,
            "bass": self.bass,
            "dials": {dial.label: dial.value for dial in self.dials.values()},
        }

    def restore(self, saved: Saved) -> None:
        """For the start, while nothing plays. What is missing or wrong stays as it is."""
        key = saved.get("key", KEY_NAMES.__contains__, music.name(self.home))
        self.home = KEY_NAMES.index(key) + music.HOME_MIN
        styles = {style.name: style for style in STYLES}
        self.style = styles[saved.get("style", list(styles).__contains__, self.style.name)]
        beats = self.style.beats
        name = saved.get("beat", beats.__contains__)
        self.beat = beats.index(name) if name else 0
        self.busier = saved.get("busier", lambda value: isinstance(value, bool), False)
        self.busier = self.busier and name is not None  # another beat begins with the simple one
        names = [instrument.name for instrument in INSTRUMENTS]
        self.instrument = names.index(saved.get("instrument", names.__contains__, names[0]))
        self.sound.instrument(self.instrument)
        self.sticky = saved.get("sticky", lambda value: isinstance(value, bool), self.sticky)
        self.bass = saved.get("bass", lambda value: isinstance(value, bool), self.bass)
        self.sound.bass(self.bass)
        dials = saved.part("dials")
        for number, dial in self.dials.items():
            # Only the value: where the real dial is, its first move tells.
            dial.value = dials.get(dial.label, lambda value: is_number(value, 0, 1), dial.value)
            if number in VOLUMES:
                dial.value = max(QUIET, dial.value)
            self._apply(number)

    # State

    @property
    def bpm(self) -> int:
        return self.dials[2].number

    @property
    def _version(self) -> str:
        return "busier" if self.busier else "simple"

    def pads(self) -> dict[int, PadState]:
        pads = {}
        for i, chord in enumerate(self.chords(), start=1):
            role = "Home" if i == self.style.home_pad else "Minor" if chord.minor else "Major"
            colour = {"Home": "magenta", "Minor": "cyan", "Major": "yellow"}[role]
            if chord.same_sound(self.ringing):
                colour = "white"
            pads[i] = PadState(colour, role, chord.name)
        pads[7] = PadState("blue", "Style", f"← {self._neighbour(-1).name}")
        pads[8] = PadState("blue", "Style", f"{self._neighbour(1).name} →")
        for i, beat in enumerate(self.style.beats):
            chosen = i == self.beat
            label = f"{beat}: {self._version}" if chosen else beat
            pads[9 + i] = PadState("white" if chosen else "yellow", "Beat", label)
        pads[PAD_FILL] = PadState("cyan" if self.playing else "off", "", "Fill")
        pads[PAD_START] = (
            PadState("red", "", "Stop beat")
            if self.playing
            else PadState("green", "", "Start beat")
        )
        pads[PAD_TAP] = PadState("blue", "", "Tap tempo")
        pads[PAD_INSTRUMENT] = PadState("cyan", "", INSTRUMENTS[self.instrument].name)
        return pads

    def view(self) -> dict[str, object]:
        """Everything the page shows. The page works nothing out for itself."""
        now_chords = self.chords()
        in_key = any(c.same_sound(self.ringing) for c in now_chords)
        guitar = self.ringing if in_key and self.ringing else now_chords[self.style.home_pad - 1]
        if in_key:  # use this key's spelling
            guitar = next(c for c in now_chords if c.same_sound(guitar))
        shapes = self._shapes(guitar)
        return {
            "home": music.name(self.tonic),
            "style": self.style.name,
            "wheel": self._wheel(),
            "chord": self.ringing.name if self.ringing else None,
            "repeat": ". ".join(
                filter(None, (self.part_words(), self._repeat_view(), self._loop_view()))
            ),
            "chord_mode": "Sticky chords" if self.sticky else "Held chords",
            "guitar": {
                "ringing": in_key,
                "shape": shapes["shape"],
                "frets": shapes["frets"],
                "capo": shapes["capo"],
            },
            "bass": shapes["bass"],
            "bass_line": self.bass,
            "drums": self.drums,
            "guitarist": self._guitarist(),
            "scale": [music.name(note) for note in self.style.scale_notes(self.home)],
            "scale_name": self.style.scale_name,
            "keys": self._keys(),
            "beat": {
                "name": self.style.beats[self.beat],
                "version": self._version,
                "bpm": self.bpm,
                "playing": self.playing,
            },
            "dials": self.dial_view(),
        }

    def _shapes(self, chord: Chord) -> dict[str, object]:
        """Where to play a chord of this key on a guitar and a bass."""
        bass, bass_notes = music.bass_shape(chord)
        capo = "No capo"
        if self.style.capo:
            shape = music.guitar_shape(chord, self.tonic)
            frets = music.SHAPES[shape]
            fret, open_key = music.capo(self.tonic)
            if fret:
                capo = f"Capo {fret}, {music.name(open_key)} shapes"
        else:
            shape, frets = chord.name, music.movable_shape(chord)
        return {
            "shape": shape,
            "frets": frets,
            "capo": capo,
            "bass": {"frets": bass, "notes": bass_notes},
        }

    def _guitarist(self) -> dict[str, object]:
        """One chord, with the shapes it had when played, so that name and shape always agree.

        The last chord stays after it stops, until the key or style changes.
        """
        chords = self.chords()
        if self.last and (self.ringing or self.last_key == (self.home, self.style)):
            chord, shapes = self.last, self.last_shapes
            state = "playing" if self.ringing else "last"
        else:
            chord = chords[self.style.home_pad - 1]
            shapes, state = self._shapes(chord), "next"
        return {
            "chord": chord.name,
            "state": state,
            **shapes,
            "chords": [
                {"name": c.name, "state": state if c.same_sound(chord) else ""} for c in chords
            ],
        }

    def _wheel(self) -> list[dict[str, object]]:
        """Twelve places clockwise from the top, each with a major chord and its minor."""
        chords = self.chords()
        home = chords[self.style.home_pad - 1]
        top = home.root - 3 if home.minor else home.root  # minor chords are on the inner ring
        places = []
        for step in range(12):
            place: dict[str, object] = {}
            for ring, kind, start in (("major", "", 0), ("minor", "m", 3)):
                root = music.wrap(top + step) + start
                here = [
                    c for c in chords
                    if c.minor == bool(kind) and music.pitch_class(c.root) == music.pitch_class(root)
                ]  # fmt: skip
                colour = "far"
                if here:
                    colour = "magenta" if home in here else "cyan" if kind else "yellow"
                    root = here[0].root
                if any(c.same_sound(self.ringing) for c in here):
                    colour = "white"
                place[ring] = {"name": Chord(music.spell(root), kind).name, "colour": colour}
            places.append(place)
        return places

    def _safe_notes(self) -> dict[int, str]:
        """Pitch class and name of each note that may sound."""
        return {music.pitch_class(n): music.name(n) for n in self.style.scale_notes(self.home)}

    def _keys(self) -> list[dict[str, object]]:
        safe = self._safe_notes()
        tones = self.ringing.pitch_classes() if self.ringing else []
        keys = []
        for i in range(KEY_COUNT):
            pc = i % 12
            kind = "silent"
            if pc in safe:
                kind = "chord" if pc in tones else "safe"
                kind = "home" if pc == music.pitch_class(self.tonic) else kind
            keys.append(
                {"kind": kind, "name": safe.get(pc, ""), "held": self.lowest_key + i in self.held}
            )
        return keys

    def dial_view(self) -> list[dict[str, object]]:
        tone, strum = self.dials[6].value, self.dials[7].number
        words = {
            2: f"{self.bpm} BPM",
            6: "Warm" if tone < 0.34 else "Clear" if tone < 0.67 else "Bright",
            7: "Together" if strum < 10 else "Quick" if strum < 60 else "Slow",
            8: RICHNESS[self.dials[8].number],
        }
        wheel = (self.home - music.HOME_MIN) / (music.HOME_MAX - music.HOME_MIN)
        view: list[dict[str, object]] = [
            {"number": 1, "label": "Wheel", "value": wheel, "text": music.name(self.tonic)}
        ]
        for number, dial in self.dials.items():
            text = words.get(number, f"{dial.number}%")
            if number == 16 and self.muted:
                text = "Muted"
            label = "Drums, bass" if number == 3 and self.bass else dial.label
            view.append({"number": number, "label": label, "value": dial.value, "text": text})
        return view
