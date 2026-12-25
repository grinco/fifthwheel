"""Plays the sung take through the synth's sequencer, as one long note, planned with the drums."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, NamedTuple

from .tape import VOICE_KEYS

if TYPE_CHECKING:
    from .sound import Player, Sequencer

VOICE = 18  # the MIDI channel. LOOP_CHANNELS and ECHO_CHANNELS are the ones around it

Places = list[tuple[float, float]]  # from when to when somebody sings, in seconds


class Part(NamedTuple):
    """What sounds in one bar: this sound font, from this many ms into it."""

    file: str
    skip_ms: float
    begins: bool  # with this bar. Otherwise it goes on, unless it does not sound yet
    rings: bool = False  # the last bar, and its echo goes on over the one after it


Ask = Callable[[int], Part | None]  # for a bar, counted from the first bar of the drums
# For the bar asked last: where somebody sings, from the bar on. True when nothing sounded before.
AskRoom = Callable[[int, bool], Places]


class VoicePlayer:
    def __init__(
        self, synth: Player, sequencer: Sequencer, to_synth: int,
        make_room: Callable[[int, Places], None], end_room: Callable[[int | None], None],
    ) -> None:  # fmt: skip
        self._synth, self._sequencer, self._to_synth = synth, sequencer, to_synth
        self._make_room, self._end_room = make_room, end_room
        self._source = sequencer.register_client("voice", lambda *_: None)
        self._ask: Ask | None = None
        self._ask_room: AskRoom | None = None
        self._part: Part | None = None  # what sounds
        self._echoes = False  # after the last bar
        self._key = VOICE_KEYS[0]  # of what sounds, or sounded last

    def follow(self, ask: Ask | None, room: AskRoom | None = None) -> None:
        self._ask, self._ask_room = ask, room
        if not ask:
            self.stop()

    @property
    def sounds(self) -> bool:
        return self._part is not None

    def bar(self, bar: int, at: int) -> None:
        """Plans one more bar, after all the others."""
        part, before = self._ask(bar) if self._ask else None, self._part
        if part and self._ask_room:
            self._make_room(at, self._ask_room(bar, before is None))
        if part and before and part.file == before.file and not part.begins:
            self._part = part
            return
        rings = before is not None and before.rings and (not part or part.begins)
        if (before and not rings) or self._echoes:
            self._off(at, self._key)
        if before and not part:  # maybe in the middle, when its part of the song is over
            self._end_room(at)
        self._part, self._echoes = part, rings and not part
        if part:
            # The synth itself ends an echo of two rounds ago, which has the same key.
            self._key = VOICE_KEYS[1 - VOICE_KEYS.index(self._key)]
            self._synth.voice(VOICE, part.file, part.skip_ms)
            self._sequencer.note_on(
                at, VOICE, self._key, 127, source=self._source, dest=self._to_synth
            )

    def _off(self, at: int, key: int) -> None:
        """1 ms before, because the next note may be the same one."""
        self._sequencer.note_off(at - 1, VOICE, key, source=self._source, dest=self._to_synth)

    def stop(self) -> None:
        """Now. It comes in again with the next bar, if there is something to play."""
        self._sequencer.cancel(self._source, self._to_synth)
        self._synth.all_notes_off(VOICE)
        if self._part or self._echoes:
            self._end_room(None)
        self._part, self._echoes = None, False
