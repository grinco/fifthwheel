"""Packs the Chrome extension for the Chrome Web Store.

Usage: uv run tools/pack_extension.py

The zip holds the manifest, the files it names and the script of its window, nothing else. A new site in the manifest needs no
change here. The same files always give the same zip. docs/CHROME-STORE.md says what to do with it.
"""

import io
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTENSION = ROOT / "fifthwheel/extension"


def pack(folder: Path = EXTENSION) -> bytes:
    manifest = json.loads((folder / "manifest.json").read_text())
    names = {manifest["background"]["service_worker"], *manifest["icons"].values()}
    for script in manifest["content_scripts"]:
        names |= {*script["js"], *script.get("css", [])}
    window = manifest["action"]["default_popup"]
    names |= {window, *re.findall(r'src="([^"]+)"', (folder / window).read_text())}
    if (
        unused := {path.name for path in folder.iterdir() if path.suffix in (".js", ".html")}
        - names
    ):
        raise ValueError(f"not in manifest.json: {', '.join(sorted(unused))}")
    # The store can refuse "key", because it gives every extension a key of its own.
    manifest.pop("key", None)
    files = {name: (folder / name).read_bytes() for name in names}
    files["manifest.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:  # not compressed: zlib versions differ
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name)  # always dated 1980
            entry.create_system = 3
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, content)
    return output.getvalue()


if __name__ == "__main__":
    version = json.loads((EXTENSION / "manifest.json").read_text())["version"]
    target = ROOT / f"build/fifthwheel-extension-{version}.zip"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(pack())
    print(target)
