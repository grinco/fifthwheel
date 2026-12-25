"""The sound card's rate, and Fifthwheel's rest. On a private PipeWire, with silence only."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from test_chain import following, switch
from test_chain import until as wait

from fifthwheel import sound
from fifthwheel.audio import EQUALISER, Audio, equalised, stay_open
from fifthwheel.chain import LOST_SECONDS, Chain
from fifthwheel.waker import GROUP, works

# Newer WirePlumbers read the first file, and older ones the rest. Only with these does it leave the
# real sound cards, headsets and cameras of this computer alone.
NO_HARDWARE = {
    "wireplumber.conf.d/none.conf": "wireplumber.profiles = { main = { hardware.audio = disabled "
    "hardware.bluetooth = disabled hardware.video-capture = disabled } }",
    "main.lua.d/60-none.lua": "alsa_monitor.enabled = false v4l2_monitor.enabled = false "
    "libcamera_monitor.enabled = false",
    "bluetooth.lua.d/60-none.lua": "bluez_monitor.enabled = false bluez_midi_monitor.enabled = false",
}


@pytest.fixture
def card(desktop, bus, monkeypatch):
    """Made-up speakers that may run at three rates, and WirePlumber to connect players to them."""
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")
    desktop.env["DBUS_SESSION_BUS_ADDRESS"] = bus.address
    for name, text in NO_HARDWARE.items():
        file = desktop.folder / "config/wireplumber" / name
        file.parent.mkdir(parents=True)
        file.write_text(text)
    desktop.run(
        "pw-metadata", "-n", "settings", "0", "clock.allowed-rates", "[ 44100 48000 96000 ]"
    )
    try:
        desktop.servers.append(desktop._spawn("wireplumber"))
    except FileNotFoundError:
        pytest.skip("wireplumber is not installed")
    monkeypatch.setenv("PIPEWIRE_RUNTIME_DIR", desktop.env["PIPEWIRE_RUNTIME_DIR"])
    monkeypatch.setenv("PULSE_SERVER", desktop.server)
    monkeypatch.setattr(sound, "REST_SECONDS", 0.1)
    yield desktop


def rate(desktop):
    (line,) = [
        s for s in desktop.pactl("list", "short", "sinks").splitlines() if "\tspeakers\t" in s
    ]
    return int(line.split("\t")[3].split()[-1].removesuffix("Hz"))


def runs(synth, seconds=0.5):
    """Whether sound is asked for now. The sequencer's clock counts it."""
    before = synth._sequencer.get_tick()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if synth._sequencer.get_tick() != before:
            return True
        time.sleep(0.001)
    return False


def until(check, what, seconds=10):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, what
        time.sleep(0.02)


def rest(synth):
    def rests():
        synth.pump()
        return not runs(synth, 0.1)

    until(rests, "Fifthwheel does not let the card go")


@pytest.fixture
def synth(card):
    if not works():
        pytest.xfail("Fifthwheel never rests with a PipeWire this old, as in CI")
    synth = sound.Synth()
    synth.may_rest = True
    until(lambda: runs(synth), "no sound at the start")
    yield synth
    synth.close()


def test_the_card_follows_the_music_and_keeps_its_rate_for_the_keys(card, synth):
    for music in (44100, 96000, 48000):
        rest(synth)
        player = card.play("Music", "music", rate=music)
        until(lambda music=music: rate(card) == music, f"the card is not at {music}")
        synth.key_on(60, 100)
        assert runs(synth), "no sound with music"
        synth.key_off(60)
        rest(synth)
        player.kill()
        until(lambda: len(card._streams()) == 1, "the player is still there")
        synth.key_on(60, 100)
        assert runs(synth), "no sound after a rest"
        assert rate(card) == music
        synth.key_off(60)


def test_the_buffer_is_not_shorter_on_a_card_at_44100(card, synth):
    def buffer():
        return max(
            int(line.split()[2])
            for line in card.run("pw-top", "-b", "-n", "2").splitlines()
            if line.split()[-1] == "speakers"
        )

    synth.beat_start(1, 100)
    at_48000 = buffer()
    synth.beat_stop()
    synth.silence()
    rest(synth)
    card.play("Music", "music", rate=44100)
    until(lambda: rate(card) == 44100, "the card is not at 44100")
    assert buffer() >= at_48000 > 0


def test_another_output_while_it_plays_and_while_it_rests(card, synth):
    card.add("second", "Audio/Sink", "session.suspend-timeout-seconds=0")

    def plays_on(name):
        sinks = [line.split("\t") for line in card.pactl("list", "short", "sinks").splitlines()]
        number = next(sink[0] for sink in sinks if sink[1] == name)
        streams = card.pactl("list", "short", "sink-inputs").splitlines()
        return any(stream.split("\t")[1] == number for stream in streams)

    for name in ("second", "speakers"):
        synth.beat_start(1, 100)
        card.pactl("set-default-sink", name)
        until(lambda name=name: plays_on(name), f"it does not move to {name}")
        until(lambda: runs(synth), "the beat stands still")
        synth.beat_stop()
        synth.silence()
    rest(synth)
    card.pactl("set-default-sink", "second")
    until(lambda: plays_on("second"), "it does not move in a rest")
    synth.key_on(60, 100)
    assert runs(synth), "no sound on the other output"


async def test_it_rests_and_wakes_with_the_equaliser(card, synth, monkeypatch):
    card.add("second", "Audio/Sink", "session.suspend-timeout-seconds=0")
    starts, start = [], Chain.start
    monkeypatch.setattr(Chain, "start", lambda *known: starts.append(1) or start(*known))
    audio = Audio()

    async def key(way):
        synth.key_on(60, 100)
        assert await asyncio.to_thread(runs, synth), "no sound"
        synth.key_off(60)
        assert f"fluidsynth:output_FL\n  |-> {way}:playback_FL" in card.run("pw-link", "-l")

    async with following(audio) as effects:
        switch(effects)
        await wait(lambda: effects.equaliser.state == "On")
        await asyncio.to_thread(rest, synth)
        for music in (44100, 96000, 48000):
            player = card.play("Music", "music", rate=music)
            await wait(lambda music=music: rate(card) == music)
            await key(EQUALISER)
            player.kill()
            await wait(lambda: len(card._streams()) == 2)  # Fifthwheel and the equaliser
            await key(EQUALISER)
            await asyncio.to_thread(rest, synth)
        await asyncio.sleep(LOST_SECONDS + 1)
        assert effects.equaliser.state == "On"
        assert len(starts) == 1, "a rest looked as if the sound went past the equaliser"
        card.pactl("set-default-sink", "second")
        await wait(lambda: audio.equalised == "second" and effects.equaliser.state == "On")
        await key(EQUALISER)
        await asyncio.to_thread(rest, synth)
        switch(effects)
        await wait(
            lambda: effects.equaliser.state == "" and EQUALISER not in card.run("pw-link", "-l")
        )
        await key("second")


def test_fifthwheel_itself_shows_that_the_sound_goes_through_the_equaliser():
    """Also when another app was led past it on purpose."""

    def stream(sink, **properties):
        named = {name.replace("_", "."): value for name, value in properties.items()}
        return {"sink": sink, "client": "9", "properties": named}

    def group(name):
        return {"properties": {"node.link-group": name}}

    everything = {
        "clients": [],
        "sinks": [{"index": 1, "name": "speakers"}, {"index": 2, "name": EQUALISER}],
        "sink_inputs": [
            stream(1, node_name=f"{EQUALISER}-out"), stream(1), stream(2) | group(GROUP),
        ],
    }  # fmt: skip
    assert equalised(everything) == "speakers"
    everything["sink_inputs"][2] |= group("another effect")
    assert equalised(everything) is None


def test_without_the_waker_the_stream_is_always_open(card, monkeypatch):
    def broken():
        raise OSError

    monkeypatch.setattr(sound, "Waker", broken)
    synth = sound.Synth()
    synth.may_rest = True
    until(lambda: runs(synth), "no sound")
    time.sleep(0.3)
    synth.pump()
    assert runs(synth)
    synth.close()


class Switch:
    def __init__(self):
        self.awake = True

    def set(self, awake):
        self.awake = awake

    def close(self): ...


@pytest.fixture
def alone():
    """A synth without a sound card, and a pretended waker."""
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")
    synth = sound.Synth(driver=None)
    synth._waker, synth.may_rest = Switch(), True

    def wait(seconds=sound.REST_SECONDS + 1):
        synth._last_sound -= seconds
        synth.pump()
        return synth._waker.awake

    synth.wait = wait
    yield synth
    synth.close()


def test_it_rests_only_after_some_silence(alone):
    assert alone.wait(sound.REST_SECONDS - 1)
    assert not alone.wait(2)


@pytest.mark.parametrize(
    "play",
    [
        lambda s: s.key_on(60, 100),
        lambda s: s.chord_on([48, 52, 55], 0, 100),
        lambda s: s.beat_start(1, 100),
        lambda s: s.chime(rising=True),
        lambda s: s.alert(0.5),
    ],
    ids=["key", "chord", "beat", "chime", "alert"],
)
def test_every_sound_wakes_it_at_once(alone, play):
    assert not alone.wait()
    play(alone)
    assert alone._waker.awake


def test_it_does_not_rest_while_something_sounds(alone):
    alone.key_on(60, 100)
    alone._synth.get_samples(480)
    assert alone.wait()
    alone.key_off(60)
    alone._synth.get_samples(48000 * 5)
    assert not alone.wait()


def test_it_does_not_rest_during_the_beat_or_a_recording(alone):
    alone.beat_start(1, 100)
    assert alone.wait()
    alone.beat_stop()
    alone._synth.get_samples(48000 * 5)
    assert not alone.wait()
    alone.tape.start()  # its silence is timed by the sound card
    assert alone.wait()
    alone.tape.stop()
    assert not alone.wait()


def test_it_does_not_rest_where_that_would_close_the_card(alone):
    assert not alone.wait()
    alone.may_rest = False
    assert alone.wait()


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Server Name: PulseAudio (on PipeWire 1.6.8)", True),
        ("Server Name: PulseAudio (on PipeWire 1.10.0)", True),
        ("Server Name: PulseAudio (on PipeWire 1.0.5)", False),
        ("Server Name: pulseaudio", False),
        ("", False),
    ],
)
def test_an_older_pipewire_keeps_the_stream_open(monkeypatch, said, expected):
    answer = SimpleNamespace(stdout=said)
    monkeypatch.setattr("fifthwheel.waker.subprocess.run", lambda *_, **__: answer)
    assert works() is expected


def test_which_cards_stay_open():
    def sink(**properties):
        return {"properties": {name.replace("_", "."): value for name, value in properties.items()}}

    suspend = "session.suspend-timeout-seconds"
    open_card = {"properties": {"device.id": "1", suspend: "0"}}
    assert stay_open([open_card, sink(node_name="an effect")])
    assert not stay_open([open_card, sink(device_id="2")])
    assert not stay_open([{"properties": {"device.id": "1", suspend: "5"}}])
    assert not stay_open([])
