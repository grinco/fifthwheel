# Fifthwheel

[![CI](https://github.com/grinco/fifthwheel/actions/workflows/ci.yml/badge.svg)](https://github.com/grinco/fifthwheel/actions/workflows/ci.yml)

**Jam along on your first day, with no wrong notes.** Fifthwheel turns an Arturia MiniLab MkII
into an instrument a beginner can play with a guitarist. Later it will also control calls
and Claude Code sessions from the same pads and dials.

![The Jam screen, playing blues in G: the wheel of fifths, the chord now playing, its guitar and bass shapes, the safe keys and the pads](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/jam.png)

*The real Jam screen, while playing. The pads on the MiniLab light up to match the cards.*

- **One pad, one chord.** Six pads hold the chords of the key and style. A dial turns the wheel of
  fifths to a new key.
- **Six styles.** Folk, rock, blues, country, funk and jazz. Each brings its own chords, safe
  notes and beats.
- **No wrong notes.** Only the safe notes of the key and style make a sound, and the screen shows
  where they are.
- **A screen for the guitarist.** It shows the chord, its shape and where to put the capo. A
  bass player sees the root and fifth.
- **A drummer.** Four beats for each style, a fill and tap tempo.
- **Lessons.** Eight popular songs, from pressing the pad that blinks to playing real chords on the
  keys. The song waits for you.
- **A mixer.** The second row of dials controls your microphone, speakers and app volumes, and
  the page always shows whether the microphone is live, muted or unknown.

**Status:** Jam works and has been played on a real MiniLab, though not yet with a guitarist.
The styles are new, and no player has judged them yet. Nobody has learned a song with Lessons yet.
The mixer is new: the microphone, speakers and Spotify have been tried for real, games, Chrome
and Slack have not.
It runs on a Linux desktop only.

## What comes next

These are mock-ups, and their content is made up. The pads of Call mode are built, but have not
been used in a real call. Code and Lessons are planned.

| Call | Code |
|---|---|
| ![Mock-up of Call mode: a large Muted sign, call buttons and marks from the call](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/call.png) | ![Mock-up of Code mode: one coloured card for each Claude Code session](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/code.png) |
| Mute, push-to-talk and camera in Google Meet, through a small Chrome extension. Without a call, the pad mutes the system microphone | One pad for each Claude Code session: working, needs you, done or error. Quick actions send common prompts |

The [high-level design](https://github.com/grinco/fifthwheel/blob/main/docs/hld.md) has the details.

## Set up

For Linux with PipeWire and an Arturia MiniLab MkII. You need
[uv](https://docs.astral.sh/uv/), which fetches Python 3.12 by itself; newer versions do not work
yet. You also need FluidSynth and `pactl`:

| On | Run |
|---|---|
| Any Linux with [Homebrew](https://brew.sh) | `brew install fluid-synth`. `pactl` comes from your system, in `pulseaudio-utils` |
| Ubuntu | `sudo apt install libfluidsynth3 pulseaudio-utils` |
| Fedora | `sudo dnf install fluidsynth-libs pulseaudio-utils` |

Only the Homebrew way has been played on a real MiniLab.

### From the repository

```sh
git clone https://github.com/grinco/fifthwheel.git
cd fifthwheel
uv run fifthwheel --setup
```

`--setup` downloads the sounds (31 MB) to `~/.local/share/fifthwheel/soundfonts/`, checks them, and
says what else is missing. It never installs system packages. You can run it again at any time.

### As a package

**Not published yet: this does not work today.** Once Fifthwheel is on PyPI:

```sh
uv tool install --python 3.12 fifthwheel
fifthwheel --setup
fifthwheel
```

Every command below then works in any folder, without `uv run`. `uv tool upgrade fifthwheel` gets a
new version. `--python 3.12` is needed: without it uv may take a newer Python, and the installation
fails.

## Play

In the `fifthwheel` folder of the repository:

```sh
uv run fifthwheel
```

Run it on the computer the MiniLab is plugged into, while logged in to its desktop. Then open
<http://127.0.0.1:8765> there. Sound goes to the default output. `Ctrl+C` stops it.

For a guitarist or bass player, open <http://127.0.0.1:8765/guitar> on a second monitor or in a
second window of the same computer. It shows the chord and its shapes, large enough to read from
a distance.

| Control | Does |
|---|---|
| Pads 1-6 | Play a chord, louder when hit harder. Sticky: press again to stop. Hold: let go to stop |
| Pads 7 and 8 | Previous or next style, as shown on their cards |
| Pads 9-12 | Choose a beat |
| Pad 13 | Drum fill, while the beat plays |
| Pad 14 | Start or stop the beat |
| Pad 15 | Tap two or more times to set the tempo |
| Pad 16 | Next instrument for the keys: piano, electric piano, organ, strings, vibraphone, synth lead |
| Tap dial 1 | Switch chords between sticky and hold |
| Hold dial 1 for half a second, press a pad | Choose a mode from the menu: Jam, Lessons, Call or Code |
| Keys | Only the notes that fit the key and style make a sound |
| Dials 1-4 | Wheel, tempo, drum volume, chord volume |
| Dials 5-7 | Key volume, tone, strum speed |
| Dial 8 | Colour: bare, full or seventh chords |
| Dial 9 | Microphone level. Tap it to mute or unmute, in any mode |
| Dials 10-15 | Volume of the speakers, Chrome, Spotify, games, Slack and every other app. [Dials 11-14 can be changed](#choose-the-apps-for-dials-11-14) |
| Dial 16 | Volume of everything Fifthwheel plays: chords, keys and drums together |
| Hold dial 9, press a pad | Mute one channel. Pads 1-8 stand for dials 9-16, so pad 1 is the microphone and pad 2 the speakers |
| In Code: pads 1-8 | Select a Claude Code session and bring its GNU screen window forward |
| In Code: pads 9-16 | Quick actions. Press once to check, again within 3 seconds to send |
| In Code: dials 1 and 5 | Select a session, choose the set of quick actions |
| Touch strips | Never used: bending could turn a safe note into a wrong one |

In Lessons these controls differ:

| Control | Does |
|---|---|
| Pads 1-6 | Play the chords of the song. The one to press blinks |
| Pads 7 and 8 | Previous or next song |
| Pads 9-12 | Choose a step: pads, beat, root or chords |
| Pad 14 | Stop the sound and start the round again |
| Keys | In the last two steps, only the notes to press now make a sound |
| Dials 2-5 | Tempo, and the volume of drums, chords and keys |

Joining a Google Meet call opens Call mode by itself, if you have the Chrome extension. Leaving the
call brings back the mode before, unless you switched modes meanwhile. For half a second after such
a change the pads ignore presses. To choose modes only by hand, put this line at the top of
`~/.config/fifthwheel/config.toml`, above any `[dials...]` section, and start Fifthwheel again:

```toml
auto_call_mode = false
```

In Call mode the pads do this instead. Camera, hand and leave need the
[Chrome extension](https://github.com/grinco/fifthwheel/blob/main/fifthwheel/extension/README.md). `uv run fifthwheel --extension` shows its folder:

| Control | Does |
|---|---|
| Pad 1 | Mute or unmute |
| Pad 2 | Talk while held, if you are muted |
| Pad 3 | Camera: hold for half a second to turn on, press once to turn off |
| Pads 4 and 5 | Raise or lower your hand; leave with two presses within 3 s |
| Pads 6-8 | Mark an action item, a decision or a question, with the time, in `~/.local/share/fifthwheel/marks/` |

The bank button on the MiniLab switches between pads 1-8 and 9-16.

### Start it by itself after login

```sh
uv run fifthwheel --install-service
```

This writes a systemd user service to `~/.config/systemd/user/fifthwheel.service` and switches it
on from your next login. It starts again after a crash, but gives up after 5 starts in a minute.
Run the command again if you move the `fifthwheel` folder or install Fifthwheel another way. It needs a desktop that tells systemd
about the login, as GNOME and KDE do.

| To | Run |
|---|---|
| Start it now, after stopping any other Fifthwheel | `systemctl --user start fifthwheel` |
| Stop it until the next login | `systemctl --user stop fifthwheel` |
| See what it says | `journalctl --user -u fifthwheel` |
| Try again after it gave up | `systemctl --user reset-failed fifthwheel`, then start it |
| Stop it and remove the service | `uv run fifthwheel --remove-service` |

### Choose the apps for dials 11-14

1. Start some sound in the app and run `uv run fifthwheel --apps`. It only looks. It lists every
   app that plays, the dial it is on now, and its names:

   ```
   Dial  Label           Names you can use
   12    Spotify         com.spotify.client, spotify
   15    Others          org.mozilla.firefox, firefox
   ```

2. Write the dials you want to change in `~/.config/fifthwheel/config.toml`:

   ```toml
   [dials.11]
   label = "Firefox"
   apps = ["org.mozilla.firefox", "firefox"]

   [dials.14]
   label = "Games"
   steam_games = true
   ```

3. Start Fifthwheel again. As a service: `systemctl --user restart fifthwheel`.

- `label` is what the page shows, up to 14 letters. `apps` can hold several names, of one app or
  of a group. Capital letters do not matter.
- `steam_games = true` stands for every game started by Steam.
- Dials you leave out keep their usual app. If you gave that app to another dial, as with the
  games above, the old dial (13) shows "Not used".
- If the file has a mistake, Fifthwheel says what is wrong in the terminal, or in the service's log, and uses the usual
  four apps.

## Claude Code sessions

```sh
uv run fifthwheel-hooks
```

This shows what it would add to `~/.claude/settings.json`, asks first and keeps a backup. Claude Code
then tells Fifthwheel when a session works, needs you or is done, but never your prompts or code.
Quick actions need the session to run in GNU screen 5. They refuse when Claude's prompt is not
empty, and its grey suggestions count as text: turn off "Prompt suggestions" in Claude Code's
`/config` to avoid that. Code mode has not been tried with real sessions yet.

## Develop

```sh
uv run tools/test.py   # all tests, in three processes; or plain `uv run pytest`
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

The tests use a fake MiniLab and play nothing aloud. Those for the mixer
start a private audio system, so they cannot change your volumes. Those for the
[Chrome extension](https://github.com/grinco/fifthwheel/blob/main/fifthwheel/extension/README.md) use a headless Chrome with a made-up Meet page. Those for
Code start their own GNU screen sessions with a made-up Claude. Without the sounds, a MIDI system,
PipeWire, Chrome or GNU screen some are skipped, but not in CI.

Changes go through pull requests. The [engineering tenets](https://github.com/grinco/fifthwheel/blob/main/docs/ENGINEERING-TENETS.md) say how
we work.

## Licence

[MIT](https://github.com/grinco/fifthwheel/blob/main/LICENSE). The sounds are a separate download with
[their own licence](https://github.com/mrbumpy409/GeneralUser-GS).
