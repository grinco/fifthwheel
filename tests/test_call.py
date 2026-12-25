"""Call mode against a fake Meet, with a stand-in for the app's reading and writing of mutes."""

import asyncio
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from fifthwheel import call as call_module
from fifthwheel import system as computer
from fifthwheel.audio import MIC, OTHERS, Audio, Target
from fifthwheel.call import Call, marker, mute_if_left_open, watch_camera
from fifthwheel.device import LIGHT_VALUES, Click, Key, Pad
from fifthwheel.mixer import Mixer


class Own:
    muted = False

    def toggle_mute(self): ...


class Meet:
    """Answers only when told to, as the real one takes a moment."""

    def __init__(self):
        self.calls, self.lost = 0, False
        self.mic, self.camera, self.hand = "unknown", "unknown", "unknown"
        self.asked = []

    def join(self, mic="live", camera="on"):
        self.calls, self.mic, self.camera, self.hand = 1, mic, camera, "down"

    def lose(self):
        self.calls, self.lost = 0, True
        self.mic = self.camera = self.hand = "unknown"

    def set_mic(self, live):
        self.asked.append(("mic", live))

    def set_camera(self, on):
        self.asked.append(("camera", on))

    def set_hand(self, up):
        self.asked.append(("hand", up))

    def leave(self):
        self.asked.append(("leave", True))

    def hold_mic(self, held):
        self.asked.append(("hold", held))

    def take(self):
        asked, self.asked = self.asked, []
        return asked


class Desk:
    """The microphones, and what the app does with `mixer.pending`."""

    def __init__(self, data, muted=False):
        self.data = data
        self.mics = {"mic": muted}
        self.broken = False  # writes fail
        self.meet = Meet()
        self.mixer = Mixer(Own())
        self.now = 100.0
        self.read()
        self.start()

    def start(self):
        clock = lambda: datetime(2026, 1, 2, 14, 6)
        self.call = Call(self.mixer, self.meet, self.data, clock)
        self.call.tick(self.now)

    def write(self):
        writes = dict(self.mixer.pending)
        self.mixer.pending.clear()
        if (MIC, "mute") in writes and not self.broken:
            for target in self.mixer.channels[MIC].targets:
                self.mics[target.id] = writes[MIC, "mute"]

    def read(self):
        found = {n: [] for n in range(MIC, OTHERS + 1)}
        found[MIC] = [Target("source", n, 0.8, m, f"The {n}") for n, m in self.mics.items()]
        self.mixer.update(found)

    def settle(self, seconds=0.1):
        """Lets time pass, with the app writing and reading all along."""
        end = self.now + seconds
        while self.now < end - 1e-9:
            self.now += 0.05
            self.call.tick(self.now)
            self.write()
            self.read()
        self.call.tick(self.now)

    def press(self, pad):
        self.call.handle(Pad(pad, True), self.now)

    def release(self, pad):
        self.call.handle(Pad(pad, False), self.now)

    @property
    def marked(self):
        return marker(self.data).exists()


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


@pytest.fixture
def muted(tmp_path):
    return Desk(tmp_path, muted=True)


def tap_dial_9(desk):
    desk.mixer.handle(Click(9, True), desk.now)
    desk.mixer.handle(Click(9, False), desk.now)


# The system microphone alone


@pytest.mark.parametrize("press", [lambda d: d.press(1), tap_dial_9])
def test_mute_and_unmute(desk, press):
    assert desk.call.pads()[1].role == "Live"
    press(desk)
    assert desk.call.mic == "live"  # until it is confirmed
    desk.settle()
    assert (desk.call.mic, desk.mics, desk.call.pads()[1].colour) == ("muted", {"mic": True}, "red")
    press(desk)
    assert desk.call.mic == "unknown"  # it may be open any moment now
    desk.settle()
    assert (desk.call.mic, desk.mics) == ("live", {"mic": False})


def test_second_quick_tap_undoes_the_first(desk):
    tap_dial_9(desk)
    tap_dial_9(desk)
    desk.settle()
    assert desk.mics == {"mic": False}


def test_unknown_blinks_and_can_only_be_muted(desk):
    desk.mixer.update(None)
    assert desk.call.pads()[1].blink
    desk.press(2)
    assert not desk.call.talking
    desk.press(1)
    desk.settle()
    assert desk.mics == {"mic": True}


def test_mute_that_fails_is_never_shown_and_is_tried_again(desk):
    desk.broken = True
    desk.press(1)
    desk.settle(3)
    assert desk.call.mic == "live"
    desk.broken = False
    desk.settle(1)
    assert desk.call.mic == "muted"


def test_unmuting_in_the_desktop_is_respected(muted):
    muted.press(1)
    muted.settle()
    muted.press(1)
    muted.settle()
    muted.mics["mic"] = False
    muted.settle(2)
    assert muted.call.mic == "live"


# Push-to-talk


def test_talk_while_held(muted):
    muted.press(2)
    assert muted.marked  # before the microphone opens
    assert muted.mics == {"mic": True}
    assert muted.call.mic == "unknown"
    muted.settle()
    assert (muted.call.mic, muted.mics) == ("live", {"mic": False})
    assert muted.call.pads()[2].role == "Talking"
    muted.release(2)
    muted.write()
    muted.call.tick(muted.now)
    assert muted.marked  # until the mute is confirmed
    muted.settle()
    assert (muted.call.mic, muted.mics, muted.marked) == ("muted", {"mic": True}, False)


def test_letting_go_while_the_microphone_is_still_opening(muted):
    muted.press(2)
    muted.write()  # open now, but the last thing read still says muted
    muted.release(2)
    muted.call.tick(muted.now)
    assert muted.mics == {"mic": False}
    assert muted.call.mic != "muted"
    assert muted.marked
    muted.settle()
    assert (muted.call.mic, muted.mics, muted.marked) == ("muted", {"mic": True}, False)


def test_talk_only_while_muted(desk):
    desk.press(2)
    desk.settle()
    assert not desk.call.talking
    assert "only while you are muted" in desk.call.view()["warnings"][0]
    desk.release(2)
    desk.settle()
    assert desk.mics == {"mic": False}  # someone who chose to be live stays live


@pytest.mark.parametrize("end", [lambda d: d.call.stop(), lambda d: d.press(1), tap_dial_9])
def test_everything_else_that_ends_talking(muted, end):
    """A lost MiniLab and a mode change both call stop()."""
    muted.press(2)
    muted.settle()
    end(muted)
    muted.settle()
    assert (muted.mics, muted.marked) == ({"mic": True}, False)
    muted.release(2)
    muted.settle()
    assert muted.mics == {"mic": True}


def test_failed_mute_after_talking_keeps_the_marker(muted):
    muted.press(2)
    muted.settle()
    muted.broken = True
    muted.release(2)
    muted.settle(2)
    assert muted.call.mic == "live"
    assert muted.marked
    muted.broken = False
    muted.settle(1)
    assert (muted.call.mic, muted.marked) == ("muted", False)


def test_no_talking_without_a_marker(muted):
    (muted.data / "file").touch()
    muted.call.data = muted.data / "file"  # not a folder
    muted.press(2)
    muted.settle()
    assert muted.mics == {"mic": True}
    assert "safety file" in muted.call.view()["warnings"][0]


def test_microphone_changed_while_talking(muted):
    muted.press(2)
    muted.settle()
    muted.mics = {"headset": False}  # the first one is open, and out of sight
    muted.settle()
    muted.release(2)
    muted.settle()
    assert muted.mics == {"headset": True}
    assert muted.marked  # so that the stop step mutes the first one
    muted.mics = {"mic": False}
    muted.settle()
    assert (muted.mics, muted.marked) == ({"mic": True}, False)


def test_marker_from_an_earlier_run_mutes(desk):
    marker(desk.data).touch()
    desk.start()
    desk.settle(1)
    assert desk.mics == {"mic": True}
    assert desk.marked  # another microphone may have been the open one
    desk.press(1)
    desk.settle()
    assert (desk.mics, desk.marked) == ({"mic": False}, False)


# In a Meet call


def test_muted_when_either_is_live_when_both_are(desk):
    desk.meet.join()
    for system, meet, state in [
        (False, "live", "live"), (True, "live", "muted"), (False, "muted", "muted"),
        (True, "muted", "muted"), (False, "unknown", "unknown"), (True, "unknown", "muted"),
    ]:  # fmt: skip
        desk.mics["mic"], desk.meet.mic = system, meet
        desk.settle()
        assert desk.call.mic == state
    desk.mixer.update(None)
    desk.meet.mic = "live"
    assert desk.call.mic == "unknown"


def test_mute_in_a_call_uses_meet(desk):
    desk.meet.join()
    desk.press(1)
    assert desk.meet.take() == [("mic", False)]
    assert desk.call.mic == "live"
    desk.meet.mic = "muted"
    desk.settle(3)
    assert (desk.call.mic, desk.mics) == ("muted", {"mic": False})
    assert desk.call.strip()["reason"] == "Google Meet is muted."


def test_meet_that_does_not_mute_means_the_system_does(desk):
    desk.meet.join()
    desk.press(1)
    desk.settle(1)
    assert desk.mics == {"mic": False}
    desk.settle(1)
    assert desk.mics == {"mic": True}


def test_unknown_meet_is_muted_on_both_sides(desk):
    desk.meet.join(mic="unknown")
    desk.press(1)
    desk.settle()
    assert (desk.meet.take(), desk.mics) == ([("mic", False)], {"mic": True})


def test_unmute_clears_both(muted):
    muted.meet.join(mic="muted")
    muted.press(1)
    muted.settle()
    assert (muted.meet.take(), muted.mics) == ([("mic", True)], {"mic": False})
    assert muted.call.mic == "unknown"  # Meet's last "muted" may be out of date
    muted.meet.mic = "live"
    muted.settle()
    assert muted.call.mic == "live"


def test_talk_in_a_call_opens_and_closes_both(muted):
    muted.meet.join(mic="muted")
    muted.press(2)
    muted.settle()
    muted.meet.mic = "live"
    muted.settle()
    assert (muted.call.mic, muted.mics) == ("live", {"mic": False})
    muted.release(2)
    assert muted.meet.take()[-1] == ("hold", False)
    muted.meet.mic = "muted"
    muted.settle()
    assert (muted.mics, muted.marked) == ({"mic": True}, False)


def test_talk_with_only_meet_muted_leaves_the_system_alone(desk):
    desk.meet.join(mic="muted")
    desk.press(2)
    desk.settle()
    assert (desk.meet.take(), desk.marked) == ([("hold", True)], False)
    desk.meet.mic = "live"
    desk.settle()
    desk.release(2)
    desk.settle(1)
    assert desk.mics == {"mic": False}
    desk.settle(1)  # Meet did not mute
    assert desk.mics == {"mic": True}


def test_talking_in_meet_is_renewed_only_while_held(desk):
    desk.meet.join(mic="muted")
    desk.press(2)
    desk.settle(1)
    assert 4 <= desk.meet.take().count(("hold", True)) <= 6
    desk.release(2)
    desk.settle(1)
    assert desk.meet.take() == [("hold", False)]


def test_talking_again_before_meet_has_muted(muted):
    muted.meet.join(mic="muted")
    muted.press(2)
    muted.settle()
    muted.meet.mic = "live"
    muted.settle()
    muted.release(2)
    muted.settle()  # the system is muted, and Meet still says live
    muted.meet.take()
    muted.press(2)
    assert muted.meet.take() == [("hold", True)]
    muted.settle(2)
    assert muted.mics == {"mic": False}  # not cut off by the last release


def test_joining_a_call_ends_talking(muted):
    muted.press(2)
    muted.settle()
    muted.meet.join()
    muted.settle()
    assert muted.mics == {"mic": True}


# Losing the extension


@pytest.mark.parametrize(("known", "how"), [(False, "in the call"), (True, "on the system")])
def test_without_the_extension_it_says_how_to_mute(desk, known, how):
    if not known:
        desk.mics.clear()
    desk.meet.join()
    desk.settle()
    desk.meet.lose()
    desk.settle()
    assert how in " ".join(desk.call.strip()["warnings"])


def nothing(desk): ...


def meet_muted(desk):
    desk.meet.mic = "muted"


def meet_unknown(desk):
    desk.meet.mic = "unknown"


def asked_to_mute(desk):
    desk.press(1)


def talking(desk):
    desk.meet.mic = "muted"
    desk.settle()
    desk.press(2)
    desk.meet.mic = "live"


@pytest.mark.parametrize(
    ("before", "muted"),
    [(nothing, False), (meet_muted, True), (meet_unknown, True), (asked_to_mute, True), (talking, True)],
)  # fmt: skip
@pytest.mark.parametrize("wait", [0, 0.1])
def test_losing_the_extension_mutes_unless_live(desk, before, muted, wait):
    desk.meet.join()
    desk.settle()
    before(desk)
    desk.call.tick(desk.now)
    desk.settle(wait)
    desk.meet.lose()
    desk.settle()
    assert desk.mics == {"mic": muted}
    assert "extension is gone" in " ".join(desk.call.strip()["warnings"])
    desk.press(1)  # the pads act on the system now
    desk.settle()
    assert desk.mics == {"mic": not muted}


def test_mute_pressed_just_before_the_loss(desk):
    desk.meet.join()
    desk.settle()
    desk.press(1)
    desk.meet.lose()  # with no tick in between
    desk.settle()
    assert desk.mics == {"mic": True}


@pytest.mark.parametrize(("camera", "warned"), [("on", True), ("unknown", True), ("off", False)])
def test_camera_warning(desk, camera, warned):
    desk.meet.join(camera=camera)
    desk.settle()
    desk.meet.lose()
    desk.settle(5)
    assert desk.call.camera_warning is warned
    assert desk.call.pads()[3].blink is warned
    assert (call_module.CAMERA_WARNING in desk.call.strip()["warnings"]) is warned
    desk.meet.lost = False
    desk.meet.join(camera="unknown")
    desk.settle()
    assert desk.call.camera_warning is warned
    desk.meet.camera = "on"
    desk.settle()
    assert not desk.call.camera_warning


def test_camera_just_asked_for_counts_as_on(desk):
    desk.meet.join(camera="off")
    desk.settle()
    desk.press(3)
    desk.settle(0.6)
    assert desk.call.pads()[3].role == "Unknown"
    desk.meet.lose()
    desk.settle()
    assert desk.call.camera_warning
    desk.call.dismiss()
    desk.settle()
    assert not desk.call.camera_warning


# Camera, hand, leave and two calls


def test_camera_on_needs_a_hold_and_off_does_not(desk):
    desk.meet.join(camera="off")
    desk.press(3)
    desk.settle(0.4)
    desk.release(3)
    desk.settle(1)
    assert desk.meet.take() == []
    desk.press(3)
    desk.settle(0.6)
    assert desk.meet.take() == [("camera", True)]
    desk.meet.camera = "on"
    desk.release(3)
    desk.settle()
    desk.press(3)
    assert desk.meet.take() == [("camera", False)]
    desk.meet.camera = "off"
    desk.settle(2)  # still held, and it must not come on again
    assert desk.meet.take() == []


def test_stop_cancels_what_is_half_done(desk):
    desk.meet.join(camera="off")
    desk.press(3)
    desk.press(5)
    desk.call.stop()
    desk.settle(1)
    desk.press(5)
    assert desk.meet.take() == []


def test_hand(desk):
    desk.meet.join()
    desk.press(4)
    desk.meet.hand = "up"
    desk.settle()
    assert desk.call.pads()[4].colour == "yellow"
    desk.press(4)
    assert desk.meet.take() == [("hand", True), ("hand", False)]


def test_leave_needs_two_presses_in_three_seconds(desk):
    desk.meet.join()
    desk.press(5)
    assert desk.call.pads()[5].blink
    desk.settle(3.1)
    assert not desk.call.pads()[5].blink
    desk.press(5)
    assert desk.meet.take() == []
    desk.settle(2.5)
    desk.press(5)
    assert desk.meet.take() == [("leave", True)]


def test_two_calls_can_only_be_closed(desk):
    desk.meet.join()
    desk.settle()
    desk.press(5)
    desk.meet.calls = 2
    for pad in (5, 4, 3, 1):
        desk.press(pad)
    assert desk.meet.take() == [("camera", False), ("mic", False)]
    desk.meet.mic, desk.meet.camera = "muted", "off"
    desk.settle()
    for pad in (1, 2, 3):
        desk.press(pad)
        desk.settle(1)
        assert "Two calls" in desk.call.notice
    assert desk.meet.take() == []
    assert "Two calls are open" in desk.call.strip()["warnings"]
    desk.meet.calls = 1
    desk.settle()
    desk.press(1)
    assert desk.meet.take() == [("mic", True)]


def test_nothing_but_mute_and_marks_without_a_call(desk):
    for pad in (3, 4, 5, 9, 16):
        desk.press(pad)
        desk.settle(0.6)
        desk.release(pad)
        assert desk.call.pads()[pad].colour == "off"
    desk.call.handle(Key(60, 90), desk.now)
    assert desk.meet.take() == []


# Marks and views


def test_marks(desk):
    desk.press(7)
    desk.press(8)
    file = desk.data / "marks" / "2026-01-02.md"
    assert file.read_text() == "- 14:06 Decision\n- 14:06 Question\n"
    assert desk.call.view()["marks"][0] == {"time": "14:06", "type": "Decision", "saved": True}


def test_mark_that_is_not_saved(desk):
    (desk.data / "marks").write_text("in the way")
    desk.press(6)
    pad = desk.call.pads()[6]
    assert (pad.colour, pad.role, pad.blink) == ("red", "Not saved", True)
    assert desk.call.view()["warnings"] == ["The last mark was not saved."]
    assert desk.call.view()["marks"][0]["saved"] is False
    (desk.data / "marks").unlink()
    desk.press(6)
    assert not desk.call.pads()[6].blink


def test_page_and_changes(desk):
    view = desk.call.view()
    assert view["microphones"] == ["The mic"]
    assert [d["number"] for d in view["dials"]] == list(range(9, 16))
    assert desk.call.tick(desk.now) is False
    desk.meet.join()
    assert desk.call.tick(desk.now) is True
    assert sorted(desk.call.pads()) == list(range(1, 17))
    assert all(p.colour in LIGHT_VALUES for p in desk.call.pads().values())


def test_held_dial_9_shows_the_same_as_pad_1(desk):
    desk.meet.join(mic="muted")
    desk.settle()
    assert desk.mixer.pads()[1].role == "Muted"
    assert desk.mixer.dial_view()[0]["text"] == "Muted"


# Against a private audio system

TALKER = """
import asyncio, sys
from fifthwheel.audio import MIC, Audio
from fifthwheel.call import Call
from fifthwheel.device import Pad
from fifthwheel.mixer import Mixer

async def main():
    audio, mixer = Audio(), Mixer(None)
    call = Call(mixer)
    now = 0
    while True:
        mixer.update(await audio.read())
        call.tick(now)
        if now == 1:
            call.handle(Pad(2, True), now)
        writes = dict(mixer.pending)
        mixer.pending.clear()
        for (_, _), muted in writes.items():
            for target in mixer.channels[MIC].targets:
                await audio.set_muted(target, muted)
        if call.talking and mixer.mic == "live":
            print("talking", flush=True)
        now += 1

asyncio.run(main())
"""


def test_killed_while_talking(desktop):
    env = {**desktop.env, "PYTHONPATH": os.getcwd()}
    data = Path(desktop.env["HOME"]) / ".local/share/fifthwheel"
    desktop.pactl("set-source-mute", "mic", "1")
    process = subprocess.Popen([sys.executable, "-c", TALKER], env=env, stdout=subprocess.PIPE)
    try:
        assert process.stdout.readline() == b"talking\n"
    finally:
        process.kill()
        process.communicate()
    assert "no" in desktop.pactl("get-source-mute", "mic")  # this is the danger
    assert marker(data).exists()
    desktop.default("source", "headset")  # and the open one is not even the default any more
    recovery = [sys.executable, "-m", "fifthwheel.call"]
    subprocess.run(recovery, env=env, check=True, timeout=20)
    assert "yes" in desktop.pactl("get-source-mute", "mic")
    assert not marker(data).exists()
    desktop.pactl("set-source-mute", "mic", "0")
    subprocess.run(recovery, env=env, check=True, timeout=20)
    assert "no" in desktop.pactl("get-source-mute", "mic")  # nothing to do without a marker


async def test_marker_stays_until_its_microphone_is_seen(desktop, tmp_path):
    audio = Audio(desktop.server)
    marker(tmp_path).write_text("mic\nunplugged")
    assert not await mute_if_left_open(audio, tmp_path)
    assert "yes" in desktop.pactl("get-source-mute", "mic")
    assert marker(tmp_path).exists()
    desktop.add("unplugged", "Audio/Source/Virtual")
    assert await mute_if_left_open(audio, tmp_path)
    assert "yes" in desktop.pactl("get-source-mute", "unplugged")
    assert not marker(tmp_path).exists()


async def test_marker_stays_while_the_audio_system_is_silent(tmp_path):
    marker(tmp_path).touch()
    assert not await mute_if_left_open(Audio("unix:/nonexistent"), tmp_path)
    assert marker(tmp_path).exists()


# The desktop notification, with a made-up notify-send


@pytest.mark.parametrize("dismissed", [True, False])
async def test_camera_notification(desk, tmp_path, monkeypatch, dismissed):
    monkeypatch.setattr(computer, "MAC", False)
    log = tmp_path / "log"
    answer = "echo dismiss" if dismissed else "for i in $(seq 200); do sleep 0.05; done"
    program = tmp_path / "bin" / "notify-send"
    program.parent.mkdir()
    program.write_text(
        f"#!/bin/sh\ntrap 'echo closed >> {log}; exit' INT\necho \"$@\" >> {log}\n{answer}\n"
    )
    program.chmod(0o700)
    monkeypatch.setenv("PATH", f"{program.parent}:{os.environ['PATH']}")
    desk.call.camera_warning = True
    task = asyncio.create_task(watch_camera(desk.call))
    for _ in range(100):
        await asyncio.sleep(0.03)
        if log.exists() and log.read_text().count("\n"):
            break
    if not dismissed:
        assert desk.call.camera_warning
        desk.call.camera_warning = False  # Meet is back
    for _ in range(100):  # a busy computer needs longer
        await asyncio.sleep(0.03)
        if not desk.call.camera_warning and (dismissed or "closed" in log.read_text()):
            break
    await asyncio.sleep(0.4)  # and nothing more happens after that
    assert not desk.call.camera_warning
    assert "Check Meet" in log.read_text()
    assert ("closed" in log.read_text()) is not dismissed
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_on_a_mac_each_warning_is_shown_once(desk, tmp_path, monkeypatch):
    """With a made-up osascript, which writes down one line for each time and what it was given."""
    monkeypatch.setattr(computer, "MAC", True)
    log = tmp_path / "log"
    log.touch()
    program = tmp_path / "bin" / "osascript"
    program.parent.mkdir()
    program.write_text(f'#!/bin/sh\nfor last; do before="$text"; text="$last"; done\n'
                       f'echo "$before|$last" >> {log}\n')  # fmt: skip
    program.chmod(0o700)
    monkeypatch.setenv("PATH", f"{program.parent}:{os.environ['PATH']}")
    task = asyncio.create_task(watch_camera(desk.call))
    line = f"{call_module.CAMERA_WARNING}|Fifthwheel\n"
    for times in (1, 2):
        desk.call.camera_warning = True
        for _ in range(100):
            await asyncio.sleep(0.03)
            if log.read_text() == line * times:
                break
        await asyncio.sleep(0.7)  # longer than between two looks
        assert log.read_text() == line * times
        assert desk.call.camera_warning  # nobody has answered
        desk.call.camera_warning = False
        await asyncio.sleep(0.2)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("osascript", [None, "exit 1", "exec sleep 60"])
async def test_a_mac_that_shows_no_notification_only_says_so(
    desk, tmp_path, monkeypatch, caplog, osascript
):
    monkeypatch.setattr(computer, "MAC", True)
    monkeypatch.setattr(call_module, "NOTIFY_SECONDS", 0.2)
    if osascript:
        (tmp_path / "osascript").write_text(f"#!/bin/sh\n{osascript}\n")
        (tmp_path / "osascript").chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:/nonexistent" if not osascript else
                       f"{tmp_path}:{os.environ['PATH']}")  # fmt: skip
    desk.call.camera_warning = True
    task = asyncio.create_task(watch_camera(desk.call))
    for _ in range(100):
        await asyncio.sleep(0.03)
        if caplog.text:
            break
    assert "only the page shows: Your camera may be on" in caplog.text
    assert not task.done()  # it is a part of the app, which would end with it
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
