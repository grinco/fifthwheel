"""What the drums play, as written. Whether it feels right, only a player can say."""

from dataclasses import replace
from itertools import pairwise

import pytest

from fifthwheel.beats import BEATS, BRUSH, DRUMS, LESSONS_BEAT, LOUD, STYLE_BEATS, pattern_number
from fifthwheel.styles import STYLES

ALL = [(style, i) for style, beats in STYLE_BEATS.items() for i in range(len(beats))]
VERSIONS = [(style, i, busier) for style, i in ALL for busier in (False, True)]
FOUR = {1, 2, 3, 4}
OFF = {1.5, 2.5, 3.5, 4.5}
LATE = {1.67, 2.67, 3.67, 4.67}  # the last triplet of each beat
CLAVE = {1, 2.5, 4, 6, 7}
BOSSA = {1, 2.5, 4, 6, 7.5}


def heard(pattern, bars=1, first=0, **state):
    """Beat, drum and loudness, the first beat of these bars being 1."""
    state = {"filling": False, "landing": False} | state
    return [
        (round((half + when) / 2 + 1, 2), drum, loud)
        for half in range(8 * bars)
        for when, drum, loud in pattern.hits(8 * first + half, **state)
    ]


def backbeats(style, beat, busier):
    brush = BEATS[pattern_number(style, beat, busier)].kit == BRUSH  # there, a snare is a light tap
    return strong(style, beat, busier, *(["slap", "rim"] if brush else ["snare", "rim", "clap"]))


def strong(style, beat, busier, *names, bars=2):
    """When these drums are hit with some strength, without the soft ghost notes."""
    pattern = replace(BEATS[pattern_number(style, beat, busier)], gain=1, deep=1)
    drums = {DRUMS[name] for name in names}
    return {at for at, drum, loud in heard(pattern, bars) if drum in drums and loud >= LOUD["x"]}


def twice(beats):
    return beats | {round(at + 4, 2) for at in beats}


# From the descriptions in docs/hld.md, not from the grids: the backbeat, and the kick when simple.
EXPECTED = {
    ("Folk", "Brushes"): (twice({2, 4}), twice({1, 3})),
    ("Folk", "Shaker"): (twice({2, 4}), twice({1, 3})),
    ("Folk", "Stomp"): (twice({2, 4}), twice(FOUR)),
    ("Folk", "Ballad"): (twice({3}), twice({1})),
    ("Rock", "Rock"): (twice({2, 4}), twice({1, 3, 3.5})),
    ("Rock", "Driving"): (twice({2, 4}), twice(FOUR)),
    ("Rock", "Half-time"): (twice({3}), twice({1, 2.5})),
    ("Rock", "Toms"): (twice({2, 4}), twice(FOUR)),
    ("Blues", "Shuffle"): (twice({2, 4}), twice({1, 3})),
    ("Blues", "Slow 12/8"): (twice({2, 4}), twice({1, 3})),
    ("Blues", "Texas"): (twice({2, 4}), twice(FOUR)),
    ("Blues", "Rumba"): (CLAVE, twice({1, 3})),
    ("Country", "Train"): (twice(OFF), twice(FOUR)),
    ("Country", "Two-step"): (twice({2, 4}), twice({1, 3})),
    ("Country", "Shuffle"): (twice({2, 4}), twice({1, 3})),
    ("Country", "Ballad"): (twice({3}), twice({1, 4.5})),
    ("Funk", "Funk"): (twice({2, 4}), twice({1, 1.5, 3.5})),
    ("Funk", "Late snare"): (twice({2, 4.5}), twice({1, 1.5, 3})),
    ("Funk", "Disco"): (twice({2, 4}), twice(FOUR)),
    ("Funk", "Half shuffle"): (twice({3}), twice({1, 2.67})),
    ("Jazz", "Swing"): (set(), twice(FOUR)),
    ("Jazz", "Ballad"): (set(), twice({1, 3})),
    ("Jazz", "Bossa"): (BOSSA, twice({1, 2.5, 3, 4.5})),
    ("Jazz", "Two-feel"): (set(), twice({1, 3})),
}


def test_every_style_has_four_beats_of_its_own():
    assert list(STYLE_BEATS) == [style.name for style in STYLES]
    assert [(style, STYLE_BEATS[style][i].name) for style, i in ALL] == list(EXPECTED)
    assert (
        len({pattern_number(*version) for version in VERSIONS} | {LESSONS_BEAT}) == len(BEATS) == 49
    )


@pytest.mark.parametrize(("style", "beat"), ALL)
def test_the_backbeat_and_kick_are_those_of_the_genre(style, beat):
    backbeat, kick = EXPECTED[style, STYLE_BEATS[style][beat].name]
    assert backbeats(style, beat, False) == backbeat
    simple = heard(BEATS[pattern_number(style, beat, False)], 2)
    kicks = {at for at, drum, _ in simple if drum == DRUMS["kick"]}
    assert kicks == kick


@pytest.mark.parametrize(("style", "beat"), ALL)
def test_the_busier_version_adds_to_the_same_beat(style, beat):
    simple, busier = (BEATS[pattern_number(style, beat, version)] for version in (False, True))
    assert len(heard(busier, 2)) > len(heard(simple, 2))
    if (style, STYLE_BEATS[style][beat].name) not in (("Funk", "Late snare"), ("Jazz", "Swing")):
        backbeat, _ = EXPECTED[style, STYLE_BEATS[style][beat].name]
        assert backbeat <= backbeats(style, beat, True)


@pytest.mark.parametrize("busier", [False, True])
def test_what_makes_each_genre(busier):
    def plays(style, beat, *names):
        place = [b.name for b in STYLE_BEATS[style]].index(beat)
        return strong(style, place, busier, *names, bars=1)

    assert LATE <= plays("Blues", "Shuffle", "ride") | plays("Blues", "Texas", "ride") or not busier
    swing = BEATS[pattern_number("Jazz", 0, busier)]
    ride = {at for at, drum, _ in heard(swing) if drum == DRUMS["ride"]}
    assert ride == {1, 2, 2.67, 3, 4, 4.67}
    assert plays("Jazz", "Swing", "pedal") == plays("Jazz", "Ballad", "pedal") == {2, 4}
    assert plays("Jazz", "Two-feel", "open") == {1, 3}
    assert plays("Rock", "Toms", "floor") >= {1, 1.5, 2.5, 3, 3.5}
    pattern = BEATS[pattern_number("Funk", 2, busier)]
    assert {at for at, drum, _ in heard(pattern) if drum == DRUMS["open"]} == OFF


@pytest.mark.parametrize("version", VERSIONS)
def test_the_grids_fit(version):
    pattern = BEATS[pattern_number(*version)]
    for some, lengths in ((pattern.bars, (4, 8)), (pattern.turn, (1,)), (pattern.fill, (5,))):
        assert {len(row) / some.steps for row in some.rows.values()} in [{n} for n in lengths]
        assert set("".join(some.rows.values())) <= {*LOUD, "."}


@pytest.mark.parametrize("version", VERSIONS)
def test_only_the_end_of_every_fourth_bar_differs(version):
    pattern = BEATS[pattern_number(*version)]
    bars = [heard(pattern, 1, bar) for bar in range(8)]
    assert bars[:4] == bars[4:]
    assert bars[0] == bars[2]
    before = [hit for hit in bars[1] if hit[0] < 4]
    assert [hit for hit in bars[3] if hit[0] < 4] == before
    assert bars[3] != bars[1]


@pytest.mark.parametrize("version", VERSIONS)
def test_an_open_hi_hat_is_closed_again(version):
    hats = {DRUMS[name] for name in ("hat", "pedal", "open")}
    pattern = BEATS[pattern_number(*version)]
    order = [(at, drum) for at, drum, _ in heard(pattern, 5) if drum in hats]
    for (at, drum), (after, _) in pairwise(order):
        assert drum != DRUMS["open"] or after - at <= 1


def test_lessons_has_the_same_plain_beat_in_every_bar():
    hat, kick, snare = (DRUMS[name] for name in ("hat", "kick", "snare"))
    halves = [
        [(hat, 70), (kick, 105)], [(hat, 50)], [(hat, 70), (snare, 105)], [(hat, 50)],
    ] * 2  # fmt: skip
    for half in range(64):
        hits = BEATS[LESSONS_BEAT].hits(half, False, False)
        assert sorted((drum, loud) for _, drum, loud in hits) == sorted(halves[half % 8])
        assert {when for when, _, _ in hits} == {0}
    assert BEATS[LESSONS_BEAT].kit == 0
