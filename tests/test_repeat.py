"""Which chords repeat, and in Jam, that they do so on the beat. Sound is rendered, not played."""

import math

import numpy as np
import pytest
from helpers import FakeSound

from fifthwheel import sound
from fifthwheel.beats import DRUMS
from fifthwheel.device import Click, DialAt, DialTurn, Pad
from fifthwheel.jam import Jam
from fifthwheel.repeat import READY, Repeat, played
from fifthwheel.styles import STYLES

G, C, D, E = 2, 1, 3, 5  # pads


def bars(*pads, length=4):
    """One pad each `length` beats, and None for a bar without a new one."""
    return {i * length: pad for i, pad in enumerate(pads) if pad}


def heard(round, beat, count):
    """The pads that start in this many bars from this beat."""
    return [round.starts(beat + i) for i in range(0, count * 4, 4)]


@pytest.mark.parametrize(
    ("chords", "bar", "expected"),
    [
        ((G, C, D, G), 3.6, [G, C, D, G]),
        ((G, C, D, G), 5.9, [G, C, D, G]),  # the menu took a while
        ((G, C, D), 2.5, [G, C, D]),
        ((G, C, D), 3.5, [G, C, D, None]),
        ((G, None, C), 2.5, [G, None, C, None]),  # C lasts as long as G
        ((G, D, E, C, G), 4.5, [G, D, E, C]),  # begun again
        ((G, D, E, C, G, D, E), 6.5, [G, D, E, C]),
        ((E, C, G, D, E, C, G, D, E, C), 9.5, [E, C, G, D]),
        ((G, G, C, C), 3.5, [G, G, C, C]),  # not C alone
        ((G, None, C, None, G, None, C), 6.5, [G, None, C, None]),
        # A sticky chord that still rings is not pressed again.
        ((G, C, D, G, None, C), 5.5, [G, C, D, G]),
        ((G, C, D, G, None, C, D), 6.5, [G, C, D, G]),
        ((G, C, D, G, None, C, D, G), 7.5, [None, C, D, G]),
    ],
)
def test_the_round_is_whole_bars_of_what_was_played(chords, bar, expected):
    round = played(bars(*chords), bar * 4)
    assert (round.start % 4, round.beats) == (0, 4 * len(expected))
    assert heard(round, 0, len(expected)) == expected


@pytest.mark.parametrize("length", [1, 2, 4, 8, 12])
def test_an_early_mistake_drops_out_after_the_same_twice(length):
    once = {b: [G, C, D, E, C, D, G][b * 5 % 7] for b in range(0, length * 4, 2)}
    chords = {0: E, 5: D} | {b + 8 + n * length * 4: p for b, p in once.items() for n in (0, 1)}
    round = played(chords, max(chords) + 1)
    assert round.beats == length * 4
    assert (round.start - 8) % 4 == 0
    assert [round.starts(8 + b) for b in range(length * 4)] == [
        once.get(b) for b in range(length * 4)
    ]


def test_at_most_the_last_16_bars():
    chords = bars(*[(G, C, D, E, 4)[i * i % 5] for i in range(17)], None, E, C)
    del chords[16]  # the chord of bar 3 rings on into the first bar that is left
    round = played(chords, 79)
    assert (round.start, round.beats) == (16, 64)
    assert round.starts(16) == chords[12]
    assert all(round.starts(b) == chords.get(b) for b in range(17, 80))


def test_ready_made_rounds_in_c():
    """As in the sources that the design names."""
    names = {s.name: [s.chords(1)[pad - 1].name for pad in READY[s.name]] for s in STYLES}
    assert {style: " ".join(chords) for style, chords in names.items()} == {
        "Folk": "C G Am F",
        "Rock": "C5 B♭5 F5 F5",
        "Blues": "C7 C7 C7 C7 F7 F7 C7 C7 G7 F7 C7 G7",
        "Country": "C F C G7",
        "Funk": "Cm7 F9",
        "Jazz": "Dm7 G7 Cmaj7 Cmaj7",
    }


def test_one_stray_chord_does_not_lose_the_round():
    repeat = Repeat()
    for beat, pad in bars(G, C, D, G).items():
        repeat.note(pad, beat - 0.2)
    repeat.start(15, "Folk", G)
    first = repeat.round
    repeat.stop()
    repeat.note(E, 17)
    repeat.start(19, "Folk", E)
    assert repeat.round == first
    assert repeat.pad(20) == C  # E rings, so on the next beat what belongs there


# With real sound


class Rendered(sound.Synth):
    """Keeps every note that the sequencer is told to play, and when."""

    def __init__(self):
        super().__init__(driver=None)
        self._heard = True
        self.kicks, self.starts = [], {}

    def _hit(self, at, drum, velocity):
        super()._hit(at, drum, velocity)
        if drum == DRUMS["kick"]:
            self.kicks.append(max(at, self._sequencer.get_tick()))  # late ones sound at once

    def _chord_at(self, at, chord):
        super()._chord_at(at, chord)
        if chord:
            self.starts[self._last_beat[0]] = self._coming[0]

    def sounding(self):
        """The notes held now, on each of the two channels of the chords."""
        voices = sound._lib.fluid_synth_get_voicelist
        voices.argtypes = [sound.ctypes.c_void_p, sound.ctypes.c_void_p] + [sound.ctypes.c_int] * 2
        kept = (sound.ctypes.c_void_p * 256)()
        voices(self._synth.synth, kept, 256, -1)
        found = set()
        for name in ("get_channel", "get_key", "is_on", "is_sustained"):
            getattr(sound._lib, f"fluid_voice_{name}").argtypes = [sound.ctypes.c_void_p]
        for voice in filter(None, kept):
            if sound._lib.fluid_voice_is_on(voice):
                channel = sound._lib.fluid_voice_get_channel(voice)
                found.add((channel, sound._lib.fluid_voice_get_key(voice)))
        return {n for c, n in found if c in (sound.CHORDS, sound.CHORD_ROOT)}, {
            n for c, n in found if c in (sound.CHORD_PAD, sound.CHORD_PAD_ROOT)
        }


@pytest.fixture
def jam():
    if not sound.SOUNDFONT.exists():
        pytest.skip("the sounds are not downloaded")
    jam = Jam(Rendered())
    jam.dials[2].set(120)
    jam._apply(2)
    yield jam
    jam.sound.close()


def wait(jam, beat, pump_ms=25):
    """Time passes until this beat."""
    while jam.sound.beat_place() < beat:
        for _ in range(pump_ms):
            jam.sound._synth.get_samples(48)
        jam.sound.pump()
        jam.tick()


def press(jam, pad):
    jam.handle(Pad(pad, True, 40), 0)
    jam.handle(Pad(pad, False), 0)


def start(jam, *pads):
    press(jam, 14)
    for i, pad in enumerate(pads):
        wait(jam, i * 4 + 0.1)
        press(jam, pad)


def hold(jam):
    """What must sound is what the player sees."""
    wait(jam, math.floor(jam.sound.beat_place()) + 0.8)
    notes = set(jam.voiced) if jam.ringing else set()
    assert jam.sound.sounding() == (notes, notes)


def test_repeating_starts_in_phase_without_a_gap_or_a_second_chord(jam):
    start(jam, G, C, D, G)
    wait(jam, 14.5)
    jam.press_menu(6)
    seen = []
    for bar in range(4, 12):
        wait(jam, bar * 4 + 0.5)
        seen.append(jam.ringing.name)
        hold(jam)
    assert seen == ["G", "C", "D", "G"] * 2
    assert sorted(jam.sound.starts) == list(range(16, 48, 4))


def test_a_round_that_ends_as_it_begins_is_known_when_it_begins_again(jam):
    start(jam, G, C, D, G)
    wait(jam, 20.1)
    press(jam, C)
    wait(jam, 21.5)
    jam.press_menu(6)
    seen = []
    for bar in range(5, 13):
        wait(jam, bar * 4 + 2.5)
        seen.append(jam.ringing.name)
        hold(jam)
    assert seen == ["C", "D", "G", "G"] * 2


def test_held_chords_come_back_on_the_next_beat(jam):
    jam.handle(Click(1, True), 0)
    jam.handle(Click(1, False), 0.1)
    start(jam, G, C)
    wait(jam, 5.5)
    assert jam.ringing is None
    jam.press_menu(6)
    wait(jam, 6.2)
    assert jam.ringing.name == "C"
    hold(jam)
    jam.press_menu(6)
    assert jam.ringing is None and jam.playing
    hold(jam)


@pytest.mark.parametrize(
    ("bpms", "pump_ms", "most"), [((120,), 25, 0), ((60, 160, 90), 25, 0), ((160,), 170, 1)]
)
def test_chords_start_with_the_kick(jam, bpms, pump_ms, most):
    jam.press_menu(6)
    for bar in range(32):
        jam.dials[2].set(bpms[bar % len(bpms)])
        jam._apply(2)
        wait(jam, bar * 4 + 2.5, pump_ms)
        jam.dials[2].set(bpms[(bar + 1) % len(bpms)])
        jam._apply(2)
        wait(jam, bar * 4 + 3.9, pump_ms)  # the next chord may be planned by now
    offsets = [min(abs(at - kick) for kick in jam.sound.kicks) for at in jam.sound.starts.values()]
    assert len(offsets) >= 31
    assert max(offsets) <= most


def test_the_kick_and_the_chord_are_heard_together(jam):
    """In the sound itself: each alone, from the same start."""
    first = []
    for mute in (3, 4):
        jam.sound._synth.set_reverb_level(0)
        for number in (3, 4):
            jam.sound.level("drums" if number == 3 else "chords", 0 if number == mute else 1)
        jam.press_menu(6)
        samples = []
        for _ in range(200):
            samples.append(np.abs(np.asarray(jam.sound._synth.get_samples(48), dtype=float)).max())
        first.append(
            next(i for i, loud in enumerate(samples) if loud > 10)
        )  # the chord then takes 20 ms to swell
        jam.stop()
        for _ in range(6000):
            jam.sound._synth.get_samples(48)
    assert abs(first[0] - first[1]) <= 5


def test_a_chord_missed_in_a_stall_still_sounds(jam):
    start(jam, G, C)
    wait(jam, 6.5)
    jam.press_menu(6)
    for _ in range(1500):  # 3 beats, over the change on beat 8
        jam.sound._synth.get_samples(48)
    wait(jam, 9.8)
    assert jam.ringing.name == "G"
    hold(jam)


@pytest.mark.parametrize("before", [0.9, 0.2, 0.08, 0.01, -0.02])
@pytest.mark.parametrize("what", ["pad", "same", "menu", "beat", "leave", "wheel", "style"])
def test_every_end_just_around_a_change_leaves_no_note_hanging(jam, before, what):
    jam.dials[7].value = 1  # the slowest strum
    start(jam, G, C)
    wait(jam, 6.5)
    jam.press_menu(6)
    wait(jam, 12 - before, 1)
    to_come = before > 0.01  # less than 5 ms before, it counts as begun
    if what == "pad":
        press(jam, D)
    elif what == "same":
        press(jam, G if to_come else C)
    elif what == "menu":
        jam.press_menu(6)
    elif what == "beat":
        press(jam, 14)
    elif what == "leave":
        jam.stop()
    elif what == "wheel":
        jam.handle(DialTurn(1, 4), 0)
    else:
        press(jam, 8)
    on = what in ("wheel", "style")
    assert jam.repeat.on == on
    if not on:
        for _ in range(1500):
            jam.sound._synth.get_samples(48)
            jam.sound.pump()
        now = {"pad": "D", "menu": "G" if to_come else "C"}.get(what)
        assert (jam.ringing and jam.ringing.name) == now
        notes = set(jam.voiced) if now else set()
        assert jam.sound.sounding() == (notes, notes)
        return
    wait(jam, 14.5)
    if to_come:
        assert jam.ringing.name == {"wheel": "G", "style": "C5"}[what]
    hold(jam)
    wait(jam, 18.5)
    assert jam.ringing.name == {"wheel": "D", "style": "G5"}[what]
    hold(jam)


def test_a_ready_made_round_starts_the_beat_and_follows_the_style(jam):
    press(jam, 8)
    press(jam, 8)  # Blues
    jam.press_menu(6)
    assert jam.playing
    assert jam.view()["repeat"] == "Chords repeat. Next: G7"
    wait(jam, 0.5)
    assert (jam.ringing.name, jam.view()["repeat"]) == ("G7", "Chords repeat. Next: C7")
    wait(jam, 16.5)
    assert jam.ringing.name == "C7"
    press(jam, 8)
    wait(jam, 19.5)
    assert jam.ringing.name == "C7"
    seen = []
    for bar in range(5, 9):
        wait(jam, bar * 4 + 0.5)
        seen.append(jam.ringing.name)
    assert seen == ["G", "C", "G", "D7"]


def test_a_tap_on_dial_1_does_not_cut_a_repeated_chord(jam):
    jam.press_menu(6)
    wait(jam, 1)
    jam.handle(Click(1, True), 0)
    jam.handle(Click(1, False), 0.1)
    assert jam.ringing
    hold(jam)


def test_beats_tempo_and_fill_go_on_while_repeating(jam):
    jam.press_menu(6)
    wait(jam, 1)
    for pad in (10, 13, 15, 16):
        press(jam, pad)
    jam.handle(DialAt(2, 10), 0)
    jam.handle(DialAt(2, 60), 0)
    wait(jam, 8.5)
    assert jam.repeat.on and jam.ringing.name == "Em"
    hold(jam)


@pytest.mark.parametrize("busier", [False, True])
@pytest.mark.parametrize("style", range(len(STYLES)))
def test_chords_and_drums_stay_together_through_every_change(jam, style, busier):
    """A fill, the other version, every beat of the style and then the next style."""
    jam.dials[7].value = 1  # the slowest strum
    hits, hit = [], jam.sound._hit
    jam.sound._hit = lambda at, drum, loud: (hits.append((at, drum)), hit(at, drum, loud))
    for _ in range(style):
        press(jam, 8)
    if busier:
        press(jam, 9)
    jam.press_menu(6)
    changes = [(9, 13), (10, 13), (10, 13), (11, 13), (11, 13), (12, 13), (12, 13), (8, 13)]
    for bar, pads in enumerate(changes, start=1):
        wait(jam, bar * 4 + 1.5)
        for pad in pads:
            press(jam, pad)
        wait(jam, bar * 4 + 3.5)
        hold(jam)
    wait(jam, 40.5)
    first = min(at for at, _ in hits)
    starts = {beat: at - first for beat, at in jam.sound.starts.items()}
    assert len(starts) >= 8
    assert all(abs(at - beat * 500) <= 1 for beat, at in starts.items())
    kicks = [at - first for at in jam.sound.kicks]
    for at in starts.values():
        assert min(abs(at - kick) for kick in kicks) <= 1
    crashes = {at - first for at, drum in hits if drum == DRUMS["crash"]}
    assert len(crashes) == len(changes)
    assert all(abs(at - bar * 2000) <= 1 for bar, at in enumerate(sorted(crashes), start=2))


def test_repeating_starts_the_beat_in_the_chosen_version():
    jam = Jam(FakeSound())
    press(jam, 10)
    press(jam, 10)
    jam.press_menu(6)
    asked = [call for call in jam.sound.take() if call[0] == "beat_start"]
    assert asked == [("beat_start", jam.style.pattern(1, busier=True), jam.bpm, 0)]


def test_repeating_is_not_remembered():
    jam = Jam(FakeSound())
    before = jam.settings()
    jam.press_menu(6)
    assert jam.repeat.on and jam.settings() == before
