import json

import pytest
from helpers import FIXTURES

from fifthwheel import music
from fifthwheel.music import Chord

HOMES = range(music.HOME_MIN, music.HOME_MAX + 1)
# Made by the mock-up's own JavaScript, which was checked by eye for all 12 keys.
REFERENCE = json.loads((FIXTURES / "keys.json").read_text())


@pytest.mark.parametrize("home", HOMES)
def test_key_matches_reference(home):
    expected = REFERENCE[str(home)]
    chords = music.chords(home)
    assert music.name(home) == expected["home"]
    assert [c.name for c in chords] == [c["name"] for c in expected["chords"]]
    assert [music.guitar_shape(c, home) for c in chords] == [c["shape"] for c in expected["chords"]]
    assert " ".join(music.scale_names(home)) == expected["scale"]
    fret, shape = music.capo(home)
    text = f"Capo {fret}, {music.name(shape)} shapes" if fret else "No capo"
    assert text == expected["capo"]


@pytest.mark.parametrize("home", HOMES)
def test_guitar_shape_sounds_the_chord(home):
    strings = (40, 45, 50, 55, 59, 64)
    fret, _ = music.capo(home)
    for chord in music.chords(home):
        frets = music.SHAPES[music.guitar_shape(chord, home)]
        sounding = {
            (s + fret + int(f)) % 12 for s, f in zip(strings, frets, strict=True) if f != "x"
        }
        assert sounding == set(chord.triad())


@pytest.mark.parametrize("home", HOMES)
@pytest.mark.parametrize("richness", [0, 1, 2])
def test_chords_stay_in_key(home, richness):
    major = {(music.pitch_class(home) + s) % 12 for s in (0, 2, 4, 5, 7, 9, 11)}
    for chord in music.chords(home):
        assert set(chord.notes(richness, home)) <= major


@pytest.mark.parametrize("home", HOMES)
@pytest.mark.parametrize("richness", [0, 1, 2])
def test_voicing_is_complete_and_moves_little(home, richness):
    previous = []
    for chord in music.chords(home) * 2:
        wanted = chord.notes(richness, home)
        notes = music.voicing(wanted, previous)
        assert {n % 12 for n in notes} == set(wanted)
        assert notes[0] % 12 == music.pitch_class(chord.root)
        assert 36 <= notes[0] <= 47
        assert all(52 <= n <= 76 for n in notes[1:])
        assert notes == sorted(set(notes))
        if previous:

            def centre(v):
                return sum(v[1:]) / len(v[1:])

            assert abs(centre(notes) - centre(previous)) <= 6
        previous = notes


def test_same_sound_ignores_spelling():
    assert Chord(6 + 1, False).same_sound(Chord(7 - 12, False))
    assert not Chord(2, False).same_sound(Chord(2, True))
    assert not Chord(2, False).same_sound(None)
