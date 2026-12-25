"""Stands in for Claude Code in a terminal: a prompt between two lines, and what was sent to it.

Arguments: a file for what the hook says of its place, one for what was sent, and what to do: "plain", "deaf" (shows nothing typed) or
"menu" (asks something instead of showing a prompt). SIGUSR1 types a draft into the prompt.
"""

import json
import os
import signal
import sys
import tty

from fifthwheel.hook import place

me, record, how = sys.argv[1:]
typed = ""


def draw():
    line = "─" * 60
    prompt = "❯ 1. Yes\n  2. No" if how == "menu" else f"{line}\n❯\u00a0{typed}\n{line}"
    screen = f"❯ an old prompt\n\n● an answer\n\n{prompt}\n  ? for shortcuts"
    os.write(1, ("\033[2J\033[H" + screen.replace("\n", "\r\n")).encode())


def draft(*_):
    global typed
    typed = "a draft"
    draw()


signal.signal(signal.SIGUSR1, draft)
tty.setraw(0)
draw()
with open(me, "w", encoding="utf-8") as file:
    file.write(json.dumps(place({**os.environ, "CLAUDE_PID": str(os.getpid())})))
while True:
    for key in os.read(0, 1024).decode():
        if key == "\r":
            with open(record, "a", encoding="utf-8") as file:
                file.write(typed + "\n")
            typed = ""
        elif how != "deaf":
            typed += key
    draw()
