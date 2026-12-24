import os
import sys
from pathlib import Path

import pytest
import rtmidi

sys.path.insert(0, str(Path(__file__).parent))


def through_jack(port):
    class Port(port):
        def __new__(cls, name):
            return super().__new__(cls, rtapi=rtmidi.API_UNIX_JACK, name=name)

    return Port


if os.environ.get("TEST_MIDI") == "jack":
    # CI machines have no ALSA, which is what a desktop uses.
    rtmidi.MidiIn, rtmidi.MidiOut = through_jack(rtmidi.MidiIn), through_jack(rtmidi.MidiOut)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session):
    """A skipped test is fine on a computer that lacks something, but fails the run in CI."""
    skipped = session.config.pluginmanager.get_plugin("terminalreporter").stats.get("skipped")
    if skipped and os.environ.get("CI"):
        print(f"\n{len(skipped)} skipped, which CI does not allow")
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
