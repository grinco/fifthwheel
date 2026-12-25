"""Recordings, with a synth that renders into memory. All files are in temporary folders."""

import errno
import os
import signal
import subprocess
import sys
import time
import wave
from array import array
from io import FileIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from fifthwheel import recorder, sound
from fifthwheel.beats import pattern_number
from fifthwheel.device import Click, DialAt, Key, Pad
from fifthwheel.jam import Jam
from fifthwheel.modes import Modes
from fifthwheel.recorder import LOUDEST, TAIL_MS, Level, Recorder, music_folder

if not sound.SOUNDFONT.exists():
    pytest.skip("the sounds are not downloaded", allow_module_level=True)

RATE = 48000
ROCK = pattern_number("Rock", 1, True)


class Player:
    """Jam with a recorder. Time passes only in `play`, which gives what is heard."""

    def __init__(self, folder):
        self.synth = sound.Synth(driver=None)
        self.folder = folder / "Music/Fifthwheel"
        self.recorder = Recorder(self.synth.tape, self.synth.soundfont, self.folder)
        self.jam = Jam(self.synth, self.recorder)

    def play(self, ms):
        parts = []
        for _ in range(ms // 25):
            self.synth.pump()
            self.recorder.tick(time.monotonic())
            parts.append(self.synth._synth.get_samples(RATE // 40))
        return np.concatenate(parts).reshape(-1, 2)

    def words(self):
        return self.recorder.words(True, self.jam.muted, time.monotonic())

    def file(self):
        """Ends the recording and reads it."""
        self.recorder.stop(time.monotonic())
        self.recorder._file.result(20)
        (file,) = self.folder.iterdir()
        return read(file)


def read(file):
    with wave.open(str(file)) as sound_file:
        assert sound_file.getparams()[:3] == (2, 2, RATE)
        frames = sound_file.getnframes()
        samples = np.frombuffer(sound_file.readframes(frames), np.int16).reshape(-1, 2)
    assert len(samples) == frames, "the header promises more than there is"
    return samples


@pytest.fixture
def player(tmp_path):
    player = Player(tmp_path)
    yield player
    player.recorder.close()
    player.synth.close()


def envelope(samples, ms=10):
    size = RATE * ms // 1000
    whole = samples[: len(samples) // size * size].astype(float)
    return np.sqrt((whole.reshape(-1, size * 2) ** 2).mean(axis=1))


def assert_same_music(heard, file, least=0.99, ms=10):
    """The same rise and fall at the same time, whatever the volume of each."""
    a, b = envelope(heard, ms), envelope(file[: len(heard)], ms)
    like = {lag: np.corrcoef(a[5 : len(a) - 5], b[5 + lag : len(a) - 5 + lag])[0, 1]
            for lag in range(-5, 6)}  # fmt: skip
    assert max(like, key=like.get) == 0, like
    assert like[0] > least, like


def test_the_file_has_the_chords_keys_and_drums_that_were_heard(player):
    player.jam.press_menu(7)
    heard = [player.play(300)]
    for event, ms in (
        (Pad(14, True, 100), 900),
        (Pad(2, True, 60), 700),  # strummed
        (Key(62, 90), 250),
        (Pad(16, True, 100), 100),  # another instrument, while the key is down
        (Key(62, 0), 200),
        (Key(67, 90), 300),
        (DialAt(4, 64), 25),
        (DialAt(4, 20), 300),  # softer chords
        (DialAt(6, 64), 25),
        (DialAt(6, 127), 300),  # and brighter
        (Key(67, 0), 200),
        (Pad(13, True, 100), 1500),  # a fill
        (Pad(14, True, 100), 700),  # the drums end
    ):
        player.jam.handle(event, 0)
        heard.append(player.play(ms))
    heard = np.concatenate(heard)
    file = player.file()
    assert len(file) == pytest.approx(len(heard) + TAIL_MS * RATE // 1000, abs=RATE // 100)
    assert np.abs(file[: RATE // 4]).max() < 5  # nothing was played yet
    assert_same_music(heard, file)
    assert np.abs(file[-RATE // 50 :]).max() < 100  # it has faded


def test_drums_that_were_planned_before_the_start_are_in_the_file(player):
    player.jam.handle(Pad(14, True, 100), 0)
    player.play(3175)  # just before the next drums, which the sequencer has already
    assert player.synth.tape._planned
    player.jam.press_menu(7)
    heard = player.play(2500)
    assert_same_music(heard, player.file())


@pytest.mark.parametrize("event", [Pad(1, True, 100), Key(64, 100)])
def test_what_already_sounds_is_in_the_file_from_its_first_moment(player, event):
    player.jam.handle(event, 0)
    player.play(3000)
    player.jam.press_menu(7)
    heard = player.play(1000)
    file = player.file()
    # About as loud as if it had been recorded from its first note.
    ratio = envelope(file, 200)[:5] / envelope(heard, 200)
    usual = sound.FILE_GAIN / (sound.TOP_GAIN * player.jam.dials[16].value ** 2)
    assert np.all((ratio > usual / 3) & (ratio < usual * 3)), ratio / usual


def test_what_has_ended_before_is_not_in_the_file(player):
    for event in (Pad(1, True, 100), Key(64, 100), Key(64, 0), Pad(1, True, 100)):
        player.jam.handle(event, 0)
        player.play(500)
    player.jam.press_menu(7)
    player.play(500)
    assert np.abs(player.file()).max() < 5


def test_repeated_chords_are_in_the_file_and_cancelled_ones_are_not(player):
    player.jam.press_menu(7)
    player.jam.press_menu(6)  # the ready-made round, and the drums
    player.synth.level("drums", 0)
    heard = player.play(4000)
    at = player.synth.tape.clock()
    player.synth._chords = None
    player.synth._chord_at(at + 100, ([43, 55, 59, 62], 100, 120))
    heard = np.concatenate([heard, player.play(50)])
    player.synth.beat_stop()
    player.synth.chord_off()  # before the planned chord, which must never sound
    heard = np.concatenate([heard, player.play(3000)])
    file = player.file()
    assert_same_music(heard, file, 0.98)  # the chorus of each synth is at another place
    assert envelope(file[: len(heard)])[-1] < 0.02 * envelope(file).max()


@pytest.mark.parametrize("switch", ["on", "off", "on in the middle", "off in the middle"])
@pytest.mark.parametrize("begins", ["with the beat", "over the bass"])
def test_the_bass_is_in_the_file_exactly_while_it_is_heard(player, switch, begins):
    """Without the drums, and with silent chords, so that only the bass is left."""
    player.synth._hit = lambda *_: None
    player.jam.handle(DialAt(4, 0), 0)
    player.jam.handle(DialAt(4, 1), 0)
    player.synth.level("chords", 0)
    if switch.startswith("on") != ("middle" in switch):
        player.jam.press_menu(5)
    if begins == "with the beat":
        player.jam.press_menu(7)
    player.jam.handle(Pad(1, True, 100), 0)
    player.jam.handle(Pad(14, True, 100), 0)
    before = player.play(1300)
    if begins == "over the bass":
        player.jam.press_menu(7)
        before = before[:0]
    first = player.play(2000)
    if "middle" in switch:
        player.jam.press_menu(5)
    player.jam.handle(Pad(2, True, 100), 0)  # the bass goes on with the root of this chord
    second = player.play(3000)
    heard = np.concatenate([before, first, second])
    file = player.file()
    parts = np.array_split(file[len(before) : len(heard)], [len(first)])
    for live, part, on in zip(
        (first, second), parts, (switch in ("on", "off in the middle"), "on" in switch.split()[:1]),
        strict=True,
    ):  # fmt: skip
        fades = RATE // 5  # when it is switched off
        assert (np.abs(live[fades:]).max() > 300) == on
        assert (np.abs(part[fades:]).max() > 1000) == on
    if switch != "off":
        assert_same_music(heard, file, 0.97, 25)  # one wave of a low note lasts up to 25 ms


def test_a_jam_with_the_bass_matches_what_is_heard(player):
    player.jam.press_menu(7)
    player.jam.press_menu(5)
    heard = []
    for event in (Pad(14, True, 100), Pad(1, True, 100), DialAt(6, 64), DialAt(6, 127),
                  Pad(2, True, 60), Pad(3, True, 60)):  # fmt: skip
        player.jam.handle(event, 0)
        heard.append(player.play(900))
    heard = np.concatenate(heard)
    file = player.file()
    assert_same_music(heard, file, 0.97, 25)

    def bass_share(samples):
        """Of all that sounds, below the lowest note that a chord still plays with the bass."""
        power = np.abs(np.fft.rfft(samples.astype(float).sum(axis=1))) ** 2
        low = len(samples) * 100 // RATE
        return power[:low].sum() / power.sum()

    assert bass_share(heard) > 0.2
    assert bass_share(file[: len(heard)]) == pytest.approx(bass_share(heard), rel=0.2)


@pytest.mark.parametrize("channel", sound.CHORD_CHANNELS)
def test_the_tone_dial_changes_every_note_of_a_chord_in_the_file(player, channel):
    reader = player.synth.tape.start()[2]
    player.synth.tone(0.9)
    calls = [reader.get_nowait()[1] for _ in sound.CHORD_CHANNELS]
    assert ("filter", (channel, pytest.approx(0.8 * sound.TONE_UP))) in calls


def test_the_chime_the_alert_the_volume_and_the_mute_are_not_in_the_file(player):
    player.jam.press_menu(7)
    player.synth.chime(rising=True)
    player.synth.alert(1)
    assert np.abs(player.play(1000)).max() > 50
    player.jam.toggle_mute()
    assert "You hear nothing, but the file is not muted." in player.words()
    player.jam.handle(Pad(1, True, 100), 0)
    assert np.abs(player.play(1000)).max() < 50  # the chime fades
    file = player.file()
    assert np.abs(file[: RATE * 98 // 100]).max() < 5
    assert np.abs(file[RATE : 2 * RATE]).max() > 3000


def test_what_is_heard_stays_exactly_the_same(tmp_path):
    def heard(name, record):
        player = Player(tmp_path / name)
        if record:
            player.jam.press_menu(7)
        parts = []
        for event in (Pad(14, True, 90), Pad(2, True, 60), Key(62, 90), Pad(3, True, 60)):
            player.jam.handle(event, 0)
            parts.append(player.play(400))
        player.recorder.close()
        player.synth.close()
        return np.concatenate(parts)

    assert np.array_equal(heard("without", False), heard("with", True))


def test_even_all_keys_at_full_volume_do_not_clip(player):
    for part in ("keys", "chords", "drums"):
        player.synth.level(part, 1)
    player.synth.instrument(5)
    player.jam.press_menu(7)
    player.synth.beat_start(ROCK, 120)
    player.synth.chord_on([43, 55, 59, 62, 65], 0, 120)
    for _ in range(3):
        for note in range(48, 73):
            player.synth.key_off(note)
            player.synth.key_on(note, 127)
        player.play(700)
    file = player.file()
    assert 0.8 * 32767 < np.abs(file.astype(int)).max() <= LOUDEST * 32767


def test_loud_places_are_turned_down_in_time_and_the_rest_is_not():
    level, size = Level(), 400
    pieces = [[0.5] * size, [0.5] * size, [3.0, -3.0] * (size // 2), [0.5] * size, []]
    quiet, before, loud, after = [
        np.frombuffer(level.fit(array("f", piece)), np.int16) / 32767 for piece in pieces
    ][1:]
    assert np.allclose(quiet, 0.5, atol=0.001)
    assert before[0] == pytest.approx(0.5, abs=0.01)
    assert np.all(np.diff(before) <= 0)  # no jump
    assert LOUDEST * 0.98 < np.abs(loud).max() <= LOUDEST
    assert after.max() < 0.2  # it comes back slowly


# How it ends


def lost(player, modes):
    modes.stop()  # what the app does when the MiniLab is gone, and at a normal stop


def other_mode(player, modes):
    modes.change(modes.modes[1])


def menu_pad(player, modes):
    modes.handle(Click(1, True), 1)
    modes.tick(2)
    assert modes.pads()[7].label == modes.pads()[15].label == "Stop recording"
    modes.handle(Pad(15, True), 2.1)
    assert player.jam.ringing  # the music goes on


@pytest.mark.parametrize("end", [lost, other_mode, menu_pad])
def test_every_way_to_end_leaves_a_whole_file(player, end):
    other = SimpleNamespace(name="Other", start=lambda: None, stop=lambda: None)
    modes = Modes([player.jam, other])
    modes.handle(Click(1, True), 0)
    modes.tick(0.6)
    assert modes.pads()[7].label == "Record"
    modes.handle(Pad(7, True), 0.7)
    player.jam.handle(Pad(1, True, 100), 0.8)
    player.play(1050)
    assert player.words() == "Recording 0:01. To stop: hold dial 1, then press pad 7."
    end(player, modes)
    assert not player.recorder.on
    file = player.file()
    assert len(file) == pytest.approx(4.05 * RATE, abs=RATE // 50)
    assert envelope(file[RATE // 2 : RATE]).min() > 500
    (name,) = player.folder.iterdir()
    assert player.words() == f"Recording saved in {player.folder}: {name.name}"
    later = time.monotonic() + recorder.SHOW_SECONDS + 1
    assert player.recorder.words(True, False, later) == player.words()
    assert player.recorder.words(False, False, later) == ""


def test_nothing_records_by_itself(player):
    player.jam.handle(Pad(1, True, 100), 0)
    player.play(500)
    player.jam.stop()
    assert player.words() == ""
    assert not player.folder.exists()


def test_a_forgotten_recording_ends_by_itself(player, monkeypatch):
    monkeypatch.setattr(recorder, "LIMIT_MINUTES", 1 / 30)
    player.jam.press_menu(7)
    player.play(3000)
    assert not player.recorder.on
    assert len(player.file()) < 5.2 * RATE
    assert player.words().startswith("The recording ended, because it reached 0.0333")
    assert "Saved in" in player.words()


@pytest.mark.parametrize("when", ["before", "during"])
def test_an_almost_full_disk_ends_the_recording_and_not_the_music(player, monkeypatch, when):
    free = [0] if when == "before" else [10**12] * 12 + [0]
    monkeypatch.setattr(
        recorder.shutil, "disk_usage", lambda _: SimpleNamespace(free=free.pop(0) if free else 0)
    )
    player.jam.press_menu(7)
    player.jam.handle(Pad(1, True, 100), 0)
    player.play(2000)
    player.recorder._file.result(20)
    assert np.abs(player.play(500)).max() > 300
    assert not player.recorder.on
    if when == "before":
        assert player.words() == "Nothing was recorded, because the disk is almost full."
        assert not list(player.folder.iterdir())
    else:
        assert len(player.file()) > 0.4 * RATE
        assert "because the disk is almost full. Saved in" in player.words()


def test_a_write_that_fails_half_way_leaves_what_came_before(player, monkeypatch):
    class Full(FileIO):
        def write(self, data):
            if self.tell() + len(data) > 100_000:
                super().write(bytes(data)[:999])  # as much as still fits
                raise OSError(errno.ENOSPC, "No space left on device")
            return super().write(data)

    def create(folder, name):
        return folder / name, Full(folder / name, "xb")

    monkeypatch.setattr(recorder, "create", create)
    player.jam.press_menu(7)
    player.jam.handle(Pad(1, True, 100), 0)
    player.play(1500)
    player.recorder._file.result(20)
    assert np.abs(player.play(500)).max() > 300  # the music goes on
    assert not player.recorder.on
    file = player.file()
    assert 90_000 < 4 * len(file) < 100_000
    assert np.abs(file).max() > 1000
    (whole,) = player.folder.iterdir()
    assert whole.stat().st_size == 44 + 4 * len(file)


def test_an_unexpected_failure_is_logged_once_and_keeps_the_file(player, monkeypatch, caplog):
    render, left = sound.Copy.render, [1] * 40

    def fails(copy, frames):
        left.pop()
        return render(copy, frames)

    monkeypatch.setattr(sound.Copy, "render", fails)
    player.jam.press_menu(7)
    player.jam.handle(Pad(1, True, 100), 0)
    player.play(2000)
    player.recorder._file.result(20)
    assert np.abs(player.play(500)).max() > 300  # the music goes on
    assert not player.recorder.on
    for _ in range(5):  # the page asks again and again
        assert "something went wrong, which the log explains. Saved in" in player.words()
    assert [r.message for r in caplog.records] == ["The recording failed"]
    assert len(player.file()) > 0.5 * RATE
    assert sys.getswitchinterval() == pytest.approx(0.005)


def test_no_empty_file_is_left(player, monkeypatch):
    monkeypatch.setattr(sound, "Copy", lambda _: 1 / 0)
    player.jam.press_menu(7)
    player.recorder._file.result(20)
    player.play(50)
    assert player.words().startswith("Nothing was recorded, because something went wrong")
    assert not list(player.folder.iterdir())


def test_a_folder_that_cannot_be_made_is_explained(player):
    player.folder.parent.parent.joinpath("Music").write_text("a file with the name of the folder")
    player.jam.press_menu(7)
    player.recorder._file.exception(20)
    player.play(50)
    assert player.words().startswith("Nothing was recorded, because the file could not be written")


def test_a_killed_program_leaves_a_file_that_plays(tmp_path):
    script = f"""
import sys, time
sys.path.insert(0, {str(Path(__file__).parent)!r})
from test_recorder import Pad, Path, Player
player = Player(Path({str(tmp_path)!r}))
player.jam.press_menu(7)
player.jam.handle(Pad(1, True, 100), 0)
player.play(3000)
print("played", flush=True)
time.sleep(60)
"""
    program = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE)
    assert b"played\n" in iter(program.stdout.readline, b"")  # pyfluidsynth talks too in CI
    file = next((tmp_path / "Music/Fifthwheel").iterdir())
    for _ in range(200):  # the thread is a little behind
        if file.stat().st_size > 2.7 * RATE * 4:
            break
        time.sleep(0.05)
    program.send_signal(signal.SIGKILL)
    program.wait()
    program.stdout.close()
    assert 2.7 * RATE < len(read(file)) <= 3 * RATE
    assert envelope(read(file)).min() > 0


# Where it goes


def test_a_file_that_is_there_is_never_overwritten(player, monkeypatch):
    now = recorder.datetime(2026, 12, 25, 14, 30, 5)
    monkeypatch.setattr(recorder, "datetime", SimpleNamespace(now=lambda: now))
    player.folder.mkdir(parents=True)
    names = [f"Fifthwheel 2026-12-25 14.30.05{end}.wav" for end in ("", " (2)", " (3)")]
    (player.folder / names[0]).write_text("mine")
    for _ in range(2):
        player.jam.press_menu(7)
        player.play(100)
        player.jam.press_menu(7)
    player.recorder._file.result(20)
    assert sorted(f.name for f in player.folder.iterdir()) == sorted(names)
    assert (player.folder / names[0]).read_text() == "mine"


@pytest.mark.parametrize(
    ("line", "folder"),
    [
        ('XDG_MUSIC_DIR="$HOME/Musik"', "/home/me/Musik"),
        ('XDG_MUSIC_DIR="/data/My \\"best\\" music"', '/data/My "best" music'),
        ('#XDG_MUSIC_DIR="$HOME/No"', "/home/me/Music"),
        ('XDG_MUSIC_DIR="$HOME/"', "/home/me/Music"),  # how a desktop says that there is none
        ('XDG_MUSIC_DIR="Music here"', "/home/me/Music"),
        (None, "/home/me/Music"),
    ],
)
def test_the_music_folder_of_the_desktop(tmp_path, monkeypatch, line, folder):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: Path("/home/me"))
    if line:
        (tmp_path / "user-dirs.dirs").write_text(f'XDG_DESKTOP_DIR="$HOME/Desk"\n{line}\n')
    assert music_folder() == Path(folder) / "Fifthwheel"
    assert not os.path.exists("/home/me")
