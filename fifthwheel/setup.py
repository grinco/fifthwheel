"""Fetches the sounds, and says what else is missing. It never installs system packages."""

import hashlib
import http.client
import importlib
import shutil
import tempfile
import urllib.request
from pathlib import Path

from . import system

COMMIT = "684543d5e5efaef08d02be50dcda8d552478fa60"
ADDRESS = f"https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/{COMMIT}/GeneralUser-GS.sf2"
SHA256 = "9575028c7a1f589f5770fccc8cff2734566af40cd26ed836944e9a5152688cfe"
SOUNDFONT = Path.home() / ".local/share/fifthwheel/soundfonts/GeneralUser-GS.sf2"

NO_FLUIDSYNTH = (
    "FluidSynth, which makes the sound, is missing or does not load. Install it with one of:\n"
    "  brew install fluid-synth\n"
    "  sudo apt install libfluidsynth3       (Ubuntu)\n"
    "  sudo dnf install fluidsynth-libs      (Fedora)"
)
NO_FLUIDSYNTH_MAC = (
    "FluidSynth, which makes the sound, is missing or does not load. Install Homebrew from\n"
    "https://brew.sh, and then run:\n"
    "  brew install fluid-synth"
)
NO_MIDI_MAC = (
    "python-rtmidi, which reaches the MiniLab, does not load. Install Fifthwheel again, with\n"
    "Python 3.12."
)
NO_ALSA = (
    "The ALSA library, which reaches the MiniLab, is missing. It is in the package libasound2t64\n"
    "on Ubuntu and alsa-lib on Fedora."
)
NO_PACTL = (
    "pactl, which reads and sets the volumes and the microphone, is missing. It is in the package\n"
    "pulseaudio-utils on Ubuntu and Fedora."
)
NO_PW_RECORD = (
    "pw-record, which records your voice, is missing. All else works without it. It is in the\n"
    "package pipewire-bin on Ubuntu and pipewire-utils on Fedora."
)


def setup() -> bool:
    """Tells the player what it does. True when nothing is missing."""
    no_fluidsynth = NO_FLUIDSYNTH_MAC if system.MAC else NO_FLUIDSYNTH
    no_midi = NO_MIDI_MAC if system.MAC else NO_ALSA
    problems = [
        problem
        for problem in (
            fetch(ADDRESS, SHA256, SOUNDFONT),
            None if loads("fifthwheel.sound") else no_fluidsynth,
            None if loads("rtmidi") else no_midi,
            None if system.MAC or shutil.which("pactl") else NO_PACTL,
            None if system.MAC or shutil.which("pw-record") else NO_PW_RECORD,
        )
        if problem
    ]
    if system.MAC:
        print(system.MAC_LACKS)
    print("\n\n".join(problems) or "Nothing is missing. Start Fifthwheel with: fifthwheel")
    return not problems


def fetch(address: str, sha256: str, file: Path) -> str | None:
    """Puts the sounds in place only once they are complete and right. Returns what went wrong."""
    try:
        if file.exists() and _sha256(file) == sha256:
            print(f"The sounds are already in {file}.")
            return None
        print("Downloading the sounds, GeneralUser GS (31 MB)...", flush=True)
        file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=file.parent, prefix="download-") as folder:
            part = Path(folder) / file.name
            with urllib.request.urlopen(address, timeout=30) as source, part.open("wb") as target:
                shutil.copyfileobj(source, target)
            if _sha256(part) != sha256:
                return (
                    "The downloaded sounds are not the expected file, so they were thrown away. "
                    "Try again later."
                )
            part.replace(file)
    except (OSError, http.client.HTTPException) as error:
        return f"Could not fetch the sounds: {error}"
    print(f"The sounds are now in {file}.")
    return None


def cannot_start() -> str | None:
    """One sentence for a player who starts Fifthwheel before it can make a sound."""
    if not SOUNDFONT.exists():
        lacks = "the sounds are not downloaded"
    elif not loads("fifthwheel.sound"):
        lacks = "FluidSynth is missing or does not load"
    elif not loads("rtmidi"):
        lacks = "python-rtmidi does not load" if system.MAC else "the ALSA library is missing"
    elif _sha256(SOUNDFONT) != SHA256:  # takes about 0.03 s, and a damaged file is only silent
        lacks = "the sounds are damaged"
    else:
        return None
    return f"Fifthwheel cannot start because {lacks}; run `fifthwheel --setup` first."


def loads(module: str) -> bool:
    """Both modules that need a system library load it when they are imported."""
    try:
        importlib.import_module(module)
    except (ImportError, OSError):
        return False
    return True


def _sha256(file: Path) -> str:
    with file.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()
