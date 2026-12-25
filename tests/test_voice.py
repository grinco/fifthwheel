"""The sung take: the whole app and the real synth on a private audio system. No real microphone."""

import asyncio
import contextlib
import json
import os
import signal
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from test_app import running, until
from test_effects import menu
from test_sound import clips_from

from fifthwheel import sound
from fifthwheel.audio import Audio
from fifthwheel.device import DialTurn, Key, Pad
from fifthwheel.effects import PAD_ALL
from fifthwheel.inputs import OWN_NAME, Input, linked
from fifthwheel.microphone import Microphone, clock_of
from fifthwheel.take import read_wav
from fifthwheel.tune import pitches
from fifthwheel.tuner import Tuner
from fifthwheel.tuning import CHORD, KEY, MELODY, ONE

RATE = 48000
OLD = clips_from() > 32767  # FluidSynth 2.3, as in Ubuntu 24.04


@pytest.fixture
def studio(desktop, monkeypatch):
    """A desktop with a session manager and one input, "Singer", which hears nothing yet."""
    desktop.session_manager()
    desktop.input("singer", **{"node.description": "Singer"})
    monkeypatch.setenv("PIPEWIRE_RUNTIME_DIR", desktop.env["XDG_RUNTIME_DIR"])  # for the synth
    monkeypatch.setattr("fifthwheel.app.SCAN_SECONDS", 0.05)
    if OLD:  # its PipeWire driver ends without a lock, and sometimes aborts the whole program
        monkeypatch.setattr(sound.Player, "delete", lambda _: None)
    return desktop


def singing(port, studio, tmp_path):
    env = {k: v for k, v in studio.env.items() if k != "HOME"}
    audio = Audio(studio.server)
    audio.env |= env
    return running(port, audio, data=tmp_path / "data", recordings=tmp_path / "Music",
                   driver="pipewire")  # fmt: skip


def tap(app):
    app.voice.pad(True, time.monotonic())
    app.voice.pad(False, time.monotonic())


async def state(app, name, seconds=8.0):
    await until(lambda: app.voice.state.name == name, seconds)


async def kept(app, bars=1):
    """Records a take, from the count-in to the moment it can be heard."""
    for _ in range(3):
        app.voice.take = app.voice.why = None
        tap(app)
        await state(app, "RECORDING")
        await until(lambda: app.voice._place() > 4 * (app.voice._new.begins + bars) - 1, 10)
        app.voice.pad(True, 0)
        await until(lambda: app.voice.take or app.voice.why, 10)
        if app.voice.take or "too busy" not in app.voice.why.text:
            break  # otherwise sound was missing, because of all that runs beside this test
    return app.voice.take


def sing(studio, tmp_path, sounds, name="singer"):
    """These channels are what the input hears, once."""
    file = tmp_path / f"{name}.wav"
    with wave.open(str(file), "wb") as output:
        output.setnchannels(len(sounds))
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes((np.stack(sounds, 1) * 32767).astype("<i2").tobytes())
    aux = ",".join(f"AUX{i}" for i in range(len(sounds)))
    studio.apps.append(subprocess.Popen(
        ["pw-play", "--channel-map", aux, "-P", "{node.name=song stream.dont-remix=true}", str(file)],
        env=studio.env, stderr=subprocess.DEVNULL))  # fmt: skip

    def ports(node, kind):
        return [p for p in studio.run("pw-link", kind).split() if p.startswith(f"{node}:")]

    studio._until(lambda: len(ports("song", "-o")) == len(sounds))
    for out, into in zip(ports("song", "-o"), ports(name, "-i"), strict=True):
        studio.link(out, into)


def recorders(studio):
    return [n for n in json.JSONDecoder().raw_decode(studio.run("pw-dump"))[0] if
            ((n.get("info") or {}).get("props") or {}).get("node.name") == "fifthwheel-voice"]  # fmt: skip


async def choose(app, name="Singer"):
    await until(lambda: app.mixer.mic == "live", 10)
    await until(lambda: name in [one.name for one in app.effects.tuning.inputs])
    while app.effects.tuning.chosen != name:
        app.effects.tuning.handle(DialTurn(1, 1), 0)
    app.jam.dials[2].set(120)  # so that a bar is 2 s
    app.jam._apply(2)


def card(studio):
    """The rate and the samples a round of the speakers' clock."""
    clock = clock_of(studio.run("pw-top", "-b", "-n", "2"), "fluidsynth")
    return clock and clock[1:]


@pytest.mark.parametrize("rate", [44100, 48000, 96000])
async def test_a_take_starts_and_ends_on_the_bar(
    studio, unused_tcp_port, tmp_path, rate, monkeypatch, caplog
):
    """The input hears the drums of the synth, so the take must have them on their beats."""
    studio.run("pw-metadata", "-n", "settings", "0", "clock.force-rate", str(rate))
    studio.link("speakers:monitor_FL", "singer:input_MONO")
    monkeypatch.setattr(sound, "REST_SECONDS", 0.2)
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        await choose(app)
        before = await asyncio.to_thread(card, studio)
        assert before[1] == rate
        if waker := app.synth._waker:  # it wakes the sound card. Not before PipeWire 1.6
            await until(lambda: not waker._awake)
        tap(app)
        assert app.voice.pad_state().blink and "headphones" in app.voice.words()
        await state(app, "RECORDING")
        assert app.view()["recording"].startswith("Recording your voice")
        during = await asyncio.to_thread(card, studio)
        await until(lambda: app.voice._place() > 7.2)
        app.voice.pad(True, 0)  # just before the third bar begins
        await until(lambda: app.voice.take or app.voice.why)
        assert app.voice.take, app.voice.why
        assert app.voice.take.bars == 2
        assert app.view()["recording"] == ""
        assert before == during == await asyncio.to_thread(card, studio)
        assert not recorders(studio)
        assert "clock" not in caplog.text and "delay" not in caplog.text  # both were found
        take = read_wav(app.voice.take.original)
    assert len(take) == (4 + 0.2) * RATE
    late = hits_late_by(take, app)
    print("late by ms", np.round(late, 1))
    # From the speakers to this input it takes one or two rounds of 5 ms more than to a singer.
    # On a busy computer one round of 5.3 ms may slip, and FluidSynth 2.3 is exact only to 1.5 ms.
    first, last = (-8, 3) if OLD else (-4, 13)
    assert np.ptp(late) < 7 and first < late.min() and late.max() < last


async def test_a_short_take_waits_for_the_delays(studio, unused_tcp_port, tmp_path, monkeypatch):
    """The microphone does not: it closes at the end of the take."""
    asked, answer = asyncio.Event(), Microphone._ask_delays

    async def slow(self, input):
        await answer(self, input)
        found, self._late = self._late, 0
        await asked.wait()
        self._late = found + 100

    monkeypatch.setattr(Microphone, "_ask_delays", slow)
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        await choose(app)
        sing(studio, tmp_path, [tone(57)])
        tap(app)
        await state(app, "RECORDING")
        app.voice.pad(True, 0)
        await until(lambda: app.voice._sung)
        assert not app.voice.microphone.is_open and app.voice.microphone.heard
        app.jam.handle(Pad(14, True, 100), 0)  # the beat ends, but the take is complete
        await asyncio.sleep(0.3)
        assert app.voice.state.name == "CLOSING" and not app.voice.why
        cuts, cut = [], app.voice.microphone.frame_at
        monkeypatch.setattr(app.voice.microphone, "frame_at",
                            lambda ms: cuts.append(app.voice.microphone._late) or cut(ms))  # fmt: skip
        asked.set()
        await until(lambda: app.voice.take, 10)
        assert cuts and min(cuts) > 100  # with the answer, and not with a guess


async def test_a_stop_waits_for_the_tuner(tmp_path):
    """Or it could write sung sound while its folder is deleted."""

    def children():
        command = ["pgrep", "-P", str(os.getpid())]
        found = subprocess.run(command, capture_output=True, text=True, check=False)
        return {pid for pid in found.stdout.split() if Path("/proc", pid).exists()}

    before, tuner = children(), Tuner()
    sung = [tone(57, 1).astype("<f4").tobytes()] * 60
    for i in "12":  # the second one takes the place of the first
        files = {name: str(tmp_path / f"{name}{i}") for name in ("original", "sung", "finished")}
        cut = {"channels": 1, "first": 0, "frames": 60 * RATE}
        tuner.start({**files, "by": 2, "cut": cut}, sung)
        await asyncio.sleep(0.4)
    assert children() - before
    await tuner.close()
    assert not children() - before


def hits_late_by(take, app):
    """ms, for the first drum of each half bar, compared with a synth that plays them alone."""
    copy = sound.Synth(driver=None)
    copy.beat_start(app.jam._pattern, 120)
    heard = []
    for _ in range(180):
        copy.pump()
        heard.append(copy._synth.get_samples(RATE // 40).reshape(-1, 2)[:, 0] / 32768)
    begins = round(copy.bar_at(0) * RATE / 1000)
    copy.close()
    alone = np.concatenate(heard)[begins:]
    found = []
    for beat in (0, 2, 4, 6):
        at = beat * RATE // 2
        pattern = alone[at : at + 4000]
        spare = RATE // 10
        near = take[spare + at - 2400 : spare + at + 6400]
        like = np.correlate(near, pattern, "valid")
        found.append((like.argmax() - 2400) * 1000 / RATE)
    return np.array(found)


@pytest.mark.parametrize("rate", [44100, 96000])
async def test_the_microphone_does_not_change_the_rate_of_the_card(studio, rate):
    """The card may run at three rates here, so whoever asks for another one gets it."""
    studio.run("pw-metadata", "-n", "settings", "0", "clock.allowed-rates", "[ 44100 48000 96000 ]")
    studio.run("pw-metadata", "-n", "settings", "0", "clock.rate", str(rate))
    env = {k: v for k, v in studio.env.items() if k != "HOME"}
    began = time.monotonic()
    microphone = Microphone(lambda: round(1000 * (time.monotonic() - began)), env)
    microphone.open(Input("Singer", "singer", 0, ("MONO",), False))
    try:
        await until(lambda: microphone.frames > RATE)
        top = await asyncio.to_thread(studio.run, "pw-top", "-b", "-n", "2")
        assert clock_of(top, OWN_NAME)[2] == rate
    finally:
        microphone.forget()


SECOND = np.arange(RATE) / RATE


def tone(note, seconds=30, loud=0.2):
    """Like a voice: many overtones."""
    hertz = 440 * 2 ** ((note - 69) / 12)
    second = sum(np.sin(2 * np.pi * round(hertz) * k * SECOND) / k for k in range(1, 9))
    return np.tile(second * loud / 2, seconds)


def pitch(sound):
    found = pitches(sound)
    return float(np.nanmedian(found))


async def test_the_loudest_channel_is_used_and_tuned(studio, unused_tcp_port, tmp_path):
    """An audio interface with several channels, and the singer in the third one."""
    studio.input("desk", "aux0,aux1,aux2,aux3", **{"node.description": "Desk"})
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        await choose(app, "Desk")
        quiet = tone(50, loud=0.02)
        sing(studio, tmp_path, [quiet, quiet, tone(57.4), quiet], "desk")
        take = await kept(app)
        assert take, app.voice.why
        assert pitch(read_wav(take.original)) == pytest.approx(57.4, abs=0.1)
        assert os.path.getsize(take.finished) == os.path.getsize(take.sung)
        assert app.voice.pad_state().label == "Voice: on"


async def test_silence_is_not_kept(studio, unused_tcp_port, tmp_path):
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        await choose(app)
        assert not await kept(app)
        assert "Nothing was heard" in app.voice.next()


async def test_an_input_that_is_unplugged_ends_the_take(studio, unused_tcp_port, tmp_path):
    """And nothing that another program plays gets into it, which may be a call."""
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        await choose(app)
        studio.play("Some call", "call")
        tap(app)
        await state(app, "RECORDING")
        microphone, sources = app.voice.microphone, set()
        studio.run("pactl", "unload-module", studio.module("singer"))
        until_then = time.monotonic() + 2
        while time.monotonic() < until_then:  # a hundred looks at where it listens now
            await asyncio.sleep(0.02)
            source = linked(app.audio.everything or {"clients": [], "source_outputs": []})
            sources.add(source)
        assert app.voice.why and app.voice.take is None and not microphone.heard
        assert not recorders(studio)
        assert len(sources - {None}) <= 1, "it went on with another source"


async def test_without_its_input_the_microphone_hears_nothing_else(studio):
    """PipeWire would go on with what the speakers play. Here there is no app that ends the take."""
    began = time.monotonic()
    env = {k: v for k, v in studio.env.items() if k != "HOME"}
    microphone = Microphone(lambda: round(1000 * (time.monotonic() - began)), env)
    studio.default("source", "mic")
    noise = ["sh", "-c", "while :; do head -c 4096 /dev/urandom; done | pacat --raw"]
    studio.apps.append(subprocess.Popen(noise, env=studio.env, start_new_session=True))  # noqa: ASYNC220
    studio.link("speakers:monitor_FL", "mic:input_FL")  # so every other source is loud
    microphone.open(Input("Singer", "singer", 0, ("MONO",), False))
    try:
        await until(lambda: microphone.frames > RATE // 2)
        studio.run("pactl", "unload-module", studio.module("singer"))
        with contextlib.suppress(AssertionError):
            await until(lambda: microphone.wrong, 2)
        heard = np.frombuffer(b"".join(microphone.heard), "<f4")
        # The last block of PipeWire 1.0 is not sound but whatever was in the memory. No matter:
        # the take ends there and is not kept.
        assert np.abs(heard[:-1024]).max() == 0
        assert microphone.wrong == "the input went away"
    finally:
        microphone.forget()
        os.killpg(studio.apps[-1].pid, signal.SIGKILL)


@pytest.mark.parametrize(
    "why", ["call", "program", "mute", "mode", "beat", "stop", "alone", "tempo", "input"]
)
async def test_what_ends_a_take(studio, unused_tcp_port, tmp_path, why):
    async with singing(unused_tcp_port, studio, tmp_path) as (app, fake):
        await choose(app)
        voice = app.voice
        tap(app)
        await until(lambda: voice.microphone.frames > 0)
        if why == "call":
            app.link.calls = 1
        elif why == "program":
            studio.play("Phone", "phone", record="headset")
        elif why == "mute":
            studio.pactl("set-source-mute", "mic", "1")
        elif why == "mode":
            await menu(app, fake, 2)
        elif why == "beat":
            app.jam.handle(Pad(14, True, 100), 0)
        elif why == "stop":
            app.jam.stop()
        elif why == "alone":  # and a recording of the jam goes on
            app.jam.press_menu(7)
            assert app.recorder.on
            voice.stop()
            assert not voice.microphone.is_open and app.recorder.on and app.jam.playing
        elif why == "tempo":
            app.jam.dials[2].set(100)
        elif why == "input":
            app.effects.tuning.handle(DialTurn(1, -40), 0)
        await until(lambda: voice.why)
        assert (voice.state.name, voice.take) == ("NONE", None)
        assert not voice.microphone.is_open and not voice.microphone.heard
        await until(lambda: not recorders(studio), 1)
        texts = {"call": "A call", "program": "Phone", "mute": "Tap dial 9", "mode": "stopped",
                 "beat": "beat", "stop": "stopped", "alone": "stopped", "tempo": "tempo", "input": "input"}  # fmt: skip
        assert texts[why] in voice.why.text
        assert (
            studio.pactl("get-source-mute", "mic")
            .strip()
            .endswith("yes" if why == "mute" else "no")
        )
        app.link.calls = 0


async def test_the_microphone_stays_closed_while_it_may_not_open(studio, unused_tcp_port, tmp_path):
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        voice = app.voice
        tap(app)  # no input is chosen
        assert voice.pad_state().label == "Choose an input in Effects"
        assert not app.jam.playing
        await choose(app)
        studio.pactl("set-source-mute", "mic", "1")
        await until(lambda: app.mixer.mic == "muted")
        opened = []
        voice.microphone.open = opened.append
        tap(app)
        await until(lambda: voice.why)
        assert "Tap dial 9" in voice.next() and not opened


async def test_a_voice_over_a_loop_with_effects_in_a_recording(studio, unused_tcp_port, tmp_path):
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        await choose(app)
        jam, effects, player = app.jam, app.effects, app.synth
        app.tracks.handle(Pad(12, True), 0)
        await until(
            lambda: jam.loop.start is not None and jam.playing and app.voice._place() > 0.1, 8
        )
        jam.handle(Key(59, 90), 0)
        app.tracks.handle(Pad(12, True), 0)
        await until(lambda: jam.loop.layers, 8)
        jam.handle(Key(59, 0), 0)
        (note,) = jam.loop.layers[0]
        played = note.key
        effects.tuning.dials[2].set((KEY, CHORD, MELODY, ONE).index(MELODY))
        effects.echo.on = True
        effects.echo.dials[1].set(80)
        sing(studio, tmp_path, [tone(played + 0.8)])
        take = await kept(app)
        assert take, app.voice.why
        assert dict(take.made.polish)["repeat"] and take.melody
        heard = finished(take)
        assert pitch(heard[round(0.4 * RATE) : round(1.4 * RATE)]) == pytest.approx(
            played, abs=0.15
        )
        assert len(heard) > len(finished(take, "sung"))  # the echo goes on
        await until(lambda: player.voice_sounds, 8)
        jam.press_menu(7)
        assert player._voice._part.file == take.finished
        effects.handle(Pad(PAD_ALL, True), 0)
        await until(lambda: player._voice._part and player._voice._part.file == take.sung, 5)
        assert not app.voice._tuner.busy  # nothing had to be made for it
        await asyncio.sleep(0.5)
        jam.press_menu(7)
        original = read_wav(take.original)
        await until(lambda: list((tmp_path / "Music").rglob("*voice 1.wav")))
        await until(lambda: not app.recorder.busy)
        (copy,) = (tmp_path / "Music").rglob("*voice 1.wav")
        assert np.array_equal(read_wav(copy), original)
        await until(lambda: player.voice_sounds, 8)
        jam.press_menu(7)
        app.voice.stop()
        assert not player.voice_sounds
        await asyncio.sleep(2.5)  # more than a bar, and the beat goes on
        assert jam.playing and not player.voice_sounds and app.recorder.on
        jam.stop()
        jam.start_beat()
        await until(lambda: player.voice_sounds, 8)  # it is not forgotten
        jam.stop()
        assert not player.voice_sounds
        # Clearing takes the voice away too, and the next press brings it back.
        app.voice.clear()
        assert app.voice.take is None and app.voice.can_bring_back
        app.voice.bring_back()
        assert app.voice.take is take


def finished(take, which="finished"):
    """The samples in its sound font."""
    data = Path(getattr(take, which)).read_bytes()
    at = data.index(b"smpl") + 4
    return (
        np.frombuffer(data[at + 4 :][: int.from_bytes(data[at : at + 4], "little")], "<i2") / 32768
    )


async def test_a_take_is_gone_after_a_stop(studio, unused_tcp_port, tmp_path):
    async with singing(unused_tcp_port, studio, tmp_path) as (app, _):
        await choose(app)
        sing(studio, tmp_path, [tone(57)])
        assert await kept(app), app.voice.why
        folder = tmp_path / "data/voice"
        assert folder.stat().st_mode & 0o77 == 0 and len(list(folder.iterdir())) == 3
        assert "Singer" not in app._settings()
        app.voice.pad(True, time.monotonic() - 1)  # held: a new one is recorded
        await until(lambda: app.voice.microphone.frames > 0)
    assert not folder.exists()
    assert not recorders(studio)


KILLED = """
import asyncio, signal, sys
from array import array
from fifthwheel.inputs import Input
from fifthwheel.microphone import Microphone
from fifthwheel.tuner import Tuner
signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGPIPE])  # as FluidSynth 2.3 does
async def main():
    microphone, tuner = Microphone(lambda: 0), Tuner()
    microphone.open(Input("Singer", "singer", 0, ("MONO",), False))
    while microphone.frames < 1000:
        await asyncio.sleep(0.01)
    tuner.start({"original": sys.argv[1], "sung": sys.argv[1] + " sung.sf2",
                 "finished": sys.argv[1] + ".sf2", "by": 2,
                 "cut": {"channels": 1, "first": 0, "frames": 60 * 48000}},
                [array("f", [0.1, 0.1, -0.1, 0.1] * 12000).tobytes()] * 60)
    await asyncio.sleep(0.5)  # it works on this for a second or more
    print("open", flush=True)
    await asyncio.sleep(60)
asyncio.run(main())
"""


async def test_a_crash_ends_the_microphone_and_the_tuner(studio, tmp_path):
    app = subprocess.Popen(  # noqa: ASYNC220
        [sys.executable, "-c", KILLED, str(tmp_path / "take")],
        stdout=subprocess.PIPE, text=True, env={**os.environ, **studio.env},
    )  # fmt: skip
    assert app.stdout.readline() == "open\n"
    assert recorders(studio)
    found = subprocess.run(  # noqa: ASYNC221
        ["pgrep", "-P", str(app.pid)], capture_output=True, text=True, check=True
    )
    children = [Path("/proc", pid) for pid in found.stdout.split()]
    assert len(children) == 2
    app.send_signal(signal.SIGKILL)
    app.wait()
    app.stdout.close()
    await until(lambda: not recorders(studio) and not any(c.exists() for c in children), 1)
    await asyncio.sleep(2.5)  # by when it would have written the tuned take
    assert not Path(f"{tmp_path}/take.sf2").exists()
