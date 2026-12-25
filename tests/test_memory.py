"""What a new start remembers: in Jam and Lessons alone, and in the whole app."""

import asyncio
import json
import logging
import shutil
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from helpers import FakeSound
from test_app import DIAL_1_DOWN, DIAL_1_UP, running, until

from fifthwheel import app as program
from fifthwheel import lessons as lessons_module
from fifthwheel import memory
from fifthwheel.call import DATA
from fifthwheel.device import DialAt
from fifthwheel.jam import KEY_NAMES, Jam
from fifthwheel.lessons import STEPS, Lessons
from fifthwheel.memory import QUIET, Saved
from fifthwheel.songs import SONGS
from fifthwheel.styles import STYLES


def start(settings=None):
    """Jam and Lessons as after a start with these settings, and what was wrong with them."""
    wrong = []
    saved = Saved(settings, wrong)
    jam = Jam(FakeSound())
    lessons = Lessons(jam.sound, jam.dials)
    jam.sound.take()
    jam.restore(saved.part("jam"))
    lessons.restore(saved.part("lessons"))
    return jam, lessons, wrong


def settings_of(jam, lessons):
    """As they come back from the file."""
    return json.loads(json.dumps({"jam": jam.settings(), "lessons": lessons.settings()}))


GOOD = {
    "jam": {
        "key": "E♭", "style": "Blues", "beat": STYLES[2].beats[3], "busier": True,
        "instrument": "Organ", "sticky": False, "bass": True,
        "dials": {
            "Tempo": 0.1, "Drums": 0.3, "Chords": 0.4, "Keys": 0.5, "Tone": 0.9, "Strum": 0.6,
            "Colour": 1, "Fifthwheel": 0.35,
        },
    },
    "lessons": {
        "song": ["riptide", "vance joy"], "step": "Root", "bass": False, "tempo": 63,
        "done": [["my own song", "me", "Chords"], ["riptide", "vance joy", "Pads"]],
    },
}  # fmt: skip


def test_the_tests_never_use_the_players_folder():
    assert Path.home() not in DATA.parents
    assert program.DATA == DATA


def test_everything_comes_back():
    jam, lessons, wrong = start(GOOD)
    assert settings_of(jam, lessons) == GOOD
    assert not wrong
    calls = jam.sound.take()
    assert ("level", "keys", 0.5) in calls and ("level", "master", 0.35) in calls
    assert ("tone", 0.9) in calls and ("instrument", 2) in calls
    assert ("bass", True) in calls
    assert {name for name, *_ in calls} == {"level", "tone", "instrument", "beat_change", "bass"}
    assert jam.view()["beat"] == {
        "name": STYLES[2].beats[3], "version": "busier", "bpm": 70, "playing": False,
    }  # fmt: skip
    assert ("beat_change", STYLES[2].pattern(3, True), 70) in calls


@pytest.mark.parametrize(
    ("beat", "after", "wrong"),
    [
        ("Shuffle", "Shuffle", []),
        ("Slow rock", "Shuffle", ["beat"]),
        ("Swing", "Shuffle", ["beat"]),
    ],
)
def test_a_file_from_before_the_versions(beat, after, wrong):
    """Those beats of Blues that are gone become its first one, and nothing else is lost."""
    old = {name: value for name, value in GOOD["jam"].items() if name != "busier"}
    jam, _, found = start({"jam": {**old, "beat": beat}})
    assert jam.settings() == {**old, "beat": after, "busier": False}
    assert found == wrong


def test_a_file_from_before_the_bass_starts_without_it():
    old = {name: value for name, value in GOOD["jam"].items() if name != "bass"}
    jam, _, wrong = start({"jam": old})
    assert (jam.settings(), wrong) == ({**old, "bass": False}, [])


def test_a_beat_that_is_gone_does_not_give_its_version_to_another():
    jam, _, _ = start({"jam": {**GOOD["jam"], "beat": "Gone"}})
    assert (jam.settings()["beat"], jam.settings()["busier"]) == (STYLES[2].beats[0], False)


def test_names_in_the_file_mean_one_thing():
    assert len(set(KEY_NAMES)) == 12
    for style in STYLES:
        assert len(set(style.beats)) == 4
    assert len({song.name for song in SONGS}) == len(SONGS)


@pytest.mark.parametrize("nothing", [None, {}, {"jam": {}, "lessons": {}}])
def test_nothing_remembered_is_the_first_start(nothing):
    jam, lessons, wrong = start(nothing)
    fresh = Jam(FakeSound())
    assert settings_of(jam, lessons) == settings_of(fresh, Lessons(fresh.sound, fresh.dials))
    assert not wrong


BAD = [
    None,
    True,
    5,
    -1,
    1e999,
    float("nan"),
    10**400,
    "",
    "Nonsense",
    [],
    [[]],
    [1, 2],
    {},
    {"a": 1},
]


@pytest.mark.parametrize("bad", BAD, ids=str)
def test_one_wrong_value_loses_only_itself(bad):
    fresh = settings_of(*start()[:2])
    goes_with = [("style", "beat"), ("style", "busier"), ("beat", "busier")]
    for part, name in [(p, n) for p in GOOD for n in GOOD[p]]:
        settings = {**GOOD, part: {**GOOD[part], name: bad}}
        jam, lessons, _ = start(settings)
        jam.view(), jam.pads(), lessons.view(), lessons.pads()
        now = settings_of(jam, lessons)
        if (part, name) == ("lessons", "song"):  # the step and tempo go with it
            assert now["lessons"] == {
                **fresh["lessons"],
                "done": GOOD["lessons"]["done"],
                "bass": GOOD["lessons"]["bass"],
            }
        else:
            for other in GOOD[part]:
                if other != name and (name, other) not in goes_with:
                    assert now[part][other] == GOOD[part][other], (name, other)
    for label, value in GOOD["jam"]["dials"].items():
        if type(bad) in (int, float) and 0 <= bad <= 1:
            continue
        dials = {**GOOD["jam"]["dials"], label: bad}
        jam, _, wrong = start({"jam": {"dials": dials}})
        now = settings_of(jam, start()[1])["jam"]["dials"]
        assert now == {**dials, label: fresh["jam"]["dials"][label]} and now[label] != value
        assert wrong == [label]


@pytest.mark.parametrize("label", ["Drums", "Chords", "Keys", "Fifthwheel"])
def test_no_start_in_silence(label):
    jam, _, wrong = start({"jam": {"dials": {label: 0.01}}})
    assert jam.settings()["dials"][label] == QUIET
    assert not wrong


def test_the_mute_is_not_remembered():
    jam, lessons, _ = start(GOOD)
    jam.toggle_mute()
    again, _, _ = start(settings_of(jam, lessons))
    assert not again.muted
    assert ("level", "master", 0.35) in again.sound.take()


def test_a_remembered_dial_does_not_jump():
    jam, lessons, _ = start(GOOD)
    for mode, numbers in ((jam, (2, 3, 4, 5, 6, 7, 8, 16)), (lessons, (2,))):
        for number in numbers:
            dial = mode.dials[number]
            before = dial.value
            mode.handle(DialAt(number, 100), 0)  # the first touch
            assert dial.value == before
            mode.handle(DialAt(number, 99), 0)
            assert 0 < before - dial.value < 0.02


def test_a_song_is_known_by_title_and_artist(monkeypatch):
    songs = [s for s in reversed(SONGS) if s.title != "Zombie"]
    monkeypatch.setattr(lessons_module, "SONGS", songs)
    _, lessons, wrong = start(GOOD)
    assert lessons.song.title == "Riptide" and not wrong
    other = {**GOOD["lessons"], "song": ["riptide", "somebody else"]}
    _, lessons, wrong = start({"lessons": other})
    assert (lessons.song, lessons.step, lessons.bpm) == (songs[0], 0, songs[0].bpm)
    assert wrong == ["song"]


def test_an_own_song_comes_back_and_its_ticks_outlive_it(tmp_path):
    file = tmp_path / "songs.toml"
    text = '[[song]]\ntitle = "My Song"\nkey = "G"\nbpm = 90\nchords = "G D"\n'
    file.write_text(text)
    settings = {"song": ["my song", ""], "step": "Beat", "done": [["my song", "", "Pads"]]}

    def begin():
        lessons = Lessons(FakeSound(), Jam(FakeSound()).dials, file)
        lessons.restore(Saved(settings, []))
        lessons.start()  # as when Lessons opens
        return lessons

    lessons = begin()
    assert (lessons.song.title, STEPS[lessons.step]) == ("My Song", "Beat")
    assert lessons.pads()[9].label == "✓ Pads"
    file.write_text("")
    lessons = begin()
    assert lessons.song == SONGS[0]
    file.write_text(text)
    lessons.start()
    lessons._change_song(-1)
    assert lessons.pads()[9].label == "✓ Pads"


def test_only_a_tempo_of_ones_own_is_remembered():
    _, lessons, _ = start()
    assert lessons.settings()["tempo"] is None
    lessons.dials[2].set(77)
    assert lessons.settings()["tempo"] == 77


def test_a_finished_song_has_a_tick():
    done = [["riptide", "vance joy", step] for step in STEPS]
    _, lessons, _ = start({"lessons": {"done": done[:3]}})
    assert lessons.pads()[8].label == "Riptide →"
    _, lessons, _ = start({"lessons": {"done": done}})
    assert lessons.pads()[8].label == "✓ Riptide →"
    assert not lessons.view()["song"]["finished"]
    lessons._change_song(1)
    assert lessons.view()["song"]["finished"]
    assert all(step["done"] for step in lessons.view()["steps"])


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"\xff\xfe", b"[]", b"5", b'{"jam": 3}', b'{"lessons": {"done": [1]}}',
     b"[" * 100_000, b"9" * 5000],
    ids=lambda content: content[:10].decode(errors="replace"),
)  # fmt: skip
async def test_a_damaged_file_is_one_line_in_the_log(content, tmp_path, monkeypatch, caplog):
    (tmp_path / "settings.json").write_bytes(content)
    monkeypatch.setattr(program, "MiniLab", Mock())  # opens no MIDI port
    app = program.Fifthwheel(FakeSound(), port=0, data=tmp_path)
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    app.view()
    assert app.lessons.song == SONGS[0]


# The whole app


@pytest.fixture(autouse=True)
def no_camera(monkeypatch):
    async def quiet(_call): ...

    monkeypatch.setattr(program, "watch_camera", quiet)


@pytest.fixture
def writes(monkeypatch):
    """Quick, and with a list of what was written."""
    monkeypatch.setattr(program, "REMEMBER_SECONDS", 0.1)
    written = []
    save = memory.save

    def count(file, text):
        save(file, text)
        written.append(json.loads(text))

    monkeypatch.setattr(memory, "save", count)
    return written


async def play(app, fake):
    """Changes something in Jam, starts a beat and a chord, and goes to Lessons."""
    for pad in (8, 16, 14, 1):
        fake.pad(pad)
        fake.pad(pad, down=False)
    for position in (60, 50):
        fake.keys.send_message([0xB0, 77, position])
    await until(lambda: app.jam.playing and app.jam.ringing)


async def test_a_new_start_remembers_and_is_silent(unused_tcp_port, tmp_path, writes):
    async with running(unused_tcp_port, data=tmp_path) as (app, fake):
        await asyncio.sleep(0.3)
        assert not writes  # nothing was changed
        await play(app, fake)
        await until(lambda: writes)  # without a stop, as before a crash
        assert json.loads((tmp_path / "settings.json").read_text()) == writes[-1]
        crashed = tmp_path / "crashed"  # what a crash would leave, with the beat still playing
        crashed.mkdir()
        shutil.copy(tmp_path / "settings.json", crashed)
        settled = writes[-1]
        fake.keys.send_message(DIAL_1_DOWN)
        await until(lambda: app.modes.open)
        fake.keys.send_message(DIAL_1_UP)
        fake.pad(2)
        fake.pad(2, down=False)
        await until(lambda: app.modes.current is app.lessons)
        fake.pad(8)
        await until(lambda: app.lessons.song == SONGS[1])
        before = json.loads(app._settings())
    async with running(unused_tcp_port, data=tmp_path) as (app, _fake):
        assert json.loads(app._settings()) == before == writes[-1]
        assert (app.modes.current, app.jam.style) == (app.jam, STYLES[1])
        assert (app.jam.instrument, app.lessons.song) == (1, SONGS[1])
        assert not app.jam.playing and not app.jam.ringing
        assert app.view()["view"]["style"] == STYLES[1].name
    async with running(unused_tcp_port, data=crashed) as (app, _fake):
        assert json.loads(app._settings()) == settled
        assert app.jam.style == STYLES[1]
        assert not app.jam.playing and not app.jam.ringing


async def test_a_turning_dial_is_written_once_after_it(unused_tcp_port, tmp_path, writes):
    async with running(unused_tcp_port, data=tmp_path) as (app, fake):
        for position in range(100, 0, -1):
            fake.keys.send_message([0xB0, 77, position])
            await asyncio.sleep(0.005)
        assert not writes
        await until(lambda: writes)
        await asyncio.sleep(0.3)
        assert len(writes) == 1
        assert writes[0] == json.loads(app._settings())


async def test_the_app_runs_on_when_it_cannot_write(unused_tcp_port, tmp_path, writes, caplog):
    (tmp_path / "file").touch()
    async with running(unused_tcp_port, data=tmp_path / "file") as (app, fake):
        await play(app, fake)
        await until(lambda: "Could not remember" in caplog.text)
        fake.pad(14)
        await until(lambda: not app.jam.playing)
        await asyncio.sleep(0.5)  # several more tries
        assert caplog.text.count("Could not remember") == 1
        (tmp_path / "file").unlink()  # the trouble is over, and nothing more is changed
        await until(lambda: writes)
        assert writes[-1] == json.loads(app._settings())


async def test_the_last_change_wins_over_a_slow_write(tmp_path, monkeypatch):
    """Stopped while an older write is still on its way."""
    monkeypatch.setattr(program, "REMEMBER_SECONDS", 0.01)
    save = memory.save

    def slow(file, text):
        if not (tmp_path / "started").exists():
            (tmp_path / "started").touch()
            time.sleep(0.3)
        save(file, text)

    monkeypatch.setattr(memory, "save", slow)
    async with running(0, data=tmp_path) as (app, _fake):
        app.jam.home = 0
        await until((tmp_path / "started").exists)
        app.jam.home = 6
    assert json.loads((tmp_path / "settings.json").read_text())["jam"]["key"] == "B"


async def test_a_stop_waits_for_the_last_write(tmp_path, monkeypatch):
    """Nothing has changed since it began, so the stop has nothing of its own to write."""
    monkeypatch.setattr(program, "REMEMBER_SECONDS", 0.01)
    save, started = memory.save, []

    def slow(file, text):
        started.append(text)
        time.sleep(1.5)
        save(file, text)

    monkeypatch.setattr(memory, "save", slow)
    async with running(0, data=tmp_path) as (app, _fake):
        app.jam.home = 6
        await until(lambda: started)
    assert json.loads((tmp_path / "settings.json").read_text())["jam"]["key"] == "B"
    assert len(started) == 1
