# Fifthwheel

Turns an Arturia MiniLab MkII into a jam and practice instrument, and into a desk
controller for Claude Code sessions and calls.

**Status:** design only. There is nothing to install yet.

![Wheel jam screen: the wheel of fifths, the current chord, a guitar shape and the safe keys](docs/images/jam.png)

- **Jam:** six pads hold the chords that fit the current key, and two turn the wheel of
  fifths. Only pentatonic notes sound on the keys. A shared screen shows the
  guitarist their chord and capo.
- **Dials:** a job in every mode, from turning the wheel to mic level.
- **Code:** each pad shows a Claude Code session: working, needs you, done or error.
  Quick actions send common prompts.
- **Call:** mute, push-to-talk and camera inside Google Meet, through a small Chrome extension.
  Without a call, the pad mutes the system microphone.
- **Mixer:** the second row of dials always controls the mic, speakers and app volumes.
- **Lessons (last stage):** learn popular songs, from one-finger pads to real chords.

The first version runs on a Linux desktop only.

Read the [high-level design](docs/hld.md). More mock-ups: [lesson](docs/images/lesson.png),
[code](docs/images/code.png), [call](docs/images/call.png). Session names and call
content in them are examples.
