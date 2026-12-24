"""Jam mode. Pure logic: device events in, sound commands and pad state out."""

from dataclasses import dataclass
from typing import Protocol

from . import music
from .device import DialAt, DialTurn, Event, Key, Pad
from .music import Chord


class Sound(Protocol):
    def key_on(self, note: int, velocity: int) -> None: ...
    def key_off(self, note: int) -> None: ...
    def chord_on(self, notes: list[int], strum_ms: int) -> None: ...
    def chord_off(self) -> None: ...
    def level(self, part: str, value: float) -> None: ...
    def tone(self, value: float) -> None: ...
    def beat_start(self, pattern: int, bpm: int) -> None: ...
    def beat_change(self, pattern: int, bpm: int) -> None: ...
    def beat_stop(self) -> None: ...
    def fill(self) -> None: ...
    def silence(self) -> None: ...


@dataclass(frozen=True)
class PadState:
    """The one source for both a pad's light and its card on the page."""

    colour: str
    role: str
    label: str


@dataclass
class Dial:
    label: str
    value: float  # 0 to 1
    low: int = 0
    high: int = 100
    position: int | None = None  # where the real dial is, once it has moved

    @property
    def number(self) -> int:
        return round(self.low + self.value * (self.high - self.low))

    def set(self, number: int) -> None:
        self.value = (number - self.low) / (self.high - self.low)

    def move(self, position: int) -> None:
        """Follows the dial without jumping.

        The first reading only shows where the dial is. After that, each move covers the same
        share of the remaining range on both sides, so value and dial reach the ends together.
        """
        if self.position is not None and position != self.position:
            if position > self.position:
                share = (position - self.position) / (127 - self.position)
                self.value += (1 - self.value) * share
            else:
                share = (self.position - position) / self.position
                self.value -= self.value * share
        self.position = position


BEATS = ("Slow rock", "Pop", "Ballad", "Driving")
RICHNESS = ("Bare", "Full", "Sevenths")
PAD_FILL, PAD_START, PAD_TAP = 13, 14, 15
WHEEL_TICKS = 4  # dial 1 ticks for one step of the wheel
TAP_LONGEST, TAP_SHORTEST = 1.0, 0.375  # seconds: 60 to 160 BPM
TAPS_KEPT = 4
KEY_COUNT = 25


class Jam:
    def __init__(self, sound: Sound) -> None:
        self.sound = sound
        self.home = 2  # G
        self.ringing: Chord | None = None
        self.voiced: list[int] = []
        self.held: set[int] = set()
        self.lowest_key = 48  # moves with the octave buttons, which only show in the notes
        self.beat = 0
        self.playing = False
        self.taps: list[float] = []
        self.ticks = 0
        self.dials = {
            2: Dial("Tempo", 0.32, 60, 160),
            3: Dial("Drums", 0.7),
            4: Dial("Chords", 0.6),
            5: Dial("Keys", 0.8),
            6: Dial("Tone", 0.5),
            7: Dial("Strum", 0.17, 0, 120),
            8: Dial("Colour", 0.5, 0, 2),
            16: Dial("Master", 0.7),
        }
        for number in (2, 3, 4, 5, 6, 16):
            self._apply(number)

    # Events

    def handle(self, event: Event, now: float) -> None:
        """`now` is in seconds from any fixed start."""
        match event:
            case Pad(number, True) if number <= 6:
                self._press_chord(music.chords(self.home)[number - 1])
            case Pad(7, True):
                self.home = music.wrap(self.home - 1)
            case Pad(8, True):
                self.home = music.wrap(self.home + 1)
            case Pad(number, True):
                self._press_beat_pad(number, now)
            case Key(note, velocity):
                self._press_key(note, velocity)
            case DialTurn(1, ticks):
                self._turn_wheel(ticks)
            case DialAt(number, position) if number in self.dials:
                self.dials[number].move(position)
                self._apply(number)

    def stop(self) -> None:
        """Ends every sound, for a lost device or shutdown."""
        self.sound.silence()
        self.ringing, self.playing = None, False
        self.held.clear()
        self.taps.clear()

    def _press_chord(self, chord: Chord) -> None:
        if chord.same_sound(self.ringing):
            self.sound.chord_off()
            self.ringing = None
            return
        richness = self.dials[8].number
        self.voiced = music.voicing(chord.notes(richness, self.home), self.voiced)
        self.sound.chord_on(self.voiced, self.dials[7].number)
        self.ringing = chord

    def _press_beat_pad(self, number: int, now: float) -> None:
        if number <= 12:
            self.beat = number - 9
            self.sound.beat_change(self.beat, self.bpm)
        elif number == PAD_FILL and self.playing:
            self.sound.fill()
        elif number == PAD_START:
            self.playing = not self.playing
            if self.playing:
                self.sound.beat_start(self.beat, self.bpm)
            else:
                self.sound.beat_stop()
        elif number == PAD_TAP:
            self._tap(now)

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
        if velocity and note % 12 in music.safe_notes(self.home):
            self.held.add(note)
            self.sound.key_on(note, velocity)
        elif not velocity and note in self.held:
            self.held.remove(note)
            self.sound.key_off(note)

    def _turn_wheel(self, ticks: int) -> None:
        if ticks * self.ticks < 0:
            self.ticks = 0  # a change of direction starts afresh
        self.ticks += ticks
        steps = int(self.ticks / WHEEL_TICKS)
        self.ticks -= steps * WHEEL_TICKS
        self.home = music.wrap(self.home + steps)

    def _apply(self, number: int) -> None:
        dial = self.dials[number]
        if number == 2:
            self.sound.beat_change(self.beat, self.bpm)
        elif number == 6:
            self.sound.tone(dial.value)
        elif number in (3, 4, 5, 16):
            self.sound.level(dial.label.lower(), dial.value)

    # State

    @property
    def bpm(self) -> int:
        return self.dials[2].number

    def pads(self) -> dict[int, PadState]:
        pads = {}
        for i, chord in enumerate(music.chords(self.home), start=1):
            role = "Home" if i == 2 else "Minor" if chord.minor else "Major"
            colour = {"Home": "magenta", "Minor": "cyan", "Major": "yellow"}[role]
            if chord.same_sound(self.ringing):
                colour = "white"
            pads[i] = PadState(colour, role, chord.name)
        left, right = (music.name(music.wrap(self.home + d)) for d in (-1, 1))
        pads[7] = PadState("blue", "Turn wheel", f"← {left}")
        pads[8] = PadState("blue", "Turn wheel", f"{right} →")
        for i, beat in enumerate(BEATS):
            pads[9 + i] = PadState("white" if i == self.beat else "yellow", "Beat", beat)
        pads[PAD_FILL] = PadState("cyan" if self.playing else "off", "", "Fill")
        pads[PAD_START] = (
            PadState("red", "", "Stop beat")
            if self.playing
            else PadState("green", "", "Start beat")
        )
        pads[PAD_TAP] = PadState("blue", "", "Tap tempo")
        pads[16] = PadState("off", "", "Not used")
        return pads

    def view(self) -> dict[str, object]:
        """Everything the page shows. The page works nothing out for itself."""
        now_chords = music.chords(self.home)
        in_key = any(c.same_sound(self.ringing) for c in now_chords)
        guitar = self.ringing if in_key and self.ringing else now_chords[1]
        if in_key:  # use this key's spelling
            guitar = next(c for c in now_chords if c.same_sound(guitar))
        shape = music.guitar_shape(guitar, self.home)
        fret, open_key = music.capo(self.home)
        return {
            "home": music.name(self.home),
            "wheel": self._wheel(),
            "chord": self.ringing.name if self.ringing else None,
            "guitar": {
                "ringing": in_key,
                "shape": shape,
                "frets": music.SHAPES[shape],
                "capo": f"Capo {fret}, {music.name(open_key)} shapes" if fret else "No capo",
            },
            "scale": music.scale_names(self.home),
            "keys": self._keys(),
            "beat": {"name": BEATS[self.beat], "bpm": self.bpm, "playing": self.playing},
            "pads": [{"number": n, **vars(p)} for n, p in sorted(self.pads().items())],
            "dials": self._dial_view(),
        }

    def _wheel(self) -> list[dict[str, object]]:
        """Twelve places clockwise from home, each with a major chord and its minor."""
        places = []
        for step in range(12):
            offset = step if step <= 6 else step - 12
            near = abs(offset) <= 1
            root = self.home + offset if near else music.wrap(self.home + offset)
            place: dict[str, object] = {"near": near, "home": offset == 0}
            for kind, chord in (("major", Chord(root, False)), ("minor", Chord(root + 3, True))):
                place[kind] = chord.name
                place[f"{kind}_ringing"] = near and chord.same_sound(self.ringing)
            places.append(place)
        return places

    def _keys(self) -> list[dict[str, object]]:
        safe = music.safe_notes(self.home)
        tones = self.ringing.triad() if self.ringing else []
        keys = []
        for i in range(KEY_COUNT):
            pc = i % 12
            kind = "silent"
            if pc in safe:
                kind = "chord" if pc in tones else "safe"
                kind = "home" if pc == music.pitch_class(self.home) else kind
            keys.append(
                {"kind": kind, "name": safe.get(pc, ""), "held": self.lowest_key + i in self.held}
            )
        return keys

    def _dial_view(self) -> list[dict[str, object]]:
        tone, strum = self.dials[6].value, self.dials[7].number
        words = {
            2: f"{self.bpm} BPM",
            6: "Warm" if tone < 0.34 else "Clear" if tone < 0.67 else "Bright",
            7: "Together" if strum < 10 else "Quick" if strum < 60 else "Slow",
            8: RICHNESS[self.dials[8].number],
        }
        wheel = (self.home - music.HOME_MIN) / (music.HOME_MAX - music.HOME_MIN)
        view: list[dict[str, object]] = [
            {"number": 1, "label": "Wheel", "value": wheel, "text": music.name(self.home)}
        ]
        for number, dial in self.dials.items():
            text = words.get(number, f"{dial.number}%")
            view.append({"number": number, "label": dial.label, "value": dial.value, "text": text})
        return view
