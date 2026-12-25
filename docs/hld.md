# Fifthwheel: high-level design

Status: all stages of section 8 are built. The player has played the first version of Jam on the real MiniLab,
and tried the mixer and mute on the real microphone and speakers. All else was tested in software only, and nobody has judged its
sound: the styles, beats, bass, repeated chords, Tracks, the effects and the voice. A real jam with a
guitarist has not happened yet. Reviews are in section 10.

Fifthwheel turns an Arturia MiniLab MkII into a jam instrument for a beginner and a desk
controller for Claude Code sessions and calls. This version runs on one Linux desktop, plus a
small Chrome extension for calls. On a Mac some of it is missing (section 2).
It replaces an earlier, larger
[design](https://github.com/grinco/fifthwheel/blob/f4f1845/docs/design.md), which remains
useful for detail but is no longer the plan.

## 1. Goals

1. A beginner and a guitarist can jam within a minute of starting, with no wrong notes on
   the keys, in the style that fits: folk, rock, blues, country, funk or jazz. An acoustic,
   electric or bass player sees on the screen what to play.
2. A glance at the pads shows which Claude Code sessions are working, waiting or done.
3. One pad mutes you and one turns the camera on or off, in the call itself when it runs in
   Chrome. The page shows both states in every mode for as long as a call lasts.
4. The second row of dials always controls volumes: microphone, speakers and single apps.
5. Every pad light matches its card on the screen, and the dials are useful in every mode.
6. A stray touch never does harm.

**Not in this version:** volumes of single apps on a Mac, SSH, call apps other than Google Meet and
Slack in Chrome, desktop call apps, recording anything but Fifthwheel's own sound. The one exception is a voice that the player chose to record (section 4.4). See section 9.

## 2. Shape

One Python program does everything. A browser page shows what it is doing.

```
MiniLab  <── MIDI ──>  Fifthwheel  ── notes ──>  FluidSynth ──> PipeWire ──> sound card
                         │  ^  │
        display page <───┘  │  └──> pactl (mute, volumes), GNU screen or tmux (quick actions)
                            │
        Claude Code hooks (HTTP), Chrome extension (WebSocket) ── Google Meet, Slack huddle
```

| Part | Job |
|---|---|
| Device | Finds the MiniLab, reads pads, keys and dials, sets pad lights, reconnects |
| Modes | Decides what each control does now. Pure logic: events in, commands out |
| Music | Styles, chords, safe notes, and guitar and bass shapes. Pure logic |
| Sound | FluidSynth as a library in the same process. Its own sequencer plays the beat |
| Recorder | Writes what Jam plays to a sound file (section 4.2) |
| Sessions | Turns hook events into one state per Claude session |
| Desktop | Reads and sets system mute and volumes; types quick actions into GNU screen or tmux |
| Calls | Talks to the extension, and falls back to system mute when no call can be controlled |
| Next meeting | Reads the player's calendar, if asked to, and opens a meeting's link (section 6.6) |
| Display | Serves two local pages, the main one and `/guitar`, and pushes state to them |
| Tablet | Serves the music part of both to the home network, if the player turns it on (section 7) |
| Tray | On Linux, an icon in the tray that opens the page in its own window and can quit |

- **The page only displays.** It has no buttons and accepts no commands, so everything is
  done on the MiniLab and works with the page closed. The separate clickable mock-ups are
  demos; the real page has no buttons.
- **One state object** per pad holds colour, on or off, blinking and label. Both the light
  and the card are drawn from it, so they cannot disagree by design.
- **The page can be installed as an app,** because it has a web app manifest and icons. Chrome and
  Safari need no service worker for that. An offline page would be of no use, so there is none.
- **The page fits its window without scrolling** (`static/fit.js`), at every size from 1100 px wide. First
  the style sheets save room in a lower window. If something still does not fit, the script makes the whole
  page smaller with CSS `zoom`, in steps of 1%, so a new view or a longer text needs no rule of its own.
  - It looks after each change of the page and of the window, before anything is painted. The page becomes
    smaller at once. It becomes larger again only with another view, extra line or window, so it does not
    jump with every line of text.
  - Below 60% the texts would be too small to read, so there it scrolls, as it does in a narrower window.
  - The browser's own zoom still works. Above 100%, which the script sees from the window's outer and inner
    width, the page may be higher than the window by as much, and scrolls.
  - `tests/test_fit.py` opens every mode and view with its fullest content in Chrome, from 1280x720 to
    1920x1080. A new view adds its fullest content there. The smallest text was 10.7 px, at 1280x720 with all
    extra lines at once, and 13 px from 1920x900 on.
  - The header takes a second line when it must. Only the line about what Claude does, without its news, ends
    in "…" when there is no room.
- **The tray icon belongs to the running program** (`tray.py`), so it is there exactly while
  Fifthwheel runs, with or without the service. It is a StatusNotifierItem with a menu, over D-Bus.
  It asks for its place at the start and each time a tray appears, so a panel that starts later or
  again gets it too. It runs in a task of its own: without D-Bus or a tray, one line in the log is
  all that happens. The tooltip says whether the MiniLab is connected. It leaves out the
  microphone, which the page shows. GTK or Qt would bring a second loop and a large library, so it
  uses `dbus-fast`, a small asyncio library without dependencies of its own, on Linux only.
- **The window** (`window.py`) is Chrome's or Chromium's app window, `--app=http://127.0.0.1:<port>/`,
  natively installed or from flatpak, else a tab in the default browser. Every click opens a new
  window; it does not look for an open one. `systemd-run` starts the browser as a service of its
  own. Otherwise it would be a part of Fifthwheel's service, and stopping that would close the
  whole browser. The desktop's display settings then come from systemd, as for other apps. This
  needs systemd 250; without `systemd-run` the browser is started directly.
- **Quit in the menu** is the same normal stop as `Ctrl+C`. systemd starts the service again only
  after a failure, so it stays off until the next login.
- **It can run as a systemd user service** in the desktop session. `fifthwheel --install-service`
  writes and enables it, only when the player asks, and `--remove-service` undoes that. It starts
  after PipeWire and ends with the session. After a crash it starts again 3 s later, and gives up
  after 5 starts in a minute. The mute safety of push-to-talk (section 6.2) will add its stop step
  to it. Without the service, Fifthwheel is started in a terminal.
- **Installing.** Python packages come from uv. FluidSynth comes from Homebrew, which is used first,
  or from the system. `fifthwheel --setup` downloads the sounds, GeneralUser GS, from a pinned
  address, and puts them in place only if their SHA-256 is right. It names what else is missing but
  never installs system packages. Without the sounds or FluidSynth, a start ends with one sentence
  that names this command.
- **On a Mac** the same command starts Jam and Lessons, and Linux comes first. FluidSynth, from
  Homebrew, plays through CoreAudio, and the MiniLab is found through CoreMIDI by the same name.
  What needs Linux is off: the volumes of single apps, the camera notification, `--apps`, and showing windows and sending prompts in Code (`/proc`).
  - The page and the terminal say so in one sentence.
  - The microphone and the speakers go through CoreAudio (`coreaudio.py`, with `ctypes`), and
    `audio_mac.py` gives them the methods that `audio.py` has on Linux. A device is known by its UID,
    which stays the same after a restart, because the push-to-talk marker stores it. It looks for
    changes every 0.3 s. As on Linux, the default microphone and every other one in use count.
  - A microphone without a mute of its own is "unknown" and never "muted". Volume 0 would be no mute,
    because on many microphones that is only the lowest gain. Speakers without one do get volume 0.
  - `--install-service` writes a launchd agent (`service_mac.py`). launchd starts Fifthwheel again
    after a crash, at once if it ran for 10 s, and leaves it off after Quit. It never gives up, and
    has no step after a stop as systemd has.
  - `system.MAC` is the switch for all of this, except the tray icon, which asks for
    Linux.
  - CoreAudio asks for 512 or more samples at once. FluidSynth gives no sound at all if its
    `audio.period-size` times `audio.periods` is less, so the small values for PipeWire are not used.
    Seen on GitHub's Mac: with 256 its clock stood still, with 1024 and 4096 it ran.
  - CI starts it on GitHub's macOS machine with a made-up MiniLab. Nobody has tried it with a real
    MiniLab on a Mac, listened to it or measured its delay.
- **The aim for the Mac** is the same experience as on Linux, because the player moves the MiniLab
  between the two. Nothing is sent from one computer to the other. Linux comes first, so these parts
  wait. Each issue says what was seen to work on GitHub's Mac and what is left:
  - **Menu bar ([#77](https://github.com/grinco/fifthwheel/issues/77)).** AppKit wants the main
    thread, which asyncio has. So the icon is a small program of its own, joined by pipes, and it
    ends when they close. On GitHub's Mac a click could not open the page in Chrome's window yet.
  - **Code ([#78](https://github.com/grinco/fifthwheel/issues/78)).** The facts about a process come
    from `proc_pidinfo` in place of `/proc`. Every check before typing stays as strict. Apple's own GNU
    screen is too old to check the prompt, so with it Code may only show the window.
  - **Camera notification ([#80](https://github.com/grinco/fifthwheel/issues/80)),** with
    `osascript`. That notification has no button to dismiss it.
  - **Single apps ([#79](https://github.com/grinco/fifthwheel/issues/79)).** Only Spotify, through its
    own AppleScript volume, with volume 0 as mute. macOS has no volume per app, and taking over an
    app's sound needs a native helper and the permission to record the system's sound.
- **What the player set is remembered** (`memory.py`) in `~/.local/share/fifthwheel/settings.json`:
  - Jam: key, style, beat and its version, instrument, sticky or held chords, bass on or off, and dials 2-8 and 16.
  - Lessons: the song, the step, a tempo of the player's own, and the steps that are done.
  - Call: how many minutes before the end the meeting timer warns, not the length of a call.
  - Focus timer: the two lengths. Never that it counts, so nothing starts by itself.
  - Code: the volume of its sound and the brightness of the page.
  - Tracks: the volumes of the bass, the loop and the voice.
  - Effects (section 4.5): which are on and their settings. With section 4.4 also the choice of notes and the correction for the start of a take. Never the input.
  - Not remembered: that anything played or was recorded, the loop, a take, the mode, any mute, and the microphone, calls, other apps
    and Claude sessions. A start is silent and opens Jam.
  - A song goes by title and artist, in small letters, so the list may change. Steps done stay in the file even when
    their song is gone, because it may come back.
  - A volume below 20% starts at 20%, so that nobody starts in silence without knowing why.
    The sound of Code follows this too, but when the player turned it off, it stays off.
  - The dials do not jump: only the value is kept, and the first move of a dial tells where it is.
  - Every 2 s the app compares the settings with the last look, and writes when they changed and
    then stayed the same. A normal stop writes too. A crash loses the last seconds. A write that fails is tried again. The write is in a
    thread, to a second file that is then renamed.
  - Each value is checked by itself. A wrong one is left out, with one line in the log for the whole
    file, and a file that cannot be read is a first start.
- **The package** holds the program, its page and the Chrome extension, so that the extension always
  fits the program. Publishing a GitHub release sends it to PyPI (`publish.yml`), with no stored
  password. Nothing has been published yet.

### Why Python

Speed is not the deciding factor. FluidSynth, a C library, makes the sound and keeps the
beat; Python only passes on key presses. The rest is glue between MIDI, PipeWire, HTTP and a
terminal, which is short in Python and quick to change while the feel is being tuned.

| Option | For | Against |
|---|---|---|
| **Python** | Maintained MIDI and FluidSynth libraries, tested on this machine; no build step | Needs uv and a pinned version; type errors show up late |
| TypeScript | One language with the page and the extension | Native MIDI and synth add-ons are less proven here |
| Go | One file to install; good for long-running services | MIDI and FluidSynth need C bindings and a compiler setup |
| Rust | Best timing guarantees; one file | Slowest to change, for timing this app does not need |

Checked on 2026-12-24: with Python 3.12, `python-rtmidi` and `pyfluidsynth` install and
FluidSynth renders a chord and a drum hit. On 3.13 `python-rtmidi` has to be compiled and
failed, so the version is pinned to 3.12. Looked at again on 2026-12-25: `python-rtmidi` 1.5.8 has
ready-made builds for 3.8 to 3.12 only. On 3.13 and 3.14 it needs a compiler and the ALSA headers.
The tests that open no MIDI port also pass on 3.11, but uv fetches 3.12 anyway. `uv tool install`
ignores the upper limit and takes the newest Python, so it needs `--python 3.12`.
Type hints are checked in tests.

The extension and the page are plain JavaScript, which needs no build step. If stage 0 shows
Python adds noticeable delay, only the Device and Sound parts would be rewritten.

## 3. Modes

**Tap Shift** and the menu opens when the key is let go, however long it was down. Or hold the click on
dial 1 for half a second without turning it, and it opens while the dial is still held. All 16 pads and the page then show the menu: pad 1 is the first mode, pad 2
the next, and pads 9-16 repeat them, so the bank does not matter. The current mode is white, the
others blue and the rest dark. From Jam, pads 5, 6 and 7 are there too: the bass, repeating the chords (section 4) and
a recording (section 4.2), and pad 1 opens the view Tracks. All of these stay in Jam; section 3.1 has the whole table. Press a pad
to choose. The menu closes when something is chosen, or by itself: 2 s after dial 1 opened it, and 5 s after
Shift did, because the hand moves from Shift to the pads.

**Shift again, while the menu is open, stops everything** at the press and closes the menu, however it was opened. Tested in
software only.

- **What stops:** the beat, chords, also sticky and repeated ones, the loop, the keys, their echo and a round of Lessons. The loop
  keeps its layers, as when the beat stops, and the view stays open.
- **What goes on:** a recording, the focus timer, a prompt that is armed or being typed, and calls. No mute and no volume changes. In Call there is nothing to
  stop, so the menu only closes.
- **One method for each mode does it,** `stop_playing`. Whatever is added to a mode and can sound must end there. `stop`, for a
  change of the mode, calls it too.
- **No pad while Shift is down.** The MiniLab then uses its pads and keys itself (section 8), so the page always says "tap Shift, then" the pad.
- **At the press of Shift every pad that is held counts as let go,** because the MiniLab may not send the real release while
  Shift is down. So push-to-talk ends at once.
- **Nothing opens later** when the MiniLab was lost, or the mode changed, between press and release. A release that never comes leaves
  nothing behind but that the next one opens the menu.
- **While dial 9 is held** the pads are the mixer's, and Shift opens nothing and stops nothing. If dial 9 is let go before Shift, the menu opens as usual. Over a view it opens the same menu
  as over a mode.

- **A tap on dial 1 shorter than half a second belongs to the mode.** In Jam it switches between
  sticky and held chords. Opening the menu never counts as a tap.
- **Opening the menu lets go of every pad held down**, as far as the mode can tell. This ends
  push-to-talk, and a chord in Hold. Sticky chords, the beat and the keys go on.
- **Changing the mode** stops all notes and cancels anything armed. Choosing the current mode
  only closes the menu. The new mode never sees the release of something pressed before it.
- **Losing the MiniLab** closes the menu and stops the current mode.
- **The mixer comes first:** holding dial 9 closes the menu, and pads and page show the mixer.
- **Blinking pads** are on for 0.25 s and off for 0.25 s, the light and the card at the same rate
  but not in step. Every 0.25 s the app also asks the mode for its pads and page again,
  so a mode can change them by time passing. While Lessons counts, it is also asked on every half
  beat (section 4.1).
- **On the page** each mode has its own section and script. The header, dials and pads are shared.
  Dial 16 is there in every mode. The last line, the same in every mode, names the controls that
  nothing else shows: tap Shift, once or twice, tap or hold dial 9, and the bank button. Dial 1 is in the guide.

Jam, Lessons, Call and Code are in the menu. It has been tested with a fake MiniLab, not yet on the real one.

**Joining a call in Meet or Slack opens Call mode**, and leaving it returns to the mode before. Pads
ignore presses for half a second after an automatic change, so a press meant for the old mode
does nothing, not even in a menu that was open. The mixer's pads go on, because they mean the
same in every mode. It has been tested with a made-up extension. In a real Meet call the camera and Leave have worked.

- **Once the user has switched modes during a call**, its end changes nothing.
- **Losing the extension is not the end of the call.** Call mode stays, because the warnings are
  there. When the extension returns and reports no call, the mode before comes back.
- A second call changes nothing. The call ends when none is open.
- **To switch this off**, write `auto_call_mode = false` in `~/.config/fifthwheel/config.toml`, above
  the first `[dials.N]` section. It is on by default, and also after a mistake in its value or in
  the file's syntax.

**During a call, every mode's page keeps a bar at the top with mute and camera state.** Pads
keep the lights of the mode they are in, so outside Call mode the bar is the place to look. It also
says how long the call has lasted, and its warnings include the one before the planned end (section 6.4).

**Music and games go down during a call in Meet or Slack** (`quiet.py`) and come back after it. It is tested
with made-up apps, and tried by hand with the real WirePlumber on a private PipeWire, not yet on a
real call.

- **What:** the apps of the Spotify dial and the games dial, as the player chose them, go to 20% of
  the volume they had. On that scale 20% is 42 dB softer: close to silent.
- **Never touched:** the microphone, every mute, and Chrome and Slack, also when
  the player put one of them on dial 12 or 13. Chromium, Brave and Edge count as Chrome. Other dials
  are left alone, with one exception below.
- **The player's choice wins.** After a turn of the dial or a change in the desktop, the volume stays,
  also after the call and for the app's next sound. Two volumes within 0.3% count as the same.
- **An app that starts to play** goes down after half a second. PipeWire's session manager,
  WirePlumber, gives a new sound the volume it remembers for the app, but a moment late.
- **An app closed during the call** would stay quiet, because WirePlumber remembers the low volume
  (`state-stream.lua` in 0.5.12). So the old volume stays in `~/.local/share/fifthwheel/quiet.json`,
  and the app gets it back when it next plays after the call at just that low volume. Until
  Fifthwheel runs again it stays low.
- WirePlumber's memory goes by kind of sound first ("music", "game"), then by app, and so does the
  file. **The exception:** an app on another dial that gets the low volume that way is turned up again
  after half a second. Chrome and Slack are not, so they would stay low if they shared a kind.
- **A switch of the sound device** in the call changes none of this: a sound keeps its number and its
  volume when it moves. Seen with the real WirePlumber, too.
- **No pumping:** after a call nothing goes up for 15 s, for a page that is loaded again or the next
  call. Without the extension it waits 60 s, because the call may go on.
- **A stop** turns everything up again. **After a crash** the next start waits 15 s for the call to
  show up again, then does so. The file is written before a volume goes down; if that fails, nothing
  goes down.
- **The file cannot surprise:** it holds the old volumes, and one is used only for an app that is now
  at 20% of it. A damaged file is ignored.
- **The page** names the dials that are turned down, above the dials in every mode.
- `quiet_in_calls = false`, written like `auto_call_mode`, turns it off. On a Mac it does nothing.

| Control | Jam | Lessons | Code | Call |
|---|---|---|---|---|
| Pads 1-8 | 6 chords, previous or next style | The song's chords, previous or next song | One Claude session each | Call controls (section 6) |
| Pads 9-16 | 4 beats with 2 versions each, fill, start/stop, tap tempo, next instrument for the keys | 4 steps, pad 13 plays the round, pad 14 stops the sound | Quick actions | Off |
| Keys | Safe notes only | Only the notes to press now | Safe notes only, as in Jam | Silent |
| Dial 1 | Turn the wheel to a new key. Tap: sticky or held chords | Unused | Select session | The device that sound comes out of (section 6.5) |
| Dial 2 | Tempo | Tempo | Focus timer | Planned length of the call (section 6.4) |
| Dial 3 | Volume of the drums and the bass | Drum volume | Focus break length | Minutes before the end to warn |
| Dial 4 | Chord volume | Chord volume | Volume of the "Needs you" sound (section 5.2) | Not used |
| Dial 5 | Keys volume | Keys volume | Quick action set | Unused |
| Dial 6 | Tone | Unused | Keys volume | Unused |
| Dial 7 | Strum speed | Unused | Page brightness (section 5.3) | Not built: page brightness |
| Dial 8 | Bare, full or seventh chords | Unused | Unused | Unused |

**The second row is a mixer, the same in every mode**, in a call or not:

| Dial | Controls |
|---|---|
| 9 | Microphone level. A tap mutes or unmutes, from any mode |
| 10 | Speaker volume |
| 11 | Chrome, including Meet and huddles in Chrome, unless the player chose another app |
| 12 | Spotify, the same |
| 13 | Games, the same |
| 14 | Slack, the same |
| 15 | Every other app |
| 16 | Fifthwheel's own sound (built in stage 1) |

- **Hold dial 9 down and every pad mutes one channel**, in the order of dials 9-16: pad 1 is the
  microphone and pad 8 is Fifthwheel. Pads 9-16 do the same, so the bank does not matter. Green
  is on, red is muted, dark is not playing. Only dials 1 and 9 can be pressed on the MiniLab, so
  the others cannot mute by themselves.
- **The page always says whether the mic is live, muted or unknown.** It says muted only when
  every microphone in use is, as reported by PipeWire. A tap on a muted mic makes it live. A tap
  on a live or unknown one mutes it.
- App dials act on that app's PipeWire streams. When none of an app's streams is running, its
  dial is dim and does nothing.
- **The player can choose the apps of dials 11-14** in `~/.config/fifthwheel/config.toml`, read at
  the start. Each `[dials.N]` section has a label and either a list of app names or
  `steam_games = true`. The label shows on the page and the pads. A dial left out keeps its default,
  but the player's choices come first: a default whose app moved to another dial becomes "Not
  used". Any mistake in these sections or the file's syntax is logged and all four defaults are used. `fifthwheel --apps`
  lists what plays now, its dial and its names, and changes nothing.
- Dial 11 moves every Chrome tab together.
- Games are programs started below Steam's launcher, which Fifthwheel finds from the process
  tree. This was tested with a made-up game, not a real one. A game it misses falls under dial 15.
- The page shows the mixer row in place of the first row while dial 9 is held, and for two
  seconds after a mixer dial moves. Call mode always shows it. It draws dials 2 and 3 beside its timer,
  and what dial 1 does in the list of sound devices.
- Turning a dial never changes mute. Level and mute are separate settings
  in PipeWire. Mic level stops at 5%, so a live light never hides a silent mic.

In Code dial 8 is free, and the page calls it "Not used". The keys there play Jam's safe notes with Jam's
instrument, and dial 6 is the same volume as dial 5 in Jam and Lessons, so there is one volume to
remember. Keys still held end when Code closes.

The focus timer in Code (section 5.1) counts down on the page and marks each end with a soft sound.
The meeting timer in Call never makes a sound (section 6.4).

### 3.1 Views over a mode

Built, with Effects and Tracks. A view opens on top of the current mode and changes only what some controls do. **Opening or
closing one stops nothing:** the beat, the chords, the keys and a recording go on. That is why Tracks and Effects are not modes:
changing the mode stops the music, and nobody can set an effect without hearing it.

The menu, whether a view is open or not. While a call is open, pad 8, and pad 1 in Jam, are dark and say "Not during a call"; all else stays:

| Menu pad | In Jam | In Lessons, Call and Code |
|---|---|---|
| 1 or 9 | Without a view: "Tracks" (section 4.3). With one: "Jam", which closes it | Jam, without a view |
| 2-4 or 10-12 | The other modes | The modes. The pad of the current one closes a view, or only the menu |
| 5 or 13 | "Bass: on" or "Bass: off" (section 4). Pad 10 in Tracks does the same | Dark |
| 6 or 14 | "Repeat" or "Stop repeating", as before (section 4). Pad 11 in Tracks does the same | Dark |
| 7 or 15 | Record, as before | Dark |
| 8 or 16 | Effects (section 4.5) | Effects |

- **Shift, then pad 1, goes back and forth** between Jam and Tracks. The player asked for this, and for bass, repeat and record
  one pad after Shift. The pad of the current mode had nothing useful to do in the menu.
- **While the menu is open, all pads are the menu's,** as in section 3. The pads of the view come back when it closes.
- **Effects also opens in Call mode** when no call is open.
- **Back,** in the menu: the pad of the view says "Back to Jam" while the view is open, and the pad of the current mode does the same.
  The page shows both names at the top, "Jam: Tracks". Only one view is open at a time.
- **The keys, dial 16 and the mixer** never belong to a view. A tap on dial 1, without a turn, still goes to the mode in Tracks, and does
  nothing in Effects. Holding it opens the menu in both. Turning it is a dial like the others: the key in Tracks, a setting in Effects.
- **Opening a view lets go of the pads that are held,** like the menu.
- **Dials never jump.** After a view opens or closes, the first reading of a dial only shows where it is.
- **Changing the mode or losing the MiniLab closes the view.**
- **A call closes it too, and none opens during one.** The menu pad is dark then. So the call pads are always where they
  belong, the modes stay one menu away, and push-to-talk cannot get stuck behind a view.
- A start opens Jam without a view.

## 4. Jam

- **Styles:** pads 7 and 8 pick one of six. A style sets the chords on pads 1-6, the notes that
  sound, the beats on pads 9-12 and the shapes the guitarist sees. Dial 1 moves home.

  | Style | Notes that sound, in C | Pads 1-6, in C | Guitar shapes |
  |---|---|---|---|
  | Folk | C D E G A | F C G Dm Am Em | Open, with a capo |
  | Rock | C E♭ F G B♭ | F5 C5 G5 B♭5 E♭5 A♭5 | Power chords |
  | Blues | C E♭ F G♭ G B♭ | F7 C7 G7 Cm7 Fm7 A♭7 | Movable sevenths |
  | Country | C D E♭ E G A | F C G7 D7 Am C7 | Open, with a capo |
  | Funk | C E♭ F G B♭ | F9 Cm7 Gm7 Dm7 E♭maj7 B♭ | Movable sevenths and ninths |
  | Jazz | C D E G A | Dm7 G7 Cmaj7 Am7 Fmaj7 Em7 | Movable sevenths |

  Jazz has no pentatonic scale of its own, so it uses the major one. Two notes are
  there to pass through and sound tense when held: G♭ in Blues and E♭ in Country.
- **Bass:** every style shows the root and fifth of the chord on four strings.
- **Where the styles come from:** [borrowed chords in rock](https://en.wikipedia.org/wiki/Borrowed_chord),
  [blues scales](https://www.musicradar.com/how-to/12-bar-blues-guitar-lesson),
  [the II7 chord in country](https://dummies.com/article/basics-of-secondary-dominants-on-the-guitar-155177),
  [funk chords](https://www.premierguitar.com/rhythm-rules-atypical-funk) and
  [root and fifth on bass](https://www.elixirstrings.com/node/3286). Minor blues (pads 4-6 in
  Blues) and the order of the pads are our own choice. No player has judged the styles yet.
- **Chords have two modes.** Sticky: a chord rings until the next one, and pressing the same pad
  again stops it. Hold: it sounds only while its pad is held. A tap on dial 1 switches between
  them, and the line at the bottom of the Jam panel says which is on. The first start is sticky.
- **The keys play one of six instruments:** piano, electric piano, organ, strings, vibraphone or
  synth lead. Pad 16 steps to the next and shows the current one. The first start is piano, and a
  style does not change it. A key held during the change keeps its old sound until let go. The
  chords keep their own sound. Rendered offline and weighted for the ear, the six are within
  2.7 dB of each other; the vibraphone was 3 dB above the piano, so its hits are softened. The
  top volume of everything went down 1.2 dB, because organ and vibraphone could clip with every
  volume at full. No player has judged the instruments yet.
- **Chord sound:** an electric piano gives the attack and a warm pad holds the note, because
  piano sounds fade within seconds. Harder hits are louder. In 281 hits on the real pads half
  read 15 or less out of 127 and the hardest 107, so soft hits are raised.
- **Chords can repeat by themselves,** so that both hands are free for the keys (`repeat.py`). Tested in
  software only.
  - **The control** is pad 6 or 14 in the menu, while Jam is the current mode, and pad 11 of Tracks: "Repeat" in cyan,
    then "Stop repeating" in white. It never stops the music.
  - **What repeats** is what was played over the beat, each chord on its nearest beat, in whole bars from
    the bar of the first chord. When the last bars are the same round twice, of 1, 2, 4, 8 or 12 bars,
    it is one of them, so an early mistake drops out. A round that has begun again also counts once.
    One chord alone is no such round, because the last chord often lasts for some bars.
  - **The end of a round** played once: its last chord lasts as long as the one before it, or longer if
    that makes 1, 2, 4, 8, 12 or 16 bars and they have passed. So the time to open the menu adds nothing. At most the
    last 16 bars count. Gaps are not kept: each chord rings until the next.
  - **With no chords yet, or no beat,** it plays the ready-made round of the style below, from the next bar,
    and starts the beat if needed. After a stop, "Repeat" goes on with the same round until the beat stops. One new chord
    does not replace it, two different ones do.
  - **It ends** with pad 6 in the menu, a chord pad, the end of the beat, another mode, a lost MiniLab or a normal stop. A chord pad then does what it always does, so with sticky chords the pad
    of the ringing chord stops it. Pad 6 leaves a sticky chord ringing and ends a held one. Pad 14 ends the chord too, or it would
    drone on. Repeating is never remembered.
  - **The round is kept as pad numbers.** The wheel and dials 7 and 8 count from the next chord. On a
    change of style, a ready-made round becomes that of the new style, from the next bar. The player's
    own round keeps its pads. Every chord has the same medium loudness.
  - **Lights, page and `/guitar`** show each chord as if its pad had been pressed, and both pages say
    "Chords repeat. Next: C7".
  - **Timing:** the drums ask for the chord of each beat when they plan that beat, up to 150 ms ahead, and
    FluidSynth's sequencer starts both at the same millisecond. A turn of the wheel in between
    asks again. Measured without a sound card over 31 or more chords: 0 ms between kick and chord, also when the tempo jumps
    between 60, 160 and 90 BPM, and at most 1 ms when the app wakes only every 170 ms. The chord's own
    sound takes some 20 ms to swell, as it does when played by hand. A chord missed in a longer
    stall starts as soon as the app is back. At fast tempos a slow strum is shortened, to end before the next chord is planned.

  | Style | Ready-made round, one bar each, in C | Source |
  |---|---|---|
  | Folk | C G Am F | [I V vi IV](https://en.wikipedia.org/wiki/I%E2%80%93V%E2%80%93vi%E2%80%93IV_progression), as in "Wagon Wheel" |
  | Rock | C5 B♭5 F5 F5 | [I ♭VII IV](https://fretjam.com/mixolydian-mode-guitar.html), as in "Sweet Home Alabama" |
  | Blues | C7 C7 C7 C7, F7 F7 C7 C7, G7 F7 C7 G7 | [Twelve-bar blues](https://en.wikipedia.org/wiki/Twelve-bar_blues), with the V in the last bar |
  | Country | C F C G7 | [I IV I V](https://guitarlobby.com/country-chord-progressions) |
  | Funk | Cm7 F9 | [i7 to IV](https://guitarworld.com/uncategorized/string-theory-jimmy-brown-effective-tactics-soloing-over-repeating-two-chord-vamp), one bar each. The ninth is ours |
  | Jazz | Dm7 G7 Cmaj7 Cmaj7 | [ii V I](https://en.wikipedia.org/wiki/Ii%E2%80%93V%E2%80%93I_progression) |

  Only the sources for Blues and Funk give the bars. The other lengths are our own choice.
- **A bass line can go with the beat** (`bass.py`). Tested in software only: no player has judged the feel.
  - **The control** is pad 5 or 13 in the menu, while Jam is the current mode, and pad 10 of Tracks (section 4.3): "Bass: off" in cyan,
    "Bass: on" in white. At the first start it is off, so that Jam sounds as before until the player asks, and a real
    bass player has room. The choice is remembered like sticky or held chords, because it plays nothing by itself.
  - **It plays** while the beat and a chord do, whether the player pressed the chord or Repeat plays it. It ends with
    either, so also with a held chord that is let go.
  - **Written as grids,** like the drums: one line for each version of each beat, one letter for each step. The
    letters are notes of the chord (root, third, fifth, sixth, seventh, octave), so one line fits every chord. They
    come from the chord as it sounds: a power chord, or any chord with dial 8 at "bare", gets no third, and a minor chord
    its own. A chord without a seventh gets the octave in its place.
  - **The sixth** is the one note that is not in the chord. The walk of the blues has it, and only over major chords.
    A minor chord gets its minor seventh there.
  - **A new chord** gets its root at once, together with the chord, wherever that is in the bar. If a beat
    or a note of the line comes within 100 ms, the player was a little early, so the root waits for it.
    The root then sounds until the next note of the line. Repeated chords change on the beat, and so does the bass.
  - **The chord leaves out its own lowest note** while the bass plays. Both are in the same octaves, so
    together they would be muddy, and the bass moves away from the root while the chord does not. That note has two MIDI channels of its
    own, which are silent then. So it is back at once when the bass or the beat stops.
  - **Dial 3, the drums, sets its loudness,** and is labelled "Drums, bass" while it is on. Dial 6 of Tracks makes it louder
    or softer than the drums, from 0 to 200%. At 100%, the first setting, it is as described here. At the most it is as loud as with dial 3 at full. Drums and bass are one
    group: with a guitarist, the player can turn down the chords on dial 4 and keep both. Dial 4 would take the bass away too.
  - **Timing:** the drums and the bass are planned in the same step, for the same millisecond. Measured without a sound card
    in all 48 versions with chords that repeat: 0 ms between the kick and the bass on the first beat of a bar, also when the tempo
    jumps between 60, 160 and 90 BPM. What is planned (up to 150 ms and half a beat ahead) is planned again when the chord changes.
  - **Always one note at a time,** from E1 to E♭3, below the rest of the chord. In Lessons only Practice has a bass.
  - **Loudness:** at the volumes of a first start, the loudest 200 ms of the bass alone have about the same power as those of
    the drums (1 dB less on average) and of the chords (1 dB more). Weighted for the ear they are 7 and 8 dB below, because
    the ear hears low notes less. With every volume at full, the bass
    clipped in 54 of 2304 renders in all 12 keys, and 12 clipped without it, so it is a little softer than the dial says and the top volume of everything went down
    1.1 dB. Measured once with that top volume, before it went down again for the loop, with FluidSynth 2.6.4: none of 4608 renders clips with the bass (every version, all 12 keys, at 60, 92, 120 and
    160 BPM, with a fill, with one chord and with repeating ones), nor any of 4608 without it. The closest is 0.1 dB below.
  - **The page** and `/guitar` say "with bass" in the line about the beat. The shapes for
    a bass player stay: root and fifth fit this line too.

  | Style | Pad 9 | Pad 10 | Pad 11 | Pad 12 |
  |---|---|---|---|---|
  | Folk | Root on 1, fifth on 3 | The same | Root twice, fifth twice | One long root |
  | Rock | Eighths on the root | The same, short | Root on 1 and after 2, as the kick | The eighths of the floor tom |
  | Blues | Walk up 1 3 5 6, and down 8 6 5 3 | Root on 1, fifth on 3 | Quarters: 1 1 5 6 | 1 on the first beat, 3 after the second, 5 on the third |
  | Country | Root on 1, fifth on 3, short | The same, long | The same, in triplets | Long root, fifth just before the next bar |
  | Funk | Root twice, seventh after 3, octave on 4 | Root, then fifth and seventh in beat 4 | Root and octave in eighths | Root on 1 and just before 3 |
  | Jazz | Walking quarters: 1 3 5 3 | Root on 1, fifth on 3 | Root and fifth, each with a short note before it | Root on 1, fifth on 3 |

  The busier versions add notes, mostly where the busier kick has them; the busier shuffle plays each note twice.
  - **Sources:** [root and fifth in country](https://hub.yamaha.com/?p=51101), and
    [on beats 1 and 3, with the fifth below](https://www.notreble.com/?p=21591);
    [eighths on the root in rock](https://www.dummies.com/article/academics-the-arts/music/instruments/bass-guitar/how-to-play-your-bass-guitar-line-straight-or-syncopated-154745/);
    [1 3 5 6 for the blues, with the minor seventh in minor](https://www.notreble.com/?p=21052);
    [1 3 5 6 5 for the blues rumba, first note a dotted quarter](https://www.notreble.com/buzz/2011/11/11/more-blues-feels-rumbas-funky-blues-and-rock-n-roll/);
    [the one in funk](https://musicradar.com/tuition/bass/the-basics-of-funk-bass-595034);
    [octaves in disco](https://insounder.org/bass-around-world-5-disco-fun);
    [walking quarters, root first and then chord notes](https://www.learnjazzstandards.com/?p=41641);
    [bossa nova](https://www.talkingbass.net/bossa-nova-bass-lines-beginners/).
  - **Our own choice:** folk as country, the slow 12/8, the Texas shuffle, the half shuffle, the ballads, all of rock but the
    eighths, the exact notes in funk, every busier version, and the equal strength of all notes. The jazz source
    leads into the next chord on beat 4. Ours does not, because nobody knows which chord the player presses next.
- **Voicing:** a bass root plus the inversion closest to the last chord.
- **Lights:** majors yellow, home magenta, minors cyan, style pads blue, the ringing chord
  white. The chosen beat is white and the others yellow. Fill is cyan while the beat plays;
  start is green, stop is red, tap tempo is blue, pad 16 is cyan.
- **Safe notes:** only the notes of the style's scale sound, and every other key of the keyboard is
  silent. In Blues in C these sound: C, E♭, F, G♭, G and B♭.
- **After a reconnect** every note stops, and a key still held stays silent until pressed again.
- **The strips do nothing**, because pitch bend could turn a safe note into a wrong one.
- **The drums:** each style has four beats of its own, the most typical on pad 9, and each beat has
  a simple and a busier version. Pressing the pad of the chosen beat switches between them. Another
  beat or style begins with its simple version, and in a chorus with the busier one (section 4.3). The card says "Shuffle: busier", and the line at the
  bottom of the Jam panel says it too. A new style never changes the tempo.

  | Style | Pad 9 | Pad 10 | Pad 11 | Pad 12 |
  |---|---|---|---|---|
  | Folk | Brushes: taps, slaps on 2 and 4 | Shaker, with the stick on the rim | Stomp: kick on all four, tambourine and claps | Ballad: brush sweeps, slap on 3 |
  | Rock | Rock: eighths, snare on 2 and 4 | Driving: kick on all four | Half-time: snare on 3 | Toms: floor tom in place of the hi-hat |
  | Blues | Shuffle | Slow 12/8: every triplet | Texas: shuffle on the snare too, kick on all four | Rumba: son clave on the rim, toms |
  | Country | Train: snare sixteenths, accents between the beats | Two-step: kick on 1 and 3, rim on 2 and 4 | Shuffle, with the rim | Ballad: rim on 3 |
  | Funk | Funk: kick on 1, ghost notes | Late snare: 2, and half a beat after 4 | Disco: kick on all four, open hi-hat between | Half shuffle: triplets, snare on 3 |
  | Jazz | Swing: ride, soft kick, hi-hat foot on 2 and 4 | Ballad: brush sweeps | Bossa: rim over two bars | Two-feel: kick on 1 and 3, hi-hat opens and closes |

  - **Written as grids** (`beats.py`): one line for each drum, one letter for each step, in four
    strengths. A beat is divided in 2, 3 or 4, and a pattern has one or two bars.
  - **Every fourth bar ends in a small variation,** always the same one. The timing is exact, never random.
  - **Fill** plays from the next beat to the end of the bar, and a crash marks the next 1. Asked for
    during beat 4, it lasts the whole next bar. Each genre has its own fill.
  - **Drum kits:** brushes for some of Folk and Jazz, a power kit for Rock, a room kit for Blues, a
    jazz kit, and the standard kit for the rest and for Lessons. Each kit has its own MIDI channel, so
    a new style cuts no ringing drum off. The old beat plays for up to half a second more at 92 BPM, because it
    is planned ahead, and the new one goes on at the same place in the bar.
  - **Loudness:** rendered offline over four bars at 92 BPM and weighted for the ear, the 48
    versions and the beat of Lessons are within 2.8 dB of each other.
  - **No clipping:** with every volume at full, a beat with a chord and three organ keys clipped in
    30 of 36 renders of the old beats. So kicks and toms are held back in Jam, and the top volume of
    everything went down another 1.6 dB, also in Lessons. Later it went down 1.1 dB more for the bass, and 2.6 dB more for the loop, the effects and the chorus. It is now 0.38
    (`TOP_GAIN`), and section 4.3 has the peaks with it. Measured once before the bass, so with a louder top volume, in G only, with FluidSynth
    2.6.4: none of 388 renders clips (every version at 60, 92, 120 and 160 BPM, with and without a
    fill), nor any of 768 with repeating chords. The closest is 0.13 dB below. The tests render fewer
    each time: every version at 120 and 160 BPM with a fill, and one beat with each instrument. In CI,
    with Ubuntu's FluidSynth 2.3.4, some versions reach up to 1.4 dB over, which the test allows there.
  - **Sources:** [rock and half-time](https://en.wikipedia.org/wiki/Drum_beat),
    [kick on all four](https://human.libretexts.org/Bookshelves/Music/Music_Theory/Open_Music_Theory_2e_(Gotham_et_al.)/07%3A_Popular_Music/7.02%3A_Drumbeats),
    [floor tom and snare](https://drumeo.com/beat/?p=30547),
    [12/8 blues](https://thedrumninja.com/?p=455),
    [Texas shuffle](https://adrummersjourney.blogspot.com/2013/07/porcaro-and-texas-shuffles-explained.html),
    [blues rumba](https://cruiseshipdrummer.com/2014/12/30/groove-o-the-day-al-jackson-jr-crosscut-saw/),
    [train beat, its fill, and the kick of the bossa nova](https://drumeo.com/beat/?p=25571),
    [rim in country verses](https://pas.org/?p=29221),
    [late snare and disco](https://www.drumeo.com/beat/the-ultimate-guide-to-soul-and-funk-drumming/),
    [half-time shuffle](https://www.soundbrenner.com/blogs/articles/purdie-shuffle),
    [jazz hi-hat](https://www.drumeo.com/beat/a-drummers-guide-to-jazz/),
    [soft jazz kick](https://cruiseshipdrummer.com/?p=3985),
    [jazz brushes](https://percussion.byu.edu/brushes),
    [bossa nova rim](https://www.soundbrenner.com/blogs/articles/bossa-nova-rhythm),
    [two-feel](https://parrotfish-robin-d35b.squarespace.com/drum-swing-feel-part-3),
    [brushes in folk](https://www.musicradar.com/tuition/tech/how-to-program-a-jazzy-beat-using-brushed-drum-samples-642641),
    [tambourine and shaker](https://www.izotope.com/en/learn/6-percussion-instruments-to-spice-up-your-songs-rhythm?page=10),
    [fills in the fourth bar](https://drummercafe.com/education/articles-commentary/teachers-workshop-the-3-1-exercise) and
    [the crash after a fill](https://www.drumeo.com/beat/beginner-drum-fills/). They describe the
    feel. The exact notes, the busier versions, the variations and fills, most of Folk, and the
    clave in the rumba are our own choice. No player has judged the beats yet.
- **Turning the wheel or changing the style** changes the pads and safe notes at once. Notes
  already sounding finish normally.
- **Display:** the wheel, the current chord in large type, a keyboard with live keys
  bright and named, the guitarist's chord shape with a capo hint,
  and the root and fifth for a bass.
- **Second page, `/guitar`:** the chord, its shapes and the style's chords, to read from two or
  three metres away. The last chord stays after it stops, marked as stopped, until the key or
  style changes. A chord that rings on through such a change keeps the shape it was played with.
  In Lessons it shows the song (section 4.1).
  It opens on this computer, and on a tablet if the player allows it (section 7).

### 4.1 Lessons

A complete beginner learns the chords of a popular song. The song always waits for the player.
Tested in software only: nobody has learned a song with it yet.

| Step, on pad | What to do | A chord is right when |
|---|---|---|
| Pads, 9 | Press the pad that blinks | It is the pad for this chord |
| Beat, 10 | The same with drums. The first chord's pad blinks and starts them, after 4 clicks | It is also within 0.35 of a beat of a chord change |
| Root, 11 | Play the note the chord is named after on the keys | The root is pressed, in any octave. The full chord then sounds too |
| Chords, 12 | Play all its notes together | All are held at once, in any octave and order |

- **A round with every chord right leads to the next step.** After any mistake the song still goes
  on, and the player is asked to play the round once more. Any step can be chosen at any time.
- **With the beat**, a missed chord change is no mistake: the next one, a few beats later, counts
  just as well. The page says "On the beat", "A little early" or "A little late".
- **The count-in** is one bar of 4 clicks, shown as 1 2 3 4. It counts up because musicians do, and
  because the next number is the 1 on which to play. The pad that starts it stays silent. It is the
  chord's own pad and not pad 14, which would need a change of pad bank within those 4 beats. A
  press more than 0.35 of a beat before the 1 only sounds.
- **The counter** shows the next chord and the beats left, such as "G in 2", then "G now" in a box for half a beat.
  Below it are the beats of the current chord as numbered circles, the current one filled in. The
  pad to press is lit on the beat and dark after it.
- **Listen, pad 13,** plays one round in any step: the count-in, the drums and the chords, with the
  same counter. The ringing chord's pad is white. A chord pad, a key, pad 13 or 14, a step, a song
  or a mode change stops it at once, and that press does nothing else on a chord pad or a key. It is
  no attempt, but the round begins again.
- **Practice, pad 15,** plays the drums and the bass of the song round after round, in any step and after the same count-in, until
  it is pressed again. No chord sounds by itself. The player plays them on the pads or the keys, and the counter and the
  marked keys show what comes. Nothing is a mistake and no step gets a tick. The bass follows the song and not
  the player (`Sound.bass_song`), so a wrong chord never moves it. Every key sounds. The marked ones are the chord, as a
  help: silent keys felt like a fault to the player here (issue #159). Outside Practice, keys stay silent as before. Pads 13 and 14, a step, a song or a mode change also end it.
- **For a guitar and a bass** (issue #160), Lessons sends `stand` with its view: the chord now, the next one and the beats until
  it, the whole round, the guitar shape, and the line of Practice's bass as a tab. `/guitar` shows it in every step, and
  the main page shows the shape and the tab during Practice.
  - The guitar shape is the open one (`SHAPES`), or else one that moves along the neck. There is no capo, so every name on the page is
    the chord that sounds.
  - The tab comes from the same line that Fifthwheel plays (`bass.tab`), and a test compares the two for every song. Each note is on the
    highest string that has it, so nothing is above the fourth fret except on the G string.
  - They are the simplified chords of Lessons and a plain bass line, not the tab of the original recording.
  - **Pad 16** turns Fifthwheel's bass off for a real one, and on again. The drums go on. The choice is remembered.
- **Pads, Root and Chords have no counter while the player plays,** because there the song waits.
- **The drums** play one plain beat on the standard kit, whatever Jam used before. Practice has the first beat of Rock, because it has a bass line.
- **Sound and picture:** the drum sequencer plays the clicks and drums, and Lessons keeps the time
  of the first bar on the app's clock. A new tempo changes both from the same moment. If they are
  more than 30 ms apart, Lessons moves to the sequencer's place. The app wakes on each half beat and
  pushes it to the page, which works nothing out, so a page that connects late is right too.
  Measured without a sound card: the page got nearly every beat 2 to 36 ms after the drum. While the tempo
  swept between 40 and 160 BPM, the count and the drums stayed within 14 ms. The delay of real
  speakers and of a real screen was not measured.
- **Keys that are not wanted are silent.** They count as a mistake, and the page names the keys to
  look for. Notes shared by two chords may stay down. The same chord twice needs a new press.
- **Pads during the keys steps** play their chord, only to hear it.
- **No scores.** The page shows the steps, the chords of the round, what to press in words, and
  the keys. Steps already done have a tick. A song with all four done is finished: it says
  so next to its title, and pads 7 and 8 have a tick when the song they lead to is finished. Both are remembered after a restart.
- **Volumes are shared with Jam.** Each song brings its own tempo, and dial 2 changes it.
- **Lights:** as in Jam: home magenta, majors yellow, minors cyan, the ringing chord white. The pad
  to press blinks, or with drums flashes on the beat. Listen and Practice are blue, and white while they play.
  Steps are white for the current one, green when done and yellow otherwise.

**The player's own songs** are in `~/.config/fifthwheel/songs.toml`, one `[[song]]` table each. The
[guide](GUIDE.md#add-your-own-songs) lists the settings.

- **They come after the 18 built-in ones.** The numbers of those stay the same, a beginner still
  starts with the easiest, and pad 7 on the first song goes to the last one in the file. The page says "Song 19 of 19, your own".
- **The file is read at the start and each time Lessons opens.** Nothing sounds then, so no song
  changes while it is played. The song stays chosen, by title and artist in any capitals. If it was edited, it
  starts again at the first step and keeps its ticks. If it is gone, the first song is chosen.
- **The limits are what all four steps can do:** 6 chord pads, 40 to 160 BPM on dial 2, 16 chords on
  the page, and 1, 2, 4 or 8 beats a chord, because the drums have 4 to a bar. Chords are major, minor,
  power, 7, m7 and maj7. The keys step then asks for every note, up to four. A ninth would need five.
- **A mistake** leaves out that song only, even a missing quote, because each `[[song]]` is read by
  itself. The page shows the first mistake and how many more there are, and the log has all.
- **A title and artist name one song.** A second song with both the same, in any capitals, is left out as a mistake,
  also when the first is a built-in one.

The 18 songs have 2 to 4 chords, and come easiest first. The page says where you are, such as "Song
3 of 18". The repository holds only titles, artists and chords, never words or tunes. Each is one part of the song, simplified, and the tempos are our own choice.

| Song | One round | Each lasts | Sources |
|---|---|---|---|
| A Horse with No Name, America | Em D, 4 times | 1 bar | [1](https://www.jonmaclennan.com/blog/horse-with-no-name-guitar-lesson), [2](https://www.heartwoodguitar.com/chords/america-a-horse-with-no-name/). They play D6/9 where we play D |
| Riptide, Vance Joy | Am G C C, twice | 1 bar | [1](https://www.roadiemusic.com/blog/how-to-play-riptide-on-ukulele/), [2](https://ukulelego.com/songs/riptide-ukulele-lesson-vance-joy/). The record sounds a half step higher |
| When the Saints, traditional | G G G G G G D D, G G C C G D G G | 1 bar | [1](https://en.wikibooks.org/wiki/Guitar/song_examples/Campfire_Diploma/When_the_Saints_Go_Marching_In) in D, [2](https://de.wikibooks.org/wiki/Gitarre:_Oh_When_The_Saints_durch_alle_Tonarten) with more chords |
| Three Little Birds, Bob Marley | A E A D, A E D A. The verse | 1 bar | [1](https://www.heartwoodguitar.com/chords/bob-marley-three-little-birds/), [2](https://www.hooktheory.com/theorytab/view/bob-marley/three-little-birds) |
| Knockin' on Heaven's Door, Bob Dylan | G D Am Am, G D C C | 1 bar | [1](https://songnotes.net/lessons/88/), [2](https://tabs.ultimate-guitar.com/tab/bob-dylan/knockin-on-heavens-door-chords-66559) |
| Stand by Me, Ben E. King | G G Em Em, C D G G | 1 bar | [1](https://www.laurenbateman.com/?p=3924), [2](https://guitarcontrol.com/?p=3180). The record is in A |
| Zombie, The Cranberries | Em C G D, twice | 1 bar | [1](https://www.heartwoodguitar.com/chords/the-cranberries-zombie/), which counts twice as fast, [2](https://www.hooktheory.com/theorytab/view/the-cranberries/zombie). They add notes to C, G and D |
| Brown Eyed Girl, Van Morrison | G C G D, twice | 1 bar | [1](https://beginnerguitarhq.com/brown-eyed-girl-chords), [2](https://www.laurenbateman.com/brown-eyed-girl-guitar-chord-chart/) |
| Take Me Home, Country Roads, John Denver | G D Em C, G D C G. The chorus | 1 bar | [1](https://www.heartwoodguitar.com/chords/john-denver-take-me-home-country-roads/), which counts twice as fast, [2](https://www.hooktheory.com/theorytab/view/john-denver/take-me-home---country-roads). The record is in A |
| With or Without You, U2 | D A Bm G, twice | 1 bar | [1](https://www.dummies.com/article/how-to-play-with-or-without-you-on-the-guitar-155646), [2](https://en.wikipedia.org/wiki/With_or_Without_You) |
| Wish You Were Here, Pink Floyd | C D Am G, D C Am G. The verse | 1 bar | [1](https://www.rotosound.com/blog/learn-to-play/song-lesson-wish-you-were-here-by-pink-floyd/), [2](https://www.hooktheory.com/theorytab/view/pink-floyd/wish-you-were-here) |
| Creep, Radiohead | G G B B, C C Cm Cm | 1 bar, so 2 bars a chord | [1](https://goodguitarist.com/creep-radiohead), [2](https://www.hooktheory.com/theorytab/view/radiohead/creep) |
| Sweet Home Alabama, Lynyrd Skynyrd | D C G G, twice | 2 beats | [1](https://www.laurenbateman.com/?p=3959), [2](https://songnotes.net/lessons/43), which counts twice as fast |
| Let It Be, The Beatles | C G Am F, C G F C | 2 beats | [1](https://richterguitar.com/let-it-be-the-beatles/), [2](https://ocw.mit.edu/courses/21m-299-the-beatles-fall-2017/9dcd1d96fd2b49c1fe042d00d2ce7bfe_MIT21M_299F17_Notes18.pdf) |
| No Woman, No Cry, Bob Marley | C G Am F, C F C G | 2 beats | [1](http://rockcorpus.midside.com/harmonic_analyses/rs200_harmony/no_woman_no_cry_tdc.har), [2](http://rockcorpus.midside.com/harmonic_analyses/rs200_harmony/no_woman_no_cry_dt.har), [3](https://www.hooktheory.com/theorytab/view/bob-marley/no-woman-no-cry), which has quicker changes in the third bar. The second chord is G with B in the bass |
| Boulevard of Broken Dreams, Green Day | Em G D A, twice. The verse | 2 beats | [1](https://www.laurenbateman.com/boulevard-of-broken-dreams-chord-chart/), [2](https://www.heartwoodguitar.com/chords/green-day-boulevard-of-broken-dreams/). The record sounds a half step higher |
| Enter Sandman, Metallica | F♯5 B5 three times, E5 E5, F♯5 B5, E5 six times. The end of the last chorus | 2 beats | [1](http://rockcorpus.midside.com/harmonic_analyses/rs200_harmony/enter_sandman_tdc.har), [2](http://rockcorpus.midside.com/harmonic_analyses/rs200_harmony/enter_sandman_dt.har), which has F♯ alone where the first has F♯ and B, [3](https://www.hooktheory.com/theorytab/view/metallica/enter-sandman) with F♯ and B |
| Smells Like Teen Spirit, Nirvana | F5 B♭5 A♭5 D♭5, twice | 2 beats | [1](http://rockcorpus.midside.com/harmonic_analyses/rs200_harmony/smells_like_teen_spirit_tdc.har), [2](https://www.hooktheory.com/theorytab/view/nirvana/smells-like-teen-spirit) |

The `.har` files write numerals instead of chord names. They come from
[a study of rock songs](http://rockcorpus.midside.com/harmonic_analyses.html), in which two
researchers each wrote down the chords of the same songs, bar by bar. The lengths from Hooktheory were
read in [a public copy of its data](https://github.com/chrisdonahue/sheetsage-data), because its pages
do not write them out.

- **Enter Sandman** is mostly a riff on one chord. Only the chorus has chords that change, so that
  is the part here. The song is in E minor and its chorus leans on F♯. We keep that key: it is the
  record's, and E5 is the easiest power chord on a guitar.
- **Smells Like Teen Spirit** stays in F minor, so it fits the record. Dial 2 brings the tempo up to the
  record's. In E minor it would have only white keys, but no longer fit. The guitar moves one shape
  along the neck, and on the keys each chord is only two notes.
- **A power chord** (such as F5) has only a root and a fifth. Its pad says Power and is yellow, or Home
  and magenta. The Chords step asks for two keys instead of three.

Left out: Seven Nation Army, which is a riff more than chords. Hallelujah, because it counts in 6 and the
drums count in 4. Hit the Road Jack, because the length of each chord could not be confirmed. The
lengths of Bad Moon Rising are now confirmed, but it was not needed for this list.

### 4.2 Recording

Jam can be recorded to a sound file. Tested in software only.

- **The control** is pad 7 or 15 in the menu, while Jam is the current mode: "Record" in cyan,
  then "Stop recording" in white. Nothing else starts one.
- **How:** everything Jam plays goes to FluidSynth as notes and settings. `tape.py` writes these down
  with the time of the sound card's clock. While recording, a thread (`recorder.py`) plays them on a second FluidSynth that has
  no sound card, and writes what that gives. Chords, keys, drums and bass are in it. A drum hit or
  chord that is planned ahead goes on the tape only when its time has come, so a cancelled one is never in the file.
- **Delay of the keys:** the sound card's thread does no extra work. But Python runs one thread at a time, so the
  recorder can hold up the app's loop. While recording, every thread is asked to let go after 0.5 ms in place of
  Python's usual 5 ms. Measured with a private PipeWire on a computer busy with other work: the usual wake-up was as
  early as without a recording, and about 1 in 100 came 0.3 to 2.5 ms later. Not measured with a real sound card.
- **The voice of section 4.4 is in it too.** It gets there as a note of the synth, so this recorder still opens no microphone. The untouched voice
  is a file of its own next to the jam (section 7).
- **Only Fifthwheel's own sound** can be in the file, because the recorder opens no microphone, no
  sound device and no stream of PipeWire. Its only input is that list of notes. The chime of the focus timer and the sound of Code are left
  out, because they are no music.
- **What is heard does not change.** The second synth has no part in it. A test compares the
  sound with and without a recording: every sample is the same.

| Way | Measured | Outcome |
|---|---|---|
| A second synth with the same notes | While it records, 7% more of one processor core and 17 MB of memory. A key reaches the synth in 0.07 ms, as without it | Chosen. Nothing in it needs Linux, but nobody has tried it on a Mac |
| FluidSynth's sound through a function of ours (`new_fluid_audio_driver2`) | In Python: 0.05 ms for each block of 2.7 ms, but 5.2 ms when another thread of Python was busy, and three of four blocks were missing | No. In C it could work, but then installing needs a compiler |
| PipeWire's `pw-record` on Fifthwheel's own stream | When that stream ended, WirePlumber joined the recorder to the speakers, where every other app is heard too. After a kill the file said that it was empty | No. It also follows the volume, and does not work on a Mac |

- **The file** is a WAV with 48 kHz, 16 bits and stereo, which any player and GarageBand open: 11.5 MB a
  minute. It is called `Fifthwheel 2026-12-25 14.30.05.wav` and is in the folder `Fifthwheel` of the player's music folder, which
  `user-dirs.dirs` names, or else `~/Music`. If the name is taken it gets a number. No file is ever overwritten.
- **It begins with the press,** also in the middle of a jam. A chord or key that already sounds is in it from its first moment,
  as if struck 2 s earlier. Drum hits from before are not. After the end, the last notes get 3 s to fade.
- **Volume and mute:** dial 16, the speakers and the mute do not change the file, so nobody loses a jam to a
  volume that was low. While Fifthwheel is muted, the page says that the file is not. All other dials do change it.
- **Loudness:** the file has a volume of its own, 2.7 times the loudest of dial 16. With the first settings, two bars of
  each style then have peaks at 0.36 to 0.44 of full scale, with and without the bass.
  Louder places are turned down 50 ms before they come, to 95% of full scale, and the volume rises again by 1 dB a second. So
  nothing clips, tested with 25 keys and every volume at full.
- **It ends** with pad 7, another mode, a call that opens Call mode, a lost MiniLab or a normal stop, but not with Shift twice. All but pad 7 end the music too, so nothing is
  lost. If it went on in a call, the page would say "Recording", as if the call were recorded. Each start makes a new file. After a restart nothing records.
- **It ends by itself** after 60 minutes, which is 690 MB, or when less than 1 GB is free on the disk, and does not start then either. The music
  goes on, and the page says why it ended.
- **After a crash** the file can be played, up to about 0.2 s before the crash. After each piece of sound the length at the front is
  written again. The same holds when a write fails. When the computer itself loses power, the last half minute may be missing.
- **The page** says "Recording 3:12" and how to stop, on a line of its own under the header, and so does `/guitar`. Afterwards it names the folder and the file: in
  Jam until the next recording, elsewhere for a minute. There is no link, and the server never gives out the file.

### 4.3 Tracks

It opens with pad 1 in the menu while Jam is the current mode, and the same pad goes back to Jam. On a Mac pad 13 is dark, because the voice needs PipeWire.

Tested in software only: no player has tried it. A view over Jam (section 3.1) for building a song from layers. The player is a beginner, so
every step gives something that sounds finished.

| Control | Does |
|---|---|
| Pads 1-8 | The chords and styles, as in Jam |
| Pad 9 | Drums on or off. Silent drums still count, so everything stays in time. The clicks before the first bar are always heard. A beat pad in Jam and another mode turn the drums on again, so that nobody looks for them |
| Pad 10 | Bass on or off |
| Pad 11 | Repeat the chords, or stop repeating (section 4) |
| Pad 12 | Loop: record, play, add a layer |
| Pad 13 | Voice: record, play, record again (section 4.4) |
| Pad 14 | Start or stop, as in Jam |
| Pad 15 | Verse or chorus. Hold: play the whole song |
| Pad 16 | Undo the last layer of the loop. Another press brings it back. Hold for 2 s, while the card counts: clear the loop and the voice of this part. A press then brings those back too, until something new is recorded |
| Dials 1-5 | As in Jam: key, tempo, drums with bass, chords, keys |
| Dial 6 | Bass, compared with the drums |
| Dials 7 and 8 | Volume of the loop and of the voice |

**Hold** is half a second for pads 13 and 15, 2 s for pad 16, and acts at once when that time is up, so the player sees it happen. Pads 9 to 12 have no hold and act
when they are pressed. Pads 13, 15 and 16 have one, so a short press counts when it is let go, within half a second. Pad 16 does nothing when it is let go between that and 2 s, or when the part changes under it. While the song plays, pad 15 has no hold. Beats, fill, tap tempo and the
instrument stay in Jam. Closing the view brings them back. The card and light of a pad say what the track does now:
off, waiting for the bar, recording, playing or silent. Each state has its own word, and waiting blinks.

**The loop** works like a guitarist's loop pedal. `loop.py` holds what it does and which notes it has, without any sound. `loop_sound.py` plays them.

| State | A press of pad 12 | By itself |
|---|---|---|
| Empty | Waiting | |
| Waiting | Empty | Recording, at the next bar |
| Recording | Closing | Playing, when 16 bars are full |
| Closing | Nothing | Playing, at the end of the last bar of the loop |
| Playing | Waiting for a layer | |
| Waiting for a layer | Playing | Layer, at the next bar |
| Layer | Playing, at once. What was played is kept | A layer goes on, round after round, until the press. All of it lands on the one loop |
| Playing, with 8 layers | Nothing. The card says "Full: undo with pad 16" | |

The cards say "Loop: empty", "Loop: waiting", "Loop: recording", "Loop: finishing", "Loop: playing", "Layer 2: waiting" and "Layer 2: recording", and
"Loop: silent" while the beat is off. A line on the page says what to do next. While the card says "Loop: finishing", a press of pad 12 does nothing,
on purpose: the loop is about to play.

- **Nothing played** makes no loop and no layer: a press then goes back to "Empty" or "Playing". So do 16 empty bars.
- **Pad 16 at other moments:** it ends a recording or a layer and takes it away, and another press brings it back. In a layer in which nothing was
  played yet, it only ends that layer. While the card waits for the bar, the last layer goes and the card still waits, so a
  layer can be played again with pads 16 and 12 in any order. A removed layer stops sounding at once, the others go on.
- **The end of the beat, another mode or a lost MiniLab** during a recording or a layer keeps what was played so far.

- **It starts and ends on a bar.** A press makes it wait for the next bar. If the beat is off, the press starts it, and one bar
  counts in. The first layer sets the length: 1, 2, 4, 8 or 16 bars, the smallest of these that holds all bars in which a note was
  played, counting the bar of the press only if a note began in it. The rest of the last bars stays empty. Later layers do not change the length.
  **A late press:** within the first beat of a bar, it closes the loop at the start of that bar, if a note was played before it. Keys struck since then were
  the start of the next round, so they are not in the loop, and a key held since before ends there. Later in the bar, its notes count. After 16 full bars the loop has
  closed by itself, so a press within a beat of that does nothing more.
  Nothing is heard again before that press. If it comes after the bar, the loop goes on from where it would be by then, so its very first notes are
  heard from the next round on.
  A first key up to a quarter of a beat before the bar counts as its first beat, because it was meant for it.
- **To silence the loop** without losing it, turn dial 7 down.
- **It keeps notes, not sound:** when, which key, how hard, how long, and which instrument. So it follows the tempo, and there is
  no loss with more layers.
- **Timing is tidied:** each note moves half of the way to the nearest step of the beat, so a beginner sounds tighter and it still
  feels played. This amount is our guess, for a player to judge. A beat in eighths counts as one in sixteenths here, or a sixteenth would be pulled off its place.
- **It follows the wheel.** In another key, the loop moves by as many semitones as the home note, up or down, whichever is shorter, so by at most 6. Notes can do that; a sung take can not (section 4.4). In another style, a note
  that is not safe there goes to the nearest one that is, or to the lower of two. The original stays, so going back changes nothing.
- **It has its own MIDI channels,** one for each instrument (16, 17 and 21 to 24), so neither the keys nor another layer cuts off a note of the loop. It plays through the same
  sequencer as the beat and the bass, planned in the same steps, so it is on the tape and in a recording.
- **Timing,** measured without a sound card over 10 minutes of two layers: every note on a beat has the same millisecond as the kick, also
  while the tempo jumps between 60 and 160 BPM and the wheel turns. At 90 BPM, 900 beats later, the kick and the loop are heard
  within 6 ms of each other, as at the start, and the beat is where it should be to 1 ms.
- **Loudness of the loop:** at full, it is 4 dB softer than the keys at full. With every volume at full, eight layers of one held note each, every instrument among them,
  added up to 0.9 dB to the highest peaks of 1152 renders (every beat, six keys), and the four repeats of a full echo add more. A chorus adds up to 0.5 dB more. So the top volume of everything went down 2.6 dB, to 0.38.
  With it, the loudest of 4608 renders of a verse is at 0.94 of full scale: every beat, six keys, eight layers, reverb and echo at full, and three organ keys held for four bars or struck in each.
- **With a sung take on top,** also at full, seven loud beats of a chorus were measured with loop, reverb and echo. They reach 0.86 of full scale without a voice, 0.87 with a made-up one, and
  0.96 with an echo at full on the voice as well. The loudest sound that a take can hold, almost a square wave, reaches 1.04, so that one would clip.
- **Effects:** the loop gets the reverb of the keys (section 4.5). It gets no echo, also when its keys were played with one.
- **It ends** with the beat, and starts from its first bar with the next one. Another mode stops the sound and keeps the loop. A stop of the app
  forgets it: a start is silent, and what the player wants to keep is a recording.

**Verse and chorus.** Each part has its own round of chords, loop and version of the beat, simple or busier (`parts.py`). The beat itself, the key, the
style and all dials are shared. There is one voice, and it stays in the part it was sung in (section 4.4). One for each part is still open in issue #125. Tested in software only: no player has judged it.

- **A press of pad 15** goes to the other part when the round is over, with a drum fill in the last bar before it. The card says "Chorus: waiting" and
  blinks, and the page says in how many bars. Another press stays in the part. A press less than half a beat before the end of the round is
  too late and waits for the next end, because the drums are planned ahead.
- **It needs a round,** so if the chords do not repeat yet, pad 15 starts that too, as pad 11 does: what was played over the beat, or the ready-made
  round. A chord pad or pad 11 ends the repeating, and with it a change that waits, or the song. While the beat is off, pad 15 changes the part at once, and pad 14
  starts it.
- **The first time, the chorus is ready-made for the style:** another round of chords and the busier beat. In the chorus, chords and drums are hit harder, for
  2 dB more, because a chorus that is no bigger than its verse does not feel like one. If reverb is on, the chords get 1.4 times as much of it, up to the
  most there is. The bass, drums and loop do not.
- **A part begins at its own beginning:** the first chord of its round and the first bar of its beat. Its loop comes along, so that each note is over the same chord as when it was played, also after a stop of
  the beat. A loop that was recorded from the second bar of the round begins there again, and its last bar is heard before that. No note of a loop lasts into the other part.
- **To make a part your own:** play other chords in it and press pad 11, record a loop with pad 12, or press the pad of the beat in Jam. Undo and clear with pad 16
  touch only the part that is heard. A recording or a layer that is on when the part changes ends there and is kept. One that waits for that very bar begins in the
  new part.
- **Hold pad 15** for a backing track: verse, verse, chorus, verse, verse, chorus, chorus, and then one bar in which only the home chord rings. Then the beat stops and the next start is a
  verse. The page shows all seven and where the song is. With the beat off, one bar counts in. A verse that repeats already counts as the first one, and from the chorus the song waits
  for the end of the round. A press of pad 15 leaves the song at once and stays in the part.
- **In the song, a part lasts** as long as its round, or as many rounds as it takes for 4 bars and for its whole loop. Funk has a round of 2 bars, which would be over in 5 s.
  At 92 BPM the ready-made song takes 1 minute and 13 s in Folk, 3 minutes in Blues.
- **The song is part of Jam,** not of the view, so it goes on when the view closes. The line about the chords, also on `/guitar`, says "Song: chorus, 3 of 7". "Next" names the first chord of the
  next part in time.
- **A new style** changes the ready-made rounds of both parts, the one that is heard from the next bar. The player's own rounds keep their pads. Both parts begin with their own version of the new beat.
- **What is kept:** before the first press of pad 15, everything is as without parts. After it, both rounds and loops stay when the beat stops or another
  mode opens. A stop of the app forgets them. The remembered version of the beat is that of the verse.
- **Timing:** `now` is the part that is heard. Drums, bass, chords and loop are planned up to 150 ms ahead, so they ask for the part of each beat, and not for `now`. Measured without a sound card:
  crash, kick, chord, bass and loop of the chorus start at the same millisecond, also when tempo and key turn just before. After 75 changes in
  10 minutes, every chord and note of the loop is on its beat to the millisecond.
- **Loudness, measured** and weighted for the ear: chords are 2.0 dB louder, 2.1 with half a reverb. A beat is 2.0 dB louder on average, 0.3 at the least (some hits are at the most that
  MIDI has) and 2.9 at the most. The busier beat of the chorus is 1.4 to 4.1 dB above the simple one of the verse.
- **Clipping, measured** with every volume, reverb and echo at full, a bass, eight layers and three organ keys: of 4608 renders of a chorus (every beat, six keys) none clips. The loudest is at 0.99 of full scale,
  with the top volume of 0.38; at 0.39 one clipped. Worked out from renders at 0.39, because the volume only scales them. Without a loop or effects a chorus reaches 0.79, and a verse 0.67.

  | Style | Ready-made round of the chorus, one bar each, in C | Source |
  |---|---|---|
  | Folk | F C G Am | [IV I V vi](https://en.wikipedia.org/wiki/I%E2%80%93V%E2%80%93vi%E2%80%93IV_progression), in the chorus of some songs there. The same chords as the verse, from another place |
  | Rock | A♭5 B♭5 C5 C5 | [♭VI ♭VII I](https://viva.pressbooks.pub/openmusictheory/chapter/modal-schemas/), a way to end on the home chord |
  | Blues | F7 F7 C7 C7, G7 F7 C7 G7 | [Eight-bar blues](https://en.wikipedia.org/wiki/Eight-bar_blues), as in "Mary Had a Little Lamb" by Buddy Guy |
  | Country | F C G7 C | [IV I V I](https://goodguitarist.com/this-land-is-your-land-guitar-tutorial), as in the verse and chorus of "This Land Is Your Land", which has two bars of each |
  | Funk | E♭maj7 B♭ Cm7 Cm7 | [♭III ♭VII i](https://www.jeffreypepperrodgers.com/blog/songwriting-lesson-chord-progressions-in-minor-keys), as in the chorus of "Another Brick in the Wall", whose verse is i and IV like ours |
  | Jazz | Cmaj7 Am7 Dm7 G7 | [I vi ii V](https://en.wikipedia.org/wiki/Turnaround_(music)), the usual turnaround |

  Only the sources for Blues and Country give the bars, and Country is half as long here. The other lengths, and the sevenths in Funk, are our own choice.

### 4.4 Voice

Built, but no player has judged by ear yet how it sounds. The player sings, or plays one line on another instrument, and Fifthwheel
pulls it into tune. It is recorded first and tuned afterwards. The steps are in `voice.py`, the microphone in `microphone.py`,
and the tuning in `take.py` and `tune.py`.

**Why not live:** tuning needs to hear a few waves of a note before it knows the pitch, and that comes on top of the delay of the sound card. Singers
notice their own voice late from some 10 to 20 ms on. Afterwards there is time to look ahead, so it also sounds better. A
live version stays an open question in issue #123.

**The steps**

1. Tap Shift, press pad 8 for Effects, then pad 2 for Tuning, and turn dial 1 to an input. It starts at "Off", and each input has the name that the desktop gives it.
   Without an input, pad 13 of Tracks is dark and its card says "Choose an input in Effects".
2. In Tracks, press pad 13. It waits for the next bar and records while the music plays. Another press ends the take on the nearest bar. A take is at most 16 bars, or as many whole bars as fit in 60 s.
3. The page says "Tuning", for one or two seconds, and the take plays from the next time the round begins. The
   round is the next of 1, 2, 4, 8 or 16 bars, like that of the loop, so a take of 3 bars comes round every 4. If the beat is off, the press of pad 13 starts it, and one bar counts in.
4. Pad 13 then turns it silent at once, or on from the next bar. Hold it to record a new take in its place. The old one stays until the new one is tuned.

- **Headphones:** without them the microphone also hears the music, and the tuner needs one clean voice. The page says so where the
  input is chosen and while a take waits.
- **All channels of the input are recorded, and the loudest one is used,** because the microphone may be in any socket of an audio interface.
  If none is ever louder than -50 dB, the page says "Nothing was heard" and the take is not kept.
- **48 kHz, all the bits that the input gives,** and 24 in the files. PipeWire converts once if the card runs at another rate. **The microphone never changes the rate of the card:**
  `pw-record` asks for the rate of its file unless told not to, so Fifthwheel tells it not to. Tested with made-up cards at 44.1 and 96 kHz.
- Every take is made about as loud as the others, so that a quiet microphone needs no dial. The original is not changed.

**Verse and chorus.** There is one take, and it belongs to the part in which it was sung. The words of a verse do not fit a chorus, and its notes do not fit other chords.

- It is silent in the other part, and the card says "Voice: in the verse". When its part comes back, it is over the same chords and the same notes of the loop as when it was sung, also after a stop of the beat.
  Like the loop, it may begin there with its end. If a change is called off less than 150 ms before it, the voice may be silent for a bar.
- A take that is sung when its part ends, also in a whole song, ends on that bar and is kept. One that waits for that very bar is sung in the new part.
- In a whole song, a part also lasts long enough for the whole take. Pad 16 clears the voice only in its own part, and a new take replaces the old one, whichever part that was in.

**What ends a take early:** a stop of everything (`Voice.stop`, which also silences the voice until the beat starts again), another mode, another tempo, a lost MiniLab, the end of the beat, a call, another program that opens a microphone, a stop of the app,
or the input going away. The microphone closes at once, and what was sung is dropped, because a take without its last bars does not fit the round. The card says why. Closing the view does not end it:
the page's line about the microphone is there in every view.

**How the take stays in time.** The tuned take becomes a small sound font with one sample in it, and the synth plays it as one long
note. So the voice has the same clock as the drums, goes through the same sequencer and onto the same tape, and is in a recording
without further work. Tried without a sound card: a take of 60 s loads in 5 ms, and after 58 s it is where it was after 1 s,
to a hundredth of a millisecond. During a beat at 160 BPM, 12 takes of 60 s loaded in 2 ms, 6 at most, and the sound card missed no block. The alternative, a second player next to the synth, has its own clock and would drift.

- **The start:** what a singer hears comes out of the speakers late, and what they sing goes in late. Both delays are asked from PipeWire
  at each take, with one round of each device's clock, and the take is moved earlier by their sum. On a made-up desktop at 44.1, 48 and 96 kHz, drums that went back in as the voice were between 2 ms early and 12 ms late.
  We put 5 to 10 of these down to the way back in that test. Within a take nothing moved, except by one round of 5 ms when the computer was very busy. With the older
  PipeWire 1.0 and FluidSynth 2.3 of Ubuntu 24.04 in a container, without priority for sound, the drums were between 7 ms early and 1 ms late, and up to 5 ms apart within a take. No real card or Bluetooth was tried. So the microphone stays open for that long after the last bar, and at most 0.5 s, or the end would be missing. The 0.1 s before the first bar is kept too, for
  the dial below. A delay that a device does not say counts as 0. The player can correct what is left with dial 4 of Tuning, 100 ms earlier to 100 ms later. That correction is remembered.
- **The two clocks** of microphone and speakers may differ when they are two devices. In 60 s that is a few milliseconds. Not corrected. The answer takes a second or two. If a very short take ends before it, the microphone closes and the take waits for the answer, 5 s at most.
  Without one, a round of 5 ms is taken for each device, and the log says so. When more than 15 ms go missing, because the computer is too busy, the take is not kept.
- **The rest of the sound card** (`waker.py`) does not touch a take: a beat keeps the card awake, and the test of the start begins with a card that rests.
- **Another tempo:** the take cannot stretch. It falls silent, and the card says "Sung at 92 BPM". Back at that tempo, it plays again.
- **Another key or style** (this differs from the loop, which is notes): the take is tuned again to the new notes, from the original. More than 3 semitones away from the key it was
  sung in, it falls silent instead and the card says the key, because a voice moved that far sounds like a cartoon. The 3 is a guess that nobody has judged by ear.

**Which notes it is pulled to,** chosen in Effects:

| Choice | The voice goes to |
|---|---|
| Key | The nearest of the seven notes of the key, see below. The first choice |
| Chord | The nearest note of the chord that sounds at that moment. In harmony with the band, but less of a melody |
| Melody | The note that the loop has at that moment, in the octave nearest to the voice. So the player plays the tune on the keys, and sings it afterwards. Where the loop is silent: as in Key |
| One note | The last key pressed while the choice is on, in the octave nearest to the voice. As in Key until one is pressed. For a robot or a drone |

**Why not only the safe notes:** they are five or six, and tunes use the others too. On a made-up tune in a major key with the 4th and the 7th, the
five safe notes put the voice more than 50 cents wrong for 41% of the time, and the seven for 0.4%. In Folk, Rock, Funk and Jazz the safe notes and those of the chords
are seven together. In Blues and Country they would be 11 and 10, and then hardly any note counts as wrong. So:

- **Blues:** the major scale with a lower third and seventh, which Benward and Saker name for the blues, "in effect substitutions from Dorian mode"
  ([blues scale](https://en.wikipedia.org/wiki/Blues_scale)).
- **Country:** the major scale, which holds the major pentatonic of its safe notes. This is our own choice.
- Each leaves out one safe note that the keys have, the "blue" note: the lower fifth in Blues and the lower third in Country. Sung, it goes to its neighbour.

This is the "mapping track": the loop is the track that says which note the voice gets. What sounded during the take is kept with it, so a later tuning gives the same result.

**Order of the voice's effects:** tuning, a filter against rumble, softer "s" sounds, evening out, warmth, then reverb and echo. Tuning
comes first, because it has to hear one clean voice. For the same reason it does not work on finished music.

The filter against rumble and the softer "s" are always on for a voice, except with all effects off (section 4.5), and have no control. They come with stage 6d.

**The original is never changed.** Every new setting starts from it.

**Two sounds are ready for each take:** with all its effects, and as it was sung, equally loud. So the switch for all effects is heard from the next bar on, without a wait. A
change of the notes, of an effect or of the key needs the tuner again, one or two seconds. The sound before goes on until then, but not in another key.

**An echo rings on** after the end of the round, over the beginning of the next one. For that, the rounds of a take are played on two keys in turn.

**The tuner is a process of its own** (`python -m fifthwheel.take`). In a thread it held up one wake-up in a hundred by 6 to 9 ms, and once everything for 1.4 s. The process holds up nothing
and ends with the app, also when the app is killed.

**How well it works,** on made-up voices with a known pitch: the middle of a note is 1.2 cents off after tuning, 2.9 at worst. "Natural" keeps most of the vibrato, and "Robot" hardly any.

### 4.5 Effects

The equaliser, Reverb, Echo, Even out and Warmth are built, and tested in software only: no player has judged how they sound. Tuning, Even out and Warmth
work on the sung take of section 4.4. A view over any mode (section 3.1).

| Control | Does |
|---|---|
| Pads 1-6 | Choose an effect: Equaliser, Tuning, Reverb, Echo, Even out, Warmth. A press on the chosen one turns it on or off |
| Pad 7 | "All effects" on or off. Off keeps every setting |
| Pad 8 | Dark, because a second press on the menu's pad 8 would hit it |
| Pads 9-16 | Ready-made settings of the chosen effect, with names for how it sounds: "Small room", "Big hall", "Robot" |
| Dials 1-8 | The settings of the chosen effect. Those it does not use say "Not used" |

**Three paths of sound.** Each effect belongs to one or two of them, and the page says which.

| Path | Effects | In a recording |
|---|---|---|
| Voice, from the chosen input | Tuning, Even out, Warmth, Reverb, Echo | Yes |
| Fifthwheel's music | Reverb, Echo | Yes |
| All that the speakers play, every app | Equaliser (section 4.6) | No. It corrects the player's speakers, and would sound wrong on others |

| Effect | Dials | How |
|---|---|---|
| Tuning | 1 input, 2 notes, 3 speed from natural to robot, 4 the start of the take | On the take, in a process of its own (section 4.4). Choosing an input turns it on. Pads 9-14: Natural, In tune, Robot, With the chords, My melody, One-note robot |
| Reverb | 1 music, 2 voice, 3 size, 4 tone from dark to bright | FluidSynth's own. The second synth of a recording gets the same settings through the tape |
| Echo | 1 keys, 2 voice, 3 how often: 1 to 4 times, 4 length: a half, three quarters or a whole beat | For the keys, softer repeated notes, planned through the sequencer, so they are on the tape. For the voice, on the take |
| Even out | 1 amount | On the take: loud places down, quiet ones up |
| Warmth | 1 amount | On the take: soft overdrive, with four times the sample rate inside so that it does not turn harsh |

- **All effects off means nothing of them is left:** no work, no delay and no change to the sound. The switch keeps every setting, so "on" brings the same sound back. It is on at
  the first start, and remembered. Turning on one effect while all are off changes nothing yet, and its pad says "On, but all are off". Code asks `effects.active(name)` and nothing else.
- **The top of the page says in every mode** which effects are on, or that one does not work.
- **Off until chosen.** At the first start Jam sounds as it does today. What the player sets is remembered like the volumes of Jam, and a start is still silent, because an effect makes no sound by itself. The input is not remembered: see section 7.
- **Nothing gets louder by itself.** Turning an effect on keeps the loudness within 1 dB, measured with the same music. The chorus is louder on purpose, and by a fixed amount (section 4.3).
- **While somebody sings, the music makes room:** chords and loop go down by 2 dB where the take has a voice. The places come from the untouched take, and the change is
  planned as volume messages on their channels, so it is on the tape and in a recording.
- **Reverb and chorus were there before.** FluidSynth has both on, and many sounds of the font send a little to them: 17 to 30 dB below
  the sound itself for the reverb, and about 10 dB for the chorus of the organ, the synth lead and the warm pad. "Off" is exactly that: every sample is the
  same as in an app without effects, heard and recorded, also after an effect was on. The effect adds to it. The chorus is never changed.
- **How much reverb each part gets:** keys, their echo, the loop and the chords all of dial 1, the lowest note of a chord half, the drums a fifth and
  the bass nothing extra, or it turns to mud. All drums of a kit share one MIDI channel, so the kick cannot get less than the snare. That is why the whole kit gets
  little. The chime and the sound of Code get nothing extra either. What the font sends by itself, for the bass 29 dB below its sound, goes
  into the chosen room too.
- **How the loudness stays:** a full reverb adds about 1.2 dB, and a full echo 0.8 dB. The older FluidSynth 2.3 adds nearly nothing in a small room, so there the correction is 0.8 dB. The keys and chords go down by as much, through their MIDI volume, so it is
  on the tape too. FluidSynth's reverb gets louder with its size, so the size stops at 0.8 of 1 and its level goes down as it grows.
- **Echo:** a repeat is as long as its key was held, and gets the tempo and settings of the moment when the key was pressed. A turn of the
  tempo changes the next keys, not the repeats that are on their way. It ends at once with another mode, another instrument, a lost MiniLab, or when it is
  turned off. Each of the four repeats has a channel of its own, so a long key's repeats do not cut each other off.
  When the same key is pressed again, its repeats follow the old ones in the same order. Only if the length or the tempo went down in between
  can an old and a new repeat meet on one channel: then one of them ends early, and none hangs.
- **Voices:** the synth may sound 512 notes at once in place of 256, because very fast playing on Strings with an echo needed more, and then some
  voices never ended. With 20 keys a second at 160 BPM, Strings need 418. Only a hand that slides over the keys for seconds, 50 a second, reaches the limit;
  then the synth drops old notes, and all still end. At most 80 repeats are on their way. A key beyond that sounds without any.
- **The voice** goes through `voice_effects.py`: plain functions on a list of samples, at any sample rate, without anything of the app. They run in the process that
  tunes a take, because numpy is slow to load. With an echo the result is longer than the take.
- **All effects off** also leaves out the room that the music makes for a voice, the filter against rumble and the softer "s", so a take is heard as it was sung.

| Measured, without a sound card | Result |
|---|---|
| Loudness with reverb, echo or both at full, six instruments with chords, in stereo and in mono | Within 1 dB of the same music without. The exception: both at full, a large room and keys held for 1.4 s or longer, up to 1.5 dB louder |
| Loudest peak with every volume at full: all beats, four tempos with or without bass, the organ | 0.74 of full scale with a full reverb, 0.71 with a full echo, 0.75 with both, 0.69 without. With a full loop: section 4.3 |
| Repeats against the tempo, at 60, 92 and 160 BPM | Within 1 ms |
| Work of one processor core while playing 20 keys a second on the piano | 2% without effects, 3 to 6% with both |
| The same on Strings, the heaviest | 3 to 4% without effects, 6 to 15% with both |
| One press of a key, in the app's own thread | 0.02 ms without echo, 0.05 with |
| One step of a dial of Reverb | 0.1 ms, and no click in a held chord while the size turns |
| All effects of the voice at full on a take of 60 s | 1.3 s at 48 kHz, 6 s at 96 kHz |
| Warmth on a high tone of 5 kHz: sound that is not an overtone | 112 dB below the tone. With the usual sample rate: 34 dB |

- **Only the equaliser works on other apps.** Reverb and the rest do finished music more harm than good, and tuning cannot work on it.
- **Channels:** reverb and echo are set for each MIDI channel. The loop has 16, 17 and 21 to 24, the voice 18, and the echo of the keys 19, 20, 25 and 26. The synth has 32. Before, it had 256, the first
  choice of our FluidSynth library. A test jam sounds the same to the last sample with both.
- On a Mac, the equaliser and the voice are left out for now. Reverb and echo on Fifthwheel's music need nothing from Linux.

### 4.6 The equaliser

Built, on Linux. It changes what every app plays on the speakers or headset in use. It never touches the microphone, and others in a
call hear shared sound as it was before the equaliser.

| Control | Does |
|---|---|
| Dials 1-8 | One band each: deep bass 60 Hz, bass 130, warmth 280, body 600, middle 1300, clarity 2800, bite 6000, air 13000. From 12 dB softer to 12 dB louder. The middle catches, so 0 is easy to find |
| Pad 1 | Equaliser on or off |
| Pads 9-14 | Ready-made curves: Flat, More bass, Less bass, Clear voices, Softer highs, Brighter |
| Pads 15 and 16 | Two curves of the player: hold to save, tap to use |

**The way in.** `pw-cli` holds one of PipeWire's own filter chains (`chain.py`). It is a WirePlumber *smart filter*, which WirePlumber puts
before the default device. Both ways were tried on a private PipeWire 1.6.8 with WirePlumber 0.5.12:

| | Smart filter (chosen) | A virtual output as the default |
|---|---|---|
| Default device | Stays the real one, so dials 1 and 10 work as before | Becomes the virtual one, and is remembered as the player's choice |
| Apps that play already, or were put on the device by hand | Go through it at once | Only those that follow the default |
| Another device | Fifthwheel starts the filter again for the new one | Its output has to be moved by hand. In the test it reached no device by itself |
| A crash | WirePlumber links the apps to the device again, after about 30 ms | Falls back, but the saved choice stays wrong |

- **The filter names its device.** Without a name WirePlumber follows the default by itself, but then an app that shares the computer's
  sound may get the equalised sound.
- **Off means that nothing is there:** no filter and no process. The music then reaches the device bit by bit the same, which a test holds.
  Turning on or off leaves a gap of 40 to 90 ms in what plays.
- **No crash leaves it behind.** The kernel ends `pw-cli` with Fifthwheel (`setpriv --pdeathsig`), and PipeWire ends the filter with `pw-cli`.
- **Never louder.** Everything goes down by the highest point of the whole curve, not of the highest dial, because neighbours add up. It counts
  for the lowest and an endless sample rate, because the high bands are wider at a high one. No tone gets more than 0.07 dB louder. A sum of tones
  can still have higher peaks, because each band shifts them in time. **So very loud sound can still clip.** Calculated with noise
  that was already clipped at full level, the peaks went over it by this much: at -8 dB on average, "Less bass" 1.5 dB, "Softer highs" 0.3 and all bands up not at all; at -5 dB, 2.9, 0.7 and 0.7.
  Full-level square waves went up to 5 dB over. Real music was not tried.
- **No clicks.** PipeWire forgets the sound inside a filter when its settings change, which clicks. So there are two equal chains. The silent one gets
  the new curve, and 50 ms later they fade over in 50 ms. The next change waits 120 ms, because PipeWire may start the fade a block late: with 30 ms there were loud clicks. While a dial turned, all that was added above 3 kHz stayed at least 80 dB below the tone.
- **No delay is added:** 0 samples at 44.1, 48 and 96 kHz.
- **It asks for no sample rate.** PipeWire picks the rate of the device for what plays, also with the equaliser on, and the running filter counts its bands anew. Samples stay 32-bit
  floating point. Files of 44.1, 48, 96, 192, 384 and 768 kHz each ran at their own rate with each band within 0.05 dB. What a real device does with rates above its own is PipeWire's work.
- **The limit is PipeWire's 32-bit sums.** Low bands at high rates get a little noise. It is all near the tone, where the tone hides it best. Each band is a band-pass
  that is added or taken away, which is up to 30 dB quieter at 1 kHz than PipeWire's `bq_peaking` with the same curve. With a 60 Hz tone, the noise below the tone, plain and as the ear weighs it (dB):

| Rate | Flat | More bass | All bands 12 dB up | Work for each block |
|---|---|---|---|---|
| 48 kHz | -154 | -90, ear -113 | -84, ear -102 | 1% of its time |
| 96 kHz | -158 | -80, ear -101 | -73, ear -92 | 2% |
| 192 kHz | -161 | -70, ear -93 | -66, ear -83 | 4% |
| 384 kHz | -164 | -62, ear -86 | -56, ear -74 | 7% |
| 768 kHz | -167 | -54, ear -76 | -47, ear -64 | 12% |

With music-like sound (pink noise, a bass and chords that come twice a second), the noise below the music. "Rounding" is how much the curve itself moves, at most:

| Rate | More bass | Clear voices | Rounding |
|---|---|---|---|
| 48 kHz | -90, ear -103 | -93, ear -114 | 0.01 dB |
| 192 kHz | -72, ear -84 | -74, ear -96 | 0.07 dB |
| 384 kHz | -62, ear -75 | -65, ear -87 | 0.33 dB, at "More bass" |

Less noise at the high rates needs another kind of filter. That is [issue 134](https://github.com/grinco/fifthwheel/issues/134).

- **It needs** PipeWire 1.4 and WirePlumber 0.5, both running. Otherwise the page says so, pad 1 says "Does not work", the sound stays normal, and Fifthwheel tries again after 5 s.
- **Tests** run on a private PipeWire with made-up devices. The equaliser's own (`tests/test_chain.py`) need Fedora in CI, because Ubuntu 24.04 is too old.
- **It cannot work on a device that is itself an effect,** such as virtual surround: WirePlumber leads the sound past it. The page says so, also when the player changes to one.
- **"On" means that the sound goes through it.** When nothing does for 1.5 s, the filter is started again, or the page says what is wrong. That is so while WirePlumber is gone: `pw-cli` lives on, but
  nothing is linked. A shorter moment, or no answer from the audio system, changes nothing.
- **The places of the speakers are those of the device,** also `AUX0 AUX1` of a card in its Pro Audio profile: left stays left. A device with a place that Fifthwheel does not know is refused, because
  stereo in its place would lose some speakers.
- **While dial 1 changes the device, the filter stays as it is** and is started for the new one afterwards. Taken down earlier, an app that was put on the old device by hand could stay behind. That was seen once, in CI.
- **An error in it never stops Fifthwheel.** It is logged once, shown, and tried again.
- **Echo cancelling in calls** should go on working: an app compares the microphone with what it plays, and an equaliser changes that evenly, as a
  room or a speaker does. This is reasoning and was not measured.
- **Not tried:** a real sound card, a Bluetooth headset, a real call, PipeWire's real-time priority in the player's session, and how it sounds.

### 4.7 The sound card while Fifthwheel is silent

PipeWire can run a card at the rate of the music, if it is allowed more than one rate. It changes the rate
only while nothing runs on the card. Fifthwheel's stream always ran, so every song was converted to the rate that was
there first. Now, after 5 s of silence, Fifthwheel lets the card go. It never asks for a rate or changes one: PipeWire
converts its 48 kHz to whatever the card has.

- **How:** the stream is passive (`node.passive`), so alone it does not make the card run. A second node without any sound
  (`waker.py`) is in the same link group and says when Fifthwheel needs the card. Every key, chord, beat, chime and alert
  does that first. While it is needed, that node also keeps the rate as it is (`node.lock-rate`), or the first key after a
  song would switch the card back.
- **The first key after a rest** takes 0.6 ms longer until the synth makes its sound: a median of 2.9 ms against 2.3 ms, and 5.7
  against 5.4 ms at worst (150 keys each). Measured with PipeWire 1.6.8 and a made-up ALSA card.
- **The buffer stays 256 samples** at 44.1 and 48 kHz. PipeWire rounds it down to a power of two, so counted at 48 kHz it became
  128 on a card at 44.1 kHz, and a held note broke up: some 280 gaps in 6 s on a busy computer, and none with 256. Fifthwheel had that
  before too, when it started during a song at 44.1 kHz.

| Other way to let go | First key after a song | Used? |
|---|---|---|
| Leave out the wish for 48 kHz (`node.rate`) only | As now | No. A card that runs is never switched, so nothing changes |
| Pause the stream | Up to 83 ms | No. The card keeps the large buffer of the song |
| Close the stream and open a new one | Up to 94 ms | No |

- **No click from it:** silence stayed silent through 40 rests and wakes. Under a tone at 44.1, 48 and 96 kHz, 480 rests had 96 jumps and the
  same time without rests 97. Those come from the busy computer, where the test runs without real-time priority.
- **It does not rest** while a beat runs, a note sounds or Jam records, because the clock of the sequencer stands still in a rest.
- **Only where every card stays open while idle** (`session.suspend-timeout-seconds` is 0). WirePlumber usually
  closes a card after 5 s, and opening it again would delay the key: 10 to 24 ms with the made-up card, and a real one was not tried.
  There the stream stays open as before.
- **With the equaliser on** (section 4.6) it works the same, so Fifthwheel rests there too. The filter does not keep the card
  running, and Fifthwheel wakes the whole way through it. With a made-up card, 100 of 100 first keys after a rest came out of it, and the card took the
  rate of 18 of 18 songs. Keys also came out after the equaliser or the output had changed, in a rest and during a beat.
  A rest adds as much to the first key as without the equaliser: a median of 3.7 ms against 2.9 ms (150 keys each, on a busier computer than above).
- **The equaliser counts Fifthwheel's stream as an app,** although it is in a link group like a filter. So a rest never looks as if the sound went past the equaliser.
- **If PipeWire itself restarts,** Fifthwheel is silent until it is started again, with or without this chapter: FluidSynth does not open its stream again.
  That is [issue 142](https://github.com/grinco/fifthwheel/issues/142). After a restart of WirePlumber alone the keys sound again. In about 100 tries each, it went wrong once with this
  chapter and once without.
- **Not solved:** a song that starts less than 5 s after the last sound of Fifthwheel is still converted, until
  the card is idle again.
- **Not Fifthwheel's doing:** a USB card whose playback takes its time from its microphone side can only run at the
  rate of that side while it is open. This is a rule of the Linux kernel (`hw_rule_rate` in `sound/usb/pcm.c`). The graph then follows the music, and the card does not.
- **From PipeWire 1.6 on.** With 1.0.5 (Ubuntu 24.04) Fifthwheel sometimes started without any sound, in 1 of 6 tries. Versions in
  between were not tried. With an older one, or if the second node cannot be made, the stream is always open, as before. Ubuntu in CI has
  1.0.5, so the tests of the rest run there on Fedora, beside those of the equaliser.

## 5. Code

Claude Code [hooks](https://code.claude.com/docs/en/hooks) report events to Fifthwheel over local
HTTP. This is built and tested with a made-up Claude in real GNU screen and tmux sessions. It has not been
tried with a real Claude Code session.

| State | Pad | Hook event |
|---|---|---|
| Working | Blue | `UserPromptSubmit`, or a tool finished: `PostToolUse`, `PostToolUseFailure`, `PostToolBatch` |
| Needs you | Yellow, blinking | `PermissionRequest`, `Elicitation`, `PreToolUse` of a question or a plan, or a `Notification` that a prompt is waiting |
| Done | Green | `Stop`, `Interrupt` (the user pressed Esc), `SessionStart`, or an `idle_prompt` notification |
| Error | Red, blinking | `StopFailure` |
| Unknown | White | Was working, but no event for 10 minutes |
| Empty | Off | No session, `SessionEnd`, or its process is gone |

- **Hooks never affect Claude.** `fifthwheel/hook.py` gives up after 0.8 s, and Claude Code stops it
  after 1 s. It prints nothing, always succeeds, and is quiet if Fifthwheel is not running.
- The next event from the session itself replaces Error or Unknown.
- Events apply in the order they arrive. A "tool finished" event within 1 s after Done is late and
  ignored. The 1 s is a guess, to be measured with real sessions.
- A subagent can set Needs you, even after Done. Its answer brings back what the session itself
  was doing. A subagent never sets Working, Done or Error.
- `Interrupt` needs Claude Code 2.1.335 or later. An older one skips it, and the pad stays blue
  after Esc until the `idle_prompt` notice a minute later.
- Needs you ends when the tool that asked finishes, the batch of tools it was in ends, or the turn
  ends. No hook event reports an approval, so the pad stays yellow until the approved command
  finishes.
- **Pads:** a session keeps its pad until it ends, also through `/clear`. A ninth session waits
  for a free pad, and the page says so. After Fifthwheel restarts, a session appears at its next
  event.
- Dial 1 or a session pad selects. A pad also brings the session's window forward, if its
  GNU screen or tmux session is open in a terminal.
  - **GNU screen:** it uses the window number Claude started with, so after renumbering windows it
    can show the wrong one. Typing does not rely on that number.
  - **tmux:** the pane's number never changes. If only another tmux session is open, and in one
    terminal, that terminal switches to Claude's session.

**Practising while Claude works.** In Jam and Lessons the page header has one line about the
sessions, for example "Claude: website is working, 3 min". There is no change of mode
and no new control: the menu leads to practice and back. A sound (section 5.2) comes only while nothing plays.

- **News stands out** in a yellow box with words: "Claude needs you: notes", "Claude stopped on an
  error: notes" or "Claude is done: website". It stays until the player has been in Code mode,
  the session's state changes or its terminal closes. After that, a session that still needs an answer or stopped on an error is
  in the quiet line, and one that is done is not mentioned.
- Starting a session or pressing Esc in it is no news, because the player did it.
- Each state names one session and counts the others: "website is working, and 2 more".
- **In a call in Meet or Slack the line is hidden.** Without the Chrome extension Fifthwheel does not know about
  a call, so the line stays.
- It holds folder names, states and minutes, and nothing else. `/guitar` does not show it.

**Quick actions** are saved prompts such as "Continue with the next step". There are two sets of
eight in `fifthwheel/code.py`, then the player's own, and dial 5 picks the set. The first press arms: the pad blinks and
the page shows the exact text and target, above the prompts so that a small window never hides it. A second press within 3 s sends. Selecting another
session or set, a mode change, or the session leaving Done disarms.

`fifthwheel/terminal.py` is the only code that types into a terminal. It does this, and refuses with
a reason on the page at the first step that fails:

1. The process is the same Claude as when the action was armed, by number and start time. It is in
   front in its terminal.
2. Find its window, and see that it is wide enough for the text on one line.
   - **GNU screen:** the process is below that session's own process. Windows can be renumbered, so
     for a moment Claude's own terminal gets a made-up title, and GNU screen says which window has
     it. The old title is then put back.
   - **tmux:** the server is the user's own. It says which terminal the pane has, and that must be
     Claude's, with Claude below the pane's first process. The pane must not be in copy mode, and
     its window must not copy what is typed to all panes (`synchronize-panes`).
3. The window shows Claude's prompt between two lines, and it is empty.
4. The process is still the same and in front, and the session is Done. In tmux, all of step 2 for
   the pane still holds. Type the text without Enter.
5. The prompt now holds exactly that text, and step 4 still holds. Press Enter.

- It needs tmux, or GNU screen 5. Version 4 of GNU screen leaves Claude's prompt out of the copy, so
  every action is refused there. Tested with tmux 3.4 and 3.7c and GNU screen 5.
- **One inside the other:** the hook script reports the inner one, because Claude's keys come from it.
  That is the first of the two servers above Claude's process. A pad then brings the window forward
  in the inner one only.
- If step 5 fails, the text may stay at the prompt without Enter, and the page says so.
- **A grey suggestion counts as text**, because a copy of the window has no colours. Setting
  `promptSuggestionEnabled` to false in Claude Code avoids those refusals.
- A gap of some 50 ms between check and typing remains, so saved prompts must be harmless
  if they land in a shell. The same holds if tmux starts to copy typing to all panes in that gap. They hold only letters, spaces, commas and full stops, because GNU
  screen and Claude give other characters a meaning.
- Where a GNU screen session is open in a terminal, sending takes about 3 s. GNU screen shows each
  answer on its message line and reads nothing from the window meanwhile.

**The player's own prompts** are in `~/.config/fifthwheel/prompts.toml`, one `[[set]]` table each, read by
`fifthwheel/own_prompts.py`. The [guide](GUIDE.md#add-your-own-prompts) lists the settings.

- **Every rule above holds for them too.** The characters are checked with the same `SAFE_TEXT` twice: when
  the file is read, to explain a mistake, and in `terminal.py` before anything is typed. Whether a prompt is
  harmless in a shell is up to the player. The capital letter at its start helps, because hardly any
  command has one.
- **The file is read at the start and each time Code opens.** Leaving Code has disarmed by then, and a text
  that is being typed does not change and gets no Enter. The set stays chosen by its name, in any
  capitals. If it is gone, the first set is chosen. The choice is not kept for the next start.
- **At most 6 sets of 8.** With the two built-in ones, dial 5 then has at least 18 of its 128 positions for
  each set, and at least 10 for the first and the last, once dial and value have met. Opening Code or the first move of the dial never changes the set.
- **A mistake** in a prompt leaves only its pad empty, so the others keep their places. A line that cannot be read
  leaves out its set. The page shows the first mistake and how many more there are, and the log has all.

### 5.1 Focus timer

Dial 2 sets the focus: off, or 5 to 60 minutes. Dial 3 sets the break: 5 to 30 minutes. Both go in
steps of 5. `focus.py` holds the logic, and Code hands it the two dials.

- **There is no start button.** The countdown starts when dial 2 has rested for 2 s, and stops at once at 0.
  When nothing counts, any touch of dial 2 starts it, also one that leaves the length as it is.
- While a focus or its break counts, dial 2 starts a new focus only if it rests on another length. A
  brush of the dial changes nothing.
- Dial 3 also changes a break that has begun. Nothing ends while a dial is still turning.
- **The break starts by itself** after the focus. After the break the timer waits, and the page says
  how to start again.
- **It goes on in every mode**, by the clock. The header shows it everywhere, and Code shows it
  larger. While the computer sleeps, it stands still.
- In a break the page suggests Jam or Lessons, in Code and Call. It never changes the mode.
- **Two soft notes** mark each end: down for the focus, up for the break. They have a MIDI channel of
  their own, so they touch neither held notes nor the beat nor the keys' instrument. Dial 16 is their
  volume. Weighted for the ear, they are 4 dB softer than a chord of Jam at the first volumes. Nobody has
  judged them by ear yet.
- **No sound** in a known call in Meet or Slack, after the extension was lost in one, while Fifthwheel is muted,
  and while a chord, a key or the beat sounds in Jam or Lessons. The page still shows the change.

### 5.2 The "Needs you" sound

One soft, short note of a marimba says that a session has started to wait for the player. It sounds in every mode.
Nobody has judged it by ear yet.

- **After 5 s, not at once.** A question answered within that time makes no sound. No hook event reports an
  approval, so a command that the player approved at once and that then runs longer than 5 s still sounds, once.
- **Once for each question.** Reminders of the same one are silent. A new question sounds also while an approved
  command keeps the session at "Needs you", because it may come from another subagent.
- **No burst:** one note is for every question asked by then, in all sessions. Two notes for questions are at
  least 5 s apart.
- **Silent by the rules of the focus timer:** in a known call in Meet or Slack, after the extension was lost in one, while
  Fifthwheel is muted, and while a chord, a key or the beat sounds. It is then left out, not
  played later. The page shows who waits.
- **In a focus it sounds,** because a session that waits holds up the work that the focus is for. **In a break
  it does not:** the break is for something else, and has its own sound at its end.
- **Dial 4 is its volume,** down to "Off", and dial 16 counts too. When dial 4 has rested for 0.4 s on another
  value, the note sounds once, by the same rules for silence, but also in a break.
- **It starts at 70%.** Weighted for the ear, that is 2 dB softer than the two notes of the focus timer. At 100% it
  is as loud as a chord of Jam at the first volumes. It has a MIDI channel of its own.

### 5.3 The brightness of the page

Dial 7 goes from 100%, the first value, to 80%. The state carries it, and `style.css` multiplies every
colour of the page by it, in every mode.

- **80% is the limit** because small text on a red card, such as "Mic muted", then still has a contrast of
  4.6 to 1. The usual minimum is 4.5. At 70% it would be 3.8. A test works this out from the colours in `style.css`.
- At 80% a white area gives about 60% of its light.
- **`/guitar` always keeps its full brightness,** because it is read from two or three metres away.
- **Dial 7 in Call is not built.** Call's page shows dials 9-16, so it would first need a place for dial 7.

## 6. Call

The pads and the mute rule are built in `fifthwheel/call.py` and tested with made-up
microphones and a made-up Meet. In a real Meet call the camera, raise hand and Leave have worked.

**Below, "Meet" also stands for a Slack huddle in Chrome**, unless the text names Slack. Section 6.7 has the
differences.

### 6.1 Pads

| Pad | In a Meet call the extension controls | Otherwise |
|---|---|---|
| 1 Mute | Meet's own mute | System microphone mute |
| 2 Hold to talk | Meet's own mute | System microphone mute |
| 3 Camera | Meet's own camera button | Off: Linux has no system camera switch |
| 4 Raise hand | Raise or lower | Join, from 10 minutes before the start of a meeting until 10 minutes after it (section 6.6). Otherwise off |
| 5 Leave | Two presses within 3 s | Off |

Mute and camera come first. Raise hand and leave follow once those two are solid.

- **Lights:** mute and camera are red when off, green when on, and blinking white when
  unknown. Hand is yellow when raised and blue when down. Leave is blue, and blinks red when armed. A
  hand that is unknown is dark, because a press would do nothing: so each pad that is lit does something.
- **Turning the camera on takes a half-second hold**; turning it off is one press. A stray
  touch can hide the user but never show them.
- **Pads 6-8 are dark.** Until 25 December 2026 they wrote down the time of an action item, a decision or a question. The
  player found no use for it (issue #153). Files from before stay in `~/.local/share/fifthwheel/marks/`.

### 6.2 One rule for mute

| State | When | Pad |
|---|---|---|
| Muted | Meet or the system microphone is confirmed muted | Red |
| Live | Both are confirmed live | Green |
| Unknown | Anything else | Blinking white |

Meet's state counts only during a call the extension controls. From the moment something is
asked to open, its last "muted" or "off" is no longer believed, because it may be out of date.
The state is then unknown until a new answer comes, for at most 1.5 s in Meet.

- **Mute** presses Meet's button in a controlled call, and the system mute otherwise. If Meet's
  state is unknown, or Meet is not muted 1.5 s later, the system microphone is muted too.
- A system mute that fails is asked for again every half second until it is confirmed.
- **Unmute** clears both, so nobody talks into a Meet that looks live while the system mic is
  off. The page always says which of the two is muting.
- Changes made elsewhere, in Meet or in the desktop, show on the pad.
- **Dial 9** follows the same rule: its tap does what pad 1 does, in every mode.
- System mute acts on the microphone the call records from, or the default one if nothing
  is recording. The page names it. If the source changes while muted, the new one is muted.
- **Losing the extension mid-call:** unless the last state was confirmed live without
  push-to-talk, Fifthwheel mutes the system microphone at once. The pads fall back to system
  control and the page says so. When the extension returns, the rule above applies again.
- **The camera has no fallback.** If the extension is lost while the camera is on or unknown,
  the camera pad blinks white in Call mode, and the page bar and a desktop notification say
  "Your camera may be on. Check Meet or Slack." They stay until the state is known, or the
  notification's Dismiss button is pressed.
- **Push-to-talk** works only while muted. It opens whichever of the two is muted, and closes
  the same ones on release. It also mutes if the MiniLab disconnects, the mode menu opens, or a
  call starts or ends. Fifthwheel renews the hold several times a
  second; the extension mutes Meet by itself about 1 s after the renewals stop. For the system mic,
  a marker file is written before it opens and removed after it is confirmed muted. Without the
  marker it does not open. The service's stop step (`python -m fifthwheel.call`) and the next
  start both mute every microphone if they find the marker, because the one that was open may no
  longer be the default. The marker names it, and stays until that one is seen muted or the
  player unmutes.
- **A MiniLab that is unplugged** while pad 2 is held is noticed within 2 s, or
  about 4 s if it is plugged back in at once. The microphone stays open until then.

### 6.3 The extension

It is tested on made-up pages. In a real Meet call the camera and Leave have worked. A real huddle has never been tried.

- It runs only on `meet.google.com`, on `app.slack.com` and in empty windows that Slack opens. It finds the mute, camera, hand and leave buttons,
  presses one only when its state differs from what was asked, and reports the state it reads
  back. No confirmed state within 1 s means unknown. It never guesses.
- **Two parts:** a background worker holds the WebSocket and sends a message every 20 s,
  which Chrome needs to keep it running. A script in the Meet tab reads and presses the
  buttons and holds the push-to-talk timer, so it can mute even if the worker dies. It mutes at
  once when it loses the worker, or the worker loses Fifthwheel. Chrome slows timers in hidden
  tabs, and the delay must stay under 3 s. On a made-up page, with a tab hidden for a few seconds,
  the press came 0.9 to 1.1 s after the renewals stopped. Stage 3 measures it on a real call.
- **A press that Meet does not answer** is never repeated within 3 s, because two presses would
  cancel each other out. After that, switching off is tried again. Switching on is given up
  after 1 s. Letting go of push-to-talk before Meet has shown the first press still ends muted.
- **A renewal that comes too late** does not open the microphone again. Only a new hold does,
  and only from muted.
- **"In a call"** means the leave button is present, so the lobby does not count.
- Meet offers no public interface for this, so a Meet redesign can break it. The buttons are
  found by structure, not by label text, so Meet's language does not matter. A button that is
  missing, there twice, or without a clear state is unknown and is never pressed.
  [The extension's page](../fifthwheel/extension/README.md) lists what it looks for and how
  sure we are.
- **Leaving** presses Meet's leave button. If Meet then asks whether to end the call for
  everyone, the answer is left to the mouse.
- **Two calls at once:** mute and camera off act on all of them. Everything else is off, and the
  page says "Two calls are open", until only one is left. The mic counts as live and the camera
  as on if either is, and as unknown if either is unknown.
- **More apps later:** each site is one file that answers the same questions: in a call, mute,
  camera, hand, leave. A site may answer "not supported", and that pad stays off. Meet and Slack are
  built. Teams and Zoom would need their browser versions; an extension cannot reach desktop apps.
- It is installed by hand with Chrome's developer mode, once. `fifthwheel --extension` copies it from the package to
  `~/Documents/fifthwheel-extension`, which Chrome as a Flatpak can read too. Its manifest pins a `key`, so its id is the same on
  every install. It asks for no permissions beyond running on those two sites and in the empty
  windows that Slack opens. `scripting` is only for giving its script to tabs that are open already.
- **It updates itself** (`extension_folder.py`). At its start Fifthwheel brings that folder up to date, if it holds our extension.
  With each message the extension says its version. If that is not the one in the folder and no call is open, it is
  asked to load itself again, and it checks for a call once more. It then gives the new script to open Meet and Slack tabs.
  - Fifthwheel asks at most 3 times in one run, so an extension loaded from another folder cannot reload for ever. The log then says so.
  - **Each change of the extension needs a new version in its manifest,** or Chrome loads it only at its next start.
  - Chrome does this only with Developer mode on. A huddle that is open while the extension is installed is not seen until the next one.
  - Not on a Mac yet: a look into Documents may ask the player for permission there.
- **A click on its icon opens a small window** (`popup.html`) that says in words whether Fifthwheel is
  connected, whether a call is open, and for each button whether it was found and its state. "Unknown" on
  Fifthwheel's page does not say why; this does.
  - It only shows: no buttons, nothing saved, no permission. The page script counts the buttons. The worker
    does not pass that number on to Fifthwheel.
  - Opening it does not connect the worker to Fifthwheel, because a new connection would clear the warning about a lost one.
    So without a Meet or Slack tab it cannot say whether Fifthwheel runs.
  - It cannot see a tab that was open before the installation, because that needs a permission. It
    says that no tab has reported, and to reload it. While the worker starts, it says "Checking...".
- **It is ready for the Chrome Web Store, but not in it.** `tools/pack_extension.py` makes the
  package, and [its page](CHROME-STORE.md) has the texts, the privacy policy and the owner's steps.
  The store gives its own key at the first upload. That key then replaces the pinned one, so that
  the folder and the store version have one id. Two ids could be installed side by side: every
  call would count twice, and both would press the mute button.

### 6.4 The meeting timer

Built in `fifthwheel/meeting.py`, and tested with a made-up clock and a made-up extension.

- **It knows only calls in Google Meet and Slack huddles**, through the extension. It counts from the first report of a call,
  so a restart of Fifthwheel during a call starts again at 0. A second open call changes nothing.
- **Dial 2 sets the planned length:** off, or 5 to 120 minutes in steps of 5. **Dial 3 sets when to
  warn:** 1 to 15 minutes before the end, 5 at the first start. Without a call dial 2 changes nothing.
- **The warning is one more line among the warnings of every mode's page:** "5 minutes left.", counting
  down, then "Time is up." and how far over. It makes no sound, because the others in the call could
  hear it, and it changes no light.
- **A gap of less than 60 seconds does not end the call.** Reloading the page looks like leaving it, and
  joining again takes some seconds. The price: a new call within those 60 seconds goes on with the old
  time and length. Longer would make that more likely when one meeting follows another.
  During the gap the page shows the time only while the extension is lost, because the call may still be
  on. After it the length is off again, also when the extension stays lost, as after closing Chrome.

### 6.5 The sound device

Dial 1 in Call steps through the output devices, with 4 ticks for each, as for sessions in Code.
The page lists them with their volume, because a new device can be much louder. The switch comes
when the dial has rested for half a second, so passing over a device does nothing. Leaving Call
before that drops the choice. Linux only: on a Mac the page says that it is not available.

- **What is in the list:** outputs that belong to a device (`device.id`, so sound cards, USB and
  Bluetooth) and whose port in use is not reported as unplugged. Virtual outputs, such as
  effects, and network speakers are left out. If one of those is the default, the page names it and the dial
  goes from it to a real device, but not back.
- **What moves:** `pactl set-default-sink` changes the default, and most sound follows it by itself, as
  does Fifthwheel's own. After about 0.4 s, `move-sink-input` moves what is still on the old device because
  someone once put it there. From then on that follows the default too. A move is asked for again until it is seen:
  on a busy computer PipeWire sometimes said yes and did nothing.
- **What stays:** sound on any device other than the old default, because the player chose that, and
  streams that say they may not be moved (`node.dont-move` or `node.dont-reconnect`).
- **Nothing else changes:** no volume, no mute and no microphone. Dial 10 then controls the new device. A turn of
  it that was still waiting is dropped, or it would give the new device the old one's volume.
- **By name, never by place.** A chosen device that disappears is not replaced by its neighbour: the
  page says it is gone, and the sound stays. A refused switch changes nothing. If the new device
  is not the default within about 2 s, or another one becomes it meanwhile, the old one is set again, and what was moved comes back with it. If going back fails
  too, the page says that. The log has one line for each switch and each failure, with the device's
  name as the page shows it.
- The switch has a task of its own, so muting the microphone never waits for it.
- Fifthwheel does not remember the device. PipeWire does.

### 6.6 The next meeting

Off until the player writes `calendar = "https://..."` in `~/.config/fifthwheel/config.toml`. Tested
with made-up calendars only.

- **A program of its own reads the calendar** (`calendar_reader.py`), once every 5 minutes. It gets
  the address on its standard input, fetches the calendar, and answers with the start, the end and
  the join link of the next 12 hours. Then it ends, and everything else in the calendar is gone with
  it. A thread would hold up the music, and nothing could stop it: 4.6 MB with 5000 events take about
  2 s. The app ends the program after 60 s.
- **Limits:** 20 MB, 3 redirects, 1 GB of memory, 1 s of computing for one series of events. An event
  that is damaged or takes longer is left out, and the log says how many. So one odd invitation
  cannot switch the rest off.
- **After a failure** it tries again after 1 minute, then 2, 4, 8, 16 and at most 30. The page says
  "Calendar not available". What was known before still counts, because it is at most 12 hours.
- **The wait goes by the clock on the wall,** so it looks at the calendar within 10 s of the computer waking up.
- **Left out:** all-day events, cancelled ones, and those the player declined. Only the player's own
  answer counts. Who that is comes from the address or the calendar's name, where Google puts
  the email address. If neither has one, nothing counts as declined.
- **Times** are compared in UTC. A time without a zone is in the calendar's zone (`X-WR-TIMEZONE`),
  or else in the computer's.
- **Which meeting:** the next one to start, if that is within 10 minutes. Else one that started less
  than 10 minutes ago and has not ended. Else the next one. If two start together, one with a link
  comes first. The pad follows the same rule, but looks only at meetings with a link, and its card
  says when that one starts. So a break in the calendar does not take the pad away.
- **Which link:** the first one that is allowed (section 7), looking at the calendar's own fields first:
  `X-GOOGLE-CONFERENCE`, `CONFERENCE`, `X-MICROSOFT-SKYPETEAMSMEETINGURL`, then `URL`,
  `LOCATION`, and the description last, because it often has other links.
- **Pad 4 is Join** in Call mode, while no call is open and the extension was not lost in one.
  A press opens the link in the default browser and does nothing more. Joining is a click in Meet.
  A second press within 3 s does nothing. For 5 s the page says "Opening the meeting in your browser".
  It does not say that it opened, because the browser gives no answer.
- **When a call begins, ends or is lost,** pad 4 does nothing for 1 s, if there is a calendar. This holds
  even without a meeting to join, because news from the calendar can come at that moment. So a press meant for
  Join never raises the hand, and one meant for the hand never opens a page.
- **The page** has the minutes in Call mode. The top line has them in every mode for the last 10.
- **Libraries:** `icalendar` (BSD) reads the format, and `recurring-ical-events` (LGPL 3 or later)
  works out repeated events with their exceptions. That is hard to get right in own code. With what they
  need they take about 8 MB, a third of it time zones. Only the reader loads them. The LGPL
  allows use from a program with another licence; the package does not contain them.

### 6.7 Slack huddles

Built from what other open projects say about Slack's page, and tested on a made-up one. The same
rules, timer and code as for Meet apply (`call.js`); only `slack.js` knows Slack.

- **A huddle has its own window**, which starts as `about:blank` and is filled by the Slack tab. The
  manifest's `match_about_blank` lets the script in. It covers only empty windows that Slack
  itself opens, so it needs no further permission.
- **One huddle is one call.** The Slack tab shows a leave button for the same huddle, but no
  microphone or camera. So "in a call" means the leave button and at least one of those two in one
  window. If Slack ever shows them in two windows, that counts as two calls, and Fifthwheel can only
  mute.
- **The timer in the huddle window** may be slower than in Meet when the window is hidden for long.
  Chrome spares pages in a WebRTC call, but the sound of a huddle is said to run in the Slack tab.
  Only a real huddle can tell.
- **Slack must be in English.** Its buttons are found by structure, but their state is only in their
  label, such as "Unmute microphone". In another language the state is unknown: pad 1 then mutes
  the system microphone, and nothing in Slack is pressed. The microphone's icons do not help,
  because two projects read them in opposite ways.
- **Slack's keyboard shortcuts are not used.** They switch without showing which way.
- **Raise hand is not supported.** In Slack it is a sticker from a menu. Pad 4 says "Not in Slack".
- **Closing the huddle window** ends the call for Fifthwheel. If that cuts off push-to-talk, the
  system microphone is muted. If the huddle goes on in the Slack tab, Fifthwheel does not know: Slack may still hear
  the player, and pad 1 mutes only the system microphone. Music comes
  back, the focus timer may sound and pad 4 can be Join. Only a real huddle can tell whether it goes on.
- **What acts on "in a call" does the same as in Meet:** Call mode opens, the meeting timer counts, music and games
  go down, and the focus timer is silent. Slack and Chrome are never turned down (section 3), so the huddle itself stays as loud.
- **Pad 4 is never Join in a huddle,** also shortly before a meeting. That would open a second call beside the first.
- **A Meet call and a huddle at once** are two calls: mute and camera off act on both, and nothing
  else works until one is left.

## 7. Safety and privacy

- The server listens on 127.0.0.1 only (a tablet has [its own](#on-a-tablet)) and rejects requests with another `Host` or a
  foreign `Origin`. Hook requests must carry a custom header, which a web page cannot add
  without permission from the server.
- The extension connects by WebSocket to the same address. The server accepts it only with
  the extension's pinned id as `Origin`, which a web page cannot fake. The worker opens the
  connection, because one opened from the call's page would carry that site's origin. That id opens only
  the extension's own address, and nothing else opens that one, not even Fifthwheel's page.
- The network can report session events and call state, and read the display. Call state can
  open Call mode (unless `auto_call_mode` is off), can cause a mute and can turn music and games
  down (unless `quiet_in_calls` is off). Nothing sent to the
  server can type, unmute the system mic or change any other setting. Only the MiniLab can
  unmute it. This assumes other programs run by the same user are trusted.
- The tray icon can open the page and quit, and only programs of the same user can reach it, over
  D-Bus. The server has no address for either.
- The extension sends button states, the number of open calls and which of the two sites each is on. It never reads or sends
  names, chat, meeting titles or links.
- **The calendar's address is a secret:** whoever has it can read the whole calendar. It is only in the
  config file and in memory. It is never on the page, in the log, in an error, in a program's arguments or in
  `settings.json`. The log warns, without the address, when other users can read the file.
- The calendar is asked for by https only, also after a redirect. That request goes to the address the
  player wrote, and to where that one redirects, at most 3 times. It is the only one Fifthwheel sends
  out while it runs.
- Of the calendar, the app keeps only the start, end and join link of the next 12 hours, in
  memory. Titles, people and descriptions never reach it, and the reader's errors are thrown away
  because they can quote them. The page gets the minutes and the kind of link, never the link, because
  the screen may be shared.
- **Strangers can write into a calendar** by sending an invitation. So a join link must be https, with
  the host `meet.google.com`, `zoom.us`, `teams.microsoft.com`, `teams.live.com` or
  `app.slack.com`, or a real subdomain. It must also look like a meeting on that site, because the same sites
  have help pages and redirects. The address is taken apart to check it. One with a user name, a port, a
  backslash or anything but plain ASCII is refused. It is checked again before it is opened.
- **No link opens by itself.** Only a press of pad 4 opens one, with `xdg-open` and without a shell.
  systemd would write the link in its log as the name of the service, so the service gets another name,
  and what the browser prints is thrown away.
- A recording today holds only what Fifthwheel played (section 4.2). The voice of section 4.4 is the one exception. It stays on this computer. The server never gives
  it out, and nothing from the page or the network can start one.
- **The microphone is recorded only for the voice of section 4.4**, and only when all of this holds:
  - The player chose an input in Effects since the last start. It is never remembered, and "Off" is the first choice.
  - The player pressed pad 13 for this take. Nothing on the page or from the network can do that.
  - No call is open, as far as the extension or Slack's page says, and no other program is using a microphone. A call that Fifthwheel cannot see
    may be going on there. If either begins during a take, the take ends and is thrown away.
  - The system microphone is not muted. Fifthwheel never unmutes it for a take, but says "Microphone muted. Tap dial 9".
- **Never another source.** When an input goes away, PipeWire goes on with another one by itself, or with what the speakers play, and that may be a call. In
  a test it did. So the recording has `node.dont-reconnect`, `node.dont-fallback` and `node.dont-move`, and ends instead. Before anything is kept,
  Fifthwheel also checks that it is linked to the chosen input, and again after each change of the sound system.
- **It ends with the app,** also when the app is killed. A stop waits for the tuner to end before the folder with the takes is deleted. `tied.py` asks the kernel for that. `pw-record` alone would end when nobody reads from it any more,
  but FluidSynth 2.3 blocks that signal for every program the app starts, and in a test the microphone stayed open.
- Dial 9 stays with the microphone of the desktop. An input that only the take uses is not muted or opened by it.
- **It is open only for a take.** It opens while the take waits for its bar, at most one bar earlier, and for at most 0.5 s after it (section 4.4). What came earlier than 0.1 s before the first bar stays in memory
  and is dropped before anything else is done with it. While it is open, every mode's page and `/guitar` say
  "Recording your voice", and the pad is lit.
- **The take is in memory** and, for the tuner and the synth, in a private folder (`voice`, beside `settings.json`) that is emptied at a stop and at the next start. A file in the player's music folder is made only
  when a recording runs (section 4.2): the jam with the voice in it, and each untouched take that played in it, under the same name with "voice 1", "voice 2" at the end. The page names
  how many. They are the player's files: Fifthwheel never deletes them. A take that was dropped is never written.
- The server never gives a take out. For each take the log says only that the microphone opened, for how long, and whether the take was kept or why not.
- What the player set stays in one file on this computer (section 2). It holds song titles, and
  nothing about the microphone, calls or Claude. A second one, `quiet.json` (section 3), holds names
  of apps and their volumes from before a call.
- From hooks it keeps only session id, folder name, state, tool name and window, in memory. For
  tmux the window includes the path of its socket. To
  tell sessions apart it also keeps Claude's process number and start time, and which subagent
  is asking. The hook script drops prompts and code before sending. Nothing is logged. Text is
  displayed as plain text.
- To check a prompt, Fifthwheel has GNU screen copy that window to a private temporary folder, and
  deletes the copy at once. To tell when GNU screen is ready it does the same with the window in
  front. tmux hands over its copy without a file.
- Fifthwheel connects only to a tmux socket that the user owns, whatever a hook request says.
- A hook request with any `Origin` is refused, even the page's own.
- Setup (`uv run fifthwheel-hooks`) shows the change to `~/.claude/settings.json`, asks first, and
  keeps a backup.

### On a tablet

Issue #161. A tablet as a music stand needs the pages in the home network. `tablet = true` in `config.toml` turns that on. It is off
otherwise, also when the file cannot be read.

- **A server of its own** (`tablet.py`) listens on the port after the first one's, so usually on 8766. It has only the two pages, their files and their state.
  The addresses of the extension and of the Claude Code sessions are not in it, so no mistake in a check can open them. The
  first server still listens on 127.0.0.1 only.
- **Only to look at.** Whatever a page sends is ignored, as on this computer.
- **Only the music.** `public()` names what goes out: in Jam and Lessons the mode's own view, dials and pads, whether
  the MiniLab is connected and whether a recording is being made. Something new on the page stays here until it is added there, and a test
  fails when the view of Jam or Lessons gets a new part, so that somebody decides. In other modes the
  tablet only hears "not in Jam or Lessons", because "Call" would say that the player is in one. The mixer and the views Tracks and
  Effects can name apps and microphones, so they are left out too.
- **A secret in the address,** 128 random bits. Any other address gets a 404. It is kept in the data folder in a file that only the
  player can read (if others can, a new one is made), so the tablet can keep a bookmark. To make a new one, delete `tablet-address` there and start again.
- **The address is shown only on `/tablet`** of this computer, with a QR code (made by `segno`, here). It is not on the main page and not in
  the log, because the screen may be shared.
- **Names are refused:** `Host` must be the number and port of the connection itself. A web page elsewhere that points its own name at this
  computer would arrive with that name. `Origin` must be the same. Only addresses of private networks are served, and at most 8 pages at a time.
- **The main page says it is on,** and how many pages are open.
- **What is left:** it is plain http, so somebody who can listen in on the network can learn the address and see the music pages. That
  is accepted for music in a home network. In a network of strangers, leave it off.
- **The firewall** is the player's. Fifthwheel never changes it. Fedora Workstation lets this port through by default.
- **A slow tablet** has a task of its own, so it never holds back the page here.

## 8. Stages

Each stage is usable on its own. The order can change after stage 1.

| Stage | Delivers | Done when |
|---|---|---|
| 0. Hardware check | A small test script | The table below is answered on the real device. Done, except the exact delay: the player judged it instant |
| 1. Jam | Chords, wheel, safe notes, beats, display. Added after the first play: styles, held chords, louder chords for harder hits | Used in a real jam, where a guitarist finds that the styles fit; lights match cards |
| 2. Mixer and system mute | Second dial row, mute, the mode menu, push-to-talk (built) | Pad and PipeWire agree whichever changes first; a crash or mode change during push-to-talk leaves the mic muted |
| 3. Meet extension | Mute and camera, then hand and leave (built, first tried in a real Meet call on 25 December 2026) | Used on real calls for one day before stage 4. Pad and Meet agree on mute and camera whichever is pressed first; stopping the extension, the worker or Fifthwheel during push-to-talk leaves the user muted; stopping the extension with the camera on shows the warning |
| 4. Code | Session lights and quick actions (built, not yet tried with real sessions) | Two live sessions show correct states; every refusal rule is tested |
| 5. Lessons | Eighteen songs, from pads to real chords (built) | A beginner learns one of them start to finish |
| 6a. Views and the equaliser (built) | Section 3.1, and the equaliser with its own section 4.6 | Bands turn while a jam goes on. Off, nothing is in the path of the sound; after a crash the normal sound is back |
| 6b. Tracks and the loop (built) | Section 4.3 without the voice and the parts | A loop of two layers stays in time for 10 minutes and follows the wheel |
| 6c. Voice and tuning (built) | Section 4.4 | A sung line lands on the notes and on the beat, and the microphone is open only as section 7 says |
| 6d. Reverb, echo, even out, warmth (built) | The rest of section 4.5 | A recording has the same effects as were heard |
| 6e. Verse and chorus (built) | The rest of section 4.3 | A song of two parts plays from start to end by itself |

| Stage 0 question | If the answer is bad |
|---|---|
| Is pad-to-sound delay under 30 ms? | Tune PipeWire and FluidSynth buffers; otherwise try another synth |
| Does the pad colour message work, how fast, and do colours survive a press? | Resend colours or blink more slowly; if it fails completely, the page alone shows state |
| Do both pad banks send distinct notes? | Beats and quick actions share pads 1-8: a short tap of dial 1's click swaps between the two sets |
| Does the dial 1 click send press and release? | Hold pad 8 for half a second to open the menu; a shorter press does its normal job on release |
| Do all 16 dials report separately? | Hold pad 16 to switch the first row to volumes |
| Do dials report relative turns? | Use the difference between absolute readings |
| Can a systemd user service reach PipeWire and the MiniLab? | Start it from the desktop login instead |

**Results on the real device, 2026-12-24** (MiniLab mkII, Audient iD4, `tools/hwcheck.py`):

| Control | What it sends |
|---|---|
| Keys | Notes on channel 1, with velocity |
| Pads 1-8 | Notes 36-43 on channel 10, with velocity and pressure |
| Pads 9-16 | Controllers 22-29 on channel 1: 127 on press, 0 on release |
| Bank button | SysEx `F0 00 20 6B 7F 42 02 00 00 2F vv F7`, `vv` = 7F on press, 00 on release. It does not say which bank is now active |
| Shift | SysEx `F0 00 20 6B 7F 42 02 00 00 2E vv F7`, `vv` = 7F on press, 00 on release. Tried on 25 December 2026. A normal tap lasts about 0.7 s |
| Dials 1-8 | Controllers 112, 74, 71, 76, 77, 93, 73, 75 |
| Dials 9-16 | Controllers 114, 18, 19, 16, 17, 91, 79, 72 |
| Clicks | Dial 1: controller 113. Dial 9: controller 115. 127 on press, 0 on release |
| Strips | Pitch bend, and controller 1 for modulation |

- **Shift has uses inside the MiniLab,** by [its manual](https://www.bax-shop.be/downloads/products/9000-0030-7769/minilab-mkii_manual_1_1_en.pdf) (version 1.1, sections 2.1, 3.2.1 and 4.2): while it is held, one pad lights up
  to show the current memory, a pad recalls another of the 8 memories, and a key sets the MIDI channel of the keys. Fifthwheel cannot prevent
  that. So it sends all lights again after each press and release of Shift.
- **A key that is held when Shift goes down** goes on sounding, and Shift does not cut it off. If it is let go while Shift is down, the MiniLab may
  not send that, because it then uses the keys to choose a channel. Not tried on the real MiniLab. Such a note ends when the same key is pressed and let go again, or with
  Shift twice.
- **Fifthwheel expects memory 1.** By the manual, the MiniLab loads it when it gets power, and it cannot be overwritten. In it pads 1-8 play
  notes and pads 9-16 control, like in the table above. That the real device was in memory 1 for this table was not written down, and the way back, Shift with the first pad, was not tried.
- **Dials 1 and 9 are relative**, centred on 64. The other 14 are absolute, 0-127, and stop
  sending at the ends. The first reading only shows where a dial is. After that, value and dial
  each cover the same share of what is left, so nothing jumps and both reach the ends together.
- **Pad colours work** with `F0 00 20 6B 7F 42 02 00 10 7n cc F7`, `n` = pad 0-F. Blinking
  twice a second works. Each bank kept its own colours through a bank
  switch in one test, but in an earlier one the second bank's colours did not show.
- **Delay:** the player judged the piano instant. PipeWire ran 256-sample buffers, about 5 ms.
  The full delay from key to sound was not measured.
- FluidSynth's PipeWire output works once `pw_init()` is called first.
- **A systemd user service can reach** the MiniLab and the iD4, while the user is logged in to
  the desktop.
- **Still open:** the measured delay from key to sound. In software a key reaches the synth in
  0.2 ms, 5.3 ms at worst while a mixer dial turns, before the 5 ms of buffering.
- **First play of Jam, 2026-12-24:** the player reported that pads, keys, beat and dials work,
  lights seem to match the cards, keys and chords sound instant, and the dial steps feel right.
  After unplugging and plugging back in with a key held, the note stopped.
- **First try of the mixer, 2026-12-24:** the player reported that the microphone level and mute
  work and the page agrees with the desktop, that dials 10 and 12 change the speakers and
  Spotify, and that the pads show the channels while dial 9 is held. Not tried: muting a channel
  with a pad, games, Chrome and Slack. The player did not know what "Master" on dial 16 was, so
  it is now called Fifthwheel, like its pad.
- **Not isolated:** whether a press wipes a pad's colour. The app sends a pad's colour again
  after each release, and all 16 after the bank button, so it works either way.

**Tests:** music, modes and sessions are pure logic and tested without hardware. A fake
MiniLab checks that lights equal cards in every state. Timing, colour and feel are checked
by hand.

## 9. Later, if wanted

Ideas and open work are in the [issues](https://github.com/grinco/fifthwheel/issues). None of the
ideas there shape the first version.

## 10. Review log

Vornik `companion-architectural-review`, 2026-12-24. First verdict: not green. It confirmed
the chord positions and the pentatonic.

| Finding | Outcome |
|---|---|
| Push-to-talk can leave the mic on after a restart | Fixed in 6 with the marker file |
| Make push-to-talk work when already live | Not adopted: releasing it would mute someone who chose to be live |
| Mic level dial could unmute | Wording fixed in 3; level and mute are separate in PipeWire |
| Quick action could reach another program | Fixed in 5: checked again just before typing, and the remaining gap is stated |
| Local programs can post fake hook events | Not adopted: a program running as the user could also read a token or use the socket. Fake events can only change a light or the Done check; sending still takes two pad presses |
| Unknown and Error states, failed marks, stage 0 rows | Fixed in 5, 6 and 8 |
| Cut lessons, meeting timer and mark types | Lessons stay as the last stage. The dials stay because every mode should use them |

Second verdict, same day: **not green**, with one high and six medium findings. The fixes
below were made afterwards and have not been reviewed again.

| Finding | Outcome |
|---|---|
| Changing mode during push-to-talk leaves the mic on | Fixed in 3 and 6; tested in stage 2 |
| Mic level at zero under a green light | Fixed in 3: it stops at 5% |
| Microphone changes during a call | Fixed in 6 |
| Stage 0 fallbacks unclear; timers undefined; crash not tested | Fixed in 3 and 8 |
| Late events can undo Done | Fixed in 5, except that a subagent may still set Needs you after Done, because that request is real |

**Amended after both reviews** at the user's request: the Meet extension, camera, mixer row and
the language comparison.

Third review, of the amended version, same day. Verdict: **not green**, with three high and
eight medium findings. The fixes below have not been reviewed again.

| Finding | Outcome |
|---|---|
| Camera and mute state invisible outside Call mode; no warning when the camera cannot be controlled | Fixed in 3 and 6.2: a bar in every mode, and a camera warning |
| Pads 1 and 3 keep their call lights in every mode | Not adopted: they are chord or session pads there, and lights must match their cards |
| Unknown state missing from the mute rule | Fixed in 6.2: three states, and losing an unconfirmed state mutes |
| The MiniLab may have only 8 dials | Added to stage 0. The MkII is believed to have 16 |
| Where the connection and timer live; extension id not fixed | Fixed in 6.3 and 7. The timer is in the Meet tab, not the worker as suggested, so it outlives the worker |
| Wrong reason for JavaScript; Chrome tabs; dim dials | Fixed in 2 and 3 |
| Two calls needed data the extension does not send | Simplified in 6.3 |
| Stage 3 trial undefined and camera untested; unnamed setting | Fixed in 3, 7 and 8 |

Review of the Jam code and of this document with the README, same day. All three verdicts:
**not green**. Each finding was checked against the code, the library headers or a test.

| Finding | Outcome |
|---|---|
| README said Jam works before anyone had played it; control table unclear; Python version missing | Fixed in the README |
| Design described the service as already there; two hardware answers missing | Fixed in 2 and 8 |
| Sending to an unplugged MiniLab could crash the app | Fixed: logged, then reconnects |
| One stuck page could hold back the others | Fixed: a page gets one second, then is dropped |
| Tempo dial and beat agreed only by coincidence at the start | Fixed |
| A second Ctrl+C could skip the clean-up | Not reproduced: two more signals still ended cleanly |
| The MiniLab may not answer the "are you there" question | Not a defect: the real one answers |
| Safe notes are not the pentatonic | Not a defect: the code counts in fifths, so G gives G D A E B |
| Wrong argument types in two FluidSynth calls | Not a defect: they match the installed headers |
| Fast chord presses could leave a note ringing | Not reproduced: about 2,550 quick presses all faded to silence |

Second review of the documents, same day. Verdict: **not green**, with one high and six medium
findings.

| Finding | Outcome |
|---|---|
| README does not explain the mode menu | It is not built yet, and the README now says so |
| Strips, dials and lessons described differently in the two documents | Fixed in the README |
| Stage 0 not fully answered; camera warning has no way to be dismissed; held key after a reconnect not described | Fixed in 4, 6.2 and 8 |

Second review of the Jam code, same day. Verdict: **green**, with four medium findings.

| Finding | Outcome |
|---|---|
| Any message, not only the answer, counts as a sign of life | Intended; the comment in the code now says so |
| The idle test never reaches the connection check | Not a defect: the test shortens the scan to 0.05 s |
| A key held while the octave is changed can leave the picture | Not adopted: only the picture is affected, until the key is released |
| An unexpected error while sending to a page stops the app | Not adopted: an unknown error should be seen, not hidden |

Review of the CI setup, tenets and README, same day. Verdict: **not green**, with two high and
four medium findings.

| Finding | Outcome |
|---|---|
| A test skipped in some other way would pass CI | Fixed: any skipped test fails the CI run |
| README downloads a different sound file from the one CI checks | Fixed: both use the same version |
| Sound file cache is never saved | Not a defect: the cache step saves when the job ends |
| The fake sound accepts any call | Not adopted: the type checker already checks those calls in Jam |
| Tenets name a review tool; link and section number to the design could break | Not adopted: that is the tool used, and the links work |

Second review of the README and CI, same day. Verdict: **not green**, with one high and two
medium findings.

| Finding | Outcome |
|---|---|
| The rule that a skipped test fails CI may not work | Not a defect: tried with a skipped test, and the run failed |
| CI hides why JACK did not start | Fixed: its messages are in the log |
| A fake MiniLab that fails halfway leaves a port behind | Not adopted: every test uses a new port name |

Review of this design and the README after the mixer, same day. Verdict: **not green**, with one
high and four medium findings.

| Finding | Outcome |
|---|---|
| Unmuting by tap is not squared with the rule that the network cannot unmute | Fixed in 3 and 7: both directions of the tap are stated, and only the MiniLab can unmute |
| README leaves out the unknown state and that the tap works in any mode | Fixed |
| Which pad mutes which channel is unclear | Fixed in 3 and the README |
| Dial 9 is missing from the rule for calls | Fixed in 6.2 |
| README does not say the mixer is untested | Out of date: the player has tried it. The README says which parts were not tried |

Review of the mixer code, same day. Verdict: **not green**, with two high and four medium
findings.

| Finding | Outcome |
|---|---|
| A tap on an unknown mic mutes only the default one, while a call may use another | Fixed: every microphone found in use is muted too |
| A missing audio system logs a warning every two seconds | Fixed: it warns once |
| A microphone that has just started shows as unknown | Not a defect: it is never shown as muted, and PipeWire reports it at once |
| A silent audio system freezes the mixer, or hangs it for longer than two seconds | Not a defect: the first failed read clears the channels, so nothing is left to write |
| An unknown mute state could show a percentage | Not adopted: the state cannot occur |

Checking these turned up one more: while a mixer dial kept turning, changes made elsewhere were
not read, so the page could still say muted after another program had unmuted the mic. Fixed, with
a test in the running app. A stress run then showed that one failed read was never
tried again, which left the mic shown as unknown. Also fixed, with a test.

Second review of the mixer code, same day. Verdict: **not green**, with one high and two medium
findings.

| Finding | Outcome |
|---|---|
| A muted microphone that goes away and comes back live stays live | Fixed: it is muted again |
| One failed `pactl` call stops the whole app | Not a defect: a failed call returns nothing and raises no error |
| Several writes before a read keep the page out of date for longer | Not adopted: a write takes about 7 ms, and there is rarely more than one |

**Found by CI, same day:** closing a MIDI port while messages came in could freeze the whole
program, on the desktop too. rtmidi waits for its own thread, and that thread waits for Python.
Fifthwheel now fetches messages itself every millisecond. That adds about 1 ms to a key press:
1.8 ms instead of 0.7 ms on a busy computer, and no more in the worst case.

Review of that fix. Verdict: **not green**, with one high and two medium findings.

| Finding | Outcome |
|---|---|
| A key fetched just before an unplug is played after everything was stopped, and sounds on | Fixed: messages are handled at once, with a test |
| Reading from a MiniLab that is gone raises an error and stops the app | Not a defect: reading only empties a list in memory. The unplugging tests cover it |
| Old messages can answer the question for a dead connection, for ever | Not a defect: they are read once, so the next question finds the dead connection 2 s later |

### After the first play: styles, instruments, menu, Lessons and apps (25 December)

One review per part, each **not green** except the instruments. What was real is fixed, with a test
where it is code.

| Finding | Outcome |
|---|---|
| Styles: four findings about scales, the volume call and a chord that rings on | Not defects: the scales match the sources, the volume call takes a decimal number, and the chord rings on by design |
| Instruments: two tests could miss a mistake | Fixed |
| Login service: removing it left a broken link; `--apps` stopped on garbled output | Fixed |
| `/guitar`: nothing checks that the page gets the values it reads | Fixed: a test reads them from the script |
| `/guitar` keeps the shape of a chord that rings through a change; the main page shows the new one | Kept: the guitarist is still playing that chord, and the player needs the next one |
| Menu: it came back after the mixer was held, and the next press could change the mode | Fixed: holding dial 9 closes it |
| Menu: the page is redrawn four times a second when nothing blinks | Not a defect: a state equal to the last one is not sent. The whole app uses about 8% of one core when idle |
| Menu: a mode without a script or section would stop the page | Fixed: a test checks both for every mode |
| Lessons: the fifth and the minor third are wrong | Not a defect: chords count steps on the wheel, where the next one is a fifth. A test compares them with Jam's chords |
| Lessons: early and late are mixed up | Not a defect: once a change was played, the next press belongs to the next change |
| Lessons: a key still held sounds on after pad 14 | Kept: it sounds until the finger lets go, as on a piano |
| Texts: "the sixth note" in Blues and Country could be read in two ways | Fixed: the notes are named |
| Code: a local program could report a made-up session that points at another Claude | Accepted: a program run by the same user can type into GNU screen by itself |
| Code: something could change between the last check and Enter | Accepted, as section 5 says: about 50 ms, and what is sent is harmless |
| Code: an unexpected error in one action stops the whole app | Fixed: it is logged and shown, and the next action works |
| Code: when Claude's window is not found, it can get another window's title | Accepted: only its title is wrong, and nothing is typed |
| Call: an old reading could show "Muted" while the microphone opens | Not a defect: one loop writes first and reads after, never at the same time |
| Call: unmuting with pad 1 removes the crash marker | Kept: the player asked for an open microphone. The marker is only for push-to-talk |
| Meet: when Meet answers a press after more than 3 s, push-to-talk ends live | Fixed: the extension watches such a press for 30 s, mutes again if it still comes, and then gives up |
| Meet: slow timers in a long-hidden tab delay the end of push-to-talk by a minute | Not a defect: Chrome [exempts pages in a WebRTC call](https://developer.chrome.com/blog/timer-throttling-in-chrome-88). A real call will test it |
| Meet: letting go could undo an unmute made while holding | Cannot happen: while pad 2 is held, pad 1 and dial 9 only mute |
| Meet: a second Chrome profile can clear the warning about a lost one | Accepted: it needs Meet open in two profiles and one of them to fail |
| Package: damaged sounds on the disk are used, and nothing sounds | Fixed: they are refused at the start |
| Package: nothing checks that the extension is in it | Fixed: publishing stops without it |
| Package: the publishing job may not fetch what the first job built | Not a defect: within one run it needs no extra permission |
| Package: PipeWire's library may not be found by its name | Not a defect: FluidSynth has loaded it by then. Tried in clean Ubuntu and Fedora |
| Meet: someone who unmutes in Meet during those 30 s is muted once | Accepted: their click looks the same as the late answer, and muted is the safer mistake |
| Tests on GitHub: a failed or skipped part could go unnoticed | Not found: the last check passes only when every part did |
| A Meet call opens Call mode: closing the Meet lobby could look like a lost call | Not a defect: the connection counts as lost only when a call was open |
| A Meet call opens Call mode: push-to-talk held while the call starts could stay open | Cannot happen: push-to-talk works only in Call mode, which is open already then |
| Guide: "press pad 14" does not say how, with 8 real pads | Fixed: it explains the bank button first |
| Guide: when the menu closes, a mistake in Lessons, and what works only in Meet were unclear | Fixed |
| Hints on the page: holding dial 9 does nothing until a pad is pressed, and dial 1 is similar | Fixed: both hints name the pad |
| Hints on the page: a rule for short screens changed the pads of every mode | Fixed: removed, it was not needed |
| Lesson counter: Listen could end a moment too late, on the next bar | Not so: the app also wakes every 25 ms, not only on half beats |
| Lesson counter: Listen could go on in another mode | Not so: leaving a mode always stops it |
| Lesson counter: after a missed change it can say "D in 5" with 4 beats to a chord | As meant: the next change is really 5 beats away |
| Lesson counter: the guide did not name everything that stops Listen | Fixed |
| Lesson counter: no test holds the measured delays | Not adopted: they depend on the computer. The tests hold wider limits |
| More songs: the notes of the chords look wrong | Not so: chords are numbered around the wheel of fifths, so one step is a fifth. Tests check the spelling |
| More songs: the hint for power chords goes by the number of notes | Not a defect: the songs have only chords of three notes and power chords of two |
| More songs: the test for a dial's end may look at another dial | Not so: the first dial in Lessons is dial 2, and the test failed without the fix |
| Practice breaks: news is lost when the session's terminal closes | As meant: nothing is left to answer. The design says so now |
| Practice breaks: "until the session moves on" was not clear | Fixed: until its state changes |
| tmux: a server that has gone gives an error and no refusal | Not so: the page says that the terminal could not be reached, and nothing is typed |
| tmux: typing could be copied to other panes in the last 50 ms | True, and checked again before Enter. The design says so now |
| tmux: a terminal without a name could not be switched | Not so: tmux names each one after its terminal |
| tmux: a very long socket path loses the session's window | Cannot happen: Linux allows at most 107 characters |
| Chrome Web Store: an install command could copy the whole disk if the one before it failed | Fixed: it first copies one file that must be there |
| Chrome Web Store: no test holds the key and the id together | Not so: `tests/test_meet.py` works out the id from the key |
| Chrome Web Store: the icons are missing | Not so: they are in the repository, and only the review did not get them |
| Tray: a missing picture ended the icon without a line in the log | Fixed, with a test |
| Tray: the page's icons are not in the change | Not so: they are, and only the review did not get them. CI has Chrome, so the test for them runs there |
| Tray: no second try without a session bus, and no time limit for a panel that hangs | Declined: systemd gives a user service the address of the bus, and the bus answers for a panel that is gone |
| Tray: a browser starter that has ended is not cleaned up | Declined: Python does it at the next click, so there is at most one |
| Mac: the sound buffer of 4096 is heard as delay | Not so: on a Mac it is only the most that CoreAudio may ask for at once (`fluid_coreaudio.c`). The real delay has not been measured |
| Mac: the README says that the microphone is always unknown, but Google Meet can confirm a mute | Fixed |
| Mac: the page did not say that Code cannot show windows | Fixed |
| Mac: without the extension, the page said that mute acts on the system microphone | Fixed, with a test |
| Slack: closing the huddle window, or a slow timer in it, leaves the microphone live but shown as muted | Not so: without the window, the page shows the system microphone. A mute that Slack does not confirm in 1.5 s mutes the system microphone, and a test holds that |
| Slack: a camera button in the Slack tab would make one huddle two calls | Declined: Fifthwheel could then only mute, which is safe. It is on the list for the first real huddle |
| Slack: a call without a site name is taken for Google Meet | Declined: only the version before Slack leaves the name out, and it knew only Meet |
| Slack: the short description leaves out that the site is sent | Fixed |
| Slack: the guide does not say that Slack may still hear the player after its window is closed | Fixed, here too |
| Slack: a slow timer in a hidden window keeps hold to talk open after the pad is let go | Not so: letting go sends a mute at once, and without an answer in 1.5 s the system microphone is muted, with a test |
| Slack: this design leaves out the empty windows that the extension runs in | Fixed, and a test holds the manifest to it |
| Slack: the guide says that pad 4 does nothing in a huddle | Fixed: the page says that it cannot |
| Slack: a huddle counted twice would also lose pad 5 | True, and accepted: mute still works, and Slack's own button leaves |
| Needs-you sound: a session that asks just before the note gets none of its own | As meant: one note is for all that wait, and the page names them |
| Needs-you sound: a saved brightness of 0 makes the page black | Not so: 0 is the low end of the dial, which is 80%, with a test |
| Needs-you sound: `/guitar` could get darker too | Not so: it has its own styles and script |
| Needs-you sound: `call` also means a phone call in the code | Fixed: renamed |
| Extension window: after a failed try it says "Not connected" and not "Looking" while it tries again | As meant: that is what the player can act on, and it changes within 2 s of a connection |
| Extension window: "If one is open, reload it" also shows when no tab is open | As meant: without a permission it cannot tell, and the sentence says "if" |
| Extension window: this design seems to say that Fifthwheel counts the buttons | Fixed |
| Extension window: its help leaves out "Found 2 times" and "Not in Slack" | Fixed |
| Bass: setting the volume of the keys would stop the app | Not so: tried |
| Bass: after a new start of the beat under a ringing chord it is silent for up to a bar | Not so: every line begins with the root, 20 ms after the start |
| Bass: after a start of the app its volume can differ from dial 3 | Not so: Jam sets every volume when it starts |
| Bass: a fifth mode would hide its pad in the menu | True, and left: there is no fifth mode |
| Bass: only the number of lines is tested, not that each belongs to its beat | Declined: both lists are built in the same order of styles, beats and versions |
| Bass: a comment says that it is as loud as the drums | Fixed |
| Recording: Python's shorter waiting time stays after a recording | Not so: it is set back however the recording ends. The design now says that it holds for the whole app |
| Recording: after a failed write that cannot be cut off, the file cannot be played | Not so: the length at the front counts only the sound before it |
| Recording: a mode change could forget to end it | Not so: every way out of Jam goes through `Jam.stop`, and the tests try them |
| Recording: the guide does not say how big an hour is | Fixed |
| Recording: a message is put together from half words | Fixed |
| Recording: it asks for the free space 20 times a second | True, and left: it is one quick call |
| Studio design: when a loop stops recording and plays is not said | Fixed: a table with every state |
| Studio design: Repeat cannot be stopped from the menu | Fixed: it stays on pad 6. The bass can wait for Tracks, because it ends with the beat |
| Studio design: effects are remembered, but section 2 does not say so | Fixed |
| Studio design: the voice file contradicts sections 1 and 4.2 | Fixed: the exception is named, and so are the files |
| Studio design: during a call the menu is dark, so no mode can be chosen | Not meant: only the pads of the views are dark. Now said |
| Studio design: holding pad 16 for half a second loses a song | Fixed: 2 s with a count, and a press brings it back |
| Studio design: how to choose the input is hidden | Fixed: the steps are written out |
| Studio design: the quieter music under a voice would not be in a recording | Fixed: it is planned as messages and so on the tape |
| Studio design: the louder chorus breaks the rule for loudness | Fixed: a fixed amount, with room left for it, and no more reverb on bass and drums |
| Studio design: what ends a take is not said | Fixed |
| Studio design: stage 6 is too big, and the equaliser has no section | Fixed: five stages. The equaliser's section comes with its code, which is being measured first |
| Studio design: what is heard before a take begins, and the log | Fixed: only in memory, and one line in the log for each take |
| Studio design, second round: section 4.2 does not name the voice as an exception | Fixed |
| Studio design, second round: no view has a pad to go back | Not so: it is in the menu. Now said |
| Studio design, second round: menu and view claim the same pads | Fixed: an open menu has all of them |
| Studio design, second round: dial 1 does nothing in Effects, but chooses the input there | Fixed: a tap does nothing, a turn does |
| Studio design, second round: moving a take needs sound that is thrown away | True, but at the end and not at the start: the microphone stays open for up to 0.5 s more |
| Studio design, second round: nobody builds the filter against rumble | Fixed: always on, with stage 6d |
| Tracks and the loop: 7 findings | None is real. `Dial.value` is always 0 to 1, so the bass dial has one scale. A press while the loop is finishing is ignored on purpose, now written down. A stopped beat leaves no held notes, so place 0 does no harm. `_plan` skips notes whose end was sent. Pads 1-8 never reach `_press_beat_pad`. Dial 8 comes with the voice |
| Views and the Effects view (#128): 5 findings, none real | Not so: only dials 1 and 9 send relative turns, never 2 to 8. `focus.leave()` only forgets where its dials were, and does not end the timer. No menu pad is used twice with the views of today. The page's header on a Mac is settled with the reverb. `Saved.get` gives None for a missing key |
| Equaliser: the page says "On" while WirePlumber is gone | Fixed, with tests: it looks whether the sound still goes through the filter. Two smaller ones fixed too: a mark that was kept after a wrong answer, and "On" for a filter that was about to be replaced |
| Equaliser: an error in `show`, a race of two reads, FL FR for speakers in unknown places | Declined: `_refresh` only sets an event. The fields are cleared and set without an `await` between them. The last was true for surround with speakers in the ceiling, so such a device is refused now, and the known places are complete |
| Reverb and echo: 7 findings | One real bug, fixed with a test: the third and fourth repeat of a long key ended too early. Two texts fixed. The rest declined: volume and reverb messages do reach the tape, through `Player.cc`; numpy stays a normal dependency, because the app starts the tuning; leaving Jam, Lessons or Code does end the echo; a sentence as the marker for the voice hint is harmless |
| Mac login: installing it again shows a command that launchd refuses | Fixed: it first says to unload the old one, with a test |
| Mac login: the remove command says "stopped" when nothing ran | Fixed, with a test |
| Mac microphone: a device that does not say how many channels it has is left out, so "muted" could be wrong | Fixed: it counts, and is unknown |
| Mac microphone: after one failed look nothing is noticed any more | Not so: the app starts listening again after 2 s, as on Linux |
| Mac speakers without a mute: turned to 0, the dial could not turn them up again | Fixed, with a test |
| Own songs: a song whose capitals were changed is no longer found | Fixed: one rule for what is the same song, with a test |
| Own songs: a mode without the new `start` would crash | Not so: every mode is in this program, and mypy checks them |
| Remembered settings: a write that fails is not tried again | Fixed, with a test |
| Remembered settings: the guide put the tick of the current song on pads 7 and 8 | Fixed: they show the songs before and after it |
| Remembered settings: a mistake while collecting them could stop the app | Declined: they are plain text and numbers, and the tests write all of them |
| Remembered settings: the file has no version number | Declined: each value is checked by itself, so an older file loses only what no longer fits |
| Repeat: the guide did not say that chords from before the beat do not count | Fixed |
| Repeat: a chord could start twice after a stall | Not so: the missed chord is planned once, when the app is back |
| Repeat: the menu knows Jam by name, and a sixth mode would lose its pad | Declined: there are four modes. Pads 5 and 7 are free, because the fifth mode is only in a test |
| Drums: the clipping numbers do not come from the test suite | Fixed: the design says so |
| Drums: Jazz "Ballad" fails its own test of the backbeat | Not so: the test passes |
| Drums: a fill asked for early in beat 4 lasts one beat | Not so: beat 4 is planned already when it sounds, so the next bar gets it |
| Drums: `pattern_number` repeats the order of `BEATS` | Declined: a test checks them against each other |
| Meeting timer: the guide said the length never goes into the next call | Fixed: within a minute it does, and so does the time |
| Meeting timer: its dials could take turns away from the mixer | Not so: the app gives dials 9-15 to the mixer and dial 16 to Jam first, so Call never sees them |
| Meeting timer: dial 2 keeps its place after a call | As meant: only the length goes to off. The dial is still followed, so the next call starts without a jump |
| Own prompts: the explanation of a mistake has its own copy of the allowed characters | Kept, with a test that fails when it and `SAFE_TEXT` disagree about any printable character |
| Own prompts: 18 positions of dial 5 for a set and 9 for the ends do not add up to 128 | Fixed: 18 and 10, measured with the real `Dial` |
| Own prompts: with sets around it, the test of a wrong set checked no message | Fixed: it checks the words, and the numbers of the set and line |
| Own prompts: "the letters A to Z" can be read as capitals only | Fixed in the guide |
| Sound device: after a switch that is given up, streams that were moved may stay on the new device | Measured in a private PipeWire: they come back with the default, unless it changed just before the move. Fixed for that case: exactly those are moved back, with a test. The page also says when going back fails. On a busy computer some moves were reported as done and lost, so a move is now asked for again |
| Sound device: the guide did not say that sound put on the old device by hand moves too | Fixed |
| Sound device: a switch left nothing in the log | Fixed: one line for a switch that worked and one for each way it can fail |
| Sound device: `isinstance` in `app.py` decides whether there is a choice | Declined: there are two platforms, and it is one line |
| Focus timer: in the guide, "muted (dial 16)" can be read as turned down | Fixed: it names dial 9 and pad 8. Pressing dial 16, as the review proposed, does nothing |
| Focus timer: the running app was never tried with dial 3 | Fixed: the test turns it too |
| Focus timer: it belongs outside Code | Declined: Code owns its two dials, and the app only needs to hear what ended |
| Focus timer: does a beat alone keep it silent? | Yes, with a test: `jam.playing` is true from the start of the beat to its end, also when Repeat starts it |
| Music in calls: at a stop, one look that fails leaves the apps at 20% | Fixed: it looks again for up to 3 s, with a test |
| Music in calls: a turn of dial 12 while Spotify plays nothing is lost | As meant: the dial is idle and changes nothing, in a call or not. The next song is turned down |
| Music in calls: a turn just as the song ends is lost | True, and fixed: the next song gets that volume, with a test. Only a restart of Fifthwheel before it forgets the turn |
| Music in calls: after a failed save the page says that music is turned down | Not so: it names only an app that is really at the low volume. A test holds it |
| Music in calls: Chrome is known by its built-in names, not by those in the player's file | As meant: a Meet call needs a browser with the extension, whatever dial it is on. A test holds it |
| Next meeting: a browser that fails to open is silent | Fixed: the page says that it is opening the meeting, and not that it opened, with a test |
| Next meeting: reading the calendar could end without a word | Not so: it runs in the app's task group, so an error there stops the app with a message, and systemd starts it again |
| Next meeting: pad 4 can change from raise hand to Join without a call starting or ending | Not so, with a test. But news from the calendar just after a call ended, or just before one began, got past the 1 s pause. Fixed: the pause no longer depends on a meeting |
| Next meeting: a protocol, and a class that does nothing, for a missing calendar | Declined: there is one implementation, and it does nothing without an address |
| Documents: the README says Linux and the guide says that a Mac works too | Not so: the README says next that not everything works on a Mac, and the guide links there |
| Documents: the new README table reads as if Spotify, games and the sound device were tried for real | Fixed: it says that nobody has used these features for real, and names dial 1 |
| Documents: the guide's steps for the menu leave out Repeat | Not so: step 2 names pads 6 and 14, in Jam |
| The card's rate: memory, order of arguments and the end of a loop in `waker.py`; settings that may do nothing; a start that waits up to 2 s for `pactl`; a restart of the sound system | Declined, except the last. The structure keeps its array, the order is right, and stopping a loop that never ran does nothing. Tests see the card change its rate. The 2 s come only when nobody answers. A restart was tried, and is the same with and without the change (section 4.7) |
| Shift (#143): in Jam, pad 1 opens Tracks, but README and guide only said "pad 1 for Jam" | Fixed in both |
| Shift: a key let go while Shift is down may never send its release | Open: not tried on the real MiniLab. The same key again or Shift twice ends the note, with a test (section 8) |
| Shift: the menu opens while dial 9 is held; "Not during a call" is missing on pad 1; the echo goes on; dial 1 while Shift is down | Not so: nothing opens while dial 9 is held, and if it is let go before Shift, the menu opens as usual; the pad says it, with a test; `silence()` ends the echo, with a test; the menu only stays open longer |
| Voice: a stop of the app deleted the folder while the tuner could still write to it | Fixed: it waits until that process is gone, with a test |
| Voice: at the end of a very short take, the delays of the sound card may not be known yet | Fixed: the take waits for them, 5 s at most, with the microphone closed, with a test |
| Voice: the look for a reason to stop at each tick; `Microphone.close` is not awaited; `prctl` is not checked; `_voices` is shared with a thread; `_part` and `_room` change state | Declined: 3.3 µs with 25 programs, every 25 ms; the program that records is killed in the next round of the loop, within ms; that call can not fail with a valid signal; nothing is added once the recording is off; and the last is by design |
| Page size (#136): `outerWidth` cannot be set in a test; the rows of Call may be squeezed; the line about Claude may wrap; the search costs time at each change; the page stays small after a long text; the guide promises too much | Not so for the first four: Chrome lets a test set it, and the test goes red without the rule for zoom; the rows are in normal flow; the line has `nowrap`; a change takes 2 to 4 ms, and another view at 1280x720 40 to 60 ms, once. The fifth is as meant (section 2). Fixed in the guide: it names when the page scrolls |
