"""The equaliser in the path of the sound, on a private PipeWire with the real WirePlumber.

It needs newer ones than Ubuntu 24.04 has, so CI runs this file on Fedora.
"""

import asyncio
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time

import numpy as np
import pytest
from conftest import Desktop

from fifthwheel.audio import EQUALISER, Audio, equalised
from fifthwheel.chain import NEEDS, SILENT, Chain, _missing, follow_effects, module
from fifthwheel.device import Pad
from fifthwheel.effects import Effects
from fifthwheel.equaliser import BANDS, lowered, place_of, response

HERTZ = [hertz for _, hertz in BANDS]
RATES = (44100, 48000, 96000, 192000, 384000, 768000)
NO_HARDWARE = """wireplumber.profiles = { main = {
    hardware.audio = disabled, hardware.bluetooth = disabled, hardware.video-capture = disabled
    support.reserve-device = disabled, monitor.alsa.reserve-device = disabled
    monitor.alsa-midi = disabled, support.portal-permissionstore = disabled
    support.logind = disabled } }"""


class Desk(Desktop):
    """With two outputs that count as devices, and the real session manager."""

    def start(self):
        settings = self.folder / "config/pipewire/pipewire.conf.d/defaults.conf"
        rates = " ".join(map(str, RATES))
        settings.write_text(f"context.properties = {{ default.clock.allowed-rates = [ {rates} ] }}")
        manager = self.folder / "config/wireplumber/wireplumber.conf.d"
        manager.mkdir(parents=True, exist_ok=True)
        (manager / "no-hardware.conf").write_text(NO_HARDWARE)
        self.env["DBUS_SYSTEM_BUS_ADDRESS"] = "disabled:"
        self.env["XDG_STATE_HOME"] = str(self.folder / "state")
        self.servers = [self._spawn("pipewire")]
        self._until(lambda: self.run("pw-cli", "info", "0"))
        self.servers += [self._spawn("wireplumber"), self._spawn("pipewire-pulse")]
        self._until(lambda: self.run("pactl", "info"))
        for name in ("speakers", "headset"):
            self.output(name)
        self.run("pactl", "set-default-sink", "speakers")
        self._until(lambda: ": speakers\n" in self.run("pactl", "info"))

    def output(self, name, places="front-left,front-right", more=""):
        assert self.run(
            "pactl", "load-module", "module-null-sink", f"sink_name={name}", "channels=2",
            f"channel_map={places}", f"sink_properties=device.id=77 {more}",
        )  # fmt: skip

    def music(self, sound, rate=48000, channels=1):
        """An app that plays this once, as raw samples."""
        path = self.folder / f"{time.monotonic_ns()}.raw"
        np.asarray(sound, dtype=np.float32).tofile(path)
        return self._app("pw-cat", "--raw", "-p", *_format(rate, channels), str(path))

    @contextlib.contextmanager
    def recording(self, output="speakers", rate=48000, place="FL"):
        """What comes out of the device itself, linked by hand. The list is filled at the end."""
        path = self.folder / f"{time.monotonic_ns()}.raw"
        name = f"recorder-{path.stem}"
        alone = json.dumps({"node.name": name, "node.autoconnect": False})
        app = self._app(
            "pw-cat", "--raw", "-r", "--target", "0", "-P", alone, *_format(rate, 1), str(path)
        )
        ports = f"{output}:monitor_{place}", f"{name}:input_MONO"
        self._until(lambda: self.run("pw-link", *ports))
        heard = []
        yield heard
        app.send_signal(signal.SIGINT)
        app.wait(5)
        raw = path.read_bytes()
        heard.extend(np.frombuffer(raw[: len(raw) // 4 * 4], dtype=np.float32))

    def path(self):
        """The nodes that each playing app and the equaliser feed."""
        return self.run("pw-link", "-l")

    def stop_manager(self):
        self.servers[1].kill()
        self.servers[1].wait()

    def start_manager(self):
        self.servers[1] = self._spawn("wireplumber")

    def _app(self, *command, stdin=None):
        app = subprocess.Popen(
            command,
            env={**os.environ, **self.env},
            stdin=stdin,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.apps.append(app)
        return app


def _format(rate, channels):
    return "--format", "f32", "--rate", str(rate), "--channels", str(channels)


@pytest.fixture
def desk(tmp_path_factory, monkeypatch):
    for program in ("pipewire", "wireplumber", "pipewire-pulse", "pw-cat", "pw-cli", "setpriv"):
        if not shutil.which(program):
            pytest.skip(f"{program} is not installed")
    desk = Desk(tmp_path_factory.mktemp("desk"))
    for name in ("PIPEWIRE_RUNTIME_DIR", "XDG_RUNTIME_DIR", "PULSE_SERVER"):
        monkeypatch.setenv(name, desk.env[name])
    yield desk
    desk.stop()


@contextlib.asynccontextmanager
async def following(audio):
    """The part of the app that this file is about, which also reads as often as the app would."""
    effects = Effects()

    async def read():
        while True:
            await audio.read()
            await asyncio.sleep(0.1)

    tasks = [
        asyncio.create_task(follow_effects(effects, audio, lambda: None)),
        asyncio.create_task(read()),
    ]
    try:
        yield effects
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def until(check, seconds=8):
    for _ in range(int(seconds / 0.05)):
        if check():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("it did not happen")


def switch(effects):
    effects.handle(Pad(1, True), 0)
    effects.handle(Pad(1, False), 0)


def turn(effects, gains):
    for dial, gain in zip(effects.equaliser.dials, gains, strict=True):
        dial.value = place_of(gain)


def tones(hertz, seconds, rate=48000, loud=0.05):
    times = np.arange(int(seconds * rate)) / rate
    return sum(loud * np.sin(2 * np.pi * one * times) for one in hertz)


def level(sound, hertz, rate=48000):
    sound = np.asarray(sound, dtype=float)
    window = np.hanning(len(sound))
    wave = np.exp(-2j * np.pi * hertz * np.arange(len(sound)) / rate)
    return 2 * abs(np.sum(sound * window * wave)) / window.sum()


async def test_off_is_exactly_the_music_and_leaves_nothing_behind(desk):
    noise = np.random.default_rng(1).uniform(-0.9, 0.9, 48000 * 2).astype(np.float32)

    def untouched(heard):
        """The longest part of the noise that came out, bit by bit the same."""
        heard = np.array(heard, dtype=np.float32)
        start = np.flatnonzero(heard)[0]
        same = np.flatnonzero(noise == heard[start])
        if not len(same):
            return False
        first = same[0]
        size = min(len(noise) - first, len(heard) - start, 48000)
        assert size == 48000
        return np.array_equal(heard[start : start + size], noise[first : first + size])

    async with following(Audio()) as effects:
        for on in (False, True, False):
            if effects.equaliser.on != on:
                switch(effects)
                await until(lambda on=on: effects.equaliser.state == ("On" if on else ""))
            turn(effects, [6.0] * 8)
            await asyncio.sleep(0.4)
            with desk.recording() as heard:
                app = desk.music(noise)
                await asyncio.to_thread(app.wait, 10)
            assert untouched(heard) != on
            assert (EQUALISER in desk.path()) == on


@pytest.mark.parametrize("rate", RATES)
async def test_the_bands_at_the_rate_of_the_music(desk, rate):
    """The graph runs at the rate of the file, also with the equaliser on, and so do its bands."""
    gains = [6.0, 5.0, 2.0, 0.0, 0.0, -3.0, 0.0, 4.0]
    async with following(Audio()) as effects:
        switch(effects)
        turn(effects, gains)
        await until(lambda: effects.equaliser.state == "On")
        desk.music(tones(HERTZ, 6, rate), rate)
        await asyncio.sleep(1.5)
        with desk.recording(rate=rate) as heard:
            await asyncio.sleep(1.5)
        used = desk.run("pw-top", "-b", "-n", "2").split("\n")
        await until(lambda: effects.equaliser.state == "On")
    row = [line.split() for line in used if line.split()[-1:] == ["speakers"]][-1]
    assert row[3] == str(rate)
    middle = heard[len(heard) - rate :]
    down = lowered(gains)
    for hertz in HERTZ:
        got = 20 * np.log10(level(middle, hertz, rate) / 0.05)
        assert got == pytest.approx(response(gains, hertz, rate) - down, abs=0.05), hertz


async def test_one_running_filter_takes_every_rate(desk, monkeypatch):
    """Also the second chain, which was silent when the filter started."""
    starts, start = [], Chain.start
    monkeypatch.setattr(Chain, "start", lambda *known: starts.append(1) or start(*known))
    gains = [6.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 4.0]
    async with following(Audio()) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On")
        turn(effects, gains)
        await asyncio.sleep(0.5)
        for rate in (44100, 192000, 48000):
            app = desk.music(tones(HERTZ, 3, rate), rate)
            await asyncio.sleep(1)
            with desk.recording(rate=rate) as heard:
                await asyncio.sleep(1.2)
            row = desk.run("pw-top", "-b", "-n", "2").split("\n")
            row = [line.split() for line in row if line.split()[-1:] == ["speakers"]][-1]
            assert row[3] == str(rate)
            for hertz in HERTZ:
                got = 20 * np.log10(level(heard[-rate // 2 :], hertz, rate) / 0.05)
                right = response(gains, hertz, rate) - lowered(gains)
                assert got == pytest.approx(right, abs=0.05), (rate, hertz)
            app.kill()
            app.wait()
    assert len(starts) == 1


async def test_turning_a_band_neither_clicks_nor_gets_louder(desk):
    async with following(Audio()) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On")
        desk.music(tones([300], 20, loud=0.9))
        await asyncio.sleep(1)
        with desk.recording() as heard:
            for step in range(12):
                turn(effects, [0, 0, step, step, 0, 0, 0, 0])
                await asyncio.sleep(0.2)
    sound = np.array(heard)[4800:-4800]
    assert len(sound) > 48000
    assert np.abs(sound).max() < 0.905
    # A click is energy far above the tone. Blocks, so that one click is not lost in the rest.
    for block in sound[: len(sound) // 2400 * 2400].reshape(-1, 2400):
        high = np.abs(np.fft.rfft(block * np.hanning(2400)))[200:]  # from 4 kHz
        assert high.max() / 600 < 0.9 * 10 ** (-60 / 20)


async def test_it_follows_to_another_device_and_no_dial_sees_it(desk, monkeypatch):
    audio = Audio()
    stop, during = Chain.stop, []
    monkeypatch.setattr(Chain, "stop", lambda c: during.append(audio.switching) or stop(c))
    async with following(audio) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On" and audio.equalised == "speakers")
        # An app that was once put on this device by hand. It goes along too.
        desk._app("pacat", "--device=speakers", "--client-name=Music", "/dev/zero")
        await until(lambda: "|<- Music:" in desk.path())
        snapshot = await audio.read()
        playing = [app for number in range(11, 17) for app in snapshot.get(number, [])]
        assert len(playing) == 1  # the equaliser's own stream is nobody's to turn or mute
        assert [s.id for s in audio.outputs.devices] == ["speakers", "headset"]
        assert await audio.use_output("headset") == ""
        await until(lambda: effects.equaliser.state == "On" and audio.equalised == "headset")
        assert during == [False]  # after all had moved, or an app could stay behind
        assert audio.outputs.current.id == "headset"
        await until(lambda: f"{EQUALISER}:playback_FL\n  |<- Music:" in desk.path())
        assert "speakers:playback_FL\n" not in desk.path()
        with desk.recording("headset") as heard:
            desk.music(tones([1000], 2))
            await asyncio.sleep(1.5)
        assert level(heard[-24000:], 1000) == pytest.approx(0.05, rel=0.01)
        with desk.recording("speakers") as heard:
            desk.music(tones([1000], 2))
            await asyncio.sleep(1)
        assert not np.any(heard)


async def test_a_call_that_shares_the_sound_gets_it_unchanged(desk):
    async with following(Audio()) as effects:
        switch(effects)
        turn(effects, [-12.0] * 8)
        await until(lambda: effects.equaliser.state == "On")
        path = desk.folder / "shared.raw"
        desk.music(tones([1000], 8))
        await asyncio.sleep(1)
        app = desk._app(
            "parec", "--latency-msec=50", "--device=@DEFAULT_MONITOR@", "--raw", "--format=float32le", "--rate=48000",
            "--channels=1", str(path),
        )  # fmt: skip
        with desk.recording() as heard:
            await asyncio.sleep(3)
        app.terminate()
        app.wait(5)
    shared = np.fromfile(path, dtype=np.float32, count=path.stat().st_size // 4)
    assert level(shared[48000:96000], 1000) == pytest.approx(0.05, rel=0.01)
    assert level(heard[-48000:], 1000) < 0.02


async def test_it_says_so_when_the_device_is_itself_an_effect(desk):
    """WirePlumber leads the sound past the equaliser then, so "On" would be wrong."""
    surround = desk._app("setpriv", "--pdeathsig", "KILL", "pw-cli", stdin=subprocess.PIPE)
    line = module("speakers", ["front-left", "front-right"], [0.0] * 8)
    line = line.replace(EQUALISER, "surround").replace("filter.smart = true", "")
    surround.stdin.write(line.encode() + b"\n")
    surround.stdin.flush()
    await until(lambda: "surround" in desk.run("pactl", "list", "short", "sinks"))
    async with following(Audio()) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On")
        desk.run("pactl", "set-default-sink", "surround")
        await until(lambda: "itself an effect" in effects.equaliser.state)
        assert EQUALISER not in desk.path()
        desk.run("pactl", "set-default-sink", "speakers")
        await until(lambda: effects.equaliser.state == "On")


async def test_the_sound_is_normal_again_after_a_crash(desk):
    program = (
        "import asyncio; from fifthwheel.audio import Audio; from fifthwheel.effects import Effects\n"
        "from fifthwheel.chain import follow_effects\n"
        "async def main():\n"
        "    effects, audio = Effects(), Audio(); effects.equaliser.on = True; await audio.read()\n"
        "    await follow_effects(effects, audio, lambda: None)\n"
        "asyncio.run(main())"
    )
    app = desk._app(sys.executable, "-c", program)
    desk.music(tones([1000], 20))
    await until(lambda: desk.path().count(EQUALISER) > 4)
    app.kill()
    app.wait()
    await until(lambda: EQUALISER not in desk.path(), 2)
    with desk.recording() as heard:
        await asyncio.sleep(1)
    assert level(heard[-24000:], 1000) == pytest.approx(0.05, rel=0.01)


async def test_the_page_never_says_on_while_the_session_manager_is_gone(desk):
    """Without WirePlumber nothing is linked any more, but PipeWire and the filter live on."""
    async with following(Audio()) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On")
        turn(effects, [-12.0] * 8)
        desk.music(tones([1000], 30))
        await until(lambda: f"{EQUALISER}:playback_FL\n  |<- pw-cat:" in desk.path())
        desk.stop_manager()
        await until(lambda: effects.equaliser.failed, 4)
        seen = []
        await until(lambda: seen.append(effects.equaliser.state) or len(seen) > 60)
        assert set(seen) == {NEEDS}  # it does not flicker, and does not fill the page with tries
        desk.start_manager()
        await until(lambda: effects.equaliser.state == "On", 15)
        with desk.recording() as heard:
            await asyncio.sleep(1)
    assert 0.001 < level(heard[-24000:], 1000) < 0.02


async def test_a_moment_without_the_session_manager_changes_nothing(desk, monkeypatch):
    starts, start = [], Chain.start
    monkeypatch.setattr(Chain, "start", lambda *known: starts.append(1) or start(*known))
    async with following(Audio()) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On")
        desk.stop_manager()
        desk.start_manager()
        await asyncio.sleep(3)
        assert effects.equaliser.state == "On" and len(starts) == 1


async def test_a_filter_that_the_sound_goes_past_is_started_again(desk, monkeypatch):
    """As when WirePlumber comes back and links the apps to the device itself."""
    starts, start = [], Chain.start
    monkeypatch.setattr(Chain, "start", lambda *known: starts.append(1) or start(*known))
    audio = Audio()
    async with following(audio) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On")
        app = desk._app("pacat", "--client-name=Music", "/dev/zero")
        await until(lambda: "|<- Music:" in desk.path())
        everything = json.loads(desk.run("pactl", "-f", "json", "list"))
        assert equalised(everything) == "speakers"
        sinks = {sink["name"]: sink["index"] for sink in everything["sinks"]}
        for stream in everything["sink_inputs"]:
            if stream["sink"] == sinks[EQUALISER]:
                stream["sink"] = sinks["speakers"]
        assert equalised(everything) is None
        # The follower itself: from here on it is told that nothing goes through the filter.
        read = Audio._look

        async def past(self):
            found = await read(self)
            if len(starts) == 1:
                self.equalised = None
            return found

        monkeypatch.setattr(Audio, "_look", past)
        await until(lambda: len(starts) == 2 and effects.equaliser.state == "On")
        app.kill()


async def test_a_card_whose_channels_have_no_place(desk):
    """The Pro Audio profile. Left stays left, as without the equaliser."""
    desk.output("card", "aux0,aux1", "node.group=pro-audio-0")
    desk.run("pactl", "set-default-sink", "card")
    audio = Audio()
    loud = {}
    async with following(audio) as effects:
        for on in (False, True):
            if on:
                switch(effects)
                await until(lambda: effects.equaliser.state == "On" and audio.equalised == "card")
                assert audio.speakers == ("card", ["aux0", "aux1"])
                assert f"card:playback_AUX1\n  |<- {EQUALISER}-out:output_AUX1" in desk.path()
            app = desk.music(np.stack([tones([1000], 6), tones([2000], 6)], 1), channels=2)
            await asyncio.sleep(0.7)
            for place in ("AUX0", "AUX1"):
                with desk.recording("card", place=place) as heard:
                    await asyncio.sleep(1)
                loud[on, place] = [level(heard[-24000:], hertz) for hertz in (1000, 2000)]
            app.kill()
            app.wait()
    for on in (False, True):
        assert loud[on, "AUX0"] == pytest.approx([0.05, 0], abs=0.0005)
        assert loud[on, "AUX1"] == pytest.approx([0, 0.05], abs=0.0005)


async def test_speakers_in_unknown_places_are_refused(desk):
    """Stereo in place of them would lose some of the speakers."""
    audio = Audio()
    audio.speakers = "speakers", ["front-left", "front-right", "somewhere"]
    assert "places" in await _missing(audio, audio.speakers)
    everywhere = "front-left,front-right,front-center,lfe,rear-left,rear-right,top-front-left"
    assert await _missing(audio, ("speakers", everywhere.split(","))) == ""


async def test_it_comes_back_after_pipewire_was_restarted(desk):
    async with following(Audio()) as effects:
        switch(effects)
        await until(lambda: effects.equaliser.state == "On")
        desk.stop()
        await until(lambda: effects.equaliser.state == SILENT)
        desk.start()
        await until(lambda: effects.equaliser.state == "On", 15)
