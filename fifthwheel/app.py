"""Puts the parts together. One asyncio loop owns all state."""

import argparse
import asyncio
import contextlib
import json
import logging
import signal
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, cast

from . import extension_folder, memory, service, service_mac, system
from .apps import APPS, Apps, auto_call_mode, config_file, describe, load, on_tablet, quiet_in_calls
from .audio import DEFAULT_MIC, MIC, Audio, Desktop, Target
from .audio_mac import MacAudio
from .call import DATA, Call, mute_if_left_open, watch_camera
from .chain import follow_effects
from .code import Code, work
from .device import BankButton, DialAt, Key, MiniLab, Pad, Shift, decode
from .effects import Effects
from .focus import BREAK
from .inputs import inputs, others
from .jam import Jam
from .lessons import Lessons
from .meet import Link
from .microphone import Microphone
from .mixer import OWN, SHOW_SECONDS, Mixer
from .modes import Mode, Modes
from .next_meeting import NextMeeting, address
from .outputs import follow_choice
from .pads import PadState
from .quiet import Quiet
from .recorder import Recorder, music_folder
from .server import Display
from .sessions import Report
from .setup import cannot_start, setup
from .tablet import Tablet, public
from .tracks import Tracks
from .voice import Problem, State, Voice

if TYPE_CHECKING:
    from .sound import Synth  # needs FluidSynth, which may be missing until after --setup

log = logging.getLogger(__name__)
PORT = 8765
PUMP_SECONDS = 0.025
SCAN_SECONDS = 2.0
READ_SECONDS = 0.001  # between two looks for messages from the MiniLab
LIGHT_SECONDS = 0.01  # between two light messages, as tested on the MiniLab
SETTLE_SECONDS = 0.05  # for the MiniLab to finish changing a pad's light itself
AUDIO_SECONDS = 0.02  # the least time between two looks at the volumes
RETRY_SECONDS = 2.0  # before asking a silent audio system again
PAGE_SECONDS = 0.03  # the page is redrawn at most this often
REMEMBER_SECONDS = 2.0  # settings are written when they stay the same this long
# To turn music up again at a stop. The page can take 10 s more, and systemd waits 20 s for all.
QUIET_STOP_SECONDS = 3.0
BLINK_SECONDS = 0.25  # on, then the same off; style.css has the same rate


class Fifthwheel:
    def __init__(
        self,
        synth: "Synth",
        audio: Desktop | None = None,  # None leaves the desktop's volumes alone
        port: int = PORT,
        device_name: str = "MiniLab",
        other_modes: Sequence[Mode] = (),  # after the built-in ones, in the order of the menu
        data: Path = DATA,  # for push-to-talk's marker and what is remembered
        auto_call: bool = True,  # a call in Meet or Slack opens Call mode
        quiet: bool = True,  # music and games go down during a call
        songs: Path | None = None,  # the file with the player's own songs for Lessons
        prompts: Path | None = None,  # and the one with their own prompts for Code
        calendar: str = "",  # its secret address. "" leaves the next meeting out
        recordings: Path | None = None,  # the folder for them. None leaves recording out
        tablet: int | None = None,  # the port for the network. None keeps the pages here
    ) -> None:
        self.synth = synth
        self.audio = audio
        self.recorder: Recorder | None = None
        if recordings:
            self.recorder = Recorder(synth.tape, synth.soundfont, recordings)
        self.jam = Jam(synth, self.recorder)
        self.mixer = Mixer(self.jam, audio.apps) if audio else Mixer(self.jam)
        if system.MAC:
            self.mixer.idle = "Not on a Mac"
        self.data = data
        self._memory = data / "settings.json"
        self.link = Link(self._follow_call)
        self.meeting = NextMeeting(calendar)
        self.call = Call(self.mixer, self.link, data, meeting=self.meeting)
        self.auto_call = auto_call
        self.code = Code(self.jam, own=prompts)
        self._owed = data / "quiet.json"  # the volumes from before a call
        apps = audio.apps if audio else APPS
        self.quiet = Quiet(apps, quiet and not system.MAC, memory.load(self._owed))
        self.lessons = Lessons(synth, self.jam.dials, songs)
        self.effects = Effects(synth)
        self.voice: Voice | None = None  # the sung take, which needs PipeWire
        if isinstance(audio, Audio):
            self.voice = Voice(
                self.jam, synth, Microphone(lambda: synth.tape.clock(), audio.env), self.effects,
                data / "voice", self.recorder,
            )  # fmt: skip
        self.tracks = Tracks(self.jam, self.voice)
        self.modes = Modes(
            [self.jam, self.lessons, self.call, self.code, *other_modes],
            [self.tracks, self.effects],
        )
        self.tablet = Tablet(tablet, data, self._refresh) if tablet else None
        self.display = Display(port, self.link, self._hear, self.tablet)
        self._restore()
        self._remembered = self._settings()  # so that a start alone writes nothing
        self._write_failed = False
        self._writer = ThreadPoolExecutor(1)  # one, so that the newest settings are written last
        self._loop = asyncio.get_running_loop()
        self.minilab = MiniLab(device_name)
        self._changed = asyncio.Event()
        self._lit: dict[int, str] = {}  # what each pad was last sent
        self._blink_on = True
        self._light_changed = asyncio.Event()
        self._audio_changed = asyncio.Event()

    def on_message(self, message: list[int]) -> None:
        event = decode(message)
        if event is None:
            return
        now = time.monotonic()
        if self.mixer.handle(event, now):
            self._loop.call_later(SHOW_SECONDS + PAGE_SECONDS, self._changed.set)
            if self.mixer.held:
                self.modes.close_menu()
        elif isinstance(event, DialAt) and event.number == OWN:
            self.jam.handle(event, now)  # Fifthwheel's own volume, in every mode
        else:
            if isinstance(event, Shift) and self.mixer.held:
                self.modes.close_menu()  # the pads are the mixer's, so Shift opens no menu
            self.modes.handle(event, now)
            if isinstance(event, Key) and event.note in self.jam.held:
                self.effects.tuning.key(event.note)
        if self.mixer.pending:
            self._audio_changed.set()
        self._light_changed.set()
        self._changed.set()
        # The MiniLab may change lights itself when a pad or the bank button is used. With Shift
        # it does, by its manual: one pad shows which memory is on.
        if isinstance(event, BankButton):
            self._relight(*range(1, 17))
        elif isinstance(event, Shift):
            self._relight(*range(1, 17))
            self._loop.call_later(SETTLE_SECONDS, self._relight, *range(1, 17))
        elif isinstance(event, Pad) and not event.down:
            self._relight(event.number)
            self._loop.call_later(SETTLE_SECONDS, self._relight, event.number)

    def pads(self) -> dict[int, PadState]:
        """The one source for both the lights and the cards on the page."""
        return self.mixer.pads() if self.mixer.held else self.modes.pads()

    def view(self) -> dict[str, object]:
        view = self.modes.current.view()
        dials = cast(list[dict[str, object]], view["dials"])
        over = self.modes.over
        laid = over.view() if over else {}
        if laid:
            own = cast(list[dict[str, object]], laid["dials"])
            taken = {d["number"] for d in own}
            # The mode's other dials of the first row stay. The mixer has its own turn below.
            stay = [d for d in dials if cast(int, d["number"]) <= 8 and d["number"] not in taken]
            dials = sorted(own + stay, key=lambda d: cast(int, d["number"]))
        if self.mixer.held or time.monotonic() < self.mixer.show_until:
            dials = self.mixer.dial_view()
        dials = [d for d in dials if d["number"] != OWN]
        dials += [d for d in self.jam.dial_view() if d["number"] == OWN]
        call = self.call.strip()
        practising = self.modes.current.name in ("Jam", "Lessons") and not call["in_call"]
        return {
            "mode": self.modes.current.name,
            "view": view,  # only the current mode's section reads this
            "effects": self.effects.words(),
            "over": {"name": over.name, **laid} if over else None,  # and only this view's, this
            "menu": None if self.mixer.held else self.modes.menu(),
            "dials": dials,
            "pads": [{"number": n, **vars(p)} for n, p in sorted(self.pads().items())],
            "call": call,  # for the bar on every mode's page
            "recording": self._recording(),
            "quiet": self.quiet.words(),
            "claude": self.code.strip() if practising else None,
            "focus": self.code.focus.view(
                time.monotonic(), self.modes.current.name, bool(call["in_call"])
            ),
            "next_meeting": self.meeting.header(),
            "brightness": self.code.brightness.number / 100,
            "lacks": system.MAC_LACKS if system.MAC else "",
            "connected": self.minilab.connected,
            "network": self.tablet.words() if self.tablet else "",
        }

    def _recorded(self) -> bool:
        """Whether a file or a sung take is being made now."""
        sung = self.voice is not None and self.voice.state is State.RECORDING
        return sung or (self.recorder is not None and self.recorder.on)

    def _recording(self) -> str:
        """What is recorded now, for every mode's page and for the page of the guitar."""
        voice = self.voice.words() if self.voice else ""
        jam = ""
        if self.recorder:
            in_jam = self.modes.current is self.jam
            jam = self.recorder.words(in_jam, self.jam.muted, time.monotonic())
        return ". ".join(filter(None, (voice, jam)))

    def _no_take(self) -> Problem | None:
        """Why no microphone may be open for a sung take now (section 7 of the design)."""
        if not self.minilab.connected:
            return Problem("minilab lost", "The MiniLab went away")
        if self.modes.current is not self.jam:
            return Problem("another mode", "The mode was changed")
        if self.link.calls > 0 or self.link.lost:
            return Problem("a call", "A call is open")
        everything = self.audio.everything if isinstance(self.audio, Audio) else None
        if everything is None:
            return Problem("no answer", "The sound system does not answer")
        if names := others(everything):
            return Problem("microphone in use", f"{names[0]} uses a microphone")
        chosen = self.effects.tuning.input
        muting = self.mixer.mic != "live" or self.mixer.mic_wanted
        if muting or (chosen and chosen.muted):
            return Problem("muted: tap dial 9", "Microphone muted. Tap dial 9")
        return None

    def _light_colour(self, pad: PadState) -> str:
        return "off" if pad.blink and not self._blink_on else pad.colour

    def _relight(self, *pads: int) -> None:
        """Sends these pads again even if their colour has not changed."""
        for pad in pads:
            self._lit.pop(pad, None)
        self._light_changed.set()

    def _refresh(self) -> None:
        self._light_changed.set()
        self._changed.set()

    def _hear(self, report: Report) -> None:
        """A Claude Code session changed. Heard in every mode, so Code is right when opened."""
        self.code.hear(report, time.monotonic())
        self._refresh()

    def _restore(self) -> None:
        wrong: list[str] = []
        saved = memory.Saved(memory.load(self._memory), wrong)
        self.jam.restore(saved.part("jam"))
        self.lessons.restore(saved.part("lessons"))
        self.call.timer.restore(saved.part("call"))
        self.code.focus.restore(saved.part("focus"))
        self.code.restore(saved.part("code"))
        self.effects.restore(saved.part("effects"))
        self.tracks.restore(saved.part("tracks"))
        if wrong:
            log.warning("Not everything in %s could be used: %s", self._memory, ", ".join(wrong))

    def _settings(self) -> str:
        settings = {
            "jam": self.jam.settings(),
            "lessons": self.lessons.settings(),
            "call": self.call.timer.settings(),
            "focus": self.code.focus.settings(),
            "code": self.code.settings(),
            "effects": self.effects.settings(),
            "tracks": self.tracks.settings(),
        }
        return json.dumps(settings, indent=1)

    async def _remember(self) -> None:
        """Looks now and then, so that a turning dial does not write each time."""
        before = self._remembered
        while True:
            await asyncio.sleep(REMEMBER_SECONDS)
            settings = self._settings()
            if settings == before:
                await self._write(settings)
            before = settings

    async def _write(self, settings: str) -> None:
        if settings != self._remembered:
            self._remembered = settings
            # Not in the loop, which a slow disk would hold up. A stop does not cancel the write.
            try:
                await asyncio.shield(
                    self._loop.run_in_executor(self._writer, memory.save, self._memory, settings)
                )
                self._write_failed = False
            except OSError as error:
                self._remembered = ""  # so the next look tries again
                if not self._write_failed:  # one line, not one every 2 s
                    log.warning("Could not remember the settings, trying again: %s", error)
                self._write_failed = True

    async def run(self) -> None:
        if self.audio:
            await mute_if_left_open(self.audio, self.data)
        await self.display.start()
        if self.tablet:
            await self.tablet.start()
        log.info("Open http://127.0.0.1:%s", self.display.port)
        self._changed.set()
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._watch_device())
            tasks.create_task(self._read())
            tasks.create_task(self._pump())
            tasks.create_task(self._light())
            tasks.create_task(self._blink())
            tasks.create_task(self._draw())
            if self.tablet:
                tasks.create_task(self.tablet.run())
            tasks.create_task(self._remember())
            if not system.MAC:
                tasks.create_task(watch_camera(self.call))
            tasks.create_task(work(self.code, self._refresh))
            tasks.create_task(self.meeting.follow(self._refresh))
            if self.audio:
                tasks.create_task(self._listen(self.audio))
                tasks.create_task(self._mix(self.audio))
            if isinstance(self.audio, Audio):  # not on a Mac
                tasks.create_task(follow_choice(self.call.output, self.audio, self._refresh))
                tasks.create_task(follow_effects(self.effects, self.audio, self._refresh))

    async def _watch_device(self) -> None:
        while True:
            if self.minilab.check():
                if not self.minilab.connected:
                    self.modes.stop()
                    self.mixer.release()
                    if self.mixer.pending:
                        self._audio_changed.set()
                self._relight(*range(1, 17))
                self._changed.set()
            await asyncio.sleep(SCAN_SECONDS)

    async def _read(self) -> None:
        while True:
            for message in self.minilab.read():
                # At once: later could be after a disconnect, and leave a note sounding.
                try:
                    self.on_message(message)
                except Exception:
                    log.exception("Could not handle %s", message)
            await asyncio.sleep(READ_SECONDS)

    async def _light(self) -> None:
        while True:
            await self._light_changed.wait()
            self._light_changed.clear()
            while stale := [
                (n, colour)
                for n, p in self.pads().items()
                if self._lit.get(n) != (colour := self._light_colour(p))
            ]:
                pad, colour = stale[0]
                self.minilab.light(pad, colour)
                self._lit[pad] = colour
                await asyncio.sleep(LIGHT_SECONDS)

    async def _blink(self) -> None:
        """Also looks at the mode again, so what it changes by time passing shows up."""
        while True:
            await asyncio.sleep(BLINK_SECONDS)
            self._blink_on = not self._blink_on
            self.code.tick(time.monotonic())
            self._refresh()

    async def _listen(self, audio: Desktop) -> None:
        warned = False
        while True:
            self._loop.call_later(RETRY_SECONDS / 4, self._audio_changed.set)
            async for _ in audio.changes():
                warned = False
                self._audio_changed.set()
            if not warned:
                log.warning("No answer from the audio system; trying again until it does")
                warned = True
            self._audio_changed.set()
            await asyncio.sleep(RETRY_SECONDS)

    async def _mix(self, audio: Desktop) -> None:
        """Writes first and reads after, so an old value never overrides a newer turn."""
        mixer = self.mixer
        self._audio_changed.set()
        while True:
            await self._audio_changed.wait()
            self._audio_changed.clear()
            # Only what is waiting now, or a dial that keeps turning would hold up the reading.
            writes = dict(mixer.pending)
            mixer.pending.clear()
            for (number, what), value in writes.items():
                targets = mixer.channels[number].targets
                if what == "level":
                    self.quiet.turned(number, value)
                if not targets and number == MIC:
                    targets = [Target("source", DEFAULT_MIC, 0, False)]
                for target in targets:
                    if what == "mute":
                        await audio.set_muted(target, bool(value))
                    else:
                        await audio.set_level(target, value)
            snapshot = await audio.read()
            self.synth.may_rest = isinstance(audio, Audio) and audio.stay_open
            mixer.update(snapshot)
            self._hear_inputs()
            if await self.quiet.apply(audio, snapshot, time.monotonic(), self._save_owed):
                self._audio_changed.set()
            if snapshot is None:  # maybe only this once, and nothing else would ask again
                self._loop.call_later(RETRY_SECONDS, self._audio_changed.set)
            self._light_changed.set()
            self._changed.set()
            if mixer.pending:
                self._audio_changed.set()
            await asyncio.sleep(AUDIO_SECONDS)

    def _hear_inputs(self) -> None:
        if self.voice and isinstance(self.audio, Audio):
            everything = self.audio.everything
            self.effects.tuning.found(inputs(everything) if everything else [])
            self.voice.everything = everything
            self.voice.looks += 1

    async def _pump(self) -> None:
        while True:
            self.synth.pump()
            now = time.monotonic()
            if self.recorder:
                self.recorder.tick(now)
            changed = self.modes.tick(now) | self.jam.tick()
            if self.voice:
                if self.voice.needs_look:
                    self._audio_changed.set()
                changed |= self.voice.tick(now, self._no_take())
            if self.lessons.tick(now) or changed:
                self._light_changed.set()
                self._changed.set()
            self._follow_call()
            self._follow_focus(now)
            if self.code.sound_due(now) and self._may_sound():
                self.synth.alert(self.code.alert.value)
            # While Lessons counts, wake on the beat and not up to one pump after it.
            wait = self.lessons.due - time.monotonic()
            await asyncio.sleep(max(0, min(PUMP_SECONDS, wait)))

    def _follow_call(self) -> None:
        now = time.monotonic()
        changed = self.call.tick(now)  # first, because it ends push-to-talk when a call ends
        # A lost extension does not end the call, and Call mode has the warnings.
        in_call = self.link.calls > 0 or self.link.lost
        changed |= self.modes.block_views(in_call, now)
        if self.auto_call:
            changed |= self.modes.follow_call(in_call, self.call, now)
        if changed:
            self._light_changed.set()
            self._changed.set()
        if self.quiet.follow(self.link.calls > 0, self.link.lost, now) or self.mixer.pending:
            self._audio_changed.set()

    def _follow_focus(self, now: float) -> None:
        """The end of a focus or a break has a soft sound, where that disturbs nobody."""
        ended = self.code.focus.tick(now)
        if not ended:
            return
        if self._may_sound():
            self.synth.chime(rising=ended == BREAK)
        self._refresh()

    def _may_sound(self) -> bool:
        """Whether a soft sound would disturb neither a call nor what the player plays."""
        jam, lessons = self.jam, self.lessons
        playing = jam.playing or jam.ringing or jam.held
        playing = playing or lessons.beat_from is not None or lessons.ringing or lessons.held
        # `in_call` also after a lost extension, because the call may go on.
        return not (playing or self.call.strip()["in_call"] or jam.muted)

    async def _save_owed(self, owed: dict[str, object]) -> None:
        text = json.dumps(owed, indent=1)
        await self._loop.run_in_executor(self._writer, memory.save, self._owed, text)

    async def _end_quiet(self, audio: Desktop) -> None:
        """The last chance to turn music and games up again. The last look confirms it."""
        self.quiet.end()
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(QUIET_STOP_SECONDS):
                while True:
                    look = await audio.read()
                    changed = await self.quiet.apply(audio, look, time.monotonic(), self._save_owed)
                    if look is not None and not changed and not self.quiet.settling:
                        return
                    await asyncio.sleep(QUIET_STOP_SECONDS / 30)

    async def _draw(self) -> None:
        while True:
            await self._changed.wait()
            self._changed.clear()
            view = self.view()
            if self.tablet:
                self.tablet.put(public(view, self.modes.current.pads(), self._recorded()))
            await self.display.show(view)
            await asyncio.sleep(PAGE_SECONDS)

    async def close(self) -> None:
        if self.voice:
            self.voice.microphone.forget()
        self.modes.stop()
        if self.audio:  # nothing writes what the mixer still wants, so this does
            await mute_if_left_open(self.audio, self.data)
            await self._end_quiet(self.audio)
        await self._write(self._settings())
        await asyncio.to_thread(self._writer.shutdown)  # waits for the last write
        if self.recorder:
            await asyncio.to_thread(self.recorder.close)
        if self.voice:
            await self.voice.close()
        for pad in range(1, 17):
            self.minilab.light(pad, "off")
            await asyncio.sleep(LIGHT_SECONDS)
        self.minilab.close()
        await self.display.stop()
        if self.tablet:
            await self.tablet.stop()
        self.synth.close()


def desktop_audio(apps: Apps) -> Desktop:
    if not system.MAC:
        return Audio(apps=apps)
    from .coreaudio import CoreAudio

    return MacAudio(CoreAudio(), apps)


async def serve(port: int) -> None:
    from .sound import Synth

    file = config_file()
    audio = desktop_audio(load(file))
    if system.MAC:
        log.info(system.MAC_LACKS)
    songs = file.with_name("songs.toml")
    prompts = file.with_name("prompts.toml")
    app = Fifthwheel(
        Synth(),
        audio,
        port,
        auto_call=auto_call_mode(file),
        quiet=quiet_in_calls(file),
        songs=songs,
        prompts=prompts,
        calendar=address(file),
        recordings=music_folder(),
        tablet=port + 1 if on_tablet(file) else None,
    )
    if not system.MAC:  # there, a look into Documents may ask the player for permission
        app.link.newest = extension_folder.refresh()
    running = asyncio.create_task(app.run())
    icon = None
    if sys.platform == "linux":
        from .tray import show_icon

        # A task of its own, so that nothing that goes wrong with it can stop the app.
        icon = asyncio.create_task(
            show_icon(port, lambda: app.minilab.connected, quit=running.cancel)
        )
    for number in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(number, running.cancel)
    try:
        await running
    except asyncio.CancelledError:
        log.info("Stopping")
    finally:
        if icon:
            icon.cancel()
        await app.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="fifthwheel", description=__doc__)
    parser.add_argument("--port", type=int, default=PORT, help="for the page (default %(default)s)")
    parser.add_argument("--apps", action="store_true", help="list what plays now and its dial")
    parser.add_argument(
        "--setup", action="store_true", help="fetch the sounds, say what is missing"
    )
    parser.add_argument(
        "--extension", action="store_true", help="copy the Chrome extension to Documents"
    )
    parser.add_argument("--install-service", action="store_true", help="start after every login")
    parser.add_argument("--remove-service", action="store_true", help="undo --install-service")
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if system.MAC and options.apps:
        sys.exit("--apps works on Linux only. On a Mac, dials 11-15 do nothing.")
    if options.apps:
        audio = Audio(apps=load(config_file()))
        print(describe(asyncio.run(audio.playing()), audio.apps))
        return
    if options.install_service or options.remove_service:
        login = service_mac if system.MAC else service
        print(login.install() if options.install_service else login.remove())
        return
    if options.setup:
        sys.exit(0 if setup() else 1)
    if options.extension:
        print(extension_folder.install())
        return
    if problem := cannot_start():
        sys.exit(problem)
    asyncio.run(serve(options.port))
