"""The reverb of Fifthwheel's own music: what the dials mean to FluidSynth. No sound here."""

SEND = 91  # the MIDI controller for how much of a channel goes into the reverb
# Of what the keys get. The bass gets none, and the drums little: the kick is on the same
# channel as the rest of its kit, and low notes in a reverb turn to mud.
CHORDS_SHARE, ROOT_SHARE, DRUMS_SHARE = 1.0, 0.5, 0.2
CHORUS_SHARE = 1.4  # of the chords in a chorus, up to the most that MIDI has
SMALLEST, LARGEST = 0.2, 0.8  # above that, FluidSynth's reverb gets louder and louder
DARKEST = 0.7  # above that, it has hardly any tail


def room(size: float, brightness: float) -> tuple[float, float, float]:
    """FluidSynth's size, damping and level. A larger room is louder by itself, so it gets less."""
    space = SMALLEST + size * (LARGEST - SMALLEST)
    return space, DARKEST * (1 - brightness), 1.1 - space / 2


def send(amount: float, share: float = 1.0) -> int:
    return min(127, round(127 * amount * share))


def lower(decibels: float) -> float:
    """What to multiply a MIDI volume with, for this many dB less."""
    return float(10 ** (-decibels / 40))


def louder(amount: float, size: float) -> float:
    """About how many dB this adds to keys and chords, so they are turned down by it. In a small
    room it is 1.2 dB with FluidSynth 2.6 but nearly nothing with 2.3, so this is in between."""
    return amount**2 * (0.8 + 0.4 * size)
