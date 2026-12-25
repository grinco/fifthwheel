"""Never the real download, and never the player's own folder."""

import hashlib
import os
import shutil
import subprocess
import sys

import pytest

from fifthwheel import app, setup, system

SOUNDS = b"made-up sounds" * 1000
RIGHT = hashlib.sha256(SOUNDS).hexdigest()


@pytest.fixture
def address(tmp_path):
    file = tmp_path / "server.sf2"
    file.write_bytes(SOUNDS)
    return file.as_uri()


@pytest.fixture
def file(tmp_path):
    return tmp_path / "data/soundfonts/sounds.sf2"


def test_fetches_the_sounds(address, file):
    assert setup.fetch(address, RIGHT, file) is None
    assert file.read_bytes() == SOUNDS
    assert list(file.parent.iterdir()) == [file]  # nothing left behind


def test_does_nothing_when_the_sounds_are_right(file):
    file.parent.mkdir(parents=True)
    file.write_bytes(SOUNDS)
    assert setup.fetch("file:///nonexistent", RIGHT, file) is None


def test_replaces_a_broken_file(address, file):
    file.parent.mkdir(parents=True)
    file.write_bytes(SOUNDS[:100])
    assert setup.fetch(address, RIGHT, file) is None
    assert file.read_bytes() == SOUNDS


def test_a_wrong_download_changes_nothing(address, file):
    file.parent.mkdir(parents=True)
    file.write_bytes(b"what was there")
    assert "not the expected file" in setup.fetch(address, "0" * 64, file)
    assert file.read_bytes() == b"what was there"
    assert list(file.parent.iterdir()) == [file]


def test_a_failed_download_is_explained(file):
    assert "Could not fetch" in setup.fetch("file:///nonexistent", RIGHT, file)
    assert list(file.parent.iterdir()) == []


@pytest.mark.parametrize(
    "lacks", [set(), {"fifthwheel.sound"}, {"rtmidi"}, {"pactl"}, {"fifthwheel.sound", "pactl"}]
)
@pytest.mark.parametrize("mac", [False, True])
def test_says_what_is_missing(monkeypatch, capsys, address, file, lacks, mac):
    monkeypatch.setattr(system, "MAC", mac)
    monkeypatch.setattr(setup, "ADDRESS", address)
    monkeypatch.setattr(setup, "SHA256", RIGHT)
    monkeypatch.setattr(setup, "SOUNDFONT", file)
    monkeypatch.setattr(setup, "loads", lambda module: module not in lacks)
    monkeypatch.setattr(shutil, "which", lambda name: None if name in lacks else f"/usr/bin/{name}")
    monkeypatch.setattr(sys, "argv", ["fifthwheel", "--setup"])
    with pytest.raises(SystemExit) as stop:
        app.main()
    said = capsys.readouterr().out
    if mac:  # which has no pactl and does not need one
        lacks = lacks - {"pactl"}
        problems = {"fifthwheel.sound": setup.NO_FLUIDSYNTH_MAC, "rtmidi": setup.NO_MIDI_MAC}
        assert system.MAC_LACKS in said
        assert not any(word in said for word in ("pactl", "ALSA", "Ubuntu"))
    else:
        problems = {
            "fifthwheel.sound": setup.NO_FLUIDSYNTH,
            "rtmidi": setup.NO_ALSA,
            "pactl": setup.NO_PACTL,
        }
        assert "Mac" not in said
    for name, problem in problems.items():
        assert (problem in said) == (name in lacks)
    assert ("Nothing is missing" in said) == (stop.value.code == 0) == (not lacks)


@pytest.fixture
def run(tmp_path):
    """Runs the real program in an empty home, where neither system library can be found."""
    (tmp_path / "stub").mkdir()
    for module in ("fluidsynth", "rtmidi"):
        (tmp_path / f"stub/{module}.py").write_text("raise ImportError('no library')\n")
    home = tmp_path / "home"
    env = {**os.environ, "HOME": str(home), "PYTHONPATH": str(tmp_path / "stub")}

    def run(*options):
        program = [sys.executable, "-c", "from fifthwheel.app import main; main()", *options]
        return subprocess.run(
            program, env=env, capture_output=True, text=True, timeout=30, check=False
        )

    run.home = home
    run.sounds = home / ".local/share/fifthwheel/soundfonts/GeneralUser-GS.sf2"
    return run


def test_help_needs_no_library(run):
    result = run("--help")
    assert result.returncode == 0, result.stderr
    assert "--setup" in result.stdout


def test_a_start_without_sounds_or_library_names_the_command(run):
    def refusal(lacks):
        return f"Fifthwheel cannot start because {lacks}; run `fifthwheel --setup` first.\n"

    result = run()
    assert (result.returncode, result.stderr) == (1, refusal("the sounds are not downloaded"))
    run.sounds.parent.mkdir(parents=True)
    run.sounds.write_bytes(SOUNDS)
    result = run()
    assert result.returncode == 1
    assert result.stderr == refusal("FluidSynth is missing or does not load")


def test_damaged_sounds_are_refused(monkeypatch, file):
    file.parent.mkdir(parents=True)
    file.write_bytes(SOUNDS)
    monkeypatch.setattr(setup, "SOUNDFONT", file)
    monkeypatch.setattr(setup, "loads", lambda module: True)
    monkeypatch.setattr(setup, "SHA256", RIGHT)
    assert setup.cannot_start() is None
    file.write_bytes(SOUNDS[:-1])
    assert "damaged" in setup.cannot_start()


def test_copies_the_extension_to_documents(run):
    result = run("--extension")
    folder = run.home / "Documents/fifthwheel-extension"
    assert result.returncode == 0 and str(folder) in result.stdout
    assert (folder / "manifest.json").is_file()
