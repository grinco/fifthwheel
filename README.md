# Fifthwheel

[![CI](https://github.com/grinco/fifthwheel/actions/workflows/ci.yml/badge.svg)](https://github.com/grinco/fifthwheel/actions/workflows/ci.yml)

**Jam along on your first day, with no wrong notes.** Fifthwheel turns an Arturia MiniLab MkII
into an instrument a beginner can play with a guitarist. The same pads and dials also control
volumes, calls and Claude Code sessions.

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
- **A drummer and a bass player.** Four beats for each style, each in a simple and a busier version. The bass follows
  your chords.
- **Lessons.** Eighteen popular songs, from pressing the pad that blinks to playing real chords on
  the keys. A counter shows when to play, and Listen plays the round to you first. You can
  [add your own songs](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#add-your-own-songs).
- **Recording.** Save what you play as a sound file, to listen to later or to open in GarageBand. Only Fifthwheel's own
  sound is in it, and your voice if you sang in Tracks.
- **A mixer.** The second row of dials controls your microphone, speakers and app volumes, and
  the page always shows whether the microphone is live, muted or unknown.

## New: build a whole song

| Tracks | A whole song |
|---|---|
| ![Tracks: drums, bass and repeating chords play, and a second layer of a loop of two bars is being recorded](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/tracks.png) | ![Tracks while a whole song plays: seven boxes for its parts, two done, the chorus now, and the next verse after it](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/song.png) |
| Play a tune on the keys, and it comes round again in time with the drums. Put up to eight layers over each other | One pad goes from the verse to the chorus and back. Hold it, and a backing track plays from start to end |

| Your voice | Effects |
|---|---|
| ![Tracks while the player sings: the page says Recording your voice, and drums, bass, chords and a loop play](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/voice.png) | ![The equaliser: eight bands with their curve, and More bass is chosen](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/equaliser.png) |
| Sing with headphones on. Fifthwheel pulls each note into tune and plays it round after round. On Linux only | Reverb and echo for what you play. On Linux also an equaliser for all that you hear |

- **Chords that repeat.** Play a few chords in time with the drums, and they go round by themselves. Or let Fifthwheel choose them. Both hands are then free for a melody.
- **Tap Shift for the menu,** then press a pad: another mode, Tracks, the bass, a recording or the effects.
- **Tap Shift twice to stop everything** that Fifthwheel plays.
- **The page fits its window,** also with a taskbar and window borders on a 1080p screen.

**Start here:** [try the new things](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#try-the-new-things), ten short steps at the MiniLab.

**Status:** Jam works and has been played on a real MiniLab, though not yet with a guitarist.
The styles, their drums, the bass, the repeating chords, the loop, the verse and chorus, the voice, the effects and the recordings are new. They were tested in software, and no player has judged their sound yet. Nobody has learned a song with Lessons yet.
The mixer is new: the microphone, speakers and Spotify have been tried for real, games, Chrome
and Slack have not.
It runs on a Linux desktop. [On a Mac](#on-a-mac) not everything works, and nobody has tried
it with a real MiniLab yet.

## More than jamming

These are the real screens, with made-up sessions and meetings.

| Call | Code |
|---|---|
| ![Call mode: a large Muted sign, the sound devices, the time to the next meeting and a meeting timer](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/call.png) | ![Code mode: one coloured card for each Claude Code session, quick actions and a focus timer](https://raw.githubusercontent.com/grinco/fifthwheel/main/docs/images/code.png) |
| Mute, push-to-talk and camera in Google Meet and Slack huddles, through a small Chrome extension. Without a call, the pad mutes the system microphone. The camera, raise hand and Leave have worked in a real Meet call, and a huddle has not been tried | One pad for each Claude Code session: working, needs you, done or error. Quick actions send common prompts. Not tried with real sessions yet |

| Also | What it does |
|---|---|
| Headset or speakers | In Call mode, dial 1 moves the sound to another device, also during a call |
| [Meeting timer](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#call) | How long the call has lasted, and a warning before its planned end |
| Quiet during calls | Spotify and games go down in a call in Google Meet or Slack and come back after it |
| [Next meeting](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#the-next-meeting) | The minutes until it starts, and a pad that opens its page. Off until you give it your calendar's address |
| [Focus timer](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#focus-timer) | Minutes of work and then a break, with two soft notes |
| [A sound when Claude needs you](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#the-sound-when-claude-needs-you) | One soft note after a session has waited 5 seconds for an answer, but not while you play in Jam or Lessons, nor in a call in Google Meet or Slack if you have the extension |
| [Your own prompts](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#add-your-own-prompts) | More sets of quick actions, from a text file |

These are new. They were tested with made-up devices, apps, calls, calendars and sessions, and nobody has
used them for real yet.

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

Only the Homebrew way has been played on a real MiniLab. Two things need newer versions, and all else works without them: the equaliser
needs PipeWire 1.4 and WirePlumber 0.5, and [music at its own sample rate](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#music-at-its-own-sample-rate) needs PipeWire 1.6.
`pactl info` shows the version of PipeWire.

### On a Mac

Jam, Lessons, and the microphone and speakers work. This was only tested on GitHub's Mac, which has macOS 26 and an Apple chip, with
a made-up MiniLab and nobody listening.

1. Install [Homebrew](https://brew.sh): open the Terminal app and paste the command from its page.
2. In Terminal, run `brew install uv fluid-synth`.
3. Go on with [the repository](#from-the-repository) below. macOS may ask to install its command
   line tools for `git`: say yes.

Quit GarageBand while you use Fifthwheel. It hears the MiniLab too, so you would hear both.

| Does not work on a Mac | What you see |
|---|---|
| Dials 11-15: the volumes of single apps | "Not on a Mac" |
| The equaliser, and singing in tune | Pads 1, 2, 5 and 6 of Effects are dark, and so is pad 13 of Tracks. Reverb and echo work |
| Dial 1 in Call: another sound device | The page says that it is not available |
| Music and games go down during a call | Nothing. They stay as loud as they are |
| Muting a microphone that macOS itself cannot mute, such as some USB ones | "Unknown". Mute it in the call |
| Showing a session's window and sending prompts in Code | The page says that it cannot |
| `--apps` | A sentence in the terminal |
| The tray icon | Nothing. Open the page in your browser |
| The desktop notification about the camera | Only the page warns |

The Chrome extension and the Claude Code hooks need nothing from Linux, but were not tried on a Mac.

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
<http://127.0.0.1:8765> there, or click the wheel in the tray. Sound goes to the default output.
`Ctrl+C` stops it, and so does Quit in the menu of the tray icon.

The [guide](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md) explains every mode with pictures. The least you need to know:

| To | Do this |
|---|---|
| Play | Pads 1-6 are chords. For drums, press the bank button and then the sixth pad, which is pad 14 |
| Switch chords between sticky and hold | Tap dial 1 |
| Switch modes | Tap Shift, let go, then press pad 1 for Jam, 2 for Lessons, 3 for Call or 4 for Code. In Jam, pad 1 opens [Tracks](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#tracks-build-a-song-in-layers), and once more goes back |
| Stop everything | Tap Shift twice |
| Mute the microphone | Tap dial 9 |

### The tray icon and the window

While Fifthwheel runs, a small wheel is in the tray. A click on it opens the page in a window of its
own, without tabs or an address bar, if you have Chrome or Chromium. Otherwise the page opens in
your browser. A right click has Open and Quit. KDE has a tray; GNOME needs the
[AppIndicator extension](https://extensions.gnome.org/extension/615/appindicator-support/).
Without a tray everything else works the same. You can also
[install the page as an app](https://github.com/grinco/fifthwheel/blob/main/docs/GUIDE.md#the-page-as-an-app).
Not tried on a real desktop yet.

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
| Stop it until the next login | `systemctl --user stop fifthwheel`, or Quit in the tray |
| See what it says | `journalctl --user -u fifthwheel` |
| Try again after it gave up | `systemctl --user reset-failed fifthwheel`, then start it |
| Stop it and remove the service | `uv run fifthwheel --remove-service` |

**On a Mac** the same command writes a launchd agent to `~/Library/LaunchAgents`. It also starts again
after a crash, but never gives up. Run the command again if you move the folder, and then the two
commands that it shows. This was only tried on GitHub's Mac.

| To | Run |
|---|---|
| Start it now, the first time | The command that `--install-service` shows |
| Start it again after a stop | `launchctl kickstart gui/$UID/io.github.grinco.fifthwheel` |
| Stop it until the next login | `launchctl kill INT gui/$UID/io.github.grinco.fifthwheel` |
| See what it says | `cat ~/Library/Logs/fifthwheel.log` |
| Stop it and remove the agent | `uv run fifthwheel --remove-service` |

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
Quick actions need the session to run in tmux or GNU screen 5. They refuse when Claude's prompt is not
empty, and its grey suggestions count as text: turn off "Prompt suggestions" in Claude Code's
`/config` to avoid that. Code mode has not been tried with real sessions yet.

## Develop

```sh
uv run tools/test.py   # all tests, in five processes; or plain `uv run pytest`
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

After a change to `fifthwheel/static/icon.svg`, `uv run tools/icons.py` draws the other icons again.

The tests use a fake MiniLab and play nothing aloud. Those for the tray icon use a private D-Bus. Those for the mixer
start a private audio system, so they cannot change your volumes. Those for the
[Chrome extension](https://github.com/grinco/fifthwheel/blob/main/fifthwheel/extension/README.md) use a headless Chrome with made-up Meet and Slack pages. Those for
Code start their own GNU screen and tmux sessions with a made-up Claude. Without the sounds, a MIDI system,
PipeWire, WirePlumber, Chrome, `dbus-daemon`, GNU screen or tmux some are skipped, but not in CI. On a Mac, run
the files that the `mac` job in [ci.yml](https://github.com/grinco/fifthwheel/blob/main/.github/workflows/ci.yml) names.

Changes go through pull requests. The [engineering tenets](https://github.com/grinco/fifthwheel/blob/main/docs/ENGINEERING-TENETS.md) say how
we work.

## Licence

[MIT](https://github.com/grinco/fifthwheel/blob/main/LICENSE). The sounds are a separate download with
[their own licence](https://github.com/mrbumpy409/GeneralUser-GS).
