"""The player's own songs in Lessons, from songs.toml."""

import re
from pathlib import Path

import pytest
from helpers import FakeSound
from test_lessons import choose, here, marked, play, play_pads, press

from fifthwheel import own_songs
from fifthwheel.jam import Jam
from fifthwheel.lessons import Lessons, tones
from fifthwheel.own_songs import KINDS, load, read
from fifthwheel.songs import SONGS, chord

GUIDE = Path(__file__).parent.parent / "docs/GUIDE.md"
GOOD = {"title": '"My Song"', "key": '"G"', "bpm": "90", "chords": '"G D G D"'}


def song(**settings):
    """One song as in the file. None leaves a setting out."""
    table = GOOD | settings
    return "\n[[song]]\n" + "".join(f"{k} = {v}\n" for k, v in table.items() if v is not None)


@pytest.fixture
def file(tmp_path):
    return tmp_path / "songs.toml"


def learn(file):
    sound = FakeSound()
    lessons = Lessons(sound, Jam(sound).dials, file)
    sound.take()
    return lessons


def learn_all_steps(lessons, title):
    choose(lessons, title)
    song = lessons.song
    play_pads(lessons)
    assert here(lessons) == "Beat"
    play_pads(lessons, 100, song.beats * 60 / song.bpm)
    for step in ("Root", "Chords"):
        assert here(lessons) == step
        for _ in song.round:
            play(lessons, *marked(lessons))
    assert "You can play" in lessons.view()["feedback"]


def test_the_example_in_the_guide_can_be_learned(file):
    (example,) = re.findall(r"```toml\n( *\[\[song\]\].*?)```", GUIDE.read_text(), re.DOTALL)
    file.write_text(example)
    lessons = learn(file)
    assert lessons.view()["mistakes"] == []
    learn_all_steps(lessons, lessons.songs[-1].title)


@pytest.mark.parametrize("beats", own_songs.BEATS)
@pytest.mark.parametrize("bpm", [own_songs.SLOWEST, own_songs.FASTEST])
@pytest.mark.parametrize("line", ["C", "C Cm C5 C7 Cm7 Cmaj7", "F#maj7 Bbm7 " * 8, "G D7 G"])
def test_whatever_is_allowed_can_be_learned(file, line, bpm, beats):
    file.write_text(song(chords=f'"{line}"', bpm=bpm, beats=beats))
    lessons = learn(file)
    assert lessons.mistakes == []
    learn_all_steps(lessons, "My Song")
    press(lessons, 13, 1000)  # Listen, to its end
    assert lessons.listening
    for i in range(20 * 60 * 4):
        lessons.tick(1000 + i / 20)
    assert lessons.view()["feedback"].startswith("That was the round")


def test_the_keys_to_press_are_the_notes_of_the_chord():
    for root in ("Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#"):
        for kind in KINDS:
            assert list(tones(chord(root + kind))) == chord(root + kind).pitch_classes()
    assert list(tones(chord("G7")).values()) == ["G", "B", "D", "F"]
    assert list(tones(chord("Cmaj7")).values()) == ["C", "E", "G", "B"]


def test_a_song_with_the_least_and_the_signs_of_the_page(file):
    file.write_text(song(key='"F♯m"', chords='"F#m B♭"'))
    lessons = learn(file)
    choose(lessons, "My Song")
    shown = lessons.view()["song"]
    assert (shown["title"], shown["artist"], shown["key"]) == ("My Song", "", "F♯m")
    assert shown["place"] == "19 of 19, your own"
    assert lessons.song.beats == 4
    assert [c["name"] for c in lessons.view()["chords"]] == ["F♯m", "B♭"]


@pytest.mark.parametrize(
    "text, words",
    [
        (song(chords='"C D E F G A B"'), "'My Song' uses 7 different chords, but there are only 6"),
        (song(chords='"G "') + 'chord = "G"', "unknown setting: chord. Use title,"),
        (song(chords=f'"{"G " * 17}"'), "has 17 chords in its line, but only 16 fit"),
        (song(chords='"G Bbsus4"'), "uses the chord Bbsus4. Only these kinds work: Bb, Bbm, Bb5,"),
        (song(chords='"G/B"'), "uses the chord G/B. Only these kinds work: G, Gm, G5, G7, Gm7 and"),
        (song(chords='"G9"'), "uses the chord G9."),
        (song(chords='"G | D"'), "uses the chord |. Only these kinds work: G, Gm"),
        (song(chords='"g"'), "uses the chord g."),
        (song(chords='""'), 'needs its chords in quotes, like chords = "G D G D".'),
        (song(chords='["G", "D"]'), "needs its chords in quotes"),
        (song(chords=None), "'My Song' has no chords."),
        (song(key='"G7"'), "has the key G7. Write it like G, or Em for a minor key."),
        (song(key='"minor"'), "has the key minor."),
        (song(key=None), "'My Song' has no key."),
        (song(bpm=39), "a whole number from 40 to 160"),
        (song(bpm=161), "a whole number from 40 to 160"),
        (song(bpm='"90"'), "a whole number from 40 to 160, no quotes."),
        (song(bpm="true"), "a whole number"),
        (song(bpm=None), "needs a bpm"),
        (song(beats=3), "has beats = 3. It can be 1, 2, 4 or 8"),
        (song(beats="true"), "has beats = True"),
        (song(title=None), "song number 1 has no title."),
        (song(title="7"), "song number 1 needs its title in quotes"),
        (song(title=f'"{"a" * 31}"'), "has title with 31 letters, but only 30 fit."),
        (song(artist="5"), "'My Song' needs its artist in quotes"),
        (song(title='"RIPTIDE"', artist='"Vance Joy"'), "'RIPTIDE' is there already."),
        (song().replace("[[song]]", "[song]"), "line 2 is [song]. Every song must start with"),
        (song().replace("[[song]]", "[[songs]]"), "line 2 is [[songs]]. Every song must start"),
        (song().replace("[[song]]", "[[song]"), "line 2 is [[song]. Every song must start"),
        (song(title='"My Song'), "song number 1 has a mistake in line 3."),
    ],
)
def test_a_mistake_is_explained_and_the_other_songs_stay(text, words):
    songs, mistakes = read(text)
    assert songs == []
    (mistake,) = mistakes
    assert mistake.startswith("songs.toml: ") and words in mistake
    # A song before it is read all the same, and one after it too.
    before, after = song(title='"Before"'), song(title='"After"')
    songs, mistakes = read(before + text + after)
    assert [s.title for s in songs] == ["Before", "After"]


def test_a_missing_quote_is_found_in_its_own_line():
    text = "# My songs\n" + song(title='"One"') + song(key='"G')
    (mistake,) = read(text)[1]
    line = text.splitlines().index('key = "G') + 1
    assert f"song number 2 has a mistake in line {line}." in mistake


def test_settings_above_the_first_song():
    songs, (mistake,) = read('title = "Up here"\n' + song())
    assert len(songs) == 1
    assert "settings above the first song" in mistake


def test_the_same_title_and_artist_twice():
    twice = song(artist='"Me"') + song(artist='"me"')
    songs, (mistake,) = read(twice + song(artist='"You"'))
    assert [s.artist for s in songs] == ["Me", "You"]
    assert mistake == "songs.toml: 'My Song' is there already. Change its title a little."


def test_no_file_and_files_that_cannot_be_read(file, caplog):
    assert load(file) == ([], [])  # most players have none
    assert not caplog.records
    file.write_bytes(b"\xff\xfe\x00")
    assert "cannot be read" in load(file)[1][0]
    file.unlink()
    file.mkdir()
    lessons = learn(file)
    assert len(lessons.songs) == len(SONGS)
    assert "cannot be read" in lessons.view()["mistakes"][0]
    assert str(file) in caplog.text


def test_a_song_with_the_title_of_another_has_its_own_ticks(file):
    file.write_text(song(title='"Riptide"'))
    lessons = learn(file)
    choose(lessons, "Riptide")
    play_pads(lessons)
    assert lessons.view()["steps"][0]["state"] == "Done"
    press(lessons, 7)
    choose(lessons, "Smells Like Teen Spirit")
    press(lessons, 8)
    assert lessons.view()["song"]["place"] == "19 of 19, your own"
    assert lessons.pads()[9].label == "Pads"  # without a tick


def test_a_changed_file_is_read_when_lessons_opens(file):
    file.write_text(song())
    lessons = learn(file)
    choose(lessons, "My Song", 3)
    lessons.dials[2].set(70)

    file.write_text(song(title='"First"') + song())
    press(lessons, 9 + 2)
    assert len(lessons.songs) == 19  # nothing changes while it is open
    lessons.start()
    assert lessons.view()["song"]["place"] == "20 of 20, your own"
    assert (here(lessons), lessons.bpm) == ("Root", 70)  # the song is the same, so go on

    file.write_text(song(bpm=100, chords='"Am"'))
    lessons.start()
    assert lessons.view()["say"] == "Press Am, pad 1"
    assert (here(lessons), lessons.bpm) == ("Pads", 100)

    file.write_text(song(chords='"H"'))
    lessons.start()
    assert lessons.song is SONGS[0]
    assert (lessons.bpm, len(lessons.view()["mistakes"])) == (SONGS[0].bpm, 1)
    assert lessons.pads()[1].label == "Em"


def test_the_mark_that_some_editors_put_first(file):
    file.write_text(song().lstrip(), encoding="utf-8-sig")
    songs, mistakes = load(file)
    assert [s.title for s in songs] == ["My Song"] and not mistakes


def test_other_capitals_are_still_the_same_song(file):
    file.write_text(song())
    lessons = learn(file)
    choose(lessons, "My Song")
    play_pads(lessons)
    file.write_text(song(title='"my song"'))
    lessons.start()
    assert lessons.view()["song"]["title"] == "my song"
    assert lessons.pads()[9].label == "✓ Pads"
