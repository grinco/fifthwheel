"""The second row of dials, in every mode. Pure logic: device events in, wanted changes out."""

from dataclasses import dataclass, field
from typing import Protocol

from .audio import MIC, OTHERS, Snapshot, Target
from .device import Click, DialAt, DialTurn, Event, Pad
from .dial import Dial
from .pads import PadState

LABELS = ("Mic", "Speakers", "Chrome", "Spotify", "Games", "Slack", "Others")
OWN = 16  # Fifthwheel's own sound, which Jam looks after
MIC_FLOOR = 0.05  # so that a live light never hides a silent microphone
TICK = 0.02  # of the microphone's range, for one tick of dial 9
TAP_SECONDS = 0.5
SHOW_SECONDS = 2.0


class Own(Protocol):
    muted: bool

    def toggle_mute(self) -> None: ...


@dataclass
class Channel:
    dial: Dial
    targets: list[Target] = field(default_factory=list)
    muted: bool | None = None  # as the audio system last said; None is unknown
    wanted: bool | None = None  # asked for, and not confirmed yet


class Mixer:
    def __init__(self, own: Own) -> None:
        self.own = own
        self.channels = {
            number: Channel(Dial(label, 0)) for number, label in enumerate(LABELS, start=MIC)
        }
        # Changes to make, newest only: (dial, "level" or "mute") to the value.
        self.pending: dict[tuple[int, str], float | bool] = {}
        self.show_until = 0.0
        self._pressed_at: float | None = None  # while dial 9 is held down
        self._only_tapped = False
        self._mics: set[str] = set()
        self._mic_muted = False

    # Events

    def handle(self, event: Event, now: float) -> bool:
        """True when the event was for the mixer."""
        match event:
            case Click(9, True):
                self._pressed_at, self._only_tapped = now, True
            case Click(9, False):
                if self._only_tapped and now - (self._pressed_at or 0) < TAP_SECONDS:
                    self.toggle_mute(MIC)
                self._pressed_at, self._only_tapped = None, False
            case Pad(number, True) if self.held:
                self._only_tapped = False
                self.toggle_mute(number if number > 8 else number + 8)
            case DialTurn(9, ticks):
                self._only_tapped = False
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
        return self._pressed_at is not None

    def release(self) -> None:
        """For a lost device, which will not send the release."""
        self._pressed_at, self._only_tapped = None, False

    def toggle_mute(self, number: int) -> None:
        if number == OWN:
            self.own.toggle_mute()
            return
        channel = self.channels[number]
        if not channel.targets and number != MIC:
            return
        if not channel.targets:  # an unknown microphone: mute it, and any other found in use
            self._mic_muted, self._mics = True, set()
            self._mute(MIC, True)
            return
        now = channel.muted if channel.wanted is None else channel.wanted
        self._mute(number, not now)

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
            channel.targets = snapshot[number] if snapshot else []
            channel.muted = None
            if (number, "mute") not in self.pending:
                channel.wanted = None
            if channel.targets:
                if (number, "level") not in self.pending:
                    channel.dial.value = min(1.0, max(t.level for t in channel.targets))
                channel.muted = all(t.muted for t in channel.targets)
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
        return {True: "muted", False: "live", None: "unknown"}[self.channels[MIC].muted]

    def pads(self) -> dict[int, PadState]:
        """The pads while dial 9 is held: both banks show the same eight channels."""
        pads = {}
        for number in range(MIC, OWN + 1):
            label = "Fifthwheel" if number == OWN else self.channels[number].dial.label
            muted = self.own.muted if number == OWN else self.channels[number].muted
            role = "Muted" if muted else "On"
            colour = "red" if muted else "green"
            if muted is None:
                role, colour = ("Unknown", "white") if number == MIC else ("Idle", "off")
            pads[number] = pads[number - 8] = PadState(colour, role, label)
        return pads

    def dial_view(self) -> list[dict[str, object]]:
        view: list[dict[str, object]] = []
        for number, channel in self.channels.items():
            text = "Muted" if channel.muted else f"{channel.dial.number}%"
            if not channel.targets:
                text = "Unknown" if number == MIC else "Idle"
            value = channel.dial.value if channel.targets else 0
            view.append(
                {"number": number, "label": channel.dial.label, "value": value, "text": text}
            )
        return view
