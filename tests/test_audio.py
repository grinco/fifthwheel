"""Against a private audio system with made-up devices and apps."""

import asyncio
import json
import os

from fifthwheel.audio import CHROME, GAMES, MIC, OTHERS, SLACK, SPEAKERS, SPOTIFY, Audio, sort


async def test_tests_cannot_reach_the_real_volumes():
    assert await Audio().read() is None


async def test_every_stream_belongs_to_one_dial(desktop):
    apps = {"Google Chrome": "chrome", "Spotify": "spotify", "Slack": "slack", "VLC": "vlc"}
    for name, binary in apps.items():
        desktop.play(name, binary)
    game = ("sh", "-c", '"$@"; exit', "SteamLaunch")
    desktop.play("Some Game", "game.exe", before=game)
    found = await Audio(desktop.server).read()
    assert {n: len(t) for n, t in found.items()} == {
        MIC: 1, SPEAKERS: 1, CHROME: 1, SPOTIFY: 1, GAMES: 1, SLACK: 1, OTHERS: 1,
    }  # fmt: skip


async def test_own_sound_is_not_another_app(desktop):
    own = f"application.process.id={os.getpid()}"
    desktop.env["PULSE_PROP"] = own
    desktop.play("Fifthwheel", f"python {own}")
    found = await Audio(desktop.server).read()
    assert found[OTHERS] == []


async def test_level_and_mute(desktop):
    audio = Audio(desktop.server)
    (mic,) = (await audio.read())[MIC]
    await audio.set_level(mic, 0.42)
    await audio.set_muted(mic, True)
    (mic,) = (await audio.read())[MIC]
    assert (round(mic.level, 2), mic.muted) == (0.42, True)
    assert "yes" in desktop.pactl("get-source-mute", "mic")
    assert "no" in desktop.pactl("get-source-mute", "headset")


def test_every_mic_in_use_counts(desktop):
    desktop.play("Google Chrome", "chrome", record="headset")
    desktop.play("Meter", "meter", record="speakers.monitor")
    info, everything = (json.loads(desktop.pactl("-f", "json", c)) for c in ("info", "list"))
    # Nothing connects the two apps here, as the session manager would on a real desktop.
    sources = {s["name"]: s["index"] for s in everything["sources"]}
    chrome, meter = everything["source_outputs"]
    chrome["source"], meter["source"] = sources["headset"], sources["speakers.monitor"]
    assert sorted(t.id for t in sort(info, everything)[MIC]) == ["headset", "mic"]


async def test_changes_made_elsewhere_are_noticed(desktop):
    audio, seen = Audio(desktop.server), asyncio.Event()

    async def listen():
        async for _ in audio.changes():
            seen.set()

    task = asyncio.create_task(listen())
    await asyncio.sleep(0.3)
    seen.clear()
    await audio.read()  # looking is not a change
    await asyncio.sleep(0.2)
    assert not seen.is_set()
    desktop.pactl("set-source-mute", "mic", "1")
    await asyncio.wait_for(seen.wait(), 2)
    desktop.stop()
    await asyncio.wait_for(task, 2)  # ends when the audio system does


async def test_missing_pactl_is_not_an_error(monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    audio = Audio()
    assert await audio.read() is None
    assert [c async for c in audio.changes()] == []
