"""Lessons mode: songs, from one-finger pads to real chords. Pure logic, like Jam.

The song always waits for the player. A round with every chord right leads to the next step.
"""

import math
from pathlib import Path

from . import bass, music, own_songs
from .beats import BAR, LEAD_SECONDS, LESSONS_BEAT, pattern_number
from .device import DialAt, Event, Key, Pad
from .dial import Dial
from .jam import KEY_COUNT, Sound, loudness
from .memory import Saved, is_number
from .music import Chord
from .pads import PadState
from .songs import SONGS, Song

STEPS = ("Pads", "Beat", "Root", "Chords")
PADS, BEAT, ROOT, CHORDS = range(4)
PAD_LISTEN = 13
PAD_STOP = 14  # where Jam stops its beat
PAD_PRACTICE, PAD_BASS = 15, 16
PRACTICE_BEAT = pattern_number("Rock", 0, False)  # plain, and it has a bass line
VOLUMES = (3, 4, 5)
STRUM_MS = 20
ON_BEAT = 0.35  # of a beat, early or late: 0.3 s at 70 BPM
DRIFT_SECONDS = 0.03  # the count may be this far from the drums; the sound comes in blocks
LISTEN_HIT = 50  # how hard Listen plays its chords
END_EARLY = 0.1  # of a beat, so that the drums do not begin another bar


def listed(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def tones(chord: Chord) -> dict[int, str]:
    """Pitch class and name of each note, the root first. A power chord has no third."""
    third = [] if chord.kind == "5" else [chord.root + (-3 if chord.minor else 4)]
    seventh = {"7": [chord.root - 2], "m7": [chord.root - 2], "maj7": [chord.root + 5]}
    notes = [chord.root, *third, chord.root + 1, *seventh.get(chord.kind, [])]
    return {music.pitch_class(n): music.name(n) for n in notes}


class Lessons:
    name = "Lessons"

    def __init__(self, sound: Sound, dials: dict[int, Dial], own: Path | None = None) -> None:
        """`dials` are Jam's. Lessons shares its volumes, so they are the same in both modes.

        `own` is the file with the player's own songs.
        """
        self.sound = sound
        self.own = own
        self.songs, self.mistakes = self._read_songs()
        self.song = self.songs[0]
        self.step = PADS
        self.done: set[tuple[str, str, str]] = set()  # name of the song, and step
        self.dials = {2: Dial("Tempo", 0, 40, 160)} | {n: dials[n] for n in VOLUMES}
        self.dials[2].set(self.song.bpm)
        self.ringing: Chord | None = None
        self.held: set[int] = set()  # keys that sound
        self.lowest_key = 48  # moves with the octave buttons, as in Jam
        self.beat_from: float | None = None  # when the first bar starts, after the count-in
        self.half = 0  # half beats since then, as shown; below 0 is the count-in
        self.last_change = -1  # the newest chord change that was played, counted from there
        self.listening = False  # the song plays itself
        self.practising = False  # drums and bass go round, and the player plays the chords
        self.bass = True  # of Practice; off when somebody plays a real one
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
            case Pad(number, True) if number == PAD_LISTEN:
                self._listen(now)
            case Pad(number, True) if number == PAD_PRACTICE:
                self._practise(now)
            case Pad(number, True) if number == PAD_BASS:
                self.bass = not self.bass
            case Key(note, velocity):
                self._press_key(note, velocity)
            case DialAt(2, position):
                self._turn_tempo(position, now)
            case DialAt(number, position) if number in VOLUMES:
                dial = self.dials[number]
                dial.value = dial.follow(position)
                self.sound.level(dial.label.lower(), dial.value)

    def _read_songs(self) -> tuple[list[Song], list[str]]:
        """The built-in songs and then the player's own, and the mistakes in those."""
        own, mistakes = own_songs.load(self.own) if self.own else ([], [])
        return [*SONGS, *own], mistakes

    def start(self) -> None:
        """Reads the player's songs again. Nothing sounds yet, so no song changes under the hands."""
        self.songs, self.mistakes = self._read_songs()
        if self.song in self.songs:
            return
        names = [song.name for song in self.songs]
        self.song = self.songs[names.index(self.song.name) if self.song.name in names else 0]
        self.dials[2].set(self.song.bpm)
        self._go(PADS)

    def stop(self) -> None:
        """The song, the step and what is done stay."""
        self.stop_playing()
        self.forget_dials()

    def stop_playing(self) -> None:
        """Ends every sound and the round."""
        self._go(self.step)
        self.sound.silence()
        self.held.clear()

    def forget_dials(self) -> None:
        """They may be turned while Lessons does not see it."""
        for number in (2, *VOLUMES):
            self.dials[number].position = None

    def _change_song(self, step: int) -> None:
        self.song = self._neighbour(step)
        self.dials[2].set(self.song.bpm)
        self._go(PADS)

    def _neighbour(self, step: int) -> Song:
        return self.songs[(self.songs.index(self.song) + step) % len(self.songs)]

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
        """The chord to play now or next."""
        if self.practising:
            return self._chord_of(self._next_change()[0])
        return self.song.round[len(self.notes)]

    def _chord_of(self, change: int) -> Chord:
        """The song goes round and round."""
        return self.song.round[change % len(self.song.round)]

    # Counting

    def _count_in(self, now: float) -> None:
        self.sound.beat_start(self._beat, self.bpm, BAR)
        self.beat_from = now + LEAD_SECONDS + BAR * 60 / self.bpm
        self.half, self.last_change = -2 * BAR, -1

    def _place(self, now: float) -> float:
        """Beats since the first bar began."""
        assert self.beat_from is not None
        return (now - self.beat_from) * self.bpm / 60

    @property
    def due(self) -> float:
        """When `tick` has something new to show. Never, if nothing counts."""
        if self.beat_from is None:
            return math.inf
        return self.beat_from + (self.half + 1) * 30 / self.bpm

    def tick(self, now: float) -> bool:
        """Follows the drums. True when a half beat has passed."""
        if self.beat_from is None:
            return False
        heard = self.sound.beat_place()
        if heard is not None and abs(self._place(now) - heard) * 60 / self.bpm > DRIFT_SECONDS:
            self.beat_from = now - heard * 60 / self.bpm
        place = self._place(now)
        if self.listening:
            if place >= len(self.song.round) * self.song.beats - END_EARLY:
                self._go(self.step)
                self.feedback = "That was the round. Now it is your turn."
                return True
            change = math.floor(place / self.song.beats)
            if change > self.last_change:
                self._ring(self.song.round[change], loudness(LISTEN_HIT))
                self.last_change = change
        before, self.half = self.half, max(-2 * BAR, math.floor(place * 2))
        return self.half != before

    def _listen(self, now: float) -> None:
        """Plays one round for the player, or ends that. It is no attempt."""
        was = self.listening
        self._go(self.step)
        if not was:
            self._count_in(now)
            self.listening = True

    def _practise(self, now: float) -> None:
        """Drums and bass play the song until this is pressed again. Nothing is right or wrong."""
        was = self.practising
        self._go(self.step)
        if not was:
            self.practising = True
            self.sound.bass_song(
                lambda beat: self._voiced(beat // self.song.beats) if self.bass else []
            )
            self._count_in(now)

    def _voiced(self, change: int) -> list[int]:
        return music.voicing(self._chord_of(change).pitch_classes(), [])

    @property
    def _beat(self) -> int:
        return PRACTICE_BEAT if self.practising else LESSONS_BEAT

    def _next_change(self) -> tuple[int, int]:
        """The change to play next, and how many beats are left; 0 is now, for half a beat."""
        beat = self.half // 2
        change = max(0, math.ceil(self.half / 2 / self.song.beats))
        if not (
            self.listening or self.practising
        ):  # one already played, maybe a little early, is not wanted again
            change = max(change, self.last_change + 1)
        return change, change * self.song.beats - beat

    # Playing

    def _press_chord(self, number: int, velocity: int, now: float) -> None:
        chord = self.song.chords[number - 1]
        if self.listening:
            self._go(self.step)
            return
        if self.practising:
            self._ring(chord, loudness(velocity))
            return
        if self.step == BEAT and self.beat_from is None and chord == self.wanted:
            self._go(BEAT)
            self._count_in(now)
            return
        self._ring(chord, loudness(velocity))
        if self.step not in (PADS, BEAT):
            return  # only to hear it
        if self.step == BEAT:
            if self.beat_from is None:
                return
            if self._place(now) < -ON_BEAT:
                self.feedback = "Not yet. Wait for the 1 after the 4 clicks."
                return
        if chord != self.wanted:
            self._wrong(f"That was {chord.name}. Now find {self._where()}.")
        elif self.step == PADS:
            self._right("Right")
        else:
            self._right(self._timing(now))

    def _timing(self, now: float) -> str:
        """Compares a press with the nearest chord change that was not played yet."""
        changes = self._place(now) / self.song.beats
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
        elif self.listening:
            self._go(self.step)
        elif self.practising:
            self.held.add(note)
            self.sound.key_on(note, velocity)
        elif self.step in (ROOT, CHORDS):
            if note % 12 in self._wanted_keys():
                self.held.add(note)
                self.sound.key_on(note, velocity)
                self._key_sounds()
            else:
                keys = listed(list(self._wanted_keys().values()))
                self._wrong(f"Not that key. Look for {keys}.")

    def _place_in_song(self) -> int:
        """The chord change that the drums are at. The first one also during the count-in."""
        return max(0, self.half // 2 // self.song.beats)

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
        return keys if self.practising or self.step == CHORDS else dict(list(keys.items())[:1])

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
            self.done.add((*self.song.name, STEPS[self.step]))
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
        self.beat_from, self.listening, self.practising = None, False, False

    def _turn_tempo(self, position: int, now: float) -> None:
        old, dial = self.bpm, self.dials[2]
        dial.value = dial.follow(position)
        if self.beat_from is not None:
            # As many beats have passed as before, however fast the next ones are.
            self.beat_from = now - (now - self.beat_from) * old / self.bpm
            self.sound.beat_change(self._beat, self.bpm)

    # Between two starts

    def settings(self) -> dict[str, object]:
        """What the next start brings back. A song goes by title and artist, not by its place."""
        return {
            "song": list(self.song.name),
            "step": STEPS[self.step],
            "bass": self.bass,
            "tempo": None if self.bpm == self.song.bpm else self.bpm,
            "done": [list(done) for done in sorted(self.done)],
        }

    def restore(self, saved: Saved) -> None:
        """For the start, while nothing plays. What is missing or wrong stays as it is."""
        done = saved.get("done", lambda value: isinstance(value, list), [])
        right = [d for d in done if isinstance(d, list) and [type(x) for x in d] == [str] * 3]
        if len(right) < len(done):
            saved.wrong.append("done")
        # Also of songs that are not here now: they may come back.
        self.done = {(title, artist, step) for title, artist, step in right}

        self.bass = saved.get("bass", lambda value: isinstance(value, bool), self.bass)
        songs = {song.name: song for song in self.songs}
        name = saved.get("song", lambda value: value in [list(key) for key in songs])
        if name is None:
            return  # the step and the tempo belong to that song
        self.song = songs[tuple(name)]
        self.step = STEPS.index(saved.get("step", STEPS.__contains__, STEPS[PADS]))
        dial = self.dials[2]
        bpm = saved.get("tempo", lambda bpm: bpm is None or is_number(bpm, dial.low, dial.high))
        dial.set(self.song.bpm if bpm is None else bpm)
        self._start_round()

    # State

    @property
    def bpm(self) -> int:
        return self.dials[2].number

    def _where(self) -> str:
        return f"{self.wanted.name}, pad {self.song.chords.index(self.wanted) + 1}"

    def pads(self) -> dict[int, PadState]:
        pads = {number: PadState("off", "", "") for number in range(1, 17)}
        counting = self.beat_from is not None
        for number, chord in enumerate(self.song.chords, start=1):
            role = "Minor" if chord.minor else "Power" if chord.kind == "5" else "Major"
            if chord.root == self.song.home:
                role = "Home"
            colour = {"Home": "magenta", "Minor": "cyan"}.get(role, "yellow")
            if chord == self.ringing:
                colour = "white"
            by_pad = self.step in (PADS, BEAT) or self.practising
            press = by_pad and not self.listening and chord == self.wanted
            if press and counting:  # flashes with the drums: lit on the beat, dark after it
                left = self._next_change()[1]
                role = f"In {left}" if left else "Press now"
                colour = "off" if self.half % 2 else colour
            elif press:
                role = "Start" if self.step == BEAT else "Press now"
            pads[number] = PadState(colour, role, chord.name, press and not counting)
        pads[7] = PadState("blue", "Song", f"← {self._ticked(self._neighbour(-1))}")
        pads[8] = PadState("blue", "Song", f"{self._ticked(self._neighbour(1))} →")
        for step, name in enumerate(STEPS):
            done = self._is_done(self.song, step)
            colour = "white" if step == self.step else "green" if done else "yellow"
            pads[9 + step] = PadState(colour, "Step", f"✓ {name}" if done else name)
        pads[PAD_LISTEN] = PadState("white" if self.listening else "blue", "", "Listen")
        pads[PAD_PRACTICE] = PadState("white" if self.practising else "blue", "", "Practice")
        pads[PAD_BASS] = PadState(
            "white" if self.bass else "cyan", "Practice", f"Bass: {'on' if self.bass else 'off'}"
        )
        if self.ringing or counting:
            pads[PAD_STOP] = PadState("red", "", "Stop")
        return pads

    def view(self) -> dict[str, object]:
        say, hint = self._words()
        number = self.songs.index(self.song) + 1
        place, notes, now = len(self.notes), self.notes, "Play this now"
        if self.listening:
            place = max(0, self.last_change)
            notes = [""] * place
        if self.practising:
            place = self._place_in_song() % len(self.song.round)
            notes = [""] * place
        if self.beat_from is not None:
            left = self._next_change()[1]
            now = "You hear this" if self.ringing else "Next"
            if self.practising:
                now = "The bass is here" if self.half >= 0 else "Starts here"
            elif not self.listening:
                now = f"In {left}" if left else "Play this now"
        elif self.step == BEAT:
            now = "Start with this"
        return {
            "song": {
                "title": self.song.title,
                "artist": self.song.artist,
                "key": self.song.key,
                "place": f"{number} of {len(self.songs)}"
                + (", your own" if number > len(SONGS) else ""),
                "finished": self._finished(self.song),
            },
            "mistakes": self.mistakes,
            "steps": [self._step_view(step) for step in range(len(STEPS))],
            "chords": [
                {
                    "name": chord.name,
                    "state": "done" if i < place else "now" if i == place else "later",
                    "note": notes[i] if i < place else now if i == place else "",
                }
                for i, chord in enumerate(self.song.round)
            ],
            "say": say,
            "hint": hint,
            "feedback": self.feedback,
            "count": self._count_view(),
            "keys": self._keys(),
            "practising": self.practising,
            "stand": self._stand(place),
            "dials": self.dial_view(),
        }

    def _count_view(self) -> dict[str, object] | None:
        """The beat of this chord, or of the count-in, and how many are left to the next one."""
        if self.beat_from is None:
            return None
        beat, beats = self.half // 2, self.song.beats
        change, left = self._next_change()
        chord = self.wanted.name
        if self.listening:
            chord = self.song.round[change].name if change < len(self.song.round) else "End"
        return {
            "beat": (beat + BAR if beat < 0 else beat % beats) + 1,
            "beats": BAR if beat < 0 else beats,
            "label": "Count in" if beat < 0 else "Beats of this chord",
            "next": chord,
            "left": left,
        }

    def _stand(self, place: int) -> dict[str, object]:
        """The chord at this place of the round for a guitar and a bass, and what comes after it."""
        song, counting = self.song, self.beat_from is not None
        goes_on = counting and (self.practising or self.listening)
        plays = goes_on and self.half >= 0
        now, then = song.round[place], self._chord_of(place + 1)
        change = self._place_in_song()
        after = f"Then {then.name}"
        own_bass = "" if not self.practising else "With bass, " if self.bass else "Without bass, "
        if goes_on and not plays:
            after = f"Starts in {-(self.half // 2)}"
        elif plays:
            after += f" in {(change + 1) * song.beats - self.half // 2}"
        frets, names = music.bass_shape(now)
        first = 2 * song.beats * (change if goes_on else place)
        return {
            "key": song.title,
            "style": f"Key of {song.key}",
            "beat": f"{own_bass}{self.bpm} BPM",
            "title": "Play now" if plays else "Get ready" if goes_on else "Next chord",
            "after": after,
            "chord": now.name,
            "state": "playing" if plays else "next",
            "shape": now.name,
            "frets": music.easy_shape(now),
            "capo": "No capo",
            "bass": {"frets": frets, "notes": names},
            "tab": bass.tab(
                PRACTICE_BEAT, music.voicing(now.pitch_classes(), []), first, 2 * song.beats
            ),
            "chords": [
                {
                    "name": chord.name,
                    "state": ("playing" if plays else "next") if i == place else "",
                    "mark": music.easy_shape(chord),
                }
                for i, chord in enumerate(song.round)
            ],
        }

    def _is_done(self, song: Song, step: int) -> bool:
        return (*song.name, STEPS[step]) in self.done

    def _finished(self, song: Song) -> bool:
        return all(self._is_done(song, step) for step in range(len(STEPS)))

    def _ticked(self, song: Song) -> str:
        return f"✓ {song.title}" if self._finished(song) else song.title

    def _step_view(self, step: int) -> dict[str, object]:
        done = self._is_done(self.song, step)
        state = "You are here" if step == self.step else "Done" if done else "Not yet"
        return {"name": STEPS[step], "state": state, "done": done}

    def _words(self) -> tuple[str, str]:
        """What to do now, and some help with it."""
        if self.listening:
            return "Listen to one round", "Any chord pad stops it. This is not a try."
        names = list(self._wanted_keys().values())
        if self.practising:
            return f"Play {self._where()}, or {listed(names)} on the keys", (
                "Every key sounds, and nothing is a mistake. Pad 15 ends it."
            )
        if self.step == PADS:
            hint = "It blinks. Take your time, the song waits for you."
            if not self.notes:
                hint = "It blinks. To hear the round first, press Listen, pad 13."
            return f"Press {self._where()}", hint
        if self.step == BEAT:
            if self.beat_from is None:
                return f"Press {self._where()}, to start", (
                    f"You hear 4 clicks. Then press {self.wanted.name} again, on the 1."
                )
            return f"Press {self._where()}, on “now”", "If you miss it, take the next one."
        if self.step == ROOT:
            return f"Play {names[0]} on the keys", (
                "The root is the note a chord is named after. "
                f"Any {names[0]} will do. The other keys are silent."
            )
        missing = self._missing()
        hint = {
            2: "A power chord has only two notes. Hold both.",
            3: "Hold all three.",
            4: "Hold all four.",
        }[len(names)]
        hint += " Any octave will do, and the other keys are silent."
        if missing and len(missing) < len(names):
            hint = f"You hold {listed([n for n in names if n not in missing])}. "
            hint += f"Add {listed(missing)}."
        elif not missing:
            hint = "The same chord again. Lift your fingers and play it once more."
        return f"Play {listed(names)} together", hint

    def _keys(self) -> list[dict[str, object]]:
        """The keys to press, or with the pads, the notes of the chord that rings."""
        kind, names = "press", self._wanted_keys()
        if (self.step in (PADS, BEAT) and not self.practising) or self.listening:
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
