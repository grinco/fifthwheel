import json

import pytest
from helpers import FIXTURES

from fifthwheel import music
from fifthwheel.music import Chord
from fifthwheel.styles import STYLES

FOLK = STYLES[0]
STRINGS = (40, 45, 50, 55, 59, 64)
HOMES = range(music.HOME_MIN, music.HOME_MAX + 1)
# Made by the mock-up's own JavaScript, which was checked by eye for all 12 keys.
REFERENCE = json.loads((FIXTURES / "keys.json").read_text())


@pytest.mark.parametrize("home", HOMES)
def test_key_matches_reference(home):
    expected = REFERENCE[str(home)]
    chords = FOLK.chords(home)
    assert music.name(home) == expected["home"]
    assert [c.name for c in chords] == [c["name"] for c in expected["chords"]]
    assert [music.guitar_shape(c, home) for c in chords] == [c["shape"] for c in expected["chords"]]
    assert " ".join(music.name(n) for n in FOLK.scale_notes(home)) == expected["scale"]
    fret, shape = music.capo(home)
    text = f"Capo {fret}, {music.name(shape)} shapes" if fret else "No capo"
    assert text == expected["capo"]


def sounding(frets, capo=0):
    return {(s + capo + int(f)) % 12 for s, f in zip(STRINGS, frets, strict=True) if f != "x"}


@pytest.mark.parametrize("home", HOMES)
@pytest.mark.parametrize("style", STYLES, ids=lambda s: s.name)
def test_guitar_and_bass_shapes_sound_the_chord(home, style):
    tonic = style.tonic(home)
    capo, _ = music.capo(tonic)
    for chord in style.chords(home):
        if style.capo:
            heard = sounding(music.SHAPES[music.guitar_shape(chord, tonic)], capo)
        else:
            heard = sounding(music.movable_shape(chord))
        wanted = set(chord.pitch_classes())
        # The usual open C7 leaves out the fifth, which is the least missed.
        fifth = {chord.pitch_classes()[2]} if chord.kind == "7" else set()
        assert heard in (wanted, wanted - fifth), chord.name
        frets, names = music.bass_shape(chord)
        low, high = ((s + int(f)) % 12 for s, f in zip(STRINGS, frets, strict=False) if f != "x")
        assert (low, high) == (music.pitch_class(chord.root), (low + 7) % 12)
        assert names[0] == music.name(chord.root)


@pytest.mark.parametrize("home", HOMES)
@pytest.mark.parametrize("richness", [0, 1, 2])
def test_chords_stay_in_key(home, richness):
    major = {(music.pitch_class(home) + s) % 12 for s in (0, 2, 4, 5, 7, 9, 11)}
    for chord in FOLK.chords(home):
        assert set(chord.notes(richness, home)) <= major


@pytest.mark.parametrize("home", HOMES)
@pytest.mark.parametrize("richness", [0, 1, 2])
@pytest.mark.parametrize("style", STYLES, ids=lambda s: s.name)
def test_voicing_is_complete_and_moves_little(home, richness, style):
    previous = []
    for chord in style.chords(home) * 2:
        wanted = chord.notes(richness, style.tonic(home))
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
    assert Chord(7).same_sound(Chord(7 - 12))
    assert not Chord(2).same_sound(Chord(2, "m"))
    assert not Chord(2).same_sound(None)


@pytest.mark.parametrize(
    ("style", "scale", "chords"),
    [
        ("Folk", "C D E G A", "F C G Dm Am Em"),
        ("Rock", "C E♭ F G B♭", "F5 C5 G5 B♭5 E♭5 A♭5"),
        ("Blues", "C E♭ F G♭ G B♭", "F7 C7 G7 Cm7 Fm7 A♭7"),
        ("Country", "C D E♭ E G A", "F C G7 D7 Am C7"),
        ("Funk", "C E♭ F G B♭", "F9 Cm7 Gm7 Dm7 E♭maj7 B♭"),
        ("Jazz", "C D E G A", "Dm7 G7 Cmaj7 Am7 Fmaj7 Em7"),
    ],
)
def test_styles_in_c(style, scale, chords):
    found = next(s for s in STYLES if s.name == style)
    assert " ".join(music.name(n) for n in found.scale_notes(1)) == scale
    assert " ".join(c.name for c in found.chords(1)) == chords


@pytest.mark.parametrize("home", HOMES)
def test_no_name_has_two_flats_or_sharps(home):
    for style in STYLES:
        notes = [*style.scale_notes(home), *(c.root for c in style.chords(home))]
        assert all(len(music.name(n)) <= 2 for n in notes), style.name
        assert len({music.pitch_class(n) for n in style.scale}) == len(style.scale)
