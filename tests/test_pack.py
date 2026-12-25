"""The package for the Chrome Web Store."""

import io
import json
import runpy
import shutil
import struct
import zipfile
from pathlib import Path

import pytest

from fifthwheel import meet

ROOT = Path(__file__).parent.parent
EXTENSION = ROOT / "fifthwheel/extension"
MANIFEST = json.loads((EXTENSION / "manifest.json").read_text())
pack = runpy.run_path(str(ROOT / "tools/pack_extension.py"))["pack"]


def test_the_package_holds_what_the_extension_needs_and_nothing_else():
    archive = zipfile.ZipFile(io.BytesIO(pack()))
    scripts = {path.name for path in EXTENSION.glob("*.js")} | {"popup.html"}
    assert "popup.js" in scripts
    icons = {f"icons/icon{size}.png" for size in (16, 32, 48, 128)}
    assert sorted(archive.namelist()) == sorted({"manifest.json"} | scripts | icons)
    for name in scripts | icons:
        assert archive.read(name) == (EXTENSION / name).read_bytes()
    packed = json.loads(archive.read("manifest.json"))
    assert packed == {field: value for field, value in MANIFEST.items() if field != "key"}


def test_the_same_files_give_the_same_package(tmp_path):
    copy = tmp_path / "extension"
    shutil.copytree(EXTENSION, copy, copy_function=shutil.copyfile)  # with new dates
    assert pack(copy) == pack()


def test_a_forgotten_or_missing_script_stops_the_packing(tmp_path):
    copy = shutil.copytree(EXTENSION, tmp_path / "extension")
    (copy / "other.js").write_text("")
    with pytest.raises(ValueError, match=r"other\.js"):
        pack(copy)
    (copy / "other.js").unlink()
    (copy / "worker.js").unlink()
    with pytest.raises(FileNotFoundError):
        pack(copy)


def test_the_store_accepts_the_name_the_description_and_the_icons():
    assert len(MANIFEST["name"]) <= 75
    assert len(MANIFEST["description"]) <= 132
    for brand in ("Google", "Meet", "Chrome", "Slack"):
        assert brand not in MANIFEST["name"]
    assert set(MANIFEST["icons"]) == {"16", "32", "48", "128"}
    for size, name in MANIFEST["icons"].items():
        header = (EXTENSION / name).read_bytes()[:24]
        assert header[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", header[16:]) == (int(size), int(size))


def test_the_install_steps_name_the_id_that_the_app_accepts():
    assert meet.ORIGIN.removeprefix("chrome-extension://") in (EXTENSION / "README.md").read_text()
