"""With made-up devices, on every computer. test_mac.py asks the real CoreAudio."""

import asyncio

import pytest

from fifthwheel.audio import DEFAULT_MIC, MIC, OTHERS, SPEAKERS
from fifthwheel.audio_mac import INPUT, OUTPUT, MacAudio
from fifthwheel.call import marker, mute_if_left_open


class FakeCore:
    """Each device has its own numbers: [muted, level], and None for what it cannot do."""

    def __init__(self):
        self.sides = {}  # (device, side) to [muted, level]
        self.used = set()
        self.defaults = {}

    def add(self, device, side, muted, level, default=False, used=False):
        self.sides[device, side] = [muted, level]
        if default:
            self.defaults[side] = device
        if used:
            self.used.add(device)

    def devices(self):
        return sorted({device for device, _ in self.sides})

    def default(self, side):
        return self.defaults.get(side)

    def uid(self, device):
        return f"uid{device}"

    def name(self, device):
        return f"Device {device}"

    def in_use(self, device):
        return device in self.used

    def channels(self, device, side):
        return 2 if (device, side) in self.sides else 0

    def muted(self, device, side):
        return self.sides[device, side][0]

    def set_muted(self, device, side, muted):
        assert self.sides[device, side][0] is not None
        self.sides[device, side][0] = muted

    def level(self, device, side):
        return self.sides[device, side][1]

    def set_level(self, device, side, level):
        self.sides[device, side][1] = level


@pytest.fixture
def core():
    core = FakeCore()
    core.add(1, INPUT, False, 0.4, default=True)
    core.add(2, OUTPUT, False, 0.6, default=True)
    return core


async def test_level_and_mute(core):
    audio = MacAudio(core)
    found = await audio.read()
    (mic,), (speakers,) = found[MIC], found[SPEAKERS]
    assert (mic.id, mic.level, mic.muted) == ("uid1", 0.4, False)
    assert (speakers.id, speakers.level, speakers.muted) == ("uid2", 0.6, False)
    assert not any(found[number] for number in range(SPEAKERS + 1, OTHERS + 1))
    await audio.set_level(mic, 0.3)
    await audio.set_muted(mic, True)
    await audio.set_muted(speakers, True)
    assert core.sides == {(1, INPUT): [True, 0.3], (2, OUTPUT): [True, 0.6]}


async def test_every_mic_in_use_counts(core):
    core.add(3, INPUT, True, 1, used=True)
    core.add(4, INPUT, True, 1)
    assert [m.id for m in (await MacAudio(core).read())[MIC]] == ["uid1", "uid3"]


async def test_a_mic_without_a_mute_is_unknown_and_never_muted(core):
    """Volume 0 is only the lowest gain, so that is no mute."""
    core.sides[1, INPUT] = [True, 1]
    core.add(3, INPUT, None, 0, used=True)
    audio = MacAudio(core)
    assert (await audio.read())[MIC] == []


async def test_an_unknown_mic_still_mutes_what_it_can(core):
    core.add(3, INPUT, None, 0.7, used=True)
    audio = MacAudio(core)
    target = type((await audio.read())[SPEAKERS][0])("source", DEFAULT_MIC, 0, False)
    await audio.set_muted(target, True)
    assert core.sides[1, INPUT][0] is True and core.sides[3, INPUT] == [None, 0.7]


async def test_speakers_without_a_mute_get_volume_0_and_their_volume_back(core):
    core.sides[2, OUTPUT] = [None, 0.6]
    audio = MacAudio(core)

    async def now():
        (speakers,) = (await audio.read())[SPEAKERS]
        return speakers

    await audio.set_muted(await now(), True)
    assert core.sides[2, OUTPUT][1] == 0
    assert ((await now()).muted, (await now()).level) == (True, 0.6)
    await audio.set_level(await now(), 0.2)  # turned while muted: it stays muted
    assert core.sides[2, OUTPUT][1] == 0
    await audio.set_muted(await now(), False)
    assert ((await now()).muted, (await now()).level) == (False, 0.2)


async def test_speakers_without_a_mute_can_be_turned_to_0_and_up_again(core):
    core.sides[2, OUTPUT] = [None, 0.6]
    audio = MacAudio(core)
    for level in (0, 0.3):
        (speakers,) = (await audio.read())[SPEAKERS]
        await audio.set_level(speakers, level)
        (speakers,) = (await audio.read())[SPEAKERS]
        assert (speakers.level, speakers.muted) == (level, False)


async def test_speakers_that_were_muted_and_then_turned_up_elsewhere(core):
    core.sides[2, OUTPUT] = [None, 0.6]
    audio = MacAudio(core)
    await audio.set_muted((await audio.read())[SPEAKERS][0], True)
    core.sides[2, OUTPUT][1] = 0.5
    (speakers,) = (await audio.read())[SPEAKERS]
    assert (speakers.level, speakers.muted) == (0.5, False)


async def test_speakers_without_a_volume_are_left_alone(core):
    core.sides[2, OUTPUT] = [False, None]
    assert (await MacAudio(core).read())[SPEAKERS] == []


async def test_after_a_crash_while_talking_every_mic_is_muted(core, tmp_path):
    core.add(3, INPUT, False, 1)
    core.add(4, INPUT, None, 1)  # push-to-talk could not have opened this one
    marker(tmp_path).write_text("uid3\n")
    assert await mute_if_left_open(MacAudio(core), tmp_path)
    assert core.sides[1, INPUT][0] and core.sides[3, INPUT][0]
    assert not marker(tmp_path).exists()


async def test_the_marker_stays_while_the_opened_mic_is_not_there(core, tmp_path):
    marker(tmp_path).write_text("uid9\n")
    assert not await mute_if_left_open(MacAudio(core), tmp_path)
    assert marker(tmp_path).exists()


async def test_changes_made_elsewhere_are_noticed(core):
    changes = MacAudio(core).changes()
    waiting = asyncio.ensure_future(anext(changes))
    await asyncio.sleep(0.5)
    assert not waiting.done()
    core.sides[1, INPUT][0] = True
    await asyncio.wait_for(waiting, 2)
    await changes.aclose()


async def test_a_refusal_is_no_crash(core, caplog):
    def refuse(*_):
        raise OSError("CoreAudio did not do it (-1)")

    core.set_muted = refuse
    audio = MacAudio(core)
    await audio.set_muted((await audio.read())[MIC][0], True)
    assert "did not do it" in caplog.text
