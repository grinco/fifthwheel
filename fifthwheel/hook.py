"""Tells Fifthwheel what a Claude Code session is doing.

Claude Code runs this file by itself at each event, so it uses only what comes with Python. It
must never get in Claude's way: it takes at most a second, prints nothing and always succeeds.
"""

import contextlib
import json
import os
import signal
import socket
import stat
import struct
import sys
from collections.abc import Mapping
from typing import NamedTuple

PATH = "/hook"
HEADER, HEADER_VALUE = "X-Fifthwheel", "hook"  # a web page cannot send this without permission
LIMIT_SECONDS = 0.8


class Process(NamedTuple):
    parent: int
    started: int  # with the number, tells it from a later process with the same number
    tty: str  # "" when it has no terminal of its own
    in_front: bool  # it is what the terminal's keys go to


def process(pid: int) -> Process | None:
    """What the system says about a process, or None when it is gone or says nothing."""
    return _process_on_a_mac(pid) if sys.platform == "darwin" else _process_on_linux(pid)


def _process_on_linux(pid: int) -> Process | None:
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as file:
            fields = file.read().rpartition(")")[2].split()
    except OSError:
        return None
    parent, group, tty, front, started = (int(fields[i]) for i in (1, 2, 4, 5, 19))
    name = f"/dev/pts/{os.minor(tty)}" if os.major(tty) == 136 else ""
    return Process(parent, started, name, bool(name) and group == front)


def _process_on_a_mac(pid: int) -> Process | None:
    import ctypes  # only here, because Linux does not need it at each event

    system = ctypes.CDLL(None)
    system.proc_pidinfo.argtypes = (
        ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int,
    )  # fmt: skip
    system.devname.argtypes = (ctypes.c_int32, ctypes.c_uint16)
    system.devname.restype = ctypes.c_char_p
    # From <sys/proc_info.h>: proc_bsdinfo is flavour 3, and proc_bsdshortinfo flavour 13
    layout, short = struct.Struct("=16xI80xI4xiI4x2Q"), struct.Struct("=4xI56x")
    answer = ctypes.create_string_buffer(layout.size)
    if system.proc_pidinfo(pid, 3, 0, answer, layout.size) != layout.size:
        # Of another user's process macOS tells only the parent. Apple's GNU screen starts each
        # window with one, `login`. Without a start time or terminal it never counts as Claude.
        if system.proc_pidinfo(pid, 13, 0, answer, short.size) != short.size:
            return None
        return Process(short.unpack_from(answer)[0], 0, "", False)
    parent, group, tty, front, seconds, micros = layout.unpack(answer.raw)
    name = (system.devname(tty, stat.S_IFCHR) or b"").decode(errors="replace")
    name = f"/dev/{name}" if name.startswith("ttys") else ""
    return Process(parent, seconds * 1_000_000 + micros, name, bool(name) and group == front)


def place(env: Mapping[str, str]) -> dict[str, object] | None:
    """Which process Claude is, and its GNU screen window or tmux pane if its keys go there."""
    pid = int(env.get("CLAUDE_PID") or os.getppid())
    claude = process(pid)
    if claude is None:
        return None
    found: dict[str, object] = {"pid": pid, "started": claude.started}
    if claude.in_front:
        found |= window(env, claude.parent)
    return found


def window(env: Mapping[str, str], above: int) -> dict[str, object]:
    """The window or pane, or nothing. `above` is the process that started Claude.

    GNU screen can run inside tmux, or tmux inside GNU screen, and then both are in `env`. Keys
    reach Claude through the inner one, which is the first one above it.
    """
    windows: dict[int, dict[str, object]] = {}  # by the process number of its server
    with contextlib.suppress(KeyError, ValueError):
        session = env["STY"]
        windows[int(session.partition(".")[0])] = {"sty": session, "number": int(env["WINDOW"])}
    with contextlib.suppress(KeyError, ValueError):
        socket_path, server, _ = env["TMUX"].rsplit(",", 2)
        pane = int(env["TMUX_PANE"].removeprefix("%"))
        if socket_path.startswith("/") and socket_path.isprintable():
            windows[int(server)] = {"tmux": socket_path, "number": pane}
    while windows and above > 1 and above not in windows:
        found = process(above)
        above = found.parent if found else 0
    return windows.get(above, {})


def report(event: Mapping[str, object], env: Mapping[str, str]) -> dict[str, object]:
    """The few things Fifthwheel needs. Prompts, code and results never leave this process."""
    folder = env.get("CLAUDE_PROJECT_DIR") or str(event.get("cwd", ""))
    kind = event.get("notification_type") or event.get("source") or event.get("reason")
    return {
        "event": event["hook_event_name"],
        "session": event["session_id"],
        "folder": os.path.basename(folder.rstrip("/")),
        "agent": event.get("agent_id") or "",
        "tool": event.get("tool_name") or "",
        "kind": kind or "",
        "place": place(env),
    }


def send(body: bytes, port: int) -> None:
    head = (
        f"POST {PATH} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{HEADER}: {HEADER_VALUE}\r\n"
        f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    )
    with socket.create_connection(("127.0.0.1", port), LIMIT_SECONDS) as connection:
        connection.sendall(head.encode() + body)
        connection.recv(1)  # so that the next event cannot overtake this one


def main() -> None:
    signal.signal(signal.SIGALRM, lambda *_: os._exit(0))
    signal.setitimer(signal.ITIMER_REAL, LIMIT_SECONDS)
    with contextlib.suppress(Exception):  # whatever it is, Claude must not notice
        event = json.load(sys.stdin.buffer)
        send(json.dumps(report(event, os.environ)).encode(), int(sys.argv[1]))
    os._exit(0)


if __name__ == "__main__":
    main()
