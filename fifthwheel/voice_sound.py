"""Plays the sung take through the synth's sequencer, as one long note, planned with the drums."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, NamedTuple

from .tape import VOICE_KEY

if TYPE_CHECKING:
    from .sound import Player, Sequencer

VOICE = 18  # the MIDI channel. The loop has 16 and 17, and the echo of the keys 19 and 20


class Part(NamedTuple):
    """What sounds in one bar: this sound font, from this many ms into it."""

    file: str
    skip_ms: float
    begins: bool  # with this bar. Otherwise it goes on, unless it does not sound yet


Ask = Callable[[int], Part | None]  # for a bar, counted from the first bar of the drums


class VoicePlayer:
    def __init__(self, synth: Player, sequencer: Sequencer, to_synth: int) -> None:
        self._synth, self._sequencer, self._to_synth = synth, sequencer, to_synth
        self._source = sequencer.register_client("voice", lambda *_: None)
        self._ask: Ask | None = None
        self._sounds = ""  # the file

    def follow(self, ask: Ask | None) -> None:
        self._ask = ask
        if not ask:
            self.stop()

    @property
    def sounds(self) -> bool:
        return bool(self._sounds)

    def bar(self, bar: int, at: int) -> None:
        """Plans one more bar, after all the others."""
        part = self._ask(bar) if self._ask else None
        if part and part.file == self._sounds and not part.begins:
            return
        if self._sounds:  # 1 ms before, because the next note is the same one
            self._sequencer.note_off(
                at - 1, VOICE, VOICE_KEY, source=self._source, dest=self._to_synth
            )
        self._sounds = part.file if part else ""
        if part:
            self._synth.voice(VOICE, part.file, part.skip_ms)
            self._sequencer.note_on(
                at, VOICE, VOICE_KEY, 127, source=self._source, dest=self._to_synth
            )

    def stop(self) -> None:
        """Now. It comes in again with the next bar, if there is something to play."""
        self._sequencer.cancel(self._source, self._to_synth)
        if self._sounds:
            self._synth.all_notes_off(VOICE)
        self._sounds = ""
