"""The sung take: when it is recorded, tuned and played, and all that ends it early.

`tick` runs with the pump and moves everything on. The rules about the microphone are in section 7
of the design, and the steps of a take in section 4.4.
"""

import logging
import math
import shutil
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from . import music
from .beats import BAR
from .effects import Effects
from .inputs import linked
from .jam import Jam
from .loop import LENGTHS
from .microphone import RATE, Microphone
from .pads import PadState
from .parts import Part as SongPart
from .tuner import SPARE_MS, Cut, Tuner, Wishes
from .tuning import CHORD, MELODY, ONE, key_notes
from .voice_sound import Part

if TYPE_CHECKING:
    from .recorder import Recorder
    from .sound import Synth

log = logging.getLogger(__name__)
HOLD_SECONDS = 0.5
MOST_BARS, MOST_SECONDS = 16, 60
OPENING_MS = 500  # an input needs a moment. With less left, the take waits for the bar after
TAIL_MS = 500  # the most that the microphone stays open after the last bar
FARTHEST = 3  # semitones. A guess that nobody judged by ear yet
CALM_SECONDS = 0.3  # a dial that still turns does not start a tuning each time
SHOW_SECONDS = 10.0  # how long the card says why a take was not kept
ROOM_SECONDS = 0.08  # the music needs this long to get softer
TOUCH_SECONDS = 0.35  # and it gets louder and softer again in this time
FOR_EVER = 1e6
LOWEST, HIGHEST = 36, 90  # MIDI notes of voices, with room on both sides


class Problem(Exception):
    """Why there can be no take: short for the card, and what to do for the page."""

    def __init__(self, short: str, text: str) -> None:
        super().__init__(text)
        self.short, self.text = short, text


class State(Enum):
    NONE = "record"
    WAITING = "waiting"
    RECORDING = "recording"
    CLOSING = "finishing"
    TUNING = "tuning"


Polish = tuple[tuple[str, float], ...]


class Want(NamedTuple):
    """All that the sound of a take depends on."""

    home: int
    style: str
    notes: tuple[str, float, int | None] | None  # None while Tuning is off
    polish: Polish  # the other effects


@dataclass
class Take:
    original: str  # the file with what was sung, which never changes
    begins: int  # the bar
    bars: int
    bpm: int
    home: int
    run: int  # which start of the beat it was sung to
    part: SongPart | None = None  # the verse or the chorus, and it is only heard there
    start: int = 0  # a beat on which it begins. The part moves it, together with its loop
    chords: list[tuple[float, set[int]]] = field(default_factory=list)  # from this second on
    melody: list[tuple[float, float, int]] = field(default_factory=list)  # from, to, and which
    sung: str = ""  # sound fonts
    finished: str = ""  # with all effects
    places: list[tuple[float, float]] = field(default_factory=list)  # where somebody sings, s
    made: Want | None = None  # for what
    waits: bool = True  # for the next round

    @property
    def period(self) -> int:
        """It comes round again after 1, 2, 4, 8 or 16 bars, like the loop."""
        return next(length for length in LENGTHS if length >= self.bars)

    @property
    def seconds(self) -> float:
        return self.period * 60 * BAR / self.bpm


def joined(places: list[tuple[float, float]], round: float) -> list[tuple[float, float]]:
    """Where somebody sings, from the first bar on, as the take goes round and round.

    When the end of the round and its beginning are one place, it is one here too, and may end in the
    next round. Otherwise the music would get louder and softer at the same time.
    """
    spare = SPARE_MS / 1000
    places = [(max(0, a - spare), min(round, b - spare)) for a, b in places if b - spare > 0]
    if not places or places[0][0] + round - places[-1][1] > TOUCH_SECONDS:
        return places
    if len(places) == 1:
        return [(0.0, FOR_EVER)]
    return [*places[1:-1], (places[-1][0], places[0][1] + round)]


class Voice:
    def __init__(
        self,
        jam: Jam,
        synth: "Synth",
        microphone: Microphone,
        effects: Effects,
        folder: Path,  # only for this, and emptied at the start and at the end
        recorder: "Recorder | None" = None,
    ) -> None:
        self.jam, self.synth, self.microphone = jam, synth, microphone
        self.effects, self.tuning, self.recorder = effects, effects.tuning, recorder
        self._makes_room = True  # the music, where somebody sings. Not with all effects off
        self.state = State.NONE  # of the new take
        self.take: Take | None = None  # the one that can be heard
        self.silent = False
        self.why: Problem | None = None  # the last take was not kept
        self._why_until = 0.0
        self._new: Take | None = None
        self._ends = 0  # the bar
        self._sung: tuple[float, float] | None = None  # from when to when, once it is complete
        self._halves = 0  # how many half beats of the loop are in its melody already
        self._asked: tuple[int, SongPart | None] | None = None  # the last bar, and its part then
        self._look_needed = 0
        self.looks = 0  # at the audio system. The app counts them
        self.everything: dict[str, object] | None = None  # what it said, for `linked`
        self._cleared: Take | None = None
        self._pressed: float | None = None
        self._tuner = Tuner()
        self._making: Want | None = None
        self._files: tuple[str, str] = "", ""
        self._want: Want | None = None
        self._want_since = 0.0
        self._plays = False
        self._stopped = -1  # which start of the beat it was stopped in
        jam.stop_voice = self.stop
        self._old: list[Path] = []
        self._count = 0
        self._folder = folder
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True, mode=0o700)

    # Pad 13

    def pad(self, down: bool, now: float) -> None:
        if not down:
            if self._pressed is not None and self.take:
                self.silent = not self.silent
            self._pressed = None
        elif self.state is State.WAITING:
            self._forget()
        elif self.state is State.RECORDING:
            self._end_take()
        elif self.state is State.NONE and self.take:
            self._pressed = now  # a tap silences it, and holding records again
        elif self.state is State.NONE:
            self._start(now)

    def _start(self, now: float) -> None:
        self.why = None
        if not self.tuning.input:
            return
        jam = self.jam
        if jam.playing:
            bar = int(max(0, self._place()) // BAR) + 1
            soon = self.synth.bar_at(bar)
            if soon is not None and soon - self._clock() < OPENING_MS:
                bar += 1
        else:
            jam.start_beat(count_in=BAR)
            bar = 0
        self._new = Take("", bar, 0, jam.bpm, jam.home, jam.runs)
        self._ends = bar + max(1, min(MOST_BARS, MOST_SECONDS * jam.bpm // (60 * BAR)))
        self._look_needed = self.looks + 2  # one that began after the press
        self.state = State.WAITING

    def stop(self) -> None:
        """At once: no microphone, and no voice until the beat starts again.

        What was sung to its end is kept, also while it is being tuned. A recording of the jam goes on.
        """
        if self.state in (State.WAITING, State.RECORDING, State.CLOSING):
            self._drop(Problem("stopped", "Everything was stopped"), time.monotonic())
        self._pressed, self._stopped = None, self.jam.runs
        self.synth.voice(None)
        self._plays = False

    def _end_take(self) -> None:
        """At the nearest bar, which may have been just before."""
        assert self._new
        nearest = round(self._place() / BAR)
        self._ends = min(self._ends, max(self._new.begins + 1, nearest))
        self.state = State.CLOSING

    def clear(self) -> None:
        """Pad 16, held."""
        if self.is_here:
            self._cleared, self.take = self.take, None
            self._tell_parts()

    def bring_back(self) -> None:
        if self.can_bring_back:
            self.take, self._cleared = self._cleared, None
            self._tell_parts()

    @property
    def is_here(self) -> bool:
        """Whether there is a take, and it is of the part that plays."""
        return self.take is not None and self.take.part is self.jam.parts.now

    @property
    def needs_look(self) -> bool:
        """At the audio system, before the take goes on."""
        return self.state is State.WAITING and self.looks < self._look_needed

    @property
    def can_bring_back(self) -> bool:
        cleared = self._cleared
        return self.take is None and cleared is not None and cleared.part is self.jam.parts.now

    def _tell_parts(self) -> None:
        """Which takes they have, to move them along."""
        for part in self.jam.parts.both:
            part.sung = [
                take for take in (self.take, self._cleared, self._new) if take and take.part is part
            ]
            here = self.take is not None and self.take.part is part
            part.sung_bars = self.take.period if self.take and here else 0

    # Time

    def tick(self, now: float, problem: Problem | None) -> bool:
        """`problem` is why no take may go on now. True when something changed."""
        before = self.shown
        if self._pressed is not None and now - self._pressed >= HOLD_SECONDS:
            self._pressed = None
            self._start(now)
        if self.why and now >= self._why_until:
            self.why = None
        try:
            if self.state in (State.WAITING, State.RECORDING, State.CLOSING):
                self._follow(problem)
        except Problem as why:
            self._drop(why, now)
        self._follow_tuner(now)
        self._play()
        self._tidy()
        return self.shown != before

    @property
    def shown(self) -> tuple[object, ...]:
        return self.pad_state(), self.words(), self.tuning.message

    def _follow(self, problem: Problem | None) -> None:
        """While the new take waits for its bar or is sung."""
        new, jam, microphone = self._new, self.jam, self.microphone
        assert new
        if self._sung:  # to its end, so nothing can end it early any more
            if microphone.knows_delay:
                self._cut(new, *self._sung)
            return
        last_bar = self._last_bar(new)
        begins, ends = self.synth.bar_at(new.begins), self.synth.bar_at(last_bar)
        if problem:
            raise problem
        if not jam.playing or jam.runs != new.run or begins is None or ends is None:
            raise Problem("beat ended", "The beat ended")
        if jam.bpm != new.bpm:
            raise Problem("tempo changed", "The tempo changed")
        if not self.tuning.input:
            raise Problem("input gone", "The input went away")
        now = self._clock()
        if not microphone.is_open:
            bar_ms = 60000 * BAR / new.bpm
            if self.looks >= self._look_needed and now >= begins - bar_ms:
                microphone.open(self.tuning.input)
                self._look_needed = self.looks + 2
        elif microphone.wrong:
            raise Problem("microphone", f"Something went wrong: {microphone.wrong}")
        elif self.looks >= self._look_needed and self.everything:
            source = linked(self.everything)
            if source != microphone.input_index and (source is not None or now >= begins):
                raise Problem("input gone", "The chosen input is not the one that was heard")
        if self.state is State.WAITING and now >= begins:
            if not microphone.is_open or not microphone.frames or not self._is_linked():
                raise Problem("no sound", "The input did not open in time. Try again")
            self.state, self._halves = State.RECORDING, 0
            new.part, new.start = jam.parts.at(BAR * new.begins), BAR * new.begins
            if not new.part:
                raise Problem("song over", "The song is over")
            self._tell_parts()
        if self.state is not State.WAITING:
            self._note_loop(new, min(now, ends) - begins)
            if now < ends:
                self._note_chord(new, (now - begins) / 1000)
        if self.state is State.RECORDING and now >= ends:
            self.state = State.CLOSING
        if self.state is State.CLOSING and now >= ends:
            self._ends = last_bar
            microphone.start_at(begins)
            last = microphone.frame_at(ends + SPARE_MS) if microphone.knows_delay else None
            if now >= ends + TAIL_MS or (last is not None and microphone.frames >= last):
                microphone.close()
                self._sung = begins, ends

    def _last_bar(self, new: Take) -> int:
        """The bar before which it ends: with its part, because another one has other chords."""
        ends = self.jam.parts.section(BAR * new.begins, 0).ends
        return self._ends if math.isinf(ends) else min(self._ends, int(ends) // BAR)

    def _is_linked(self) -> bool:
        found = linked(self.everything) if self.everything else None
        return found is not None and found == self.microphone.input_index

    def _note_chord(self, new: Take, second: float) -> None:
        ringing = self.jam.ringing
        tones = set(ringing.pitch_classes()) if ringing else set()
        if not new.chords or new.chords[-1][1] != tones:
            new.chords.append((second, tones))

    def _cut(self, new: Take, begins: float, ends: float) -> None:
        """What was sung between the two bars goes to the tuner. The microphone is closed."""
        microphone = self.microphone
        first = microphone.frame_at(begins - SPARE_MS)
        channels, self._sung = microphone.channels, None
        assert first is not None
        frames = round((ends - begins + 2 * SPARE_MS) * RATE / 1000)
        heard, first = microphone.between(first, first + frames)
        new.bars = self._ends - new.begins
        new.melody.sort()
        new.original = self._file("wav")
        self.state = State.TUNING
        self._make(new, {"channels": channels, "first": first, "frames": frames}, heard)
        log.info("The take of %d bars goes to the tuner", new.bars)

    def _note_loop(self, new: Take, ms: float) -> None:
        """What the loop plays during the take. At once, because it moves when its part is over."""
        jam, second = self.jam, 60 / new.bpm
        assert new.part
        safe = [music.pitch_class(n) for n in jam.style.scale_notes(jam.home)]
        while self._halves * second * 500 < ms:
            half = 2 * BAR * new.begins + self._halves
            for note in new.part.loop.notes(half, music.pitch_class(jam.home), safe):
                at = (self._halves + note.when) / 2 * second
                new.melody.append((at, at + note.beats * second, note.key))
            self._halves += 1

    def _drop(self, why: Problem, now: float) -> None:
        log.info("The sung take is not kept: %s", why.short)
        self._forget()
        self.why, self._why_until = why, now + SHOW_SECONDS
        self.tuning.message = f"{why.text}. The take was not kept."

    def _forget(self) -> None:
        self.microphone.forget()
        self.state, self._new, self._sung = State.NONE, None, None
        self._tell_parts()

    # Tuning

    def _wanted(self) -> Want:
        tuning, jam = self.tuning, self.jam
        note = tuning.note if tuning.choice == ONE else None
        polish = self.effects.for_voice(jam.bpm)
        if not polish["repeat"]:
            polish |= {"times": 0, "delay": 0}  # no reason to tune it again
        notes = (tuning.choice, tuning.robot, note) if tuning.on else None
        return Want(jam.home, jam.style.name, notes, tuple(sorted(polish.items())))

    def _make(self, take: Take, cut: Cut | None = None, heard: list[bytes] | None = None) -> None:
        want = self._making = self._wanted()
        self._files = self._file("sf2"), self._file("sf2")
        sung, finished = self._files
        wishes: Wishes = {
            "original": take.original, "sung": sung, "finished": finished, "by": self._by(take),
        }  # fmt: skip
        if want.polish:
            wishes["polish"] = dict(want.polish)
        if want.notes:
            wishes["spans"], wishes["robot"] = self._spans(take), self.tuning.robot
        if cut:
            wishes["cut"] = cut
        self._tuner.start(wishes, heard or [])

    def _follow_tuner(self, now: float) -> None:
        done, made = self._tuner.result()
        if done:
            self.microphone.forget()
            take = self._new or self.take
            if self._new and not (made and made["heard"]):
                nothing = Problem("heard nothing", "Nothing was heard. Check the input in Effects")
                failed = Problem("not tuned", "It could not be tuned")
                self._drop(failed if made is None else nothing, now)
            elif made and take:
                self._old += [Path(take.sung), Path(take.finished)] if take.sung else []
                (take.sung, take.finished), take.made = self._files, self._making
                take.places = joined([(a, b) for a, b in made["places"]], take.seconds)
                if self._new:
                    self._replace(take)
        wanted = self._wanted()
        if wanted != self._want:
            self._want, self._want_since = wanted, now
        take = self.take
        if not take or self.state is not State.NONE or self._tuner.busy or take.made == wanted:
            return
        if take.bpm != self.jam.bpm or self._far(take):
            return  # it is silent
        if now - self._want_since >= CALM_SECONDS:
            self._make(take)

    def _replace(self, new: Take) -> None:
        for old in (self.take, self._cleared):
            self._old += [Path(f) for f in (old.original, old.sung, old.finished)] if old else []
        self.take, self._cleared, self._new = new, None, None
        self.state, self.silent = State.NONE, False
        self._tell_parts()
        self.tuning.message = ""
        log.info("The sung take is kept")

    def _by(self, take: Take) -> int:
        """Semitones from the key it was sung in to the key of now, the shorter way."""
        return (music.pitch_class(self.jam.home) - music.pitch_class(take.home) + 6) % 12 - 6

    def _far(self, take: Take) -> bool:
        return abs(self._by(take)) > FARTHEST

    def _spans(self, take: Take) -> list[tuple[float, list[int]]]:
        """From which second on the voice may have which notes."""
        jam, by, note = self.jam, self._by(take), self.tuning.note
        key = key_notes(jam.style, jam.home)
        found = [(0.0, key)]
        match self.tuning.choice:
            case choice if choice == CHORD:
                found += [(at, {(n + by) % 12 for n in tones} or key) for at, tones in take.chords]
            case choice if choice == MELODY:
                times = sorted({t for start, end, _ in take.melody for t in (start, end)})
                for at in times:
                    tones = {(n + by) % 12 for a, b, n in take.melody if a <= at < b}
                    found.append((at, tones or key))
            case choice if choice == ONE and note is not None:
                found = [(0.0, {note % 12})]
        spare = SPARE_MS / 1000
        return [
            (at + spare if at else 0.0, [n for n in range(LOWEST, HIGHEST) if n % 12 in tones])
            for at, tones in found
        ]

    # Playing

    def _play(self) -> None:
        if self._asked and self.take:
            bar, part = self._asked
            if part is self.take.part and self.jam.parts.at(BAR * bar) is not part:
                # The change was called off just before it. The voice comes in again when it may.
                self.synth.voice(None)
                self._asked, self._plays = None, False
        plays = self._can_play()
        if self._plays and not plays:
            self.synth.voice(None)
        # Also when it does not play yet: a new beat plans its first bar at once.
        self.synth.voice(self._part, self._room)
        self._plays = plays
        if self.recorder and self.recorder.on and self.take and self.synth.voice_sounds:
            self.recorder.add_voice(Path(self.take.original))

    def _can_play(self) -> bool:
        take, jam = self.take, self.jam
        if not take or self.silent or not jam.playing or not take.made or jam.runs == self._stopped:
            return False
        singing = self.state in (State.WAITING, State.RECORDING, State.CLOSING)
        # In another key it is silent until it is moved there.
        return not singing and take.bpm == jam.bpm and take.made.home == jam.home

    def _part(self, bar: int) -> Part | None:
        """What sounds in this bar. It is asked a little before."""
        take, part = self.take, self.jam.parts.at(BAR * bar)
        self._asked = bar, part
        if not take or bar < 0 or take.part is not part or not self._can_play():
            return None
        place = (bar - take.start // BAR) % take.period
        if place >= take.bars or (take.waits and place):
            return None
        take.waits = False
        skip = place * 60000 * BAR / take.bpm + SPARE_MS - self.tuning.later_ms
        if not self.effects.all_on:
            return Part(take.sung, skip, not place)
        echo = bool(take.made and dict(take.made.polish).get("repeat"))
        rings = echo and place == take.bars - 1
        return Part(take.finished, skip, not place, rings)

    def _room(self, bar: int, fresh: bool) -> list[tuple[float, float]]:
        """Where somebody sings from this bar on, in seconds. Each place is named once."""
        take = self.take
        assert take
        before, self._makes_room = self._makes_room, self.effects.all_on
        if not self._makes_room:
            if before:
                self.synth.end_room()
            return []
        fresh = fresh or not before
        if take.places == [(0.0, FOR_EVER)]:
            return take.places if fresh else []
        length = 60 * BAR / take.bpm
        now = (bar - take.start // BAR) % take.period * length
        late = self.tuning.later_ms / 1000
        found = []
        for begins, ends in take.places:
            for around in (0, take.seconds):  # it may go on from the round before
                start, end = begins + late - around, ends + late - around
                if not around:
                    start = max(0, start)  # the round cuts off what is earlier
                if now <= start < now + length or (fresh and start < now < end - ROOM_SECONDS):
                    found.append((max(start - now, ROOM_SECONDS if start < now else 0), end - now))
        return found

    # Files

    def _file(self, kind: str) -> str:
        self._count += 1
        return str(self._folder / f"{self._count}.{kind}")

    def _tidy(self) -> None:
        """Not while a recording may still read them."""
        if self._old and not (self.recorder and self.recorder.busy):
            for file in self._old:
                file.unlink(missing_ok=True)
            self._old = []

    async def close(self) -> None:
        """For a stop of the app, after the recorder has closed."""
        self._forget()
        await self._tuner.close()  # or it could still write a file while the folder goes
        shutil.rmtree(self._folder, ignore_errors=True)

    # State

    def _clock(self) -> int:
        return self.synth.tape.clock()

    def _place(self) -> float:
        """Beats since the first bar."""
        begins = self.synth.bar_at(0)
        return (self._clock() - begins) * self.jam.bpm / 60000 if begins is not None else 0.0

    def pad_state(self) -> PadState:
        """Pad 13 of Tracks."""
        take, role = self.take, "Voice"
        if self.why:
            return PadState("yellow", "Voice: not kept", self.why.short.capitalize())
        match self.state:
            case State.WAITING:
                return PadState("red", role, "Voice: waiting", blink=True)
            case State.RECORDING:
                return PadState("red", role, "Voice: recording")
            case State.CLOSING:
                return PadState("white", role, "Voice: finishing")
            case State.TUNING:
                return PadState("yellow", role, "Voice: tuning")
        if take:
            if take.bpm != self.jam.bpm:
                return PadState("cyan", role, f"Sung at {take.bpm} BPM")
            if self._far(take):
                key = music.name(self.jam.style.tonic(take.home))
                return PadState("cyan", role, f"Sung in {key}")
            if not self.is_here and take.part and not self.silent:
                return PadState("cyan", role, f"Voice: in the {take.part.name.lower()}")
            on = not self.silent and self.jam.playing
            return PadState("white" if on else "cyan", role, f"Voice: {'on' if on else 'silent'}")
        if not self.tuning.input:
            return PadState("off", role, "Choose an input in Effects")
        return PadState("cyan", role, "Voice: record")

    def words(self) -> str:
        """For the top of every page, as long as the microphone is open or is about to be."""
        if self.microphone.is_open:
            return "Recording your voice"
        return "Your voice is next. Use headphones" if self.state is State.WAITING else ""

    def next(self) -> str:
        """What the player can do now, for Tracks."""
        if self.why:
            return f"{self.why.text}. The take was not kept."
        match self.state:
            case State.WAITING:
                return "Use headphones. Sing when the next bar begins."
            case State.RECORDING:
                if self._new and self._last_bar(self._new) < self._ends:
                    return "Sing. Your take ends with this part."
                return "Sing. Press pad 13 at the end of your last bar."
            case State.TUNING:
                return "Tuning. It plays when the round begins again."
        return ""
