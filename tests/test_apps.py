import asyncio
import json
import re
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from helpers import FakeSound

from fifthwheel import app as program
from fifthwheel.apps import (
    APPS,
    App,
    auto_call_mode,
    config_file,
    describe,
    load,
    quiet_in_calls,
)
from fifthwheel.audio import CHROME, GAMES, MIC, OTHERS, SLACK, SPOTIFY, Audio, dial_for
from fifthwheel.mixer import Mixer

FIREFOX = '[dials.11]\nlabel = "Firefox"\napps = ["Firefox"]\n'
STEAM = ("sh", "-c", '"$@"; exit', "SteamLaunch")


@pytest.fixture
def read(tmp_path):
    def read(text):
        path = tmp_path / "config.toml"
        path.write_text(text)
        return load(path)

    return read


def test_without_a_file_nothing_changes(tmp_path, caplog):
    assert load(tmp_path / "missing.toml") == APPS
    assert not caplog.records


def test_only_the_dials_in_the_file_change(read):
    assert read(FIREFOX) == {**APPS, CHROME: App("Firefox", frozenset({"firefox"}))}


def test_the_calendar_is_a_known_setting(read, caplog):
    assert read('calendar = "https://example.com/secret"') == APPS
    assert not caplog.records


def test_an_app_that_moves_leaves_its_old_dial(read):
    apps = read(
        '[dials.14]\nlabel = "Web"\napps = ["chrome"]\n'
        '[dials.12]\nlabel = "Play"\nsteam_games = true\n'
    )
    assert {n: a.label for n, a in sorted(apps.items())} == {
        CHROME: "Not used", SPOTIFY: "Play", GAMES: "Not used", SLACK: "Web",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("[dials.11\n", "line 1"),
        ("dials = 3", "[dials.11]"),
        ("[dials]\n11 = 3", "[dials.11]"),
        ('[dials.10]\nlabel = "A"\napps = ["a"]', "'10'"),
        ('[dials.11]\nlabel = "A"\napp = ["a"]', "app"),
        ('[dials.11]\napps = ["a"]', "label"),
        ('[dials.11]\nlabel = "Fifteen letters"\napps = ["a"]', "label"),
        ('[dials.11]\nlabel = "A"\napps = "firefox"', "list"),
        ('[dials.11]\nlabel = "A"\napps = [" "]', "list"),
        ('[dials.11]\nlabel = "A"\napps = []', "names no app"),
        ('[dials.11]\nlabel = "A"\nsteam_games = "yes"', "true or false"),
        (FIREFOX + '[dials.12]\nlabel = "B"\napps = ["firefox"]', "11 and 12"),
    ],
)
def test_a_mistake_is_explained_and_the_defaults_are_used(read, caplog, text, problem):
    assert read(text) == APPS
    (record,) = caplog.records
    assert problem in record.getMessage()
    assert "config.toml" in record.getMessage()


def test_unreadable_files_do_not_stop_the_app(tmp_path, caplog):
    (tmp_path / "config.toml").write_bytes(b"\xff\xfe")
    assert load(tmp_path / "config.toml") == APPS
    assert load(tmp_path) == APPS  # a folder
    assert len(caplog.records) == 2


def test_an_unknown_setting_is_only_a_warning(read, caplog):
    assert read("[dial.11]\n" + FIREFOX)[CHROME].label == "Firefox"
    assert "dial" in caplog.text


@pytest.mark.parametrize(
    ("text", "wanted", "errors"),
    [
        ("", True, 0),
        ("auto_call_mode = true", True, 0),
        ("auto_call_mode = false\n" + FIREFOX, False, 0),
        ("auto_call_mode = false\ndials = 3", False, 0),
        ('auto_call_mode = "no"\n' + FIREFOX, True, 1),
        ("auto_call_mode = no", True, 0),  # load() reports it
    ],
)
def test_auto_call_mode_and_the_dials_do_not_spoil_each_other(
    read, tmp_path, caplog, text, wanted, errors
):
    apps = read(text)
    assert (apps[CHROME].label == "Firefox") == (FIREFOX in text)
    caplog.clear()
    assert auto_call_mode(tmp_path / "config.toml") is wanted
    assert len(caplog.records) == errors


def test_auto_call_mode_is_known_and_on_without_a_file(read, tmp_path, caplog):
    assert auto_call_mode(tmp_path / "missing.toml") is auto_call_mode(tmp_path) is True
    read("auto_call_mode = false")
    assert not caplog.records


def test_quiet_in_calls_is_read_like_auto_call_mode(read, tmp_path, caplog):
    file = tmp_path / "config.toml"
    assert quiet_in_calls(tmp_path / "missing.toml")
    read("quiet_in_calls = false")
    assert not quiet_in_calls(file)
    assert auto_call_mode(file)
    assert not caplog.records
    read("quiet_in_calls = 0")
    assert quiet_in_calls(file)
    assert "quiet_in_calls" in caplog.text


@pytest.mark.parametrize("wanted", [True, False])
async def test_auto_call_mode_reaches_the_running_app(monkeypatch, wanted, tmp_path):
    monkeypatch.setattr(program, "MiniLab", Mock())  # opens no MIDI port
    app = program.Fifthwheel(FakeSound(), port=0, data=tmp_path, auto_call=wanted)
    app.link.calls = 1
    app._follow_call()
    assert (app.modes.current is app.call) == wanted


@pytest.mark.parametrize("before", ["Jam", "Call"])
async def test_a_call_that_ends_while_talking_ends_muted(monkeypatch, before, tmp_path):
    """Also when the end changes the mode, and pad 2 is let go after that."""
    monkeypatch.setattr(program, "MiniLab", Mock())
    app = program.Fifthwheel(FakeSound(), port=0, data=tmp_path)
    if before == "Call":
        app.modes.change(app.call)
    app.link.calls, app.link.mic = 1, "muted"
    app._follow_call()
    app.modes.ignore_until = 0
    app.on_message([0x99, 37, 16])  # hold to talk
    assert app.call.talking
    app.link.calls = 0
    app._follow_call()
    assert (app.modes.current.name, app.call.talking) == (before, False)
    assert app.mixer.pending[MIC, "mute"] is True
    app.on_message([0x89, 37, 0])
    assert app.jam.ringing is None


def test_label_shows_on_the_page_and_the_pads(read):
    mixer = Mixer(None, read(FIREFOX))
    assert {d["number"]: d["label"] for d in mixer.dial_view()} == {
        9: "Mic", 10: "Speakers", 11: "Firefox", 12: "Spotify", 13: "Games", 14: "Slack",
        15: "Others",
    }  # fmt: skip


def test_the_players_choice_wins_over_a_default(read):
    apps = read('[dials.14]\nlabel = "Web"\napps = ["my browser"]')
    browser = {"application.process.binary": "chrome", "application.name": "My Browser"}
    assert apps[CHROME].label == "Chrome"
    assert dial_for(browser, apps) == SLACK


async def test_the_label_reaches_the_running_app(read, monkeypatch):
    monkeypatch.setattr(program, "MiniLab", Mock())  # opens no MIDI port
    app = program.Fifthwheel(FakeSound(), Audio("unix:/nonexistent", read(FIREFOX)), 0)
    app.on_message([0xB0, 115, 127])  # dial 9 held down shows the mixer
    view = app.view()
    assert view["pads"][2]["label"] == view["dials"][2]["label"] == "Firefox"


async def test_the_chosen_dial_gets_the_app(desktop, read):
    apps = read(
        '[dials.14]\nlabel = "Web"\napps = ["my browser"]\n'
        '[dials.11]\nlabel = "Play"\nsteam_games = true\n'
        '[dials.12]\nlabel = "Chess"\napps = ["chess"]\n'
    )
    desktop.play("My Browser", "chrome")
    desktop.play("Some Game", "game.exe", before=STEAM)
    desktop.play("Chess", "chess.exe", before=STEAM)
    desktop.play("Spotify", "spotify")
    audio = Audio(desktop.server, apps)
    found = await audio.read()
    dials = {CHROME: 1, SPOTIFY: 1, GAMES: 0, SLACK: 1, OTHERS: 1}
    assert {n: len(t) for n, t in found.items() if n > MIC + 1} == dials
    assert sorted(await audio.playing()) == [
        (CHROME, ["game.exe", "some game"]),
        (SPOTIFY, ["chess.exe", "chess"]),
        (SLACK, ["chrome", "my browser"]),
        (OTHERS, ["spotify"]),
    ]


def test_the_running_fifthwheel_is_not_listed(desktop, tmp_path):
    desktop.play("Spotify", "spotify")
    named = tmp_path / "fifthwheel"
    named.write_text("#!/bin/sh\nread forever\n")
    own = subprocess.Popen(["sh", named], stdin=subprocess.PIPE)
    desktop.apps.append(own)
    # The process number is the only thing that tells this sound from another app's.
    desktop.play("python3.12", f"python3.12 application.process.id={own.pid}")
    playing = asyncio.run(Audio(desktop.server).playing())
    assert [names for _, names in playing] == [["spotify"]]


def test_the_list_command(desktop, monkeypatch, tmp_path, capsys):
    folder = tmp_path / "fifthwheel"
    folder.mkdir()
    (folder / "config.toml").write_text(FIREFOX)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("PULSE_SERVER", desktop.server)
    monkeypatch.setattr("sys.argv", ["fifthwheel", "--apps"])
    desktop.play("Firefox", "firefox-bin")
    desktop.play("Google Chrome", "chrome")
    before = desktop.pactl("-f", "json", "list", "sink-inputs")
    program.main()
    lines = [re.split(r"  +", line) for line in capsys.readouterr().out.splitlines()[1:]]
    assert lines == [
        ["11", "Firefox", "firefox-bin, firefox"],
        ["15", "Others", "chrome, google chrome"],
    ]
    assert json.loads(desktop.pactl("-f", "json", "list", "sink-inputs")) == json.loads(before)


@pytest.mark.parametrize("answer", ["not json", "{}"])
def test_the_list_survives_an_answer_it_cannot_read(monkeypatch, answer):
    async def pactl(*_command):
        return answer

    audio = Audio()
    monkeypatch.setattr(audio, "_pactl", pactl)
    assert asyncio.run(audio.playing()) is None


def test_the_list_says_when_there_is_nothing():
    assert "No app is playing" in describe([], APPS)
    assert "does not answer" in describe(None, APPS)
    assert "no name" in describe([(OTHERS, [])], APPS)


def test_the_file_is_in_the_config_folder(monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert config_file() == Path.home() / ".config/fifthwheel/config.toml"
