"""A made-up `pactl`. It reads and changes one JSON file, and writes down every command.

Streams behave as measured with a private PipeWire and WirePlumber: one that is moved to the
default device follows the default from then on, and one that is moved to another device stays.
On a busy computer a move was sometimes reported as done and lost.
"""

import json
import sys
from pathlib import Path

FILE = Path(sys.argv[0]).with_name("state.json")  # the fixture puts both in one folder


def number(state, name):
    return next((s["index"] for s in state["list"]["sinks"] if s["name"] == name), None)


def set_default(state, name):
    state["info"]["default_sink_name"] = name
    for stream in state["list"]["sink_inputs"]:
        if stream["index"] not in state["put_there"]:
            stream["sink"] = number(state, name)


def move(state, stream, name):
    stream["sink"] = number(state, name)
    put_there = set(state["put_there"]) - {stream["index"]}
    if name != state["info"]["default_sink_name"]:
        put_there.add(stream["index"])
    state["put_there"] = sorted(put_there)


def main(command):
    state = json.loads(FILE.read_text())
    if command[:2] == ["-f", "json"]:
        what = state["list"] if command[2] == "list" else state["info"]
        if command[2:] == ["list", "sources"]:
            what = what["sources"]
        print(json.dumps(what))
        return 0
    if command == ["subscribe"]:
        import time

        before = FILE.stat().st_mtime_ns
        while True:
            time.sleep(0.03)
            if FILE.stat().st_mtime_ns != before:
                before = FILE.stat().st_mtime_ns
                print("Event 'change' on server #0", flush=True)
    with FILE.with_name("commands").open("a") as commands:
        commands.write(" ".join(command) + "\n")
    if command[0] == "set-default-sink":
        if number(state, command[1]) is None or command[1] in state["refuses"]:
            return 1
        if command[1] not in state["ignores"]:
            set_default(state, command[1])
    elif command[0] == "move-sink-input":
        stream = next(s for s in state["list"]["sink_inputs"] if s["index"] == int(command[1]))
        if stream["index"] in state["stuck"]:
            return 1
        when, other = state["taken_over"]
        if when == "before the move":
            set_default(state, other)
        if state["loses"]:
            state["loses"] -= 1
        else:
            move(state, stream, command[2])
        if when == "after the move":
            set_default(state, other)
        state["taken_over"] = ["", ""]
    elif command[0] == "set-sink-input-volume" and state["volumes"]:
        stream = next(s for s in state["list"]["sink_inputs"] if s["index"] == int(command[1]))
        stream["volume"] = {"front-left": {"value": int(command[2])}}
    else:
        return 1  # nothing else may be asked for, such as a volume or a mute
    new = FILE.with_suffix(".new")
    new.write_text(json.dumps(state))
    new.replace(FILE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
