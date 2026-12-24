# Fifthwheel

Turns an Arturia MiniLab MkII into a jam and practice instrument, and into a desk
controller for Claude Code sessions and calls.

**Status:** Jam works and has been played on a real MiniLab, though not yet in a jam with a
guitarist. Code, Call, Mixer and Lessons below are planned, and so is switching between modes.

![Wheel jam screen: the wheel of fifths, the current chord, a guitar shape and the safe keys](docs/images/jam.png)

- **Jam:** six pads hold the chords that fit the current key, and two turn the wheel of
  fifths. Only pentatonic notes sound on the keys. A shared screen shows the
  guitarist their chord and capo.
- **Dials:** a job in every mode. Jam uses dials 1-8 and 16.
- **Code:** each pad shows a Claude Code session: working, needs you, done or error.
  Quick actions send common prompts.
- **Call:** mute, push-to-talk and camera inside Google Meet, through a small Chrome extension.
  Without a call, the pad mutes the system microphone.
- **Mixer:** the second row of dials always controls the mic, speakers and app volumes.
- **Lessons (last stage):** learn a popular song, from one-finger pads to real chords.

The first version runs on a Linux desktop only.

Read the [high-level design](docs/hld.md). More mock-ups: [lesson](docs/images/lesson.png),
[code](docs/images/code.png), [call](docs/images/call.png). Session names and call
content in them are examples.

## Set up

For Linux with PipeWire. You need [uv](https://docs.astral.sh/uv/) and
[Homebrew](https://brew.sh). uv fetches Python 3.12 by itself; newer versions do not work yet.

```sh
brew install fluid-synth
mkdir -p ~/.local/share/fifthwheel/soundfonts
curl -fL -o ~/.local/share/fifthwheel/soundfonts/GeneralUser-GS.sf2 \
  https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2
```

## Play

```sh
uv run fifthwheel
```

Run it on the computer the MiniLab is plugged into, while logged in to its desktop. Then open
<http://127.0.0.1:8765> there. Sound goes to the default output. `Ctrl+C` stops it.

| Control | Does |
|---|---|
| Pads 1-6 | Play a chord. Press it again to stop |
| Pad 7 | Turn the wheel left, to the key shown on its card |
| Pad 8 | Turn the wheel right |
| Pads 9-12 | Choose a beat |
| Pad 13 | Drum fill, while the beat plays |
| Pad 14 | Start or stop the beat |
| Pad 15 | Tap two or more times to set the tempo |
| Pad 16 | Not used |
| Keys | Only the notes that fit the key make a sound |
| Dials 1-4 | Wheel, tempo, drum volume, chord volume |
| Dials 5-7 | Key volume, tone, strum speed |
| Dial 8 | Colour: bare, full or seventh chords |
| Dial 16 | Fifthwheel's overall volume |
| Dials 9-15 | Not used yet |
| Touch strips | Never used: bending could turn a safe note into a wrong one |

The bank button on the MiniLab switches between pads 1-8 and 9-16.

## Develop

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

The tests use a fake MiniLab and play nothing aloud. Without the sounds or a MIDI system some
are skipped, but not in CI.

Changes go through pull requests. The [engineering tenets](docs/ENGINEERING-TENETS.md) say how
we work.
