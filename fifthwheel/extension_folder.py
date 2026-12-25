"""The folder that Chrome loads the extension from, and keeping it up to date.

It is a copy in Documents, because Chrome as a Flatpak does not see where Fifthwheel is.
"""

import json
import logging
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

SOURCE = Path(__file__).parent / "extension"
FOLDER = Path.home() / "Documents/fifthwheel-extension"


def manifest(folder: Path) -> dict[str, str]:
    """Empty if there is none that can be read."""
    try:
        found = json.loads((folder / "manifest.json").read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def copy(folder: Path) -> None:
    """The manifest comes last, so that its version stands for files that are all there."""
    files = sorted(
        (file for file in SOURCE.rglob("*") if file.is_file()),
        key=lambda file: file.name == "manifest.json",
    )
    for file in files:
        target = folder / file.relative_to(SOURCE)
        if target.is_file() and target.read_bytes() == file.read_bytes():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)


def refresh(folder: Path = FOLDER) -> str | None:
    """Brings the player's copy up to date, if there is one. The version that Chrome can load now,
    or None if that failed. A folder that holds something else is not touched."""
    ours = manifest(SOURCE)
    if not ours:
        log.warning("The Chrome extension that comes with Fifthwheel is damaged")
        return None
    if manifest(folder).get("key") == ours["key"]:
        try:
            copy(folder)
        except OSError as error:
            log.warning("The Chrome extension in %s was not updated: %s", folder, error)
            return None
    return ours["version"]


def install(folder: Path = FOLDER) -> str:
    """What `--extension` does and says."""
    filled = folder.exists() and any(folder.iterdir())
    if filled and manifest(folder).get("key") != manifest(SOURCE)["key"]:
        return f"{folder} holds something else, so nothing was copied. Move it away first."
    copy(folder)
    return f"""The Chrome extension is in {folder}
If Chrome has it already, it updates itself. Else, once:
1. Open chrome://extensions and switch on Developer mode, at the top right.
2. Press Load unpacked and choose that folder.
Keep the folder: Chrome reads it at every start."""
