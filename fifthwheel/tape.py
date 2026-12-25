"""Keeps what the synth is told to play, so that a recording can play the same. No sound here."""

from collections.abc import Callable, Collection
from queue import SimpleQueue

Call = tuple[str, tuple[int | float | str, ...]]  # a method of the synth, and its arguments
# How many arguments say what is set, before those that say to what. One is the channel.
NAMED_BY = {"cc": 2, "reverb": 0}
Item = tuple[int, Call | None] | None  # when, in ms, and what. No call is a sign of life


VOICE_KEYS = 60, 61  # both play a sung take as it is, see take.py


class Tape:
    def __init__(self, drums: Collection[int] = ()) -> None:
        self._drums = drums  # channels on which nothing is held: a hit ends by itself
        self.clock: Callable[[], int] = lambda: 0  # in ms, moved on by the sound card
        self._settings: dict[tuple[str | int | float, ...], Call] = {}  # the last of each kind
        self._sounding: dict[tuple[int, int], Call] = {}  # notes that are held
        # When the sung take began, which one, and on which key.
        self._voice: tuple[int, Call, int] | None = None
        self._planned: list[tuple[int, int, Call]] = []  # when, by whom, and what
        self._reader: SimpleQueue[Item] | None = None

    def done(self, name: str, *args: float | str) -> None:
        """This was just played or set."""
        now = self.settle()
        self._pass(now, (name, args))

    def plan(self, at: int, source: int, name: str, *args: float) -> None:
        """This will be played, unless it is cancelled before."""
        self._planned.append((at, source, (name, args)))

    def cancel(self, source: int) -> None:
        self.settle()
        self._planned = [plan for plan in self._planned if plan[1] != source]

    def settle(self) -> int:
        """Passes on the plans that are due by now. Call it often."""
        now = self.clock()
        due = sorted((plan for plan in self._planned if plan[0] <= now), key=lambda plan: plan[0])
        if due:
            self._planned = [plan for plan in self._planned if plan[0] > now]
        for at, _, call in due:
            self._pass(at, call)
        return now

    def start(self) -> tuple[int, list[Call], SimpleQueue[Item]]:
        """When it starts, what brings another synth to where this one is, and all that follows."""
        now = self.settle()
        self._reader = SimpleQueue()
        held = dict(self._sounding)
        if self._voice:
            # It is long, so another synth has to begin in the middle of it, and only now.
            began, (name, (channel, file, skip)), key = self._voice
            note = held[int(channel), key]
            # Another held note there is the echo of the round before. A recording leaves it out.
            held = {at: call for at, call in held.items() if at[0] != int(channel)}
            self._reader.put((now, (name, (channel, file, float(skip) + now - began))))
            self._reader.put((now, note))
            # For the next one. Not at once, or it would still change this one.
            self._reader.put((now + 1, self._settings[name, channel]))
        return now, [*self._settings.values(), *held.values()], self._reader

    @property
    def running(self) -> bool:
        return self._reader is not None

    def beat(self) -> None:
        """Lets the reader go on up to now, also when nothing is played."""
        now = self.settle()
        if self._reader:
            self._reader.put((now, None))

    def stop(self) -> None:
        if self._reader:
            self.beat()
            self._reader.put(None)
            self._reader = None

    def _end_voice(self) -> None:
        if self._voice and (int(self._voice[1][1][0]), self._voice[2]) not in self._sounding:
            self._voice = None

    def _pass(self, at: int, call: Call) -> None:
        name, args = call
        channel = int(args[0])
        if name == "noteon":
            if ("voice", channel) in self._settings:
                self._voice = at, self._settings["voice", channel], int(args[1])
            if channel not in self._drums:
                self._sounding[channel, int(args[1])] = call
        elif name == "noteoff":
            self._sounding.pop((channel, int(args[1])), None)
            self._end_voice()
        elif name == "all_notes_off":
            for held in [held for held in self._sounding if held[0] == channel]:
                del self._sounding[held]
            self._end_voice()
        else:
            self._settings[name, *args[: NAMED_BY.get(name, 1)]] = call
        if self._reader:
            self._reader.put((at, call))
