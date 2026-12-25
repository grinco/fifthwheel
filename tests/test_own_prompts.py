"""The player's own prompts in Code, from prompts.toml."""

import asyncio
import re
import sys
from pathlib import Path

import pytest
from helpers import FakeSound
from test_code import PLACES, asked, hear, press

from fifthwheel import terminal
from fifthwheel.apps import Mistake
from fifthwheel.code import ACTIONS, Code, work
from fifthwheel.device import DialAt
from fifthwheel.jam import Jam
from fifthwheel.own_prompts import LONGEST_TEXT, MOST_SETS, _text, load, read
from fifthwheel.sessions import Sessions
from fifthwheel.terminal import SAFE_TEXT

GUIDE = Path(__file__).parent.parent / "docs/GUIDE.md"
BUILT_IN = list(ACTIONS)
GOOD = '"Go on" = "Go on, please."\n'


def a_set(lines=GOOD, name='"Mine"'):
    return f"\n[[set]]\nname = {name}\n{lines}"


@pytest.fixture
def file(tmp_path):
    return tmp_path / "prompts.toml"


def begin(file):
    code = Code(Jam(FakeSound()), Sessions(lambda place: True), file)
    for name in PLACES:
        hear(code, name, "Stop")
    return code


def turn(code, *positions):
    for position in positions:
        code.handle(DialAt(5, position), 0)
    return code.view()["set"]


def test_the_example_in_the_guide_can_be_sent(file):
    (example,) = re.findall(r"```toml\n( *\[\[set\]\].*?)```", GUIDE.read_text(), re.DOTALL)
    file.write_text(example)
    code = begin(file)
    assert code.mistakes == []
    assert turn(code, 127) == "Daily"  # the dial may be at its end already
    assert turn(code, 110, 127) not in ACTIONS  # so the guide says: down a little, then up
    prompts = re.findall(r'^ *"(.+)" = "(.+)"$', example, re.MULTILINE)
    assert len(prompts) >= 3
    for pad, (label, text) in enumerate(prompts, start=9):
        press(code, pad)
        assert code.request is None
        armed = code.view()["armed"]
        assert (armed["label"], armed["text"], armed["to"]) == (label, text, "api")
        press(code, pad, now=1)
        assert asked(code) == (text, "api")
        code.request = None


@pytest.mark.parametrize(
    "lines, words",
    [
        ('Ask = "Why?"', "'Ask' in 'Mine' cannot be typed with ? in it. Use only the letters A"),
        ('Ask = "Add 2 tests, don\'t run 2"', "with 2 ' in it."),
        ('Ask = "/clear"', "with / in it."),
        ('Ask = "Go ^M $HOME `ls`"', "with ^ $ ` in it."),
        ('Ask = "Go\\\\n"', "with \\ in it."),
        ('Ask = "Go\\non"', "with a line break or hidden character in it."),
        ('Ask = "Go\\ton\\u001b"', "with a line break or hidden character in it."),
        ('Ask = "Erkläre es"', "with ä in it."),
        ('Ask = "go on"', "must start with a capital letter"),
        ('Ask = "Go on,"', "end with a letter or a full stop"),
        ('Ask = "G"', "at least 2 characters"),
        (f'Ask = "{"A" * 61}"', "has 61 characters, but only 60 are allowed."),
        ('Ask = ""', "'Ask' in 'Mine' needs its text in quotes, like"),
        ("Ask = 5", "needs its text in quotes"),
        ('Ask.it = "Go on"', "needs its text in quotes"),
        ('"" = "Go on"', "a prompt in 'Mine' has no name."),
        (
            '"Fifteen letters" = "Go on"',
            "the name 'Fifteen letters' in 'Mine' is too long. Only 14",
        ),
    ],
)
def test_a_wrong_prompt_is_explained_and_leaves_its_pad_empty(lines, words):
    sets, mistakes = read(a_set(f"{lines}\n{GOOD}"), BUILT_IN)
    assert sets["Mine"][:3] == [("", ""), ("Go on", "Go on, please."), ("", "")]
    (mistake,) = mistakes
    assert mistake.startswith("prompts.toml: ") and words in mistake


@pytest.mark.parametrize(
    "text, words",
    [
        (a_set('Ask = "Go on\n'), "set number 1 has a mistake in line 4. Write each prompt once"),
        (a_set('Go on = "Go on"'), "set number 1 has a mistake in line 4."),
        (a_set(GOOD + GOOD), "set number 1 has a mistake in line"),
        (a_set(""), "the set 'Mine' has no prompts."),
        (a_set(name='""'), "set number 1 needs a name in quotes"),
        (a_set(name="5"), "set number 1 needs a name in quotes"),
        (f"\n[[set]]\n{GOOD}", "set number 1 needs a name"),
        (a_set(name='"Fifteen letters"'), "the set name 'Fifteen letters' is too long."),
        (a_set(name='"DAILY"'), "there is a set 'DAILY' already."),
        (a_set().replace("[[set]]", "[set]"), "line 2 is [set]. Every set must start with"),
        (a_set('Ask = "Why?"'), "'Ask' in 'Mine' cannot be typed"),
    ],
)
def test_a_wrong_set_is_explained_and_the_others_stay(text, words):
    sets, (mistake,) = read(text, BUILT_IN)
    assert sets == {}
    assert mistake.startswith("prompts.toml: ") and words in mistake
    # With a set before it, the numbers of its set and lines are higher.
    before, after = a_set(name='"Before"'), a_set(name='"After"')
    words = words.replace("set number 1", "set number 2")
    words = re.sub(r"line (\d+)", lambda n: f"line {int(n[1]) + before.count('\n')}", words)
    sets, (mistake,) = read(before + text + "\n" + after, BUILT_IN)
    assert list(sets) == ["Before", "After"]
    assert mistake.startswith("prompts.toml: ") and words in mistake


def test_a_mistake_blames_just_the_characters_that_the_terminal_refuses():
    differ = []
    for c in filter(str.isprintable, map(chr, range(sys.maxunicode + 1))):
        with pytest.raises(Mistake) as mistake:
            _text("Ask", f"A{c}{'a' * LONGEST_TEXT}", "'Ask'")  # too long, so always a mistake
        blamed = f"cannot be typed with {c} in it" in str(mistake.value)
        if blamed == bool(SAFE_TEXT.fullmatch(f"A{c}a")):
            differ.append(c)
    assert differ == []


def test_a_missing_quote_is_found_in_its_own_line():
    text = "# Mine\n" + a_set() + a_set('Ask = "Go on\n', '"Second"')
    line = text.splitlines().index('Ask = "Go on') + 1
    (mistake,) = read(text, BUILT_IN)[1]
    assert f"set number 2 has a mistake in line {line}." in mistake


def test_what_does_not_fit():
    lines = "".join(f'P{n} = "Go on"\n' for n in range(1, 10))
    sets, (mistake,) = read(a_set(lines), BUILT_IN)
    assert [label for label, _ in sets["Mine"]] == [f"P{n}" for n in range(1, 9)]
    assert "'P9' in 'Mine' is one prompt too many." in mistake
    many = "".join(a_set(name=f'"Set {n}"') for n in range(MOST_SETS + 1))
    sets, (mistake,) = read(many, BUILT_IN)
    assert len(sets) == MOST_SETS
    assert f"'Set {MOST_SETS}' is one set too many." in mistake
    sets, (mistake,) = read('Up = "Here"\n' + a_set(), BUILT_IN)
    assert list(sets) == ["Mine"] and "lines above the first set" in mistake
    longest = "A" * LONGEST_TEXT
    sets, mistakes = read(a_set(f'Long = "{longest}"\n'), BUILT_IN)
    assert sets["Mine"][0] == ("Long", longest) and SAFE_TEXT.fullmatch(longest)
    assert mistakes == []


def test_no_file_and_files_that_cannot_be_read(file, caplog):
    assert load(file, BUILT_IN) == ({}, [])  # most players have none
    assert not caplog.records
    file.write_text("\ufeff" + a_set().lstrip(), encoding="utf-8")
    assert list(load(file, BUILT_IN)[0]) == ["Mine"]
    file.write_bytes(b"\xff\xfe\x00")
    code = begin(file)
    assert list(code.sets) == BUILT_IN
    assert "cannot be read" in code.view()["mistakes"][0]
    assert str(file) in caplog.text


def test_a_pad_without_a_prompt_sends_nothing_and_disarms(file):
    file.write_text(a_set('Ask = "Why?"\n' + GOOD))
    code = begin(file)
    turn(code, 0, 127)
    assert code.view()["ready"] == "Ready to send"  # although pad 9 is empty
    assert [a["pad"] for a in code.view()["actions"]] == [10]
    assert sorted(code.pads()) == list(range(1, 17))
    assert (code.pads()[9].colour, code.pads()[9].label) == ("off", "No prompt")
    press(code, 10)
    assert code.armed
    for pad in (9, 9, 16, 16):
        press(code, pad)
        assert code.view()["message"] == f"Pad {pad} has no prompt in this set"
        assert code.armed is None and code.request is None


def test_every_set_is_easy_to_reach(file):
    file.write_text("".join(a_set(name=f'"Set {n}"') for n in range(MOST_SETS)))
    code = begin(file)
    sets = list(code.sets)
    assert len(sets) == 8
    turn(code, 127, 0)
    for positions, order in ((range(128), sets), (range(127, -1, -1), sets[::-1])):
        seen = [turn(code, position) for position in positions]
        assert list(dict.fromkeys(seen)) == order
        steps = [seen.count(name) for name in order]
        assert sum(steps) == 128 and min(steps[1:-1]) >= 18 and min(steps) >= 10


def test_dial_5_does_not_jump_when_code_opens(file):
    file.write_text("".join(a_set(name=f'"Set {n}"') for n in range(MOST_SETS)))
    code = begin(file)
    chosen = turn(code, 0, 40)
    code.stop()
    code.start()  # meanwhile dial 5 did something in Jam
    assert turn(code, 120) == chosen
    assert turn(code, 119) == chosen


def test_a_changed_file_is_read_when_code_opens(file):
    code = begin(file)
    file.write_text(a_set())
    assert list(code.sets) == BUILT_IN  # nothing changes while it is open
    code.stop()
    code.start()
    assert turn(code, 0, 127) == "Mine"

    file.write_text(a_set(name='"First"') + a_set('New = "Do it"', '"mine"'))
    code.stop()
    code.start()
    view = code.view()
    assert (view["set"], view["own"], view["dials"][4]["text"]) == ("mine", True, "4 of 4")
    assert code.pads()[9].label == "New"

    file.write_text(a_set(name='"First"'))
    code.stop()
    code.start()
    assert (code.view()["set"], code.view()["dials"][4]["text"]) == ("Daily", "1 of 3")


async def test_leaving_while_it_types_sends_no_other_text(file, monkeypatch):
    """The file changes and Code opens again before Enter: the old text gets none."""
    file.write_text(a_set())
    code, typed, pause = begin(file), [], asyncio.Event()

    async def send(_place, text, check):
        check()
        typed.append(text)
        await pause.wait()
        check()
        typed.append("Enter")

    monkeypatch.setattr(terminal, "send", send)
    working = asyncio.create_task(work(code, lambda: None))
    turn(code, 0, 127)
    press(code, 9, 9)
    await asyncio.sleep(0.01)
    file.write_text(a_set('"Go on" = "Something else"'))
    code.stop()
    code.start()
    pause.set()
    await asyncio.sleep(0.01)
    working.cancel()
    assert typed == ["Go on, please."]
    assert code.view()["message"].startswith("Not sent. It was cancelled")


@pytest.mark.parametrize("text", ["/clear", "Go\n", "Run $HOME", "A" * 61])
async def test_the_terminal_refuses_what_the_reader_let_through(file, monkeypatch, text):
    """The real terminal.send, which must stop before it looks for any window."""
    file.write_text(a_set())
    code, looked = begin(file), []
    monkeypatch.setattr(terminal, "_window", looked.append)
    code.sets["Mine"][0] = ("Go on", text)
    working = asyncio.create_task(work(code, lambda: None))
    turn(code, 0, 127)
    press(code, 9, 9)
    await asyncio.sleep(0.01)
    working.cancel()
    assert "not safe to type" in code.view()["message"]
    assert looked == []
