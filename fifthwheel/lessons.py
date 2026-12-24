"""Lessons mode: songs, from one-finger pads to real chords. Pure logic, like Jam.

The song always waits for the player. A round with every chord right leads to the next step.
"""

from . import music
from .beats import BEATS
from .device import DialAt, Event, Key, Pad
from .dial import Dial
from .jam import KEY_COUNT, Sound, loudness
from .music import Chord
from .pads import PadState
from .songs import SONGS, Song

STEPS = ("Pads", "Beat", "Root", "Chords")
PADS, BEAT, ROOT, CHORDS = range(4)
PAD_STOP = 14  # where Jam stops its beat
VOLUMES = (3, 4, 5)
PATTERN = [b.name for b in BEATS].index("Pop")
STRUM_MS = 20
ON_BEAT = 0.35  # of a beat, early or late: 0.3 s at 70 BPM


def listed(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def tones(chord: Chord) -> dict[int, str]:
    """Pitch class and name of the root, third and fifth."""
    third = chord.root + (-3 if chord.minor else 4)
    return {music.pitch_class(n): music.name(n) for n in (chord.root, third, chord.root + 1)}


class Lessons:
    name = "Lessons"

    def __init__(self, sound: Sound, dials: dict[int, Dial]) -> None:
        """`dials` are Jam's. Lessons shares its volumes, so they are the same in both modes."""
        self.sound = sound
        self.song = SONGS[0]
        self.step = PADS
        self.done: set[tuple[str, int]] = set()  # song and step
        self.dials = {2: Dial("Tempo", 0, 40, 160)} | {n: dials[n] for n in VOLUMES}
        self.dials[2].set(self.song.bpm)
        self.ringing: Chord | None = None
        self.held: set[int] = set()  # keys that sound
        self.lowest_key = 48  # moves with the octave buttons, as in Jam
        self.beat_from: float | None = None  # when the drums started; None is silent
        self.last_change = 0  # the newest chord change that was played, counted from there
        self.feedback = ""
        self._start_round()

    # Events

    def handle(self, event: Event, now: float) -> None:
        match event:
            case Pad(number, True, velocity) if number <= 6:
                if number <= len(self.song.chords):
                    self._press_chord(number, velocity, now)
            case Pad(7, True):
                self._change_song(-1)
            case Pad(8, True):
                self._change_song(1)
            case Pad(number, True) if 9 <= number < 9 + len(STEPS):
                self._go(number - 9)
            case Pad(number, True) if number == PAD_STOP:
                self._go(self.step)
            case Key(note, velocity):
                self._press_key(note, velocity)
            case DialAt(2, position):
                self._turn_tempo(position, now)
            case DialAt(number, position) if number in VOLUMES:
                dial = self.dials[number]
                dial.value = dial.follow(position)
                self.sound.level(dial.label.lower(), dial.value)

    def stop(self) -> None:
        """Ends every sound. The song, the step and what is done stay."""
        self._go(self.step)
        self.sound.silence()
        self.held.clear()
        self.dials[2].position = None  # it may be turned while Lessons does not see it

    def _change_song(self, step: int) -> None:
        self.song = self._neighbour(step)
        self.dials[2].set(self.song.bpm)
        self._go(PADS)

    def _neighbour(self, step: int) -> Song:
        return SONGS[(SONGS.index(self.song) + step) % len(SONGS)]

    def _go(self, step: int) -> None:
        """Starts a step from its first chord, in silence."""
        self._stop_beat()
        self._end_chord()
        self.step = step
        self.feedback = ""
        self._start_round()

    def _start_round(self) -> None:
        self.notes: list[str] = []  # how each chord of this round went, so also the place in it
        self.clean = True  # nothing wrong in this round
        self.missed = False  # something wrong since the last right chord

    @property
    def wanted(self) -> Chord:
        return self.song.round[len(self.notes)]

    # Playing

    def _press_chord(self, number: int, velocity: int, now: float) -> None:
        chord = self.song.chords[number - 1]
        self._ring(chord, loudness(velocity))
        if self.step not in (PADS, BEAT):
            return  # only to hear it
        if chord != self.wanted:
            self._wrong(f"That was {chord.name}. Now find {self._where()}.")
        elif self.step == PADS:
            self._right("Right")
        else:
            self._right(self._timing(now))

    def _timing(self, now: float) -> str:
        """Compares a press with the drums, which start with the first right press."""
        if self.beat_from is None:
            self.sound.beat_start(PATTERN, self.bpm)
            self.beat_from, self.last_change = now, 0
            return "On the beat"
        changes = (now - self.beat_from) * self.bpm / 60 / self.song.beats
        nearest = round(changes)
        off = (changes - nearest) * self.song.beats
        if nearest > self.last_change and abs(off) <= ON_BEAT:
            self.last_change = nearest
            return "On the beat"
        self.clean = False
        early = off < 0 or nearest <= self.last_change
        self.last_change = max(nearest, self.last_change)
        return "A little early" if early else "A little late"

    def _press_key(self, note: int, velocity: int) -> None:
        while note < self.lowest_key:
            self.lowest_key -= 12
        while note >= self.lowest_key + KEY_COUNT:
            self.lowest_key += 12
        if not velocity:
            if note in self.held:
                self.held.remove(note)
                self.sound.key_off(note)
        elif self.step in (ROOT, CHORDS):
            if note % 12 in self._wanted_keys():
                self.held.add(note)
                self.sound.key_on(note, velocity)
                self._key_sounds()
            else:
                keys = listed(list(self._wanted_keys().values()))
                self._wrong(f"Not that key. Look for {keys}.")

    def _key_sounds(self) -> None:
        if self.step == ROOT:
            self._ring(self.wanted, loudness(0))
            self._right("Right")
            return
        self._end_chord()  # from here on the player makes the whole chord
        if not self._missing():
            self._right("Right")

    def _wanted_keys(self) -> dict[int, str]:
        """Pitch class and name of the keys to press now, the root first."""
        keys = tones(self.wanted)
        return keys if self.step == CHORDS else dict(list(keys.items())[:1])

    def _missing(self) -> list[str]:
        held = {note % 12 for note in self.held}
        return [name for pc, name in self._wanted_keys().items() if pc not in held]

    def _wrong(self, feedback: str) -> None:
        self.clean, self.missed = False, True
        self.feedback = feedback

    def _right(self, note: str) -> None:
        self.notes.append("Found it" if self.missed else note)
        self.missed = False
        self.feedback = ""
        if len(self.notes) == len(self.song.round):
            self._end_round()

    def _end_round(self) -> None:
        if not self.clean:
            self.feedback = "You reached the end. Play it once more to make it stick."
        else:
            self.done.add((self.song.title, self.step))
            if self.step == CHORDS:
                self.feedback = f"You can play {self.song.title}! Pad 8 brings the next song."
            else:
                self.step += 1
                self.feedback = "A whole round right! On to the next step."
                self._stop_beat()
        self._start_round()

    # Sound

    def _ring(self, chord: Chord, strength: int) -> None:
        notes = music.voicing(chord.pitch_classes(), [])
        self.sound.chord_on(notes, STRUM_MS, strength)
        self.ringing = chord

    def _end_chord(self) -> None:
        if self.ringing:
            self.sound.chord_off()
        self.ringing = None

    def _stop_beat(self) -> None:
        if self.beat_from is not None:
            self.sound.beat_stop()
        self.beat_from = None

    def _turn_tempo(self, position: int, now: float) -> None:
        old, dial = self.bpm, self.dials[2]
        dial.value = dial.follow(position)
        if self.beat_from is not None:
            # As many beats have passed as before, however fast the next ones are.
            self.beat_from = now - (now - self.beat_from) * old / self.bpm
            self.sound.beat_change(PATTERN, self.bpm)

    # State

    @property
    def bpm(self) -> int:
        return self.dials[2].number

    def _where(self) -> str:
        return f"{self.wanted.name}, pad {self.song.chords.index(self.wanted) + 1}"

    def pads(self) -> dict[int, PadState]:
        pads = {number: PadState("off", "", "") for number in range(1, 17)}
        for number, chord in enumerate(self.song.chords, start=1):
            home = chord.name == self.song.key
            role = "Home" if home else "Minor" if chord.minor else "Major"
            colour = {"Home": "magenta", "Minor": "cyan", "Major": "yellow"}[role]
            if chord == self.ringing:
                colour = "white"
            now = self.step in (PADS, BEAT) and chord == self.wanted
            pads[number] = PadState(colour, "Press now" if now else role, chord.name, now)
        pads[7] = PadState("blue", "Song", f"← {self._neighbour(-1).title}")
        pads[8] = PadState("blue", "Song", f"{self._neighbour(1).title} →")
        for step, name in enumerate(STEPS):
            done = (self.song.title, step) in self.done
            colour = "white" if step == self.step else "green" if done else "yellow"
            pads[9 + step] = PadState(colour, "Step", f"✓ {name}" if done else name)
        if self.ringing or self.beat_from is not None:
            pads[PAD_STOP] = PadState("red", "", "Stop")
        return pads

    def view(self) -> dict[str, object]:
        say, hint = self._words()
        place = len(self.notes)
        return {
            "song": {"title": self.song.title, "artist": self.song.artist, "key": self.song.key},
            "steps": [self._step_view(step) for step in range(len(STEPS))],
            "chords": [
                {
                    "name": chord.name,
                    "state": "done" if i < place else "now" if i == place else "later",
                    "note": self.notes[i] if i < place else "Play this now" if i == place else "",
                }
                for i, chord in enumerate(self.song.round)
            ],
            "say": say,
            "hint": hint,
            "feedback": self.feedback,
            "keys": self._keys(),
            "dials": self.dial_view(),
        }

    def _step_view(self, step: int) -> dict[str, str]:
        state = "Done" if (self.song.title, step) in self.done else "Not yet"
        return {"name": STEPS[step], "state": "You are here" if step == self.step else state}

    def _words(self) -> tuple[str, str]:
        """What to do now, and some help with it."""
        names = list(self._wanted_keys().values())
        if self.step == PADS:
            return f"Press {self._where()}", "It blinks. Take your time, the song waits for you."
        if self.step == BEAT:
            if self.beat_from is None:
                return f"Press {self._where()}", "The drums start with you."
            count = " ".join(str(n + 1) for n in range(self.song.beats))
            return (
                f"Press {self._where()}, on the next 1",
                f"Count {count} with the drums. If you miss it, take the 1 after that.",
            )
        if self.step == ROOT:
            return f"Play {names[0]} on the keys", (
                "The root is the note a chord is named after. "
                f"Any {names[0]} will do. The other keys are silent."
            )
        missing = self._missing()
        hint = "Hold all three. Any octave will do, and the other keys are silent."
        if missing and len(missing) < len(names):
            hint = f"You hold {listed([n for n in names if n not in missing])}. "
            hint += f"Add {listed(missing)}."
        elif not missing:
            hint = "The same chord again. Lift your fingers and play it once more."
        return f"Play {listed(names)} together", hint

    def _keys(self) -> list[dict[str, object]]:
        """The keys to press, or with the pads, the notes of the chord that rings."""
        kind, names = "press", self._wanted_keys()
        if self.step in (PADS, BEAT):
            kind, names = "sounds", tones(self.ringing) if self.ringing else {}
        lit: dict[int, str] = {}
        for pc, name in names.items():  # upwards from the root, each once
            lit[pc if not lit or pc > min(lit) else pc + 12] = name
        return [
            {
                "kind": kind if i in lit else "silent",
                "name": lit.get(i, ""),
                "held": self.lowest_key + i in self.held,
            }
            for i in range(KEY_COUNT)
        ]

    def dial_view(self) -> list[dict[str, object]]:
        return [
            {
                "number": number,
                "label": dial.label,
                "value": dial.value,
                "text": f"{dial.number} BPM" if number == 2 else f"{dial.number}%",
            }
            for number, dial in self.dials.items()
        ]
