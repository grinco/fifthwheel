"""The view Tracks, which lies over Jam: drums, bass, chords and a loop, one on another. Pure logic."""

from . import music
from .beats import BAR
from .device import DialAt, Event, Pad
from .dial import Dial
from .jam import MENU_REPEAT, Jam
from .loop import MOST_LAYERS, Loop, State
from .memory import QUIET, Saved, is_number
from .modes import Mode
from .pads import PadState
from .parts import SONG, Part
from .voice import Voice

DRUMS, BASS, REPEAT, LOOP, VOICE, PART, UNDO = 9, 10, 11, 12, 13, 15, 16
HOLD_SECONDS = 0.5  # a press that lasts longer is no longer a tap
CLEAR_SECONDS = 2.0
COLOURS = {State.EMPTY: "cyan", State.CLOSING: "white", State.PLAYING: "white"}  # the rest: red


class Tracks:
    name = "Tracks"
    menu_pad = 1  # the one of Jam, so that it goes to Tracks and back

    def __init__(self, jam: Jam, voice: Voice | None = None) -> None:
        self.jam = jam
        self.voice = voice  # None on a Mac
        self.dials = {6: Dial("Bass", 0.5, 0, 200), 7: Dial("Loop", 0.8)}
        if voice:
            self.dials[8] = Dial("Voice", 0.7)
        self._undo_since: float | None = None  # when pad 16 went down
        self._undoes: Loop | None = None  # the loop it is for. The part may change meanwhile
        self._left = 0  # seconds until it clears, once the pad is held
        self._part_since: float | None = None  # when pad 15 went down
        for number in self.dials:
            self._apply(number)

    def fits(self, mode: Mode) -> bool:
        return mode is self.jam

    def handle(self, event: Event, now: float) -> bool:
        jam = self.jam
        jam.keep_up()
        match event:
            case Pad(9, True):
                jam.choose_drums(not jam.drums)
            case Pad(10, True):
                jam.toggle_bass()
            case Pad(11, True):
                jam.toggle_repeat()
            case Pad(12, True):
                self._press_loop()
            case Pad(16, True):
                self._undo_since, self._undoes = now, jam.loop
            case Pad(15, True) if jam.parts.place is not None:
                jam.leave_song()
            case Pad(15, True):
                self._part_since = now
            case Pad(15, False):
                since, self._part_since = self._part_since, None
                if since is not None and now - since < HOLD_SECONDS:
                    jam.turn_part()
            case Pad(16, False):
                self._let_go(now)
            case Pad(13, down) if self.voice:
                self.voice.pad(down, now)
            case Pad(9 | 10 | 11 | 12 | 13):
                pass
            case DialAt(number, position) if number in self.dials:
                dial = self.dials[number]
                dial.value = dial.follow(position)
                self._apply(number)
            case DialAt(8):
                pass
            case _:
                return False
        return True

    def tick(self, now: float) -> bool:
        """Counts while pad 15 or 16 is held, and acts when the time is up."""
        if self._part_since is not None and now - self._part_since >= HOLD_SECONDS:
            self._part_since = None
            self.jam.play_song()
            return True
        if self._undoes is not self.jam.loop:
            self._undo_since, self._left = None, 0
        if self._undo_since is None or not (self.jam.loop.can_undo or self._sung):
            return False
        before, held = self._left, now - self._undo_since
        self._left = 0 if held < HOLD_SECONDS else 2 if held < CLEAR_SECONDS / 2 else 1
        if held >= CLEAR_SECONDS:
            self._undo_since, self._left = None, 0
            self.jam.loop.clear(self.jam.place)
            if self.voice:
                self.voice.clear()
            self.jam.play_loop(removed=True)
        return self._left != before

    def close(self) -> None:
        self._part_since = self._undo_since = None
        self._left = 0
        for dial in self.dials.values():
            dial.position = None

    def _press_loop(self) -> None:
        jam = self.jam
        if jam.loop.full:
            return
        if jam.playing:
            jam.loop.press(jam.place)
        else:
            jam.start_beat(count_in=BAR)
            jam.loop.press(-1)  # it waits for the bar after the clicks
        jam.play_loop()

    def _let_go(self, now: float) -> None:
        since, self._undo_since, self._left = self._undo_since, None, 0
        same = self._undoes is self.jam.loop
        if since is not None and same and now - since < HOLD_SECONDS:
            if self.voice:
                self.voice.bring_back()
            self.jam.loop.undo(self.jam.place)
            self.jam.play_loop(removed=True)

    def _apply(self, number: int) -> None:
        dial = self.dials[number]
        self.jam.sound.level(dial.label.lower(), dial.value)

    # Between two starts

    def settings(self) -> dict[str, object]:
        """The two volumes. The loop itself is not kept."""
        return {dial.label: dial.value for dial in self.dials.values()}

    def restore(self, saved: Saved) -> None:
        for number, dial in self.dials.items():
            value = saved.get(dial.label, lambda value: is_number(value, 0, 1), dial.value)
            dial.value = max(QUIET, value)
            self._apply(number)

    # State

    @property
    def _sung(self) -> bool:
        """Whether there is a voice that pad 16 clears: one of this part."""
        return self.voice is not None and self.voice.is_here

    def pads(self) -> dict[int, PadState]:
        jam, loop = self.jam, self.jam.loop
        state = loop.state
        return {
            DRUMS: switch("Drums", jam.drums),
            BASS: switch("Bass", jam.bass),
            REPEAT: jam.menu_pads()[MENU_REPEAT],
            LOOP: PadState(
                "cyan" if self._silent else COLOURS.get(state, "red"), "Loop", self._loop_card(),
                blink=loop.waits,
            ),
            VOICE: self.voice.pad_state() if self.voice else PadState("off", "Not here yet", "No voice yet"),
            PART: self._part_card(),
            UNDO: self._undo_card(),
        }  # fmt: skip

    def _part_card(self) -> PadState:
        parts = self.jam.parts
        if parts.place is not None:
            words = f"Song: {parts.now.name.lower()}" if parts.place >= 0 else "Song: waiting"
            return PadState("white", "Leave the song", words, blink=parts.place < 0)
        if parts.change is not None:
            return PadState("white", "Part", f"{parts.other.name}: waiting", blink=True)
        colour = "cyan" if parts.now is parts.verse else "white"
        return PadState(colour, "Hold: the song", parts.now.name)

    @property
    def _silent(self) -> bool:
        return not self.jam.playing and bool(self.jam.loop.layers)

    def _loop_card(self) -> str:
        if self.jam.loop.full:
            return f"Full: undo with pad {UNDO}"
        return "Loop: silent" if self._silent else self.jam.loop.words

    def _undo_card(self) -> PadState:
        loop = self.jam.loop
        if self._left:
            what = (
                "loop and voice"
                if loop.can_undo and self._sung
                else "voice"
                if self._sung
                else "loop"
            )
            return PadState("red", "Clear", f"Clear {what} in {self._left}")
        if loop.can_bring_back:
            return PadState("cyan", "Loop", "Bring back")
        if loop.can_undo:
            layer = min(MOST_LAYERS, len(loop.layers) + (loop.state is State.LAYER))
            return PadState("cyan", "Loop", f"Undo layer {layer}" if layer > 1 else "Undo loop")
        if self.voice and self.voice.can_bring_back:
            return PadState("cyan", "Voice", "Bring back")
        return PadState("off", "Loop", "Hold: clear voice" if self._sung else "Nothing to undo")

    def view(self) -> dict[str, object]:
        jam, loop = self.jam, self.jam.loop
        on = "playing" if jam.playing else "waiting for the beat"
        chords = "repeating" if jam.repeat.on else "from pads 1 to 6"
        layers = f"{len(loop.layers)} layer{'' if len(loop.layers) == 1 else 's'}"
        size = f"{layers}, {loop.bars} bar{'' if loop.bars == 1 else 's'}" if loop.layers else ""
        return {
            "song": f"{music.name(jam.tonic)}, {jam.style.name}, {jam.bpm} BPM",
            "chord": jam.ringing.name if jam.ringing else "",
            "tracks": [
                {"pad": DRUMS, "name": "Drums", "state": on if jam.drums else "off"},
                {"pad": BASS, "name": "Bass", "state": self._bass_words()},
                {"pad": REPEAT, "name": "Chords", "state": chords},
                {"pad": LOOP, "name": "Loop", "state": self._loop_card().removeprefix("Loop: ")},
                *self._voice_track(),
            ],
            "part": jam.part_words() or "Hold pad 15: a whole song",
            "parts": self._parts_view(),
            "loop": {
                "size": size,
                "bars": loop.shown_bars,
                "bar": loop.bar(jam.place) if jam.playing and not loop.waits else 0,
                "notes": loop.drawing(),
            },
            "next": self._next(),
            "keys": jam.view()["keys"],
            "dials": self._dial_view(),
        }

    def _voice_track(self) -> list[dict[str, object]]:
        if not self.voice:
            return []
        state = self.voice.pad_state().label.removeprefix("Voice: ")
        return [{"pad": VOICE, "name": "Voice", "state": state}]

    def _parts_view(self) -> list[dict[str, str]]:
        """All parts of the song while it plays, and else the two there are."""
        parts = self.jam.parts
        if parts.place is None:
            coming = parts.next if parts.change is not None else None
            return [
                {
                    "name": part.name,
                    "state": "now" if part is parts.now else "next" if part is coming else "",
                    "about": self._about(part),
                }
                for part in parts.both
            ]
        over = parts.ending(self.jam.place)
        view = []
        for i, name in enumerate(SONG):
            state = "done" if i < parts.place + over else "now" if i == parts.place else ""
            state = "next" if i == parts.place + 1 and not over else state
            view.append({"name": name, "state": state, "about": ""})
        return view

    def _about(self, part: Part) -> str:
        chords = [chord.name for chord in self.jam.chords()]
        words = [" ".join(chords[pad - 1] for pad in part.pads(self.jam.style.name))]
        if part is self.jam.parts.now and part.repeat.round is None:
            words = ["Chords from pads 1 to 6"]
        words.append("busier beat" if part.busier else "simple beat")
        if layers := len(part.loop.layers):
            words.append(f"{layers} layer{'' if layers == 1 else 's'}")
        return ", ".join(words)

    def _bass_words(self) -> str:
        if not self.jam.bass:
            return "off"
        if not self.jam.playing:
            return "waiting for the beat"
        return "playing" if self.jam.ringing else "waiting for a chord"

    def _next(self) -> str:
        """What the player can do now."""
        if self.voice and (first := self.voice.next()):
            return first
        loop = self.jam.loop
        if self._silent:
            return "Press pad 14 to hear the loop."
        if loop.full:
            return f"{MOST_LAYERS} layers are the most. Pad 16 takes the last one away."
        match loop.state:
            case State.EMPTY if self.jam.playing:
                return "Press pad 12, then play the keys from the next bar on. They become a loop."
            case State.EMPTY:
                return "Press pad 12. After four clicks, play the keys. They become a loop."
            case State.WAITING:
                return "Get ready. Play the keys when the next bar begins."
            case State.RECORDING:
                return "Play the keys. In the last bar of your tune, press pad 12."
            case State.CLOSING:
                return f"The loop begins after bar {loop.bars}."
            case State.LAYER_WAITING:
                return "Get ready. Play over the loop when the next bar begins."
            case State.LAYER:
                return (
                    "Play over the loop. It all comes round again. Press pad 12 when you are done."
                )
        return "Press pad 12 to play more on top. Hold pad 16 for 2 seconds to clear the loop."

    def _dial_view(self) -> list[dict[str, object]]:
        view: list[dict[str, object]] = [
            {"number": number, "label": dial.label, "value": dial.value, "text": f"{dial.number}%"}
            for number, dial in self.dials.items()
        ]
        return (
            view
            if self.voice
            else [*view, {"number": 8, "label": "Free", "value": 0.0, "text": "Not used"}]
        )


def switch(name: str, on: bool) -> PadState:
    return PadState("white" if on else "cyan", "Track", f"{name}: {'on' if on else 'off'}")
