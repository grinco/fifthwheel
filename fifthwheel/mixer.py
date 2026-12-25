"""The second row of dials, in every mode. Pure logic: device events in, wanted changes out."""

from dataclasses import dataclass, field
from typing import Protocol

from .apps import APPS, Apps
from .audio import MIC, OTHERS, SPEAKERS, Snapshot, Target
from .device import Click, DialAt, DialTurn, Event, Pad
from .dial import Dial, Press
from .pads import PadState

OWN = 16  # Fifthwheel's own sound, which Jam looks after
MIC_FLOOR = 0.05  # so that a live light never hides a silent microphone
TICK = 0.02  # of the microphone's range, for one tick of dial 9
SHOW_SECONDS = 2.0


class Own(Protocol):
    muted: bool

    def toggle_mute(self) -> None: ...


class Rule(Protocol):
    """Call mode, which knows about calls and so decides what mute means."""

    @property
    def mic(self) -> str: ...
    def toggle(self) -> None: ...


@dataclass
class Channel:
    dial: Dial
    targets: list[Target] = field(default_factory=list)
    muted: bool | None = None  # as the audio system last said; None is unknown
    wanted: bool | None = None  # asked for, and not confirmed yet


class Mixer:
    def __init__(self, own: Own, apps: Apps = APPS) -> None:
        self.own = own
        self.idle = "Idle"  # the word for a dial that has nothing to change
        labels = {MIC: "Mic", SPEAKERS: "Speakers", OTHERS: "Others"}
        labels |= {number: app.label for number, app in apps.items()}
        self.channels = {n: Channel(Dial(label, 0)) for n, label in sorted(labels.items())}
        # Changes to make, newest only: (dial, "level" or "mute") to the value.
        self.pending: dict[tuple[int, str], float | bool] = {}
        self.show_until = 0.0
        self._press = Press()  # of dial 9
        self._mics: set[str] = set()
        self._mic_muted = False
        self._mic_opening = False  # asked for, so an older "muted" may no longer be true
        self.rule: Rule | None = None  # without one, only the system microphone counts

    # Events

    def handle(self, event: Event, now: float) -> bool:
        """True when the event was for the mixer."""
        match event:
            case Click(9, True):
                self._press.down(now)
            case Click(9, False):
                if self._press.up(now):
                    self.toggle_mute(MIC)
            case Pad(number, True) if self.held:
                self._press.used()
                self.toggle_mute(number if number > 8 else number + 8)
            case DialTurn(9, ticks):
                self._press.used()
                dial = self.channels[MIC].dial
                self._turn(MIC, dial.value + ticks * TICK)
            case DialAt(number, position) if MIC < number <= OTHERS:
                self._turn(number, self.channels[number].dial.follow(position))
            case _:
                return False
        self.show_until = now + SHOW_SECONDS
        return True

    @property
    def held(self) -> bool:
        """While dial 9 is held down, the pads mute."""
        return self._press.held

    def release(self) -> None:
        """For a lost device, which will not send the release."""
        self._press.release()

    def toggle_mute(self, number: int) -> None:
        if number == OWN:
            self.own.toggle_mute()
            return
        if number == MIC and self.rule:
            self.rule.toggle()
            return
        channel = self.channels[number]
        now = channel.muted if channel.wanted is None else channel.wanted
        if number == MIC:
            self.set_mic_muted(not now)
        elif channel.targets:
            self._mute(number, not now)

    def set_mic_muted(self, muted: bool) -> None:
        """For every microphone in use. An unknown one can only be muted."""
        if not self.channels[MIC].targets:
            # Mute the default one, and any other found in use later.
            muted, self._mics = True, set()
        if muted:
            self._mic_muted = True
        else:
            self._mic_opening = True
        self._mute(MIC, muted)

    def _mute(self, number: int, muted: bool) -> None:
        self.channels[number].wanted = muted
        self.pending[number, "mute"] = muted

    def _turn(self, number: int, value: float) -> None:
        channel = self.channels[number]
        old = channel.dial.value
        value = min(1.0, max(0.0, value))
        if number == MIC and value < old:
            value = max(value, min(old, MIC_FLOOR))
        if channel.targets and value != old:
            channel.dial.value = value
            self.pending[number, "level"] = value

    # The audio system

    def update(self, snapshot: Snapshot | None) -> None:
        """Takes in what is true now, except where a newer turn or press is still pending."""
        for number, channel in self.channels.items():
            old = {target.id for target in channel.targets}
            channel.targets = snapshot[number] if snapshot else []
            if number == SPEAKERS and old and old != {t.id for t in channel.targets}:
                # A turn meant for the old device must not make the new one loud.
                self.pending.pop((number, "level"), None)
                self.pending.pop((number, "mute"), None)
            channel.muted = None
            if (number, "mute") not in self.pending:
                channel.wanted = None
            if channel.targets:
                if (number, "level") not in self.pending:
                    channel.dial.value = min(1.0, max(t.level for t in channel.targets))
                channel.muted = all(t.muted for t in channel.targets)
        self._mic_opening = self.pending.get((MIC, "mute")) is False
        self._follow_mic()

    def _follow_mic(self) -> None:
        """A microphone that comes into use while muted is muted too."""
        mic = self.channels[MIC]
        if mic.targets:
            names = {t.id for t in mic.targets}
            if (MIC, "mute") in self.pending:
                return  # a newer press decides
            if self._mic_muted and not mic.muted and names - self._mics:
                self._mute(MIC, True)
            else:
                self._mic_muted = bool(mic.muted)
            self._mics = names
        else:
            self._mics = set()  # the same one coming back counts as new

    # State

    @property
    def mic(self) -> str:
        """The system microphone, as last confirmed. Never "muted" while it is being opened."""
        muted = self.channels[MIC].muted
        if muted and self._mic_opening:
            return "unknown"
        return {True: "muted", False: "live", None: "unknown"}[muted]

    @property
    def mic_wanted(self) -> bool | None:
        """The mute asked for and not confirmed yet, or None."""
        return self.channels[MIC].wanted

    def _muted(self, number: int) -> bool | None:
        if number == OWN:
            return self.own.muted
        if number == MIC:
            mic = self.rule.mic if self.rule else self.mic
            return {"muted": True, "live": False}.get(mic)
        return self.channels[number].muted

    def pads(self) -> dict[int, PadState]:
        """The pads while dial 9 is held: both banks show the same eight channels."""
        pads = {}
        for number in range(MIC, OWN + 1):
            label = "Fifthwheel" if number == OWN else self.channels[number].dial.label
            muted = self._muted(number)
            role = "Muted" if muted else "On"
            colour = "red" if muted else "green"
            if muted is None:
                role, colour = ("Unknown", "white") if number == MIC else (self.idle, "off")
            pads[number] = pads[number - 8] = PadState(colour, role, label)
        return pads

    def dial_view(self) -> list[dict[str, object]]:
        view: list[dict[str, object]] = []
        for number, channel in self.channels.items():
            text = "Muted" if self._muted(number) else f"{channel.dial.number}%"
            if not channel.targets:
                text = "Unknown" if number == MIC else self.idle
            value = channel.dial.value if channel.targets else 0
            view.append(
                {"number": number, "label": channel.dial.label, "value": value, "text": text}
            )
        return view
