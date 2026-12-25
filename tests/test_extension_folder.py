"""The copy of the Chrome extension in Documents, and when Fifthwheel asks it to load itself again."""

import json

import pytest

from fifthwheel import extension_folder
from fifthwheel.extension_folder import SOURCE, install, manifest, refresh
from fifthwheel.meet import UPDATE_ASKS, Link


def files(folder):
    return {f.relative_to(folder): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "Documents/fifthwheel-extension"
    install(folder)
    return folder


def test_a_copy_is_whole_and_an_old_one_becomes_new(folder):
    assert files(folder) == files(SOURCE)
    old = manifest(folder) | {"version": "0.0.1"}
    (folder / "manifest.json").write_text(json.dumps(old))
    (folder / "meet.js").write_text("old")
    (folder / "slack.js").unlink()
    assert refresh(folder) == manifest(SOURCE)["version"]
    assert files(folder) == files(SOURCE)


def test_nothing_is_made_or_changed_that_is_not_ours(tmp_path):
    refresh(tmp_path / "none")
    assert not (tmp_path / "none").exists()
    for text in ('{"key": "other"}', "{", "[]"):
        (tmp_path / "manifest.json").write_text(text)
        refresh(tmp_path)
        assert "something else" in install(tmp_path)
        assert files(tmp_path) == {
            (tmp_path / "manifest.json").relative_to(tmp_path): text.encode()
        }


def test_the_manifest_comes_last_and_a_failure_asks_for_nothing(folder, monkeypatch, caplog):
    for file in folder.glob("*.js*"):
        file.write_text(json.dumps(manifest(SOURCE) | {"version": "0"}))
    copied = []

    def copyfile(source, target):
        copied.append(target.name)
        if len(copied) == 5:
            raise OSError("disk full")

    monkeypatch.setattr(extension_folder.shutil, "copyfile", copyfile)
    assert refresh(folder) is None
    assert "disk full" in caplog.text
    assert "manifest.json" not in copied[:4]


class Outbox:
    def __init__(self):
        self.sent = []

    def put_nowait(self, text):
        self.sent.append(json.loads(text))


def test_only_another_version_is_asked_and_not_for_ever(caplog):
    link, socket, outbox = Link(), object(), Outbox()
    link._outbox[socket] = outbox
    link._update(socket, "0.4.0")  # nobody knows what the folder holds
    link.newest = "0.5.0"
    for version in ("0.5.0", None, 5):
        link._update(socket, version)
    assert outbox.sent == []
    for _ in range(9):
        link._update(socket, "0.4.0")
    assert outbox.sent == [{"do": "update"}] * UPDATE_ASKS
    assert caplog.text.count("another folder") == 1


def test_a_damaged_extension_does_not_stop_the_start(folder, tmp_path, monkeypatch, caplog):
    before = files(folder)
    monkeypatch.setattr(extension_folder, "SOURCE", tmp_path / "nothing")
    assert refresh(folder) is None
    assert "damaged" in caplog.text
    assert files(folder) == before
