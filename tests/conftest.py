import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
import rtmidi

sys.path.insert(0, str(Path(__file__).parent))
import helpers  # noqa: F401 - it keeps the address of the session bus, which is gone below

# So that no mistake in a test can reach the real volumes or microphone.
os.environ["PULSE_SERVER"] = os.environ["PIPEWIRE_RUNTIME_DIR"] = "/nonexistent"
# Nor the user's own GNU screen, tmux and Claude Code, which these tests may be running in.
os.environ["SCREENDIR"] = os.environ["CLAUDE_CONFIG_DIR"] = "/nonexistent"
# Nor the desktop, its tray and its systemd. Without an address, some programs guess the real one.
os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/nonexistent"
for name in ("STY", "WINDOW", "TMUX", "TMUX_PANE", "CLAUDE_PID", "CLAUDE_PROJECT_DIR"):
    os.environ.pop(name, None)

# Nor the player's own marks and settings: whatever is not told otherwise uses this folder.
OWN_DATA = tempfile.TemporaryDirectory()
# Nor their settings, songs and calendar. Chrome writes here, so the folder must be a real one.
os.environ["XDG_CONFIG_HOME"] = OWN_DATA.name
with pytest.MonkeyPatch.context() as patch:
    patch.setattr(Path, "home", lambda: Path(OWN_DATA.name))
    import fifthwheel.call  # it works out the folder once, here
    import fifthwheel.extension_folder  # noqa: F401 - and so does this, for Documents


if sys.platform == "darwin":
    collect_ignore = ["test_tray.py"]  # the tray icon and its library are only for Linux
else:
    # It starts the real program with the real sound output of a Mac. CI names it in its mac job.
    collect_ignore = ["test_mac.py"]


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


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """The links that pad 4 opened. Never in the player's own browser."""
    links = []
    monkeypatch.setattr("fifthwheel.next_meeting.open_link", lambda link: not links.append(link))
    return links


class Desktop:
    """A private audio system with made-up devices. The real one is never touched."""

    def __init__(self, folder):
        self.folder = folder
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
        self.add("speakers", "Audio/Sink", "session.suspend-timeout-seconds=0")
        for name in ("mic", "headset"):
            self.add(name, "Audio/Source/Virtual")
        self.default("sink", "speakers")
        self.default("source", "mic")

    def stop(self):
        for process in [*self.apps, *reversed(self.servers)]:
            process.kill()
            process.wait()
        self.apps.clear()

    def add(self, name, kind, properties=""):
        module = ("load-module", "module-null-sink", f"media.class={kind}", f"sink_name={name}",
                  f"sink_properties={properties}")  # fmt: skip
        assert self.run("pactl", *module)

    def default(self, kind, name):
        value = f'{{"name":"{name}"}}'
        self.run("pw-metadata", "-n", "default", "0", f"default.audio.{kind}", value,
                 "Spa:String:JSON")  # fmt: skip
        self._until(lambda: f": {name}\n" in self.run("pactl", "info"))

    def play(self, name, binary, *, before=(), record=None, rate=48000):
        """An app that plays silence, or records from a microphone."""
        env = {**self.env, "PULSE_PROP": f"application.process.binary={binary}"}
        what = ["parec", f"--device={record}"] if record else ["pacat", f"--rate={rate}"]
        count = len(self._streams())
        process = subprocess.Popen(
            [*before, *what, f"--client-name={name}", "/dev/null" if record else "/dev/zero"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        self.apps.append(process)
        self._until(lambda: len(self._streams()) > count)
        return process

    def session_manager(self):
        """Links streams and moves them, as on a real desktop. It must never see the hardware."""
        if not shutil.which("wireplumber"):
            pytest.skip("wireplumber is not installed")
        off = ("hardware.audio", "hardware.bluetooth", "hardware.video-capture", "support.logind",
               "support.reserve-device")  # fmt: skip
        folder = Path(self.env["XDG_CONFIG_HOME"]) / "wireplumber/wireplumber.conf.d"
        folder.mkdir(parents=True)
        settings = " ".join(f"{part}=disabled" for part in off)
        (folder / "no-hardware.conf").write_text(f"wireplumber.profiles={{main={{{settings}}}}}")
        version = self.run("wireplumber", "--version")
        # 0.4 does not know these settings, but has a configuration without the hardware.
        policy = ("-c", "policy.conf") if "0.4." in version else ()
        self.apps.append(self._spawn("wireplumber", *policy))
        self._until(lambda: "WirePlumber" in self.run("pw-cli", "ls", "Client"))
        for kind, name in (("sink", "speakers"), ("source", "mic")):  # now it decides that
            self._until(lambda kind=kind, name=name: self.run("pactl", f"set-default-{kind}", name)
                        and f": {name}\n" in self.run("pactl", "info"))  # fmt: skip
        nodes = self.run("pw-dump")
        assert not any(real in nodes for real in ("api.alsa", "api.bluez5", "api.v4l2"))

    def input(self, name, channels="mono", **properties):
        """A microphone that counts as real. What is played to it is what it hears."""
        about = " ".join(f"{k}={v}" for k, v in {"device.id": 99, **properties}.items())
        self.run("pactl", "load-module", "module-null-sink", "media.class=Audio/Source/Virtual",
                 f"sink_name={name}", f"channel_map={channels}", f"sink_properties={about}")  # fmt: skip
        self._until(lambda: name in self.run("pactl", "list", "short", "sources"))

    def module(self, name):
        """The number of the module that made this device, to unplug it."""
        lines = self.run("pactl", "list", "short", "modules").splitlines()
        return next(line.split()[0] for line in lines if f"sink_name={name} " in line)

    def link(self, out, to):
        self._until(lambda: self.run("pw-link", out, to))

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

    def _spawn(self, *command):
        return subprocess.Popen(
            command, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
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


# No folders with services, so nothing of the real desktop can start on it.
BUS = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:path={path}</listen>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/>
<allow own="*"/></policy></busconfig>"""


@pytest.fixture
def bus(tmp_path, monkeypatch):
    """A private D-Bus. The user's own, and the icons in their tray, are never used."""
    if not shutil.which("dbus-daemon"):
        pytest.skip("dbus-daemon is not installed")
    (tmp_path / "bus.conf").write_text(BUS.format(path=tmp_path / "bus"))
    process = subprocess.Popen(
        ["dbus-daemon", f"--config-file={tmp_path}/bus.conf", "--nofork", "--print-address"],
        stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    address = process.stdout.readline().strip()
    assert str(tmp_path) in address
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    process.address = address
    yield process
    process.kill()
    process.wait()
    process.stdout.close()
