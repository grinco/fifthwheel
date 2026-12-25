"""The page in a headless Chrome: in every mode and view, everything is inside the window."""

import asyncio
import copy
import json

import pytest
from helpers import FakeSound
from test_extension import Tab, chrome_command, started_chrome

from fifthwheel.app import Fifthwheel
from fifthwheel.chain import NEEDS
from fifthwheel.device import Click, Key, Pad
from fifthwheel.dial import Dial
from fifthwheel.effects import Effects
from fifthwheel.inputs import Input
from fifthwheel.loop import Note
from fifthwheel.server import Display
from fifthwheel.voice import Problem, State, Take, Voice

# The inside of a window on usual screens, with and without borders and a taskbar.
SIZES = [(1920, 1080), (1920, 1000), (1920, 940), (1920, 900), (1440, 800), (1280, 720)]
SONGS = """[[song]]
title = "The Longest Title That May Fit"
artist = "The Longest Artist Name of All"
key = "Bb"
bpm = 70
chords = "Bbmaj7 Ebmaj7 Bbmaj7 Ebmaj7 F7 Gm7 Cm7 F7 Bbmaj7 Ebmaj7 Bbmaj7 Ebmaj7 F7 Gm7 Cm7 F7"
[[song]]
title = "Broken"
"""
LONG_REPEAT = "Song: chorus, 7 of 7. Chords repeat. Next: Ebmaj7. Loop: playing, 3 layers"
LONG_TEXT = "Check the last change again and fix what is wrong, then stop"  # 60 letters, the most


VOICE = "Your voice is next. Use headphones"  # longer than "Recording your voice"
NOT_KEPT = Problem("microphone in use", "The chosen input is not the one that was heard")

WARNINGS = [
    "Your camera may be on. Check Meet or Slack.",
    "The Chrome extension is gone. Mute acts on the system microphone.",
    "Time is up, 12 minutes over.",
]


def press(app, *pads):
    for pad in pads:
        app.modes.handle(Pad(pad, True), 0.0)
        app.modes.handle(Pad(pad, False), 0.0)


def menu(app, *pads):
    """Opens the menu, and presses this pad in it."""
    app.modes.handle(Click(1, True), 0.0)
    app.modes.tick(0.6)
    app.modes.handle(Click(1, False), 0.6)
    press(app, *pads)


def fill(state, in_call):
    """The extra lines that can be there at the same time, each as long as it gets."""
    state = copy.deepcopy(state) | {
        "connected": in_call
    }  # without it, the header says so in many words
    state["recording"] = (
        "The recording ended, because the disk is almost full. "
        "Saved in Music/Fifthwheel: 2026-12-25 23-59-59 Singer-songwriter in B♭.flac"
    )
    state["quiet"] = "Turned down for the call: Spotify, Games."
    state["effects"] = "Equaliser does not work, Reverb on, Echo on, Even out on, Warmth on"
    state["next_meeting"] = "Next meeting in 10 min"
    state["focus"] |= {
        "short": "Break over", "hint": "" if in_call else "To focus again, turn dial 2 in Code",
        "left": "24:59", "say": "The break is over. To focus for 90 min again, turn dial 2 a little",
    }  # fmt: skip
    if in_call:
        state["call"] |= {
            "in_call": True, "mic": "unknown", "camera": "unknown", "timer": "Call: 62 of 60 min",
            "warnings": WARNINGS,
        }  # fmt: skip
        state["claude"] = None
    elif state["mode"] == "Jam":  # only there
        state["recording"] = f"{VOICE}. {state['recording']}"
    if not in_call and state["mode"] in ("Jam", "Lessons"):
        state["claude"] = {
            "news": "Claude needs you: website and 2 more",
            "rest": "Claude: api is working, 12 min. docs has said nothing for over 10 min",
        }
    return state


def voice_scenes(app, folder):
    """Tracks with a voice in each state, and the effect that tunes it. Tracks is open."""
    found, jam, tracks = {}, app.jam, app.tracks
    voice = tracks.voice = Voice(jam, FakeSound(), None, Effects(), folder / "voice")
    tracks.dials[8] = Dial("Voice", 0.7)
    inputs = [
        Input(f"Microphone {n} with a long name, Analog Stereo", str(n), n, ("MONO",), False)
        for n in range(5)
    ]
    found["voice without an input"] = app.view()
    voice.tuning.found(inputs)
    voice.state = State.RECORDING
    found["voice"] = app.view()
    found["voice"]["over"]["next"] = "Sing. Press pad 13 at the end of your last bar."
    voice.state = State.NONE
    voice.take = Take("", 0, 1, jam.bpm, jam.home, 0, part=jam.parts.chorus)
    found["voice of the chorus"] = app.view()
    voice.why = NOT_KEPT
    found["voice not kept"] = app.view()
    labels = [found[name]["pads"][12]["label"] for name in found]
    assert labels == [
        "Choose an input in Effects",
        "Voice: recording",
        "Voice: in the chorus",
        "Microphone in use",
    ]
    tracks.voice = None
    del tracks.dials[8]

    menu(app, 8)
    tuning = app.effects.tuning
    press(app, 2)
    tuning.found(inputs)
    tuning.on, tuning.chosen = True, inputs[0].name
    tuning.message = f"{NOT_KEPT.text}. The take was not kept."
    tuning.dials[2].set(2)  # Melody, with the longest text
    tuning.dials[4].set(-100)
    found["tuning"] = app.view()
    assert len(found["tuning"]["over"]["inputs"]) == 5
    tuning.found([])
    tuning.on, tuning.message = False, ""
    press(app, 1)
    menu(app, 8)
    menu(app, 1)
    return found


def scenes(app, folder):
    """What the page is sent, by the name of the mode or view, each with its fullest content."""
    found = {}
    jam = app.jam
    menu(app)
    found["menu"] = app.view()
    record = {"number": 7, "colour": "white", "role": "Sound file", "label": "Stop recording"}
    found["menu"]["menu"].insert(-1, record)  # this app has no recorder
    found["menu"]["menu"][5]["label"] = "Stop repeating"
    assert [pad["number"] for pad in found["menu"]["menu"]] == list(range(1, 9))
    app.modes.close_menu()
    press(app, 7)  # Jazz, which has the longest chord names
    press(app, 1)
    app.modes.handle(Key(60, 90), 0.0)
    found["jam"] = app.view()
    found["jam"]["view"]["chord"] = "G♯m7"  # the widest
    found["jam"]["view"]["repeat"] = LONG_REPEAT

    menu(app, 1)  # in Jam it opens Tracks
    jam.loop.layers = [[Note(i, i, 60 + i % 12, 90, 0, 0, 1) for i in range(32)]] * 3
    jam.loop.bars = 8
    found["tracks"] = app.view()
    tracks = found["tracks"]["over"]
    tracks["loop"]["bar"] = 3
    tracks["next"] = "Play over the loop. It all comes round again. Press pad 12 when you are done."
    jam.parts.used = True
    tracks_song = app.view()
    jam.parts.place, jam.parts.change, jam.parts.next = 3, 64, jam.parts.chorus
    found["tracks song"] = app.view()
    assert found["tracks song"]["over"]["part"] == "Song: verse, 4 of 7"
    found["tracks"]["over"] |= {
        "parts": tracks_song["over"]["parts"], "part": "The chorus begins in 4 bars",
    }  # fmt: skip
    jam.parts.leave()
    found |= voice_scenes(app, folder)
    jam.loop.layers, jam.loop.bars = [], 0

    menu(app, 8)
    found["effects"] = app.view()
    app.effects.equaliser.on = True
    app.effects.equaliser.dials[1].value = 0.9
    app.effects.equaliser.state = "On"
    found["effects on"] = app.view()
    assert "bands" in found["effects on"]["over"]
    app.effects.equaliser.state = f"The sound does not go through it. {NEEDS}"
    found["effects failed"] = app.view()
    assert found["effects failed"]["over"]["failed"]
    press(app, 3)
    found["effects simple"] = app.view()

    menu(app, 2)
    lessons = app.lessons
    lessons.song = lessons.songs[-1]
    lessons._start_round()
    found["lessons"] = app.view()
    view = found["lessons"]["view"]
    view["feedback"] = "You can play The Longest Title That May Fit! Pad 8 brings the next song."
    press(app, 10, 1)
    found["lessons counting"] = app.view()
    found["lessons counting"]["view"]["count"] |= {"next": "B♭maj7", "left": 3}

    app.modes.stop()
    press(app, 15)
    found["lessons practice"] = app.view()
    assert found["lessons practice"]["view"]["practising"]
    app.modes.stop()

    menu(app, 3)
    found["call without a call"] = app.view()
    found["call"] = app.view()
    found["call"]["view"] |= {
        "camera": "unknown",
        "microphones": ["A microphone with quite a long name, Analog Stereo", "Webcam Mono"],
        "warnings": [*WARNINGS, "Hold to talk works only while you are muted."],
        "meeting": found["call"]["view"]["meeting"] | {"text": "Call: 62 of 60 min"},
        "next_meeting": ["Next meeting in 10 min, on Google Meet", "Calendar not available"],
        "output": {
            "text": "In use now: A virtual device, volume 100%, muted",
            "message": "The sound device did not change. Try again.",
            "devices": [
                {"name": f"Sound device {n} with a long name, Analog Stereo", "volume": "100%, muted", "state": "Switching"}
                for n in range(4)
            ],
        },
    }  # fmt: skip

    menu(app, 4)
    found["code"] = app.view()
    code = found["code"]["view"]
    code |= {
        "title": "website-with-a-long-name needs you, and 2 more", "extra": "3 more without a pad",
        "selected": {"name": "website-with-a-long-name", "detail": "Unknown. It was working, but said nothing for 10 minutes"},
        "mistakes": [f"prompts.toml: 'Shorter' in 'Writing' is too long. Write it like {LONG_TEXT}.", "more"],
        "actions": [
            {"pad": n, "label": "Fourteen signs", "text": LONG_TEXT, "armed": n == 9} for n in range(9, 17)
        ],
        "armed": {"label": "Fourteen signs", "text": LONG_TEXT, "to": "website-with-a-long-name", "window": "GNU screen window 12"},
    }  # fmt: skip
    full = {}
    for name, state in found.items():
        full[f"{name}, full"] = fill(state, in_call=False)
        if not state["over"]:  # a call closes the views
            full[f"{name}, in a call"] = fill(state, in_call=True)
    return found | full


# What is wrong with the page as it is drawn now. Texts that end in "…" by design are left out.
LOOK = """(() => {
  const wrong = [], page = document.documentElement, main = document.querySelector("main");
  const footer = document.querySelector("footer"), giveWay = ["claude-rest"];
  if (page.scrollHeight > innerHeight || page.scrollWidth > innerWidth) wrong.push("the page scrolls");
  const inside = (e, box, where) => {
    const r = e.getBoundingClientRect();
    if (r.top < box.top - 1 || r.left < box.left - 1 || r.bottom > box.bottom + 1 || r.right > box.right + 1)
      wrong.push(`${e.id || e.className.baseVal || e.className || e.tagName} is outside ${where}`);
  };
  let smallest = 99, count = 0;
  for (const e of document.querySelectorAll("body *")) {
    if (!e.checkVisibility() || e.closest(giveWay.map((id) => `#${id}`).join())) continue;
    inside(e, { top: 0, left: 0, bottom: innerHeight, right: innerWidth }, "the window");
    if (footer && main.contains(e) && e !== main) inside(e, main.getBoundingClientRect(), "its part");
    const mayCut = e.id === "chord" || getComputedStyle(e).overflow !== "visible";
    if (mayCut && e.scrollWidth > e.clientWidth + 1) wrong.push(`${e.id || e.className || e.textContent} is cut off`);
    const card = e.closest(".pad, #choices li, .code-actions li, .lesson-chords li, .tracks li, .parts li");
    if (card) inside(e, card.getBoundingClientRect(), "its card");
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim())) continue;
    count += 1;
    const drawn = e.ownerSVGElement ? e.getScreenCTM().a : e.currentCSSZoom;
    smallest = Math.min(smallest, parseFloat(getComputedStyle(e).fontSize) * drawn);
  }
  return { wrong: [...new Set(wrong)], smallest, texts: count };
})()"""


@pytest.fixture
async def look(tmp_path, unused_tcp_port):
    """Opens a page. Returns its tab and what sets the inside of the window."""
    command = chrome_command(tmp_path)
    if not command:
        pytest.skip("Chrome is not installed")
    chrome = await started_chrome(command, tmp_path)
    display = Display(unused_tcp_port)
    await display.start()

    async def page(path, function):
        target = (await chrome.ask("Target.createTarget", url="about:blank"))["targetId"]
        session = await chrome.ask("Target.attachToTarget", targetId=target, flatten=True)
        tab = Tab(chrome, target, session["sessionId"])
        address = f"http://127.0.0.1:{unused_tcp_port}{path}"
        await chrome.ask("Page.navigate", tab.session, url=address)
        for _ in range(200):
            if (
                await tab.run(f"document.readyState === 'complete' && typeof {function}")
                == "function"
            ):
                break
            await asyncio.sleep(0.05)

        async def size(width, height):
            await chrome.ask(
                "Emulation.setDeviceMetricsOverride", tab.session,
                width=width, height=height, deviceScaleFactor=1, mobile=False,
            )  # fmt: skip
            await tab.run(f"outerWidth = {width}")  # as with a zoom of 100%

        return tab, size

    try:
        yield page
    finally:
        await chrome.stop()
        await display.stop()


@pytest.fixture
async def states(tmp_path, unused_tcp_port_factory):
    songs = tmp_path / "songs.toml"
    songs.write_text(SONGS)
    return scenes(
        Fifthwheel(FakeSound(), None, unused_tcp_port_factory(), data=tmp_path, songs=songs),
        tmp_path,
    )


def drawing(state):
    return f"draw({json.dumps(state)})"


async def test_every_mode_and_view_fits_the_window(look, states):
    tab, size = await look("/", "fit")
    problems = []
    for width, height in SIZES:
        await size(width, height)
        for name, state in states.items():
            await tab.run(drawing(state))
            seen = await tab.run(LOOK)
            assert seen["texts"] > 30, name
            if seen["wrong"] or seen["smallest"] < 10:
                problems.append((width, height, name, seen))
            if (width, height) == (1920, 1080) and name != "call" and "," not in name:
                assert await tab.run("percent") == 100, f"{name} is not as large as it was"
    assert not problems, problems


async def test_the_guitar_page_fits_the_window(look, states):
    tab, size = await look("/guitar", "draw")
    for width, height in SIZES:
        await size(width, height)
        for name in (
            "jam", "jam, full", "jam, in a call",
            "lessons practice", "lessons practice, full", "lessons practice, in a call",
        ):  # fmt: skip
            await tab.run(drawing(states[name]))
            seen = await tab.run(LOOK)
            assert (seen["wrong"], seen["smallest"] > 15) == ([], True), (width, height, name, seen)


async def test_the_size_changes_only_with_the_view_or_the_window(look, states):
    tab, size = await look("/", "fit")
    await size(1920, 940)
    long = states["code, in a call"]
    short = copy.deepcopy(long)
    short["view"]["mistakes"] = []
    await tab.run(drawing(short))
    before = await tab.run("percent")
    await tab.run(drawing(long))
    small = await tab.run("percent")
    assert small < before
    for state in (short, long, short):
        await tab.run(drawing(state))
        assert await tab.run("percent") == small
    await tab.run(drawing(states["menu"]))
    await tab.run(drawing(short))
    assert await tab.run("percent") == before


async def test_a_player_can_still_zoom_in_and_a_small_window_scrolls(look, states):
    tab, size = await look("/", "fit")
    height = "document.documentElement.scrollHeight"
    hidden = (
        "document.querySelector('main').scrollHeight - document.querySelector('main').clientHeight"
    )

    await size(1280, 627)  # a window of 1920x940 at 150%
    await tab.run("outerWidth = 1920")
    await tab.run(drawing(states["jam"]))
    assert await tab.run("percent") == 100
    assert 930 < await tab.run(height) < 950  # so it scrolls
    assert await tab.run(hidden) <= 0

    for width, low in ((1300, 360), (800, 900)):
        await size(width, low)
        await tab.run(drawing(states["jam"]))
        await tab.run("scrollTo(0, 200)")
        await tab.run(drawing(states["jam"]))
        assert await tab.run("scrollY") == 200  # news does not move what the player looks at
        assert await tab.run("percent") == 100
        assert await tab.run(height) > low
        assert await tab.run(hidden) <= 0
