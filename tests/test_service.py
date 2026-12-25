"""Nothing here reaches the real systemd: `systemctl` is a stand-in that writes down its orders."""

import shutil
import subprocess
import sys

import pytest

from fifthwheel import app, system
from fifthwheel.service import unit


def make_program(path, text="#!/bin/sh\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Runs `fifthwheel` with these options, and returns what it told systemctl and the player."""
    orders = tmp_path / "orders"
    make_program(tmp_path / "bin/systemctl", f'#!/bin/sh\necho "$@" >> "{orders}"\n')
    make_program(tmp_path / "venv/fifthwheel")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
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


@pytest.mark.parametrize("option", ["--install-service", "--remove-service", "--apps"])
def test_a_mac_refuses_what_needs_linux(run, tmp_path, monkeypatch, option):
    monkeypatch.setattr(system, "MAC", True)
    with pytest.raises(SystemExit, match="Linux only"):
        run(option)
    assert not (tmp_path / "config").exists()
