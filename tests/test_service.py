"""Nothing here reaches the real systemd or launchd: stand-ins write down their orders."""

import os
import plistlib
import shutil
import subprocess
import sys

import pytest

from fifthwheel import app, system
from fifthwheel.service import unit
from fifthwheel.service_mac import LABEL


def make_program(path, text="#!/bin/sh\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Runs `fifthwheel` with this option. Returns its orders and what it told the player."""
    orders = tmp_path / "orders"
    for name in ("systemctl", "launchctl"):
        make_program(tmp_path / "bin" / name, f'#!/bin/sh\necho "$@" >> "{orders}"\n')
    make_program(tmp_path / "venv/fifthwheel")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(system, "MAC", False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "venv/python"))

    def run(option):
        orders.write_text("")
        monkeypatch.setattr(sys, "argv", ["fifthwheel", option])
        app.main()
        return orders.read_text().splitlines(), capsys.readouterr().out

    return run


def test_install_and_remove(run, tmp_path):
    path = tmp_path / "config/systemd/user/fifthwheel.service"
    orders, said = run("--install-service")
    assert orders == ["--user daemon-reload", "--user enable fifthwheel.service"]  # not started
    assert path.read_text() == unit(tmp_path / "venv/fifthwheel", tmp_path / "venv/python")
    assert str(path) in said
    orders, _ = run("--remove-service")
    assert orders == ["--user disable --now fifthwheel.service", "--user daemon-reload"]
    assert not path.exists()
    orders, said = run("--remove-service")
    assert orders == []
    assert "Nothing to remove" in said


def test_remove_cleans_up_after_a_lost_service_file(run, tmp_path):
    link = tmp_path / "config/systemd/user/graphical-session.target.wants/fifthwheel.service"
    link.parent.mkdir(parents=True)
    link.symlink_to(link.parent.parent / "fifthwheel.service")
    orders, _ = run("--remove-service")
    assert orders == ["--user daemon-reload"]
    assert not link.is_symlink()


def test_install_without_the_program_changes_nothing(run, tmp_path):
    (tmp_path / "venv/fifthwheel").unlink()
    with pytest.raises(SystemExit, match="There is no"):
        run("--install-service")
    assert not (tmp_path / "config").exists()


def test_a_refusal_by_systemd_is_reported(run, tmp_path):
    make_program(tmp_path / "bin/systemctl", "#!/bin/sh\nexit 1\n")
    with pytest.raises(SystemExit, match="systemd did not do it"):
        run("--install-service")


@pytest.mark.parametrize("folder", ["plain", "my $HOME 100%h folder"])
def test_systemd_accepts_the_unit(tmp_path, folder):
    if not shutil.which("systemd-analyze"):
        pytest.skip("systemd-analyze is not installed")
    path = tmp_path / "fifthwheel.service"
    programs = [make_program(tmp_path / folder / name) for name in ("fifthwheel", "python")]
    path.write_text(unit(*programs))
    (tmp_path / "run").mkdir(mode=0o700)
    result = subprocess.run(
        ["systemd-analyze", "--user", "verify", path],
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_RUNTIME_DIR": f"{tmp_path}/run"},
        capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip
    # It only warns about a setting it does not know, and may complain about other units.
    assert "fifthwheel" not in result.stderr
    assert result.returncode == 0, result.stderr


@pytest.fixture
def mac(monkeypatch, run):
    monkeypatch.setattr(system, "MAC", True)


def test_install_and_remove_on_a_mac(mac, run, tmp_path):
    path = tmp_path / f"home/Library/LaunchAgents/{LABEL}.plist"
    agent = f"gui/{os.getuid()}/{LABEL}"
    orders, said = run("--install-service")
    assert orders == [f"print {agent}"]  # not started, nor stopped
    # The stand-in says that an older one is loaded, and launchd refuses a second.
    assert said.index(f"launchctl bootout {agent}") < said.index("launchctl bootstrap")
    settings = plistlib.loads(path.read_bytes())
    assert settings["ProgramArguments"] == [str(tmp_path / "venv/fifthwheel")]
    assert settings["KeepAlive"] == {"SuccessfulExit": False}
    orders, said = run("--remove-service")
    assert orders == [f"print {agent}", f"bootout {agent}"]
    assert "Stopped" in said and not path.exists()


def test_remove_on_a_mac_when_it_is_not_loaded(mac, run, tmp_path):
    make_program(tmp_path / "bin/launchctl", "#!/bin/sh\nexit 113\n")
    _, said = run("--install-service")
    assert f"run: launchctl bootstrap gui/{os.getuid()} " in said and "bootout" not in said
    assert run("--remove-service")[1].startswith("Removed")
    assert "Nothing to remove" in run("--remove-service")[1]


def test_a_mac_says_when_it_could_not_stop(mac, run, tmp_path):
    make_program(tmp_path / "bin/launchctl", '#!/bin/sh\n[ "$1" = print ]\n')
    assert "until you log out" in run("--remove-service")[1]


def test_install_on_a_mac_without_the_program_changes_nothing(mac, run, tmp_path):
    (tmp_path / "venv/fifthwheel").unlink()
    with pytest.raises(SystemExit, match="There is no"):
        run("--install-service")
    assert not (tmp_path / "home").exists()


def test_a_mac_refuses_what_needs_linux(mac, run):
    with pytest.raises(SystemExit, match="Linux only"):
        run("--apps")
