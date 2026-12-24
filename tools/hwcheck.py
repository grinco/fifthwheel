"""Stage 0 hardware check: lights the pads, plays the keys, logs all MIDI.

Usage: python tools/hwcheck.py SECONDS LOGFILE
Needs Python 3.12 with python-rtmidi and pyfluidsynth.
"""
import ctypes
import ctypes.util
import sys
import threading
import time
from pathlib import Path

FLUID = "/home/linuxbrew/.linuxbrew/opt/fluid-synth/lib/libfluidsynth.so"
PIPEWIRE = "/home/linuxbrew/.linuxbrew/opt/pipewire/lib/libpipewire-0.3.so"
_find = ctypes.util.find_library
ctypes.util.find_library = lambda n: FLUID if "fluidsynth" in n else _find(n)

import fluidsynth  # noqa: E402
import rtmidi  # noqa: E402

SOUNDFONT = Path.home() / ".local/share/fifthwheel/soundfonts/GeneralUser-GS.sf2"
OFF, YELLOW, BLUE, WHITE = 0, 5, 0x10, 0x7F
# Colours that are easy to tell apart.
LIGHTS = [YELLOW, BLUE, WHITE, OFF] * 2 + [BLUE] * 4 + [YELLOW] * 4


def port(dev):
    for i, name in enumerate(dev.get_ports()):
        if "MiniLab" in name:
            return i
    sys.exit("MiniLab not found")


def colour(pad, value):
    return [0xF0, 0, 0x20, 0x6B, 0x7F, 0x42, 2, 0, 0x10, 0x70 + pad, value, 0xF7]


def main(seconds, logfile):
    log = open(logfile, "w", buffering=1)
    start = time.monotonic()
    lock = threading.Lock()

    def write(text):
        with lock:
            log.write(f"{time.monotonic() - start:9.3f} {text}\n")

    # FluidSynth's library does not initialise PipeWire itself.
    ctypes.CDLL(PIPEWIRE).pw_init(None, None)
    synth = fluidsynth.Synth(gain=0.4, samplerate=48000.0)
    synth.setting("audio.period-size", 128)
    synth.setting("audio.periods", 2)
    synth.start(driver="pipewire")
    sf = synth.sfload(str(SOUNDFONT))
    synth.program_select(0, sf, 0, 0)
    synth.program_select(9, sf, 128, 0)

    def redraw(pad):
        midi_out.send_message(colour(pad, LIGHTS[pad]))

    def on_midi(event, _):
        msg, _delta = event
        kind = msg[0] & 0xF0
        chan = msg[0] & 0x0F
        if kind == 0x90 and msg[2]:
            synth.noteon(9 if chan == 9 else 0, msg[1], msg[2])
        elif kind in (0x80, 0x90):
            synth.noteoff(9 if chan == 9 else 0, msg[1])
        write(" ".join(f"{b:02X}" for b in msg))
        # Pads 1-8 are notes 24-2B on channel 10; pads 9-16 are controllers 16-1D.
        # Odd pads are redrawn on release, even pads are left as the device sets them.
        pad = None
        if chan == 9 and (kind == 0x80 or kind == 0x90 and not msg[2]):
            pad = msg[1] - 0x24
        elif kind == 0xB0 and 0x16 <= msg[1] <= 0x1D and not msg[2]:
            pad = msg[1] - 0x16 + 8
        if pad is not None and pad % 2 == 0:
            threading.Timer(0.02, redraw, (pad,)).start()

    midi_in = rtmidi.MidiIn()
    midi_in.ignore_types(sysex=False, timing=True, active_sense=True)
    midi_in.set_callback(on_midi)
    midi_in.open_port(port(midi_in))
    midi_out = rtmidi.MidiOut()
    midi_out.open_port(port(midi_out))

    write("# identity request")
    midi_out.send_message([0xF0, 0x7E, 0x7F, 6, 1, 0xF7])
    time.sleep(0.5)
    for pad in range(16):
        redraw(pad)
        time.sleep(0.02)
    write("# lights sent, listening")
    time.sleep(seconds)
    write("# end")
    synth.delete()


if __name__ == "__main__":
    main(float(sys.argv[1]), sys.argv[2])
