"""The drum beats, written as grids: one line for each drum, one group for each beat.

A group of 2 letters is eighths, 3 is triplets and 4 is sixteenths. `|` stands between two bars.
"""

from dataclasses import dataclass

BAR = 4  # beats in one bar of drums
PHRASE = 4  # bars; the last one ends in a small variation
LEAD_SECONDS = 0.02  # from asking for a beat to its first sound

STANDARD, ROOM, POWER, JAZZ, BRUSH = KITS = (0, 8, 16, 32, 40)  # programs of the drum bank
DRUMS = {
    "kick": 36, "rim": 37, "snare": 38, "clap": 39, "hat": 42, "pedal": 44, "open": 46,
    "hi tom": 50, "low tom": 45, "floor": 41, "crash": 49, "ride": 51, "tamb": 54, "shaker": 82,
    "tap": 38, "slap": 39, "sweep": 40,  # only the brush kit has these three
}  # fmt: skip
# These add little for the ear but a lot to the peaks, so in Jam they never get louder than this.
DEEP = {DRUMS[name] for name in ("kick", "hi tom", "low tom", "floor")}
DEEP_GAIN = 0.9
LOUD = {"X": 105, "x": 88, "o": 70, ",": 50}  # a dot is a rest


@dataclass(frozen=True)
class Grid:
    steps: int  # in one beat
    rows: dict[int, str]  # what each drum plays, one letter for each step

    def hits(self, half: int) -> list[tuple[float, int, int]]:
        """What to play in this half beat: when in it, from 0 to 1, which drum, and how loud."""
        first, end = -(-half * self.steps // 2), -(-(half + 1) * self.steps // 2)
        return [
            (step * 2 / self.steps - half, drum, LOUD[row[step]])
            for step in range(first, end)
            for drum, row in self.rows.items()
            if row[step] != "."
        ]


def grid(text: str) -> Grid:
    rows, steps = {}, 0
    for line in text.strip().splitlines():
        name, letters = line.split(":")
        groups = letters.replace("|", " ").split()
        steps = len(groups[0])
        rows[DRUMS[name.strip()]] = "".join(groups)
    return Grid(steps, rows)


@dataclass(frozen=True)
class Pattern:
    """All that the drums need to play one version of a beat."""

    kit: int
    bars: Grid  # one bar or two
    turn: Grid | None  # instead of the end of every fourth bar
    fill: Grid  # one bar, and the first beat after it, which is added to the beat
    gain: float
    deep: float  # the gain of the kick and the toms

    def hits(
        self, half: int, filling: bool, landing: bool, last: bool = False
    ) -> list[tuple[float, int, int]]:
        """What to play in this half beat, counted from the first bar. `last` leaves out the beat."""
        bar, place = divmod(half, 2 * BAR)
        now, at, gain = self.bars, half % _halves(self.bars), self.gain
        if filling:
            now, at, gain = self.fill, place, min(1, self.gain)
        elif self.turn and bar % PHRASE == PHRASE - 1:
            start = 2 * BAR - _halves(self.turn)
            if place >= start:
                now, at = self.turn, place - start
        found = [(hit, gain) for hit in now.hits(at) if not last]
        if landing:
            found += [(hit, min(1, self.gain)) for hit in self.fill.hits(2 * BAR)]
        return [
            (when, drum, min(127, round(loud * (self.deep if drum in DEEP else gain))))
            for (when, drum, loud), gain in found
        ]


def _halves(some: Grid) -> int:
    return 2 * len(next(iter(some.rows.values()))) // some.steps


@dataclass(frozen=True)
class Beat:
    name: str
    kit: int
    fill: Grid
    simple: str
    busier: str
    turn: str
    gain: tuple[float, float]  # makes all beats and versions about equally loud (measured)

    def patterns(self) -> tuple[Pattern, Pattern]:
        turn, (first, second) = grid(self.turn), self.gain
        deep = [min(DEEP_GAIN, gain) for gain in self.gain]
        return (
            Pattern(self.kit, grid(self.simple), turn, self.fill, first, deep[0]),
            Pattern(self.kit, grid(self.busier), turn, self.fill, second, deep[1]),
        )


FOLK_FILL = grid("""
    kick:    o... .... o... .... | ....
    snare:   x.o. x.oo o.o. .... | ....
    hi tom:  .... .... ..oo .... | ....
    floor:   .... .... .... x.xx | ....
    crash:   .... .... .... .... | o...
""")
ROCK_FILL = grid("""
    kick:    o... o... o... o... | ....
    snare:   X.X. XxXx .... .... | ....
    hi tom:  .... .... XxXx .... | ....
    floor:   .... .... .... XxXx | ....
    crash:   .... .... .... .... | X...
""")
SHUFFLE_FILL = grid("""
    kick:    o.. o.. o.. o.. | ...
    snare:   x.o x.o ... ... | ...
    hi tom:  ... ... XxX ... | ...
    floor:   ... ... ... XxX | ...
    crash:   ... ... ... ... | x..
""")
RUMBA_FILL = grid("""
    kick:    o... .... o... .... | ....
    rim:     x..x ..x. .... .... | ....
    hi tom:  .... .... x.xx .... | ....
    floor:   .... .... .... X.X. | ....
    crash:   .... .... .... .... | x...
""")
TRAIN_FILL = grid("""
    kick:    o... o... o... o... | ....
    snare:   ,,X, ,,X, xxXx xx.. | ....
    floor:   .... .... .... ..XX | ....
    crash:   .... .... .... .... | x...
""")
FUNK_FILL = grid("""
    kick:    o... ..o. ...o ..o. | ....
    snare:   ..X, .X., X.X. XX.. | ....
    floor:   .... .... .... ...X | ....
    hat:     x... x... x... .... | ....
    crash:   .... .... .... .... | x...
""")
JAZZ_FILL = grid("""
    kick:    o.. ... o.. ..x | ...
    snare:   x.o .ox ... x.. | ...
    hi tom:  ... ... xo. ... | ...
    floor:   ... ... ..x .x. | ...
    pedal:   ... x.. ... x.. | ...
    crash:   ... ... ... ... | o..
""")
BOSSA_FILL = grid("""
    kick:    x... ..o. x... ..o. | ....
    rim:     x..x ..x. .... .... | ....
    hi tom:  .... .... o.oo .... | ....
    floor:   .... .... .... x.o. | ....
    pedal:   .... x... .... x... | ....
    crash:   .... .... .... .... | o...
""")

FOLK = (
    Beat(
        "Brushes", BRUSH, FOLK_FILL,
        gain=(1.08, 1.04),
        simple="""
            slap:    .... X... .... X...
            tap:     x.o. ..o. x.o. ..o.
            kick:    X... .... X... ....
        """,
        busier="""
            slap:    .... X... .... X...
            tap:     xooo .ooo xooo .ooo
            kick:    X... ...o X.x. ....
        """,
        turn="""
            slap:    X..x
            tap:     .oo.
            kick:    ..x.
        """,
    ),
    Beat(
        "Shaker", STANDARD, FOLK_FILL,
        gain=(0.92, 0.9),
        simple="""
            shaker:  x.o. x.o. x.o. x.o.
            rim:     .... X... .... X...
            kick:    X... .... X... ....
        """,
        busier="""
            shaker:  x,o, x,o, x,o, x,o,
            rim:     .... X... .... X...
            kick:    X... ..x. X.x. ....
            pedal:   .... x... .... x...
        """,
        turn="""
            shaker:  x,xx
            rim:     X..x
            kick:    ....
        """,
    ),
    Beat(
        "Stomp", STANDARD, FOLK_FILL,
        gain=(0.95, 0.82),
        simple="""
            kick:    X... x... X... x...
            tamb:    .... x... .... x...
            clap:    .... x... .... x...
        """,
        busier="""
            kick:    X... x... X... x.x.
            tamb:    o,o, x,o, o,o, x,o,
            clap:    .... x... .... x...
            floor:   X... .... X... ..o.
        """,
        turn="""
            kick:    X.X.
            tamb:    x.xx
            clap:    x.x.
        """,
    ),
    Beat(
        "Ballad", BRUSH, FOLK_FILL,
        gain=(1.33, 1.2),
        simple="""
            sweep:   x... x... .... x...
            slap:    .... .... x... ....
            hat:     o.,. o.,. o.,. o.,.
            kick:    X... .... .... ....
        """,
        busier="""
            sweep:   x... x... .... x...
            slap:    .... .... x... ....
            tap:     ..o. o.oo ..o. o.oo
            hat:     o.,. o.,. o.,. o.,.
            kick:    X... ..x. ..x. ....
        """,
        turn="""
            tap:     o.x.
            slap:    ...o
            hat:     o...
            kick:    ..x.
        """,
    ),
)  # fmt: skip

ROCK = (
    Beat(
        "Rock", POWER, ROCK_FILL,
        gain=(0.86, 0.84),
        simple="""
            hat:     x.o. x.o. x.o. x.o.
            snare:   .... X... .... X...
            kick:    X... .... X.X. ....
        """,
        busier="""
            hat:     x.o. x.o. x.o. x... | x.o. x.o. x.o. x.o.
            open:    .... .... .... ..x. | .... .... .... ....
            snare:   .... X... .... X... | .... X..o .o.. X...
            kick:    X... ..X. ..X. .... | X.X. .... ..X. ...x
        """,
        turn="""
            hat:     x...
            snare:   X.xX
            kick:    ..X.
        """,
    ),
    Beat(
        "Driving", POWER, ROCK_FILL,
        gain=(0.82, 0.78),
        simple="""
            hat:     X.o. X.o. X.o. X.o.
            snare:   .... X... .... X...
            kick:    X... x... X... x...
        """,
        busier="""
            open:    x.o. x.o. x.o. x.o.
            snare:   .... X... .... X...
            kick:    X.x. x.x. X.x. x.x.
        """,
        turn="""
            hat:     x...
            snare:   X.XX
            kick:    X.X.
        """,
    ),
    Beat(
        "Half-time", POWER, ROCK_FILL,
        gain=(0.87, 0.85),
        simple="""
            hat:     X... x... X... x...
            snare:   .... .... X... ....
            kick:    X... ..X. .... ....
        """,
        busier="""
            ride:    X.x. X.x. X.x. X.x.
            snare:   .... ...o X... .o..
            kick:    X..x ..X. .... ..X.
        """,
        turn="""
            hat:     x...
            hi tom:  X.x.
            floor:   ...X
            kick:    X...
        """,
    ),
    Beat(
        "Toms", POWER, ROCK_FILL,
        gain=(0.82, 0.8),
        simple="""
            floor:   x.x. ..x. x.x. ..x.
            snare:   .... X... .... X...
            kick:    X... x... X... x...
        """,
        busier="""
            floor:   X.xo ..xo X.xo ..xo | X.xo ..xo X.xo ....
            hi tom:  .... .... .... .... | .... .... .... ..xx
            snare:   .... X... .... X... | .... X... .... X...
            kick:    X... x... X... x... | X... x... X... x...
        """,
        turn="""
            snare:   X..X
            floor:   ..X.
            kick:    X...
        """,
    ),
)  # fmt: skip

BLUES = (
    Beat(
        "Shuffle", ROOM, SHUFFLE_FILL,
        gain=(1.0, 0.91),
        simple="""
            hat:     x.o x.o x.o x.o
            snare:   ... X.. ... X..
            kick:    X.. ... X.. ...
        """,
        busier="""
            ride:    X.x X.x X.x X.x
            pedal:   ... x.. ... x..
            snare:   ..o X.. ..o X.o
            kick:    X.. o.x X.. o..
        """,
        turn="""
            hat:     x..
            snare:   XxX
            kick:    ...
        """,
    ),
    Beat(
        "Slow 12/8", ROOM, SHUFFLE_FILL,
        gain=(1.02, 0.91),
        simple="""
            hat:     xoo xoo xoo xoo
            snare:   ... X.. ... X..
            kick:    X.. ... X.. ...
        """,
        busier="""
            ride:    Xxx Xxx Xxx Xxx
            pedal:   ... x.. ... x..
            snare:   ... X.o .o. X..
            kick:    X.. ..x X.x ..x
        """,
        turn="""
            hat:     x..
            snare:   X.x
            floor:   .x.
            kick:    ..x
        """,
    ),
    Beat(
        "Texas", ROOM, SHUFFLE_FILL,
        gain=(0.94, 0.86),
        simple="""
            hat:     x.o x.o x.o x.o
            snare:   ..o X.o ..o X.o
            kick:    X.. x.. X.. x..
        """,
        busier="""
            ride:    X.x X.x X.x X.x
            snare:   x.o X.o x.o X.o
            kick:    X.. x.. X.. x.x
            pedal:   ... x.. ... x..
        """,
        turn="""
            hat:     x..
            snare:   X.X
            kick:    X.x
        """,
    ),
    # The stick on the rim plays the son clave.
    Beat(
        "Rumba", ROOM, RUMBA_FILL,
        gain=(1.0, 0.96),
        simple="""
            hat:     o, o, o, o, | o, o, o, o,
            rim:     X. .X .. X. | .. X. X. ..
            low tom: .. .. .. .o | .. .. .. oo
            kick:    X. .. X. .. | X. .. X. ..
        """,
        busier="""
            shaker:  xo xo xo xo | xo xo xo xo
            rim:     X. .X .. X. | .. X. X. ..
            low tom: .. x. .. .x | .. x. .. xx
            floor:   .. .x .. .. | .. .x .. ..
            kick:    X. .x X. .. | X. .x X. ..
            pedal:   .. x. .. x. | .. x. .. x.
        """,
        turn="""
            low tom: xx.
            floor:   ..X
            kick:    X..
        """,
    ),
)  # fmt: skip

COUNTRY = (
    Beat(
        "Train", STANDARD, TRAIN_FILL,
        gain=(0.8, 0.78),
        simple="""
            snare:   ooXo ooXo ooXo ooXo
            kick:    X... x... X... x...
        """,
        busier="""
            snare:   ooXo ooXo ooXo xoXo | ooXo xoXo ooXx ooXx
            kick:    X... X... X... X..x | X... X... X..x X...
            pedal:   ..x. ..x. ..x. ..x. | ..x. ..x. ..x. ..x.
        """,
        turn="""
            snare:   xx..
            floor:   ..XX
            kick:    X...
        """,
    ),
    Beat(
        "Two-step", STANDARD, TRAIN_FILL,
        gain=(1.07, 1.0),
        simple="""
            hat:     x.o. x.o. x.o. x.o.
            rim:     .... X... .... X...
            kick:    X... .... X... ....
        """,
        busier="""
            hat:     x.oo x.oo x.oo x.oo
            rim:     .... X... .... X..o
            snare:   ...o .... ...o ....
            kick:    X... ..x. X... ..x.
        """,
        turn="""
            hat:     x...
            snare:   ..xX
            rim:     X...
            kick:    ....
        """,
    ),
    Beat(
        "Shuffle", STANDARD, SHUFFLE_FILL,
        gain=(1.09, 0.86),
        simple="""
            hat:     x.o x.o x.o x.o
            rim:     ... X.. ... X..
            kick:    X.. ... X.. ...
        """,
        busier="""
            hat:     x.o x.o x.o x.o
            snare:   o.o X.o o.o X.o
            kick:    X.. ..x X.. ..x
        """,
        turn="""
            hat:     x..
            rim:     X..
            snare:   ..x
            kick:    .x.
        """,
    ),
    Beat(
        "Ballad", STANDARD, TRAIN_FILL,
        gain=(1.33, 1.02),
        simple="""
            hat:     x.o. x.o. x.o. x.o.
            rim:     .... .... X... ....
            kick:    X... .... .... ..x.
        """,
        busier="""
            ride:    X.x. X.x. X.x. X.x.
            pedal:   x... x... x... x...
            rim:     .... .... X... ...x
            tamb:    .... .... o... ....
            kick:    X..x ..X. .... ..x.
        """,
        turn="""
            hat:     x...
            low tom: x.x.
            floor:   ...x
            kick:    ....
        """,
    ),
)  # fmt: skip

FUNK = (
    Beat(
        "Funk", STANDARD, FUNK_FILL,
        gain=(0.93, 0.91),
        simple="""
            hat:     x.o. x.o. x.o. x.o.
            snare:   .... X..o .o.. X...
            kick:    X.X. .... ..X. ....
        """,
        busier="""
            hat:     xoxo xoxo xoxo x..o
            open:    .... .... .... ..x.
            snare:   .... X..o .o.. X..o
            kick:    X.X. ...x ..Xx ....
        """,
        turn="""
            hat:     x...
            snare:   X.xX
            kick:    .X..
        """,
    ),
    Beat(
        "Late snare", STANDARD, FUNK_FILL,
        gain=(0.98, 0.93),
        simple="""
            hat:     x.o. x.o. x.o. x.o.
            snare:   .... X... .... ..X.
            kick:    X.x. .... X... ....
        """,
        busier="""
            hat:     xoxo xoxo xoxo xoxo | xoxo xoxo xoxo xoxo
            snare:   ...X .o.o .o.. X..o | .... X..o .o.. ..X.
            kick:    X... ..x. ..X. .... | X.x. ...x X... ....
        """,
        turn="""
            hat:     x.x.
            snare:   ..Xx
            kick:    X...
        """,
    ),
    Beat(
        "Disco", STANDARD, FUNK_FILL,
        gain=(0.95, 0.89),
        simple="""
            hat:     x... x... x... x...
            open:    ..o. ..o. ..o. ..o.
            snare:   .... x... .... x...
            kick:    x... o... x... o...
        """,
        busier="""
            hat:     xo.. xo.. xo.. xo..
            open:    ..o. ..o. ..o. ..o.
            tamb:    ..,, ..,, ..,, ..,,
            snare:   .... x... .... x..o
            clap:    .... o... .... o...
            kick:    x... o... x... o...
        """,
        turn="""
            hat:     x...
            snare:   XoXx
            kick:    X...
        """,
    ),
    Beat(
        "Half shuffle", STANDARD, SHUFFLE_FILL,
        gain=(1.0, 0.95),
        simple="""
            hat:     x.o x.o x.o x.o
            snare:   ... .o. X.. .o.
            kick:    X.. ..x ... ...
        """,
        busier="""
            hat:     x.o x.o x.o x..
            open:    ... ... ... ..o
            snare:   .o. .o. Xo. .o.
            kick:    X.. ..X ..x ..x
        """,
        turn="""
            hat:     x..
            snare:   oxX
            kick:    ...
        """,
    ),
)  # fmt: skip

SWING = (
    Beat(
        "Swing", JAZZ, JAZZ_FILL,
        gain=(1.44, 1.17),
        simple="""
            ride:    X.. X.o X.. X.o
            pedal:   ... x.. ... x..
            kick:    o.. o.. o.. o..
        """,
        busier="""
            ride:    X.. X.o X.. X.o | X.. X.o X.. X.o
            pedal:   ... x.. ... x.. | ... x.. ... x..
            snare:   ..o ... ... x.. | ... ..x ... .oo
            kick:    o.. o.. o.x o.. | o.. o.. x.. o..
        """,
        turn="""
            ride:    X.o
            pedal:   x..
            snare:   .xx
            kick:    o..
        """,
    ),
    Beat(
        "Ballad", BRUSH, JAZZ_FILL,
        gain=(1.28, 1.17),
        simple="""
            sweep:   x.. x.. x.. x..
            tap:     x.. x.o x.. x.o
            pedal:   ... x.. ... x..
            kick:    o.. ... o.. ...
        """,
        busier="""
            sweep:   x.. x.. x.. x..
            tap:     x.o x.x x.o x.x
            slap:    ... o.. ... o..
            pedal:   ... x.. ... x..
            kick:    o.. o.. o.. o.x
        """,
        turn="""
            sweep:   x..
            tap:     xox
            pedal:   x..
            kick:    ..o
        """,
    ),
    Beat(
        "Bossa", JAZZ, BOSSA_FILL,
        gain=(1.37, 1.09),
        simple="""
            hat:     xo xo xo xo | xo xo xo xo
            rim:     x. .x .. x. | .. x. .x ..
            kick:    x. .o x. .o | x. .o x. .o
        """,
        busier="""
            ride:    X.x. X.x. X.x. X.x. | X.x. X.x. X.x. X.x.
            shaker:  ,,o, ,,o, ,,o, ,,o, | ,,o, ,,o, ,,o, ,,o,
            pedal:   .... x... .... x... | .... x... .... x...
            rim:     x... ..x. .... x... | .... x... ..x. ....
            kick:    x..o ..o. x..o ..o. | x..o ..o. x..o ..o.
        """,
        turn="""
            hat:     x.o.
            rim:     x.x.
            low tom: ...o
            kick:    ..o.
        """,
    ),
    Beat(
        "Two-feel", JAZZ, JAZZ_FILL,
        gain=(1.29, 1.19),
        simple="""
            open:    x.. ..o x.. ..o
            hat:     ... x.. ... x..
            kick:    x.. ... x.. ...
        """,
        busier="""
            open:    x.. ..o x.. ..o | x.. ..o x.. ..o
            hat:     ... x.. ... x.. | ... x.. ... x..
            snare:   ..o ... ..o ... | ... ..o .o. ...
            rim:     ... ... ... x.. | ... ... ... x..
            kick:    x.. ... x.. ..o | x.. ... x.. ...
        """,
        turn="""
            hat:     x..
            snare:   .ox
            kick:    x..
        """,
    ),
)  # fmt: skip

STYLE_BEATS = {
    "Folk": FOLK, "Rock": ROCK, "Blues": BLUES, "Country": COUNTRY, "Funk": FUNK, "Jazz": SWING,
}  # fmt: skip

# What Lessons plays: the standard kit, and every bar the same.
POP = Pattern(
    STANDARD,
    grid("""
        hat:     o, o, o, o,
        kick:    X. .. X. ..
        snare:   .. X. .. X.
    """),
    None, ROCK_FILL, 1, 1,
)  # fmt: skip

# Every pattern by its number, which is how the sound is told what to play.
BEATS = (POP, *(p for beats in STYLE_BEATS.values() for beat in beats for p in beat.patterns()))
LESSONS_BEAT = 0


def pattern_number(style: str, beat: int, busier: bool) -> int:
    """The place in BEATS of a beat of this style."""
    return 1 + 8 * list(STYLE_BEATS).index(style) + 2 * beat + busier
