import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import rtmidi

sys.path.insert(0, str(Path(__file__).parent))

# So that no mistake in a test can reach the real volumes or microphone.
os.environ["PULSE_SERVER"] = os.environ["PIPEWIRE_RUNTIME_DIR"] = "/nonexistent"
# Nor the user's own GNU screen, tmux and Claude Code, which these tests may be running in.
os.environ["SCREENDIR"] = os.environ["CLAUDE_CONFIG_DIR"] = "/nonexistent"
for name in ("STY", "WINDOW", "TMUX", "TMUX_PANE", "CLAUDE_PID", "CLAUDE_PROJECT_DIR"):
    os.environ.pop(name, None)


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


class Desktop:
    """A private audio system with made-up devices. The real one is never touched."""

    def __init__(self, folder):
        settings = folder / "config/pipewire/pipewire.conf.d"
        settings.mkdir(parents=True)
        # On a real desktop the session manager makes this list of defaults.
        (settings / "defaults.conf").write_text(
            "context.objects = [{ factory = metadata args = { metadata.name = default } }]"
        )
        run = folder / "run"
        run.mkdir(mode=0o700)
        self.server = f"unix:{run}/pulse/native"
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(folder),
            "LC_ALL": "C.UTF-8",
            "XDG_RUNTIME_DIR": str(run),
            "XDG_CONFIG_HOME": str(folder / "config"),
            "PIPEWIRE_RUNTIME_DIR": str(run),
            "PULSE_SERVER": self.server,
            "DBUS_SESSION_BUS_ADDRESS": "disabled:",
        }
        self.apps = []
        self.start()

    def start(self):
        self.servers = [self._spawn("pipewire")]
        self._until(lambda: self.run("pw-cli", "info", "0"))
        self.servers.append(self._spawn("pipewire-pulse"))
        self._until(lambda: self.run("pactl", "info"))
        self.add("speakers", "Audio/Sink")
        for name in ("mic", "headset"):
            self.add(name, "Audio/Source/Virtual")
        self.default("sink", "speakers")
        self.default("source", "mic")

    def stop(self):
        for process in [*self.apps, *reversed(self.servers)]:
            process.kill()
            process.wait()
        self.apps.clear()

    def add(self, name, kind):
        module = ("load-module", "module-null-sink", f"media.class={kind}", f"sink_name={name}")
        assert self.run("pactl", *module)

    def default(self, kind, name):
        value = f'{{"name":"{name}"}}'
        self.run("pw-metadata", "-n", "default", "0", f"default.audio.{kind}", value,
                 "Spa:String:JSON")  # fmt: skip
        self._until(lambda: f": {name}\n" in self.run("pactl", "info"))

    def play(self, name, binary, *, before=(), record=None):
        """An app that plays silence, or records from a microphone."""
        env = {**self.env, "PULSE_PROP": f"application.process.binary={binary}"}
        what = ["parec", f"--device={record}"] if record else ["pacat"]
        count = len(self._streams())
        process = subprocess.Popen(
            [*before, *what, f"--client-name={name}", "/dev/null" if record else "/dev/zero"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        self.apps.append(process)
        self._until(lambda: len(self._streams()) > count)
        return process

    def _streams(self):
        found = (self.run("pactl", "list", "short", k) for k in ("sink-inputs", "source-outputs"))
        return [line for text in found for line in text.splitlines() if line[0].isdigit()]

    def pactl(self, *command):
        return self.run("pactl", *command)

    def run(self, *command):
        result = subprocess.run(
            command, env=self.env, capture_output=True, text=True, timeout=5, check=False
        )
        return "" if result.returncode else result.stdout or "done"

    def _spawn(self, program):
        return subprocess.Popen(
            [program], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    def _until(self, check):
        for _ in range(100):
            if check():
                return
            time.sleep(0.03)
        raise AssertionError("the private audio system did not answer")


@pytest.fixture
def desktop(tmp_path_factory):
    for program in ("pipewire", "pipewire-pulse", "pactl", "pacat", "pw-metadata"):
        if not shutil.which(program):
            pytest.skip(f"{program} is not installed")
    desktop = Desktop(tmp_path_factory.mktemp("desk"))
    yield desktop
    desktop.stop()
