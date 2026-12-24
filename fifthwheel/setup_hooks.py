"""Asks Claude Code to report its sessions to Fifthwheel, after showing the change."""

import copy
import difflib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from . import hook

PORT = 8765
SCRIPT = Path(hook.__file__).resolve()
# Event to matcher: only these of its kind are sent. None sends all.
EVENTS = {
    "SessionStart": None,
    "UserPromptSubmit": None,
    "PreToolUse": "AskUserQuestion|ExitPlanMode",
    "PermissionRequest": None,
    "PostToolUse": None,
    "PostToolUseFailure": None,
    "PostToolBatch": None,
    "Notification": "permission_prompt|idle_prompt|elicitation_dialog|elicitation_url_dialog",
    "Elicitation": None,
    "ElicitationResult": None,
    "SubagentStop": None,
    "Stop": None,
    "StopFailure": None,
    "Interrupt": None,
    "SessionEnd": None,
}


class Problem(Exception):
    pass


def settings_file() -> Path:
    folder = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    return Path(folder) / "settings.json"


def _ours(handler: Any) -> bool:
    args = handler.get("args") if isinstance(handler, dict) else None
    return isinstance(args, list) and any(str(a).endswith("/fifthwheel/hook.py") for a in args)


def with_hooks(settings: dict[str, Any]) -> dict[str, Any]:
    """The settings with Fifthwheel's hooks, in place of any from before. The rest stays."""
    settings = copy.deepcopy(settings)
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict) or not all(isinstance(g, list) for g in hooks.values()):
        raise Problem('"hooks" in it does not look as expected')
    for event in list(hooks):
        kept = []
        for group in hooks[event]:
            handlers = group.get("hooks") if isinstance(group, dict) else None
            if isinstance(handlers, list) and any(map(_ours, handlers)):
                group["hooks"] = [h for h in handlers if not _ours(h)]
                if not group["hooks"]:
                    continue
            kept.append(group)
        hooks[event] = kept
    handler = {
        "type": "command",
        "command": sys.executable,
        "args": ["-I", "-S", str(SCRIPT), str(PORT)],  # these options make it start faster
        "timeout": 1,
    }
    for event, matcher in EVENTS.items():
        group = {"matcher": matcher} if matcher else {}
        hooks.setdefault(event, []).append({**group, "hooks": [handler]})
    settings["hooks"] = {event: groups for event, groups in hooks.items() if groups}
    return settings


def _write(file: Path, text: str) -> None:
    """All or nothing, so that Claude Code never reads half a file."""
    handle, name = tempfile.mkstemp(dir=file.parent, prefix=".settings-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as new:
            new.write(text)
        if file.exists():
            shutil.copymode(file, name)
        os.replace(name, file)
    except BaseException:
        os.unlink(name)
        raise


def change(file: Path) -> str:
    """Shows the change, asks, and makes it. Returns what to tell the user."""
    file = Path(os.path.realpath(file))  # a link stays a link
    old = file.read_text(encoding="utf-8") if file.exists() else ""
    try:
        settings = json.loads(old) if old.strip() else {}
    except ValueError:
        raise Problem("it is not valid JSON") from None
    if not isinstance(settings, dict):
        raise Problem("it is not a JSON object")
    new = json.dumps(with_hooks(settings), indent=2, ensure_ascii=False) + "\n"
    if new == old:
        return "The hooks are already there. Nothing was changed."
    print(f"This would change {file}:\n")
    lines = difflib.unified_diff(old.splitlines(), new.splitlines(), "now", "after", lineterm="")
    print("\n".join(lines))
    try:
        answer = input("\nMake this change? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        return "Nothing was changed."
    if (file.read_text(encoding="utf-8") if file.exists() else "") != old:
        raise Problem("it changed in the meantime. Run this again")
    backup = None
    if file.exists():
        backup = file.with_name(f"{file.name}.before-fifthwheel-{time.time_ns()}")
        shutil.copy2(file, backup)
    file.parent.mkdir(parents=True, exist_ok=True)
    _write(file, new)
    kept = f" The old file is kept as {backup}." if backup else ""
    return f"Done.{kept} Open Claude Code sessions take it in by themselves."


def main() -> None:
    file = settings_file()
    try:
        print(change(file))
    except (Problem, OSError) as problem:
        sys.exit(f"{file} was not changed: {problem}")
