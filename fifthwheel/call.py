"""Call mode: mute, push-to-talk, camera, hand, leave and marks. Pure logic, except for two files:
the marks, and a marker that exists while push-to-talk may have left the microphone open.

`python -m fifthwheel.call` mutes every microphone if that marker is there. The service runs it
after every stop, so a crash cannot leave the microphone open.
"""

import asyncio
import contextlib
import logging
import signal
import sys
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from .audio import MIC, Audio, Desktop
from .device import DialAt, DialTurn, Event, Pad
from .meeting import Timer
from .mixer import Mixer
from .next_meeting import NextMeeting
from .outputs import OutputChoice
from .pads import PadState

log = logging.getLogger(__name__)

DATA = Path.home() / ".local/share/fifthwheel"
MUTE, TALK, CAMERA, HAND, LEAVE = range(1, 6)
MARKS = {6: ("Action item", "yellow"), 7: ("Decision", "magenta"), 8: ("Question", "cyan")}
MARKS_SHOWN = 6
CAMERA_SECONDS = 0.5  # to hold pad 3 before the camera turns on
LEAVE_SECONDS = 3.0  # for the second press of pad 5
CONFIRM_SECONDS = 1.5  # the call answers within 1 s, or its state is unknown
RENEW_SECONDS = 0.25  # the extension mutes about 1 s after the last renewal
PAD_4_SECONDS = 1.0  # it does nothing after changing between Join and raise hand
RETRY_SECONDS = 0.5  # before asking again for a mute that failed
CAMERA_WARNING = "Your camera may be on. Check Meet or Slack."


class Link(Protocol):
    """The Chrome extension, for Google Meet and Slack."""

    calls: int  # open calls it controls; 0 when there is none or it is not connected
    lost: bool  # it disappeared during a call and has not come back
    site: str  # "Google Meet" or "Slack", or "Every call" when both are open
    mic: str  # muted, live or unknown
    camera: str  # on, off or unknown
    hand: str  # up, down or unknown, or none where the site has no button for it

    def set_mic(self, live: bool) -> None: ...
    def set_camera(self, on: bool) -> None: ...
    def set_hand(self, up: bool) -> None: ...
    def leave(self) -> None: ...
    def hold_mic(self, held: bool) -> None: ...  # called again and again while held


class NoLink:
    """Without the extension there is only the system microphone."""

    calls, lost, site = 0, False, ""
    mic = camera = hand = "unknown"

    def set_mic(self, live: bool) -> None: ...
    def set_camera(self, on: bool) -> None: ...
    def set_hand(self, up: bool) -> None: ...
    def leave(self) -> None: ...
    def hold_mic(self, held: bool) -> None: ...


def marker(data: Path = DATA) -> Path:
    return data / "talking"


def left_open(data: Path) -> set[str]:
    """The microphones in the marker. The name "" stands for one that nobody knows."""
    try:
        return set(marker(data).read_text().splitlines()) or {""}
    except FileNotFoundError:
        return set()
    except (OSError, ValueError):
        return {""}


async def mute_if_left_open(audio: Desktop, data: Path = DATA) -> bool:
    """Mutes every microphone if push-to-talk was cut off. False when that is not confirmed.

    Every one, because the one that was opened may no longer be the default or in use. If it is
    not there at all, such as one that was unplugged, the marker stays for the next time.
    """
    opened = left_open(data)
    if not opened:
        return True
    for _ in range(3):
        muted = await audio.mute_microphones()
        if muted and opened - {""} <= muted:
            marker(data).unlink(missing_ok=True)
            log.warning("Push-to-talk was cut off, so every microphone was muted")
            return True
    log.error("Push-to-talk was cut off, and its microphone is not confirmed muted")
    return False


class Call:
    name = "Call"

    def __init__(
        self,
        mixer: Mixer,
        link: Link | None = None,
        data: Path = DATA,
        clock: Callable[[], datetime] = datetime.now,
        meeting: NextMeeting | None = None,
    ) -> None:
        self.mixer = mixer
        mixer.rule = self  # dial 9 does what pad 1 does
        self.link: Link = link or NoLink()
        self.data = data
        self.clock = clock
        self.meeting = meeting or NextMeeting()
        self.now = 0.0
        self.notice = ""  # why the last press did nothing
        self.marks: deque[dict[str, object]] = deque(maxlen=MARKS_SHOWN)
        self.unsaved: int | None = None  # the pad of a mark that could not be written
        self.camera_warning = False
        self.timer = Timer()
        self.output = OutputChoice()
        # Push-to-talk
        self.talking = False
        self._talk_system = self._talk_meet = False  # which of the two it opened
        self._renew_at = 0.0
        # The microphones it opened and that were not seen muted since, maybe in an earlier run.
        self._opened = left_open(data)
        self._closing = bool(self._opened)  # the system microphone must become muted
        self._retry_at = 0.0
        # The call in Meet or Slack. Below, "meet" stands for either.
        self._meet_mute_by: float | None = None  # or else the system microphone is muted
        self._asked: dict[str, float] = {}  # "mic" or "camera" was asked to open, until when
        self._calls, self._lost = self.link.calls, False
        self._was_live, self._was_off = False, False  # microphone and camera, before a loss
        self._camera_down: float | None = None  # since when pad 3 is held to turn it on
        self._leave_until: float | None = None  # armed
        self._pad_4_from = 0.0
        self._shown: object = None

    # The rule for mute

    @property
    def mic(self) -> str:
        """Muted when either is confirmed muted, live when both are confirmed live."""
        states = {self.mixer.mic}
        if self.link.calls:
            states.add(self._meet("mic"))
        if "muted" in states:
            return "muted"
        return "live" if states == {"live"} else "unknown"

    def _meet(self, what: str) -> str:
        """The call's microphone or camera. Not closed while the call may be opening it."""
        state: str = getattr(self.link, what)
        return "unknown" if what in self._asked and state in ("muted", "off") else state

    def _ask_to_open(self, what: str) -> None:
        self._asked[what] = self.now + CONFIRM_SECONDS

    def toggle(self) -> None:
        """Pad 1, and a tap on dial 9 in any mode."""
        muted = self.mic == "muted"
        if not self.link.calls and self.mixer.mic_wanted is not None:
            muted = self.mixer.mic_wanted  # a second quick tap undoes the first
        if self.talking:
            self._end_talk()
        elif not muted:
            self._mute()
        elif self.link.calls > 1:
            self.notice = "Two calls are open, so you can only mute."
        else:
            self._unmute()

    def _mute(self) -> None:
        if self.link.calls:
            self._mute_meet()
            if self.link.mic != "unknown":
                return  # tick() sees to it if Meet does not obey
        self._mute_system()

    def _mute_meet(self) -> None:
        self.link.set_mic(False)
        self._meet_mute_by, self._was_live = self.now + CONFIRM_SECONDS, False

    def _mute_system(self) -> None:
        self._closing, self._retry_at = True, self.now + RETRY_SECONDS
        self.mixer.set_mic_muted(True)

    def _unmute(self) -> None:
        if not self._microphones() and not self.link.calls:
            return
        self._closing, self._meet_mute_by = False, None
        self._forget_opened()  # the user wants it open now
        # A microphone nobody can see is left alone.
        if self._microphones() and (self.mixer.mic != "live" or self.mixer.mic_wanted):
            self.mixer.set_mic_muted(False)
        if self.link.calls:
            self._ask_to_open("mic")
            self.link.set_mic(True)

    # Push-to-talk

    def _talk(self) -> None:
        if self.link.calls > 1:
            self.notice = "Two calls are open, so you can only mute."
            return
        if self.mic != "muted":
            self.notice = "Hold to talk works only while you are muted."
            return
        self._talk_system = self.mixer.mic == "muted"
        # A Meet that is still muting after the last time will not stay live.
        muting = self.link.mic != "live" or self._meet_mute_by is not None
        self._talk_meet = bool(self.link.calls) and muting
        if self._talk_system:
            if not self._remember_opened():
                return
            self._closing = False
            self.mixer.set_mic_muted(False)
        if self._talk_meet:
            self._ask_to_open("mic")
            self._renew()
        self.talking, self._was_live, self._meet_mute_by = True, False, None

    def _renew(self) -> None:
        self.link.hold_mic(True)
        self._renew_at = self.now + RENEW_SECONDS

    def _end_talk(self) -> None:
        if not self.talking:
            return
        self.talking = False
        if self._talk_meet:
            self.link.hold_mic(False)
            self._meet_mute_by = self.now + CONFIRM_SECONDS
        if self._talk_system:
            self._mute_system()

    def _microphones(self) -> set[str]:
        return {target.id for target in self.mixer.channels[MIC].targets}

    def _remember_opened(self) -> bool:
        """Before a microphone opens. Without the marker nothing would mute it after a crash."""
        opened = self._opened | self._microphones()
        try:
            self.data.mkdir(parents=True, exist_ok=True)
            marker(self.data).write_text("\n".join(sorted(opened)))
        except OSError as error:
            log.warning("Push-to-talk is off: %s", error)
            self.notice = "Hold to talk is off: its safety file could not be written."
            return False
        self._opened = opened
        return True

    def _forget_opened(self) -> None:
        if not self._opened:
            return
        try:
            marker(self.data).unlink(missing_ok=True)
        except OSError as error:
            log.warning("The microphone will be muted at the next start: %s", error)
        self._opened = set()

    # Time

    def tick(self, now: float) -> bool:
        """Call it many times a second, in every mode. True when what it shows has changed."""
        self.now = now
        self._follow_link()
        self.timer.tick(self.link.calls, self.link.lost, now)
        if self.talking and self._talk_meet and now >= self._renew_at:
            self._renew()
        for what, until in list(self._asked.items()):
            if now >= until or getattr(self.link, what) not in ("muted", "off"):
                del self._asked[what]
        if self._meet_mute_by is not None:
            if self.link.calls and self._meet("mic") == "muted":
                self._meet_mute_by = None
            elif now >= self._meet_mute_by or not self.link.calls:
                self._meet_mute_by = None
                self._mute_system()
        self._follow_system()
        if self._camera_down is not None and now - self._camera_down >= CAMERA_SECONDS:
            self._camera_down = None
            if self.link.calls == 1 and self._meet("camera") == "off":
                self._ask_to_open("camera")
                self.link.set_camera(True)
        if self._leave_until is not None and now >= self._leave_until:
            self._leave_until = None
        before, self._shown = self._shown, (self.pads(), self.strip())
        return self._shown != before

    def _follow_system(self) -> None:
        if self.talking:
            new = self._talk_system and not self._microphones() <= self._opened
            if new and not self._remember_opened():
                self._end_talk()
            return
        if self.mixer.mic == "muted" and self.mixer.mic_wanted is None:
            self._closing = False
            if self._opened and self._opened <= self._microphones():
                self._forget_opened()
            self._opened -= self._microphones()
            return
        # With no microphone in sight, the mixer mutes the next one it finds.
        waiting = self.mixer.mic_wanted is not None or self.now < self._retry_at
        if self._closing and self._microphones() and not waiting:
            self._mute_system()

    def _follow_link(self) -> None:
        link = self.link
        lost_now = link.lost and not self._lost
        if link.calls != self._calls or lost_now:
            self._end_talk()
            self._camera_down = self._leave_until = None
        # Even if Join is not on offer now: news from the calendar can bring or take it any moment.
        if self.meeting.on and (link.calls, link.lost) != (self._calls, self._lost):
            self._pad_4_from = self.now + PAD_4_SECONDS
        self._calls, self._lost = link.calls, link.lost
        if lost_now:
            self._asked.clear()
            self._meet_mute_by = None
            self.camera_warning = not self._was_off
            if not self._was_live:
                self._mute_system()
        elif link.calls:
            quiet = self.talking or self._meet_mute_by is not None
            self._was_live = self.mic == "live" and not quiet
            self._was_off = self._meet("camera") == "off"
        if not link.lost and (not link.calls or link.camera != "unknown"):
            self.camera_warning = False

    def dismiss(self) -> None:
        """The user has seen the camera warning."""
        self.camera_warning = False

    # Events

    def handle(self, event: Event, now: float) -> None:
        self.tick(now)
        match event:
            case Pad(number, True):
                self.notice = ""
                self._press(number)
            case Pad(2, False):
                self._end_talk()
            case Pad(3, False):
                self._camera_down = None
            case DialAt(number, position):
                self.timer.turn(number, position)
            case DialTurn(1, ticks):
                self.output.turn(ticks, now)

    def _press(self, number: int) -> None:
        link = self.link
        if number == MUTE:
            self.toggle()
        elif number == TALK:
            self._talk()
        elif number in MARKS:
            self._mark(number)
        elif number == CAMERA and link.calls:
            if self._meet("camera") != "off":
                link.set_camera(False)
            elif link.calls == 1:
                self._camera_down = self.now
            else:
                self.notice = "Two calls are open, so the camera can only be turned off."
        elif number == HAND and self.now < self._pad_4_from:
            self.notice = "Pad 4 has just changed. Look at its card and press again."
        elif number == HAND and self._may_join():
            self.notice = self.meeting.join(self.now)
        elif number == HAND and link.calls == 1:
            if link.hand == "none":
                self.notice = f"Fifthwheel cannot raise a hand in {link.site}."
            else:
                link.set_hand(link.hand == "down")
        elif number == LEAVE and link.calls == 1:
            if self._leave_until is None:
                self._leave_until = self.now + LEAVE_SECONDS
            else:
                self._leave_until = None
                link.leave()

    def _may_join(self) -> bool:
        return not self.link.calls and not self.link.lost  # a lost call may still be open

    def _mark(self, number: int) -> None:
        kind, at = MARKS[number][0], self.clock()
        file = self.data / "marks" / f"{at:%Y-%m-%d}.md"
        self.unsaved = None
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("a", encoding="utf-8") as marks:
                marks.write(f"- {at:%H:%M} {kind}\n")
        except OSError as error:
            log.warning("The mark was not saved: %s", error)
            self.unsaved = number
        self.marks.append(
            {"time": f"{at:%H:%M}", "type": kind, "saved": self.unsaved is None},
        )

    def start(self) -> None: ...

    def stop(self) -> None:
        self._end_talk()
        self._camera_down = self._leave_until = None
        self.notice = ""
        self.forget_dials()
        self.output.stop()

    def stop_playing(self) -> None: ...  # Call plays nothing, and mute has its own controls

    def forget_dials(self) -> None:
        """They may be turned while Call does not see it."""
        self.timer.let_go()

    # State

    def pads(self) -> dict[int, PadState]:
        pads = {number: PadState("off", "", "Not used") for number in range(9, 17)}
        pads[MUTE] = {
            "muted": PadState("red", "Muted", "Unmute"),
            "live": PadState("green", "Live", "Mute"),
            "unknown": PadState("white", "Unknown", "Mute", blink=True),
        }[self.mic]
        pads[TALK] = PadState("off", "Not now", "Hold to talk")
        if self.talking:
            pads[TALK] = PadState("white", "Opening", "Let go to mute", blink=True)
            if self.mic == "live":
                pads[TALK] = PadState("green", "Talking", "Let go to mute")
        elif self.mic == "muted" and self.link.calls < 2:
            pads[TALK] = PadState("blue", "Ready", "Hold to talk")
        pads |= self._meet_pads()
        for number, (kind, colour) in MARKS.items():
            pads[number] = PadState(colour, "Mark", kind)
        if self.unsaved:
            kind = MARKS[self.unsaved][0]
            pads[self.unsaved] = PadState("red", "Not saved", kind, blink=True)
        return pads

    def _meet_pads(self) -> dict[int, PadState]:
        pads = {
            CAMERA: PadState("off", "No call", "Camera"),
            HAND: PadState("off", "No call", "Raise hand"),
            LEAVE: PadState("off", "No call", "Leave"),
        }
        if self.camera_warning:
            pads[CAMERA] = PadState("white", "Unknown", "Check the call", blink=True)
        elif self.link.calls:
            pads[CAMERA] = {
                "on": PadState("green", "On", "Turn off"),
                "off": PadState("red", "Off", "Hold for camera"),
                "unknown": PadState("white", "Unknown", "Turn off", blink=True),
            }[self._meet("camera")]
        if self.link.calls == 1:
            pads[HAND] = {
                "up": PadState("yellow", "Raised", "Lower hand"),
                "down": PadState("off", "Down", "Raise hand"),
                "unknown": PadState("white", "Unknown", "Lower hand", blink=True),
                "none": PadState("off", f"Not in {self.link.site}", "Raise hand"),
            }[self.link.hand]
            pads[LEAVE] = PadState("off", "Press twice", "Leave")
            if self._leave_until is not None:
                pads[LEAVE] = PadState("red", "Press again", "Leave", blink=True)
        elif self.link.calls:
            pads[HAND] = PadState("off", "Two calls", "Raise hand")
            pads[LEAVE] = PadState("off", "Two calls", "Leave")
        elif self._may_join() and (join := self.meeting.pad()):
            pads[HAND] = join
        return pads

    def strip(self) -> dict[str, object]:
        """For the bar on every mode's page."""
        in_call = self.link.calls > 0
        return {
            "in_call": in_call or self.link.lost,
            "mic": self.mic,
            "reason": self._reason(),
            # Without the extension nobody knows, and "" says that there is nothing to show.
            "camera": self._meet("camera") if in_call else "unknown" if self.camera_warning else "",
            "warnings": self._warnings(),
            "timer": self.timer.text(),
        }

    def _warnings(self) -> list[str]:
        warnings = []
        if self.camera_warning:
            warnings.append(CAMERA_WARNING)
        if self.link.lost:
            known = self.mixer.mic != "unknown"
            how = "Mute acts on the system microphone" if known else "Mute in the call"
            warnings.append(f"The Chrome extension is gone. {how}.")
        if self.link.calls > 1:
            warnings.append("Two calls are open.")
        if late := self.timer.warning():
            warnings.append(late)  # last, because the others are about being heard or seen
        return warnings

    def _reason(self) -> str:
        meet = self.link.calls > 0 and self._meet("mic") == "muted"
        if self.mic == "live":
            return (
                "People in the call can hear you." if self.link.calls else "The microphone is on."
            )
        if self.mic == "unknown":
            return "Not confirmed. Assume that people can hear you."
        if meet and self.mixer.mic == "muted":
            return f"{self.link.site} and the system microphone are both muted."
        return f"{self.link.site} is muted." if meet else "The system microphone is muted."

    def view(self) -> dict[str, object]:
        warnings = [*self._warnings(), self.notice]
        if self.unsaved:
            warnings.append("The last mark was not saved.")
        names = [target.name or target.id for target in self.mixer.channels[MIC].targets]
        return {
            **self.strip(),
            "talking": self.talking,
            "microphones": names,
            "warnings": [text for text in warnings if text],
            "marks": list(self.marks),
            "meeting": self.timer.view(),
            "output": self.output.view(),
            "next_meeting": self.meeting.lines(),
            "dials": self.mixer.dial_view(),
        }


async def watch_camera(call: Call) -> None:
    """Runs for as long as the app: a desktop notification for each camera warning."""
    while True:
        await asyncio.sleep(0.5)
        if not call.camera_warning:
            continue
        try:
            process = await asyncio.create_subprocess_exec(
                "notify-send", "--app-name=Fifthwheel", "--urgency=critical", "--wait",
                "--action=dismiss=Dismiss", CAMERA_WARNING, stdout=asyncio.subprocess.PIPE,
            )  # fmt: skip
        except FileNotFoundError:
            log.warning("notify-send is missing, so only the page shows: %s", CAMERA_WARNING)
            return
        answer = asyncio.create_task(process.communicate())
        try:
            while call.camera_warning:
                if answer.done() and answer.result()[0].strip() == b"dismiss":
                    call.dismiss()
                await asyncio.sleep(0.1)
        finally:
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.send_signal(signal.SIGINT)  # which also takes the notification away
            await asyncio.wait({answer}, timeout=1)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(not asyncio.run(mute_if_left_open(Audio())))
