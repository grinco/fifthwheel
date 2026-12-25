"""The bass line of Jam: its notes, its time and its end. Sound is rendered, not played."""

import ctypes
import random

import numpy as np
import pytest
from helpers import FakeSound
from test_repeat import Rendered, press, wait

from fifthwheel import sound
from fifthwheel.bass import LINES, LOWEST, PAUSES, tones
from fifthwheel.beats import BEATS, LESSONS_BEAT
from fifthwheel.device import DialAt, DialTurn, Pad
from fifthwheel.jam import Jam
from fifthwheel.lessons import Lessons
from fifthwheel.modes import Modes
from fifthwheel.music import UPPER_LOW, Chord, name, voicing
from fifthwheel.styles import STYLES
from fifthwheel.tracks import Tracks

VERSIONS = [(style, beat, busier) for style in STYLES for beat in range(4) for busier in (0, 1)]
FOLK, ROCK, BLUES, COUNTRY, FUNK, JAZZ = STYLES
F, C, G = 1, 2, 3  # pads of Folk in C
KEY_C = 1


def test_every_beat_has_a_line_of_whole_bars_that_begins_with_the_root():
    assert len(LINES) == len(BEATS) and LINES[LESSONS_BEAT] is None
    assert len(LINES) == 1 + len(VERSIONS)
    for line in LINES[1:]:
        bar = 4 * line.steps
        assert len(line.letters) in (bar, 2 * bar)
        assert {line.letters[i] for i in range(0, len(line.letters), bar)} <= {"1", "8"}


@pytest.mark.parametrize("richness", [0, 1, 2])
@pytest.mark.parametrize(("style", "beat", "busier"), VERSIONS)
def test_every_note_fits_the_chord_and_stays_below_the_rest_of_it(style, beat, busier, richness):
    letters = set(LINES[style.pattern(beat, busier)].letters) - set(PAUSES)
    for home in range(-4, 8):
        for chord in style.chords(home):
            notes = chord.notes(richness, style.tonic(home))
            line = tones(voicing(notes, []))
            for letter in letters:
                above = (line[letter] - notes[0]) % 12
                # The sixth of the shuffle, only over a major chord.
                sixth = letter == "6" and not chord.minor and above == 9 and richness > 0
                assert line[letter] % 12 in notes or sixth
                assert LOWEST <= line[letter] < UPPER_LOW


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("", "C E G A C C G"),
        ("m", "C E♭ G B♭ C C G"),
        ("5", "C G G C C C G"),
        ("7", "C E G A B♭ C G"),
        ("m7", "C E♭ G B♭ B♭ C G"),
        ("maj7", "C E G A B C G"),
        ("9", "C E G A B♭ C G"),
    ],
)
def test_the_notes_of_each_kind_of_chord(kind, expected):
    line = tones(voicing(Chord(KEY_C, kind).notes(1, KEY_C), []))
    names = {pos * 7 % 12: name(pos + 1) for pos in range(-4, 7)}
    assert " ".join(names[line[letter] % 12] for letter in "135678f") == expected


# With real sound


class Heard(Rendered):
    """Also keeps when the bass notes start, and tells which are held."""

    def __init__(self):
        super().__init__()
        self.planned = []
        self.sounding()  # it tells ctypes about the functions that `basses` calls

    def _bass_send(self, step):
        super()._bass_send(step)
        if step.starts:
            self.planned.append(step.at)

    def basses(self):
        """The bass notes held now. Each is a channel and a note."""
        kept = (ctypes.c_void_p * 256)()
        sound._lib.fluid_synth_get_voicelist(self._synth.synth, kept, 256, -1)
        found = [
            (sound._lib.fluid_voice_get_channel(v), sound._lib.fluid_voice_get_key(v))
            for v in kept
            if v and sound._lib.fluid_voice_is_on(v)
        ]
        return {where for where in found if where[0] in sound.BASS_CHANNELS.values()}


@pytest.fixture
def jam():
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")
    jam = Jam(Heard())
    jam.home = KEY_C
    jam.dials[2].set(120)
    jam._apply(2)
    jam.toggle_bass()
    yield jam
    jam.sound.close()


def choose(jam, style, beat=0, busier=False):
    jam.style = style
    jam._choose_beat(beat, busier)


def listen(jam, beat):
    """The bass until this beat: where each note was first heard, and the note."""
    found, last = [], jam.sound.basses()
    while (place := jam.sound.beat_place()) < beat:
        wait(jam, place + 0.002, 1)
        now = jam.sound.basses()
        if now != last and now:
            assert len(now) == 1, "two bass notes at once"
            found.append((round(jam.sound.beat_place(), 2), min(now)[1]))
        last = now
    return found


def notes(heard):
    return [note for _, note in heard]


C_LOW, E, F_LOW, G_LOW, G_HIGH, A = 36, 40, 29, 31, 43, 45


def test_root_and_fifth_with_the_kick(jam):
    press(jam, 14)
    wait(jam, 0.02)
    assert not jam.sound.basses()  # no chord yet
    press(jam, C)
    heard = listen(jam, 7.9)
    assert notes(heard) == [C_LOW, G_LOW] * 2
    assert np.allclose([at for at, _ in heard], [0.02, 2, 4, 6], atol=0.05)


def test_the_shuffle_walks(jam):
    choose(jam, BLUES)
    press(jam, C)
    press(jam, 14)
    assert notes(listen(jam, 7.9)) == [C_LOW, E, G_HIGH, A, C_LOW + 12, A, G_HIGH, E]


@pytest.mark.parametrize("bpms", [(120,), (60, 160, 90)])
@pytest.mark.parametrize("beat", range(4))
@pytest.mark.parametrize("style", STYLES, ids=lambda style: style.name)
def test_every_bar_begins_with_the_kick(jam, style, beat, bpms):
    """Of the simple version, then the busier one, also when the tempo jumps."""
    choose(jam, style, beat)
    jam.press_menu(6)  # so that the chord changes with most bars
    for bar in range(8):
        jam.dials[2].set(bpms[bar % len(bpms)])
        jam._apply(2)
        if bar == 4:
            jam._choose_beat(beat, busier=True)
        wait(jam, bar * 4 + 3.9)
    ones = [at for beat, at in jam.sound.starts.items() if beat % 4 == 0]
    assert len(ones) >= 7
    for at in ones:
        assert min(abs(at - kick) for kick in jam.sound.kicks) == 0
        assert min(abs(at - bass) for bass in jam.sound.planned) == 0


def test_the_kick_and_the_bass_are_heard_together(jam):
    """In the sound itself: each alone, from the same start."""
    first = []
    jam.sound._synth.set_reverb_level(0)
    choose(jam, ROCK)
    jam.sound.level("chords", 0)
    for channels in (sound.BASS_CHANNELS, sound.DRUM_CHANNELS):
        press(jam, C)
        press(jam, 14)
        for channel in channels.values():
            jam.sound._synth.cc(channel, 7, 0)
        samples = [
            np.abs(np.asarray(jam.sound._synth.get_samples(48), dtype=float)).max()
            for _ in range(200)
        ]
        first.append(next(i for i, loud in enumerate(samples) if loud > 10))
        jam.stop()
        for _ in range(6000):
            jam.sound._synth.get_samples(48)
    assert abs(first[0] - first[1]) <= 5


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        (3.9, [(4, F_LOW), (6, C_LOW)]),  # a little early for the 1
        (4.1, [(4.1, F_LOW), (6, C_LOW)]),  # a little late, at once
        (5.3, [(5.3, F_LOW), (6, C_LOW)]),  # between two beats, with the chord
        (5.9, [(6, F_LOW)]),  # the line has the fifth here, but the root comes first
        (6.9, [(7, F_LOW)]),  # nor does it wait where the line has a rest
    ],
)
def test_a_chord_in_the_middle_of_a_bar_gets_its_root_soon(jam, at, expected):
    press(jam, C)
    press(jam, 14)
    wait(jam, at, 1)
    press(jam, F)
    heard = listen(jam, 7.9)
    assert notes(heard) == [note for _, note in expected]
    assert np.allclose([at for at, _ in heard], [at for at, _ in expected], atol=0.02)
    assert notes(listen(jam, 11.9))[-1] == C_LOW  # and the line goes on, to the fifth


def test_a_planned_chord_that_is_taken_back_leaves_the_old_bass(jam):
    jam.press_menu(6)  # C G Am F
    wait(jam, 3.9, 1)
    jam.press_menu(6)
    assert set(notes(listen(jam, 5.5))) == {C_LOW}


def end(jam, how):
    """Every way to end the chord or the beat."""
    if how == "same pad":
        press(jam, next(i for i, c in enumerate(jam.chords(), 1) if c.same_sound(jam.ringing)))
    elif how == "let go":
        jam.handle(Pad(jam.chord_pad, False), 0)
    elif how == "stop pad":
        press(jam, 14)
    elif how == "MiniLab lost, mode or program ended":
        jam.stop()
    elif how == "another mode":
        lessons = Lessons(jam.sound, jam.dials)
        modes = Modes([jam, lessons])
        modes.change(lessons)
        lessons.handle(Pad(10, True, 80), 0)
        lessons.handle(Pad(13, True, 80), 0)  # Listen: the drums and chords of a song


ENDS = ["same pad", "let go", "stop pad", "MiniLab lost, mode or program ended", "another mode"]


@pytest.mark.parametrize("at", [5.2, 5.75, 5.9, 5.99, 6, 6.02])
@pytest.mark.parametrize("repeats", [False, True])
@pytest.mark.parametrize("how", ENDS)
def test_no_bass_note_is_left_after_any_end(jam, how, repeats, at):
    choose(jam, FOLK, 3)  # one note a bar, so that it would hang for long
    if how == "let go":
        jam.sticky = False
    press(jam, 14)
    jam.handle(Pad(C, True, 40), 0)
    if repeats and how != "let go":
        jam.press_menu(6)
    wait(jam, at, 1)
    assert jam.sound.basses()
    end(jam, how)
    for ms in range(1200):
        jam.sound._synth.get_samples(48)
        jam.sound.pump()
        if ms > 5:
            assert not jam.sound.basses()


@pytest.mark.parametrize("before", [0.005, 0.004, 0.003, 0.002])
@pytest.mark.parametrize("ends", [False, True])
def test_a_note_that_starts_while_the_plan_changes_does_not_hang(jam, ends, before):
    """The sound card goes on by itself, also between two lines of the program."""
    press(jam, C)
    press(jam, 14)
    wait(jam, 6 - before, 1)
    cancel = jam.sound._cancel

    def late(source):
        if source == jam.sound._bass:
            jam.sound._synth.get_samples(48 * 4)
        cancel(source)

    jam.sound._cancel = late
    press(jam, C if ends else F)
    jam.sound._cancel = cancel
    wait(jam, 6.5, 1)
    assert {note for _, note in jam.sound.basses()} == (set() if ends else {F_LOW})


def test_lessons_has_no_bass_and_whole_chords(jam):
    """Also when the bass was on in Jam."""
    lessons = Lessons(jam.sound, jam.dials)
    lessons.handle(Pad(10, True, 80), 0)
    lessons.handle(Pad(13, True, 80), 0)
    for _ in range(400):
        jam.sound._synth.get_samples(480)
        jam.sound.pump()
        lessons.tick(jam.sound._sequencer.get_tick() / 1000)
        assert not jam.sound.basses()
    lessons.stop()
    jam.sound.level("drums", 0)
    jam.sound.beat_start(LESSONS_BEAT, 120)
    jam.sound.chord_on([36, 60, 64, 67], 0, 85)
    whole = level(jam)
    for channel in (sound.CHORD_ROOT, sound.CHORD_PAD_ROOT):
        jam.sound._synth.cc(channel, 7, 0)
    level(jam)
    assert whole > 5 * level(jam)  # its low note was there


def test_in_practice_the_bass_plays_the_song_whatever_the_player_plays(jam):
    """Also with the bass off in Jam, which it is again afterwards."""
    jam.sound.bass(False)
    lessons = Lessons(jam.sound, jam.dials)
    lessons.handle(Pad(15, True, 80), 0)
    song = lessons.song
    fits = [set(voicing(chord.pitch_classes(), [])) for chord in song.round]
    heard = [set() for _ in song.round]
    for i in range(3000):
        jam.sound._synth.get_samples(480)
        jam.sound.pump()
        lessons.tick(jam.sound._sequencer.get_tick() / 1000)
        if i % 70 == 0:  # any chord at any time, and an end to it
            lessons.handle(Pad(1 + i // 70 % len(song.chords), True, 80), 0)
        if i % 70 == 40:
            jam.sound.chord_off()
        if i == 1000:
            lessons.handle(DialAt(2, 0), jam.sound._sequencer.get_tick() / 1000)
            lessons.handle(DialAt(2, 100), jam.sound._sequencer.get_tick() / 1000)
        place = jam.sound.beat_place()
        change = None if place is None or place < 0 else int(place / song.beats)
        if change is not None and 0.2 < place % song.beats < 3.8:  # the page says the same
            assert lessons._place_in_song() == change
        if change is not None and change < len(heard) and 0.2 < place % song.beats < 3.8:
            heard[change] |= {note % 12 for _, note in jam.sound.basses()}
    assert all(heard)
    for notes, chord in zip(heard, fits, strict=True):
        assert notes <= {note % 12 for note in chord}
    lessons.stop()
    jam.sound.beat_start(1, 120)
    jam.sound.chord_on([36, 60, 64, 67], 0, 85)
    assert not jam.sound._bass_is_on and jam.sound._bass_song is None


def test_in_practice_the_bass_can_be_silent_also_when_it_is_on_in_jam(jam):
    lessons = Lessons(jam.sound, jam.dials)
    lessons.handle(Pad(16, True, 80), 0)
    lessons.handle(Pad(15, True, 80), 0)
    for i in range(1000):
        jam.sound._synth.get_samples(480)
        jam.sound.pump()
        if i % 70 == 0:
            lessons.handle(Pad(1 + i // 70 % len(lessons.song.chords), True, 80), 0)
        assert not jam.sound.basses()
    assert jam.sound.beat_place() > 5


@pytest.mark.parametrize("seed", range(12))
def test_whatever_is_pressed_one_bass_note_of_the_chord_sounds(jam, seed):
    """Chords, tempo, beats, styles, key and Repeat at random moments, and then the end."""
    pick = random.Random(seed)
    press(jam, 14)
    for _ in range(60):
        what = pick.choice(["chord"] * 5 + ["tempo"] * 3 + ["beat", "style", "key", "repeat"])
        if what == "chord":
            press(jam, pick.randint(1, 6))
        elif what == "tempo":
            jam.handle(DialAt(2, pick.randrange(128)), 0)
        elif what == "beat":
            press(jam, pick.randint(9, 13))
        elif what == "style":
            press(jam, pick.choice((7, 8)))
        elif what == "key":
            jam.handle(DialTurn(1, 4 * pick.randint(-3, 3)), 0)
        else:
            jam.press_menu(6)
        for _pump in range(pick.choice((1, 4, 30))):
            for _ in range(25):
                jam.sound._synth.get_samples(48)
            assert len(jam.sound.basses()) <= 1
            jam.sound.pump()
            jam.tick()
    # Two bars later, in the middle of a beat, it is a note of the chord that the player sees.
    for _ in range(8):
        wait(jam, int(jam.sound.beat_place()) + 1.4)
        roots = {note % 12 for note in jam.voiced} if jam.ringing else set()
        if jam.ringing and not jam.ringing.minor:
            roots.add((jam.voiced[0] + 9) % 12)  # the sixth
        assert {note % 12 for _, note in jam.sound.basses()} <= roots
    jam.stop()
    for _ in range(200):
        jam.sound._synth.get_samples(48)
    assert not jam.sound.basses()


# Volumes


def level(jam, ms=1000):
    """How loud the sound is below 200 Hz, where only the bass, kick and lowest notes are."""
    samples = []
    for _ in range(ms // 25):
        jam.sound.pump()
        samples.append(np.asarray(jam.sound._synth.get_samples(1200), dtype=float))
    whole = np.concatenate(samples).reshape(-1, 2).mean(axis=1)
    power = np.abs(np.fft.rfft(whole)) ** 2
    return float(np.sqrt(power[: 200 * ms // 1000].sum()) / len(whole))


def test_the_bass_has_the_volume_of_the_drums_and_replaces_the_root_of_the_chord(jam):
    choose(jam, ROCK)
    press(jam, C)
    press(jam, 14)
    playing = level(jam)
    jam.handle(DialAt(3, 1), 0)
    jam.handle(DialAt(3, 0), 0)
    level(jam)
    assert level(jam) < playing / 20  # neither bass nor the chord's own low note
    jam.toggle_bass()
    level(jam)
    assert level(jam) > playing / 5  # that note is back, and the bass is not
    jam.toggle_bass()
    level(jam)
    assert level(jam) < playing / 20
    press(jam, 14)  # without the beat, too
    level(jam)
    assert level(jam) > playing / 5


@pytest.mark.parametrize("style", STYLES, ids=lambda style: style.name)
def test_the_bass_is_neither_lost_nor_too_loud(jam, style):
    """Against the drums and the chords, each alone, at the volumes of a first start."""
    choose(jam, style)
    alone = {}
    for part in ("bass", "drums", "chords"):
        if jam.bass != (part == "bass"):
            jam.toggle_bass()
        for number, wanted in ((3, part != "chords"), (4, part != "drums")):
            jam.sound.level("drums" if number == 3 else "chords", jam.dials[number].value * wanted)
        if part == "bass":
            jam.choose_drums(False)
            for channel in (sound.CHORDS, sound.CHORD_PAD):
                jam.sound._synth.cc(channel, 7, 0)
        press(jam, style.home_pad)
        press(jam, 14)
        alone[part] = loudest(jam, 2000)
        jam.stop()
        loudest(jam, 6000)
    for part in ("drums", "chords"):
        plain, heard = (
            bass - other for bass, other in zip(alone["bass"], alone[part], strict=True)
        )
        assert abs(plain) < 7
        assert -12 < heard < 0  # the ear hears low notes less


def loudest(jam, ms):
    """The loudest 200 ms in decibels: of the sound as it is, and weighted for the ear."""
    samples = []
    for _ in range(ms // 25):
        jam.sound.pump()
        samples.append(np.asarray(jam.sound._synth.get_samples(1200), dtype=float))
    whole = np.concatenate(samples).reshape(-1, 2).mean(axis=1)
    size = 9600
    f = np.fft.rfftfreq(size, 1 / 48000) ** 2
    ear = 12194**2 * f**2 / ((f + 20.6**2) * (f + 12194**2))
    ear /= np.sqrt((f + 107.7**2) * (f + 737.9**2))
    parts = [np.fft.rfft(whole[i : i + size]) for i in range(0, len(whole) - size, size // 4)]
    return [max(20 * np.log10(np.linalg.norm(p * w)) for p in parts) for w in (1, ear)]


def test_mute_and_the_first_start_are_without_bass():
    jam = Jam(FakeSound())
    assert not jam.bass
    jam.toggle_bass()
    assert ("bass", True) in jam.sound.take()
    jam.toggle_mute()
    assert jam.sound.take() == [("level", "master", 0)]  # which is above everything
    assert jam.bass


def test_pad_10_of_tracks_and_the_page_say_whether_the_bass_is_on():
    jam = Jam(FakeSound())
    tracks = Tracks(jam)
    for on, label, dial in ((False, "Bass: off", "Drums"), (True, "Bass: on", "Drums, bass")):
        assert jam.bass == on == jam.view()["bass_line"]
        assert jam.view()["dials"][2]["label"] == dial
        assert tracks.pads()[10].label == label
        assert tracks.handle(Pad(10, True), 1.1)
        assert not jam.playing and not jam.repeat.on
