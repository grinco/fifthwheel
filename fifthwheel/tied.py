"""Starts another program so that it ends with the app, also when the app crashes or is killed.

    python -m fifthwheel.tied PID program arguments...

PID is the app's. Without this, `pw-record` could keep a microphone open: it ends when nobody reads
what it writes, but only if it hears of that, and FluidSynth 2.3 blocks that signal for all programs
that the app starts. Linux only.
"""

import ctypes
import os
import signal
import sys


def main() -> None:
    app, *command = sys.argv[1:]
    ctypes.CDLL(None).prctl(
        1, signal.SIGKILL
    )  # PR_SET_PDEATHSIG. It stays when the program changes
    if os.getppid() == int(app):  # or the app was gone before
        os.execvp(command[0], command)


if __name__ == "__main__":
    main()
