# Fifthwheel: design

Status: reviewed draft. No code exists yet. Review outcomes are in section 12.

Fifthwheel turns an Arturia MiniLab MkII into two things: a jam and practice
instrument for a beginner, and a desk controller for Claude Code sessions and
calls.

## 1. Goals

1. A beginner and a guitarist can jam together within a minute of starting.
2. The player learns real chords on real keys, using ordinary popular songs.
3. A glance at the pads shows which Claude Code sessions are working, waiting or done.
4. Pads trigger useful actions in calls and coding, and a stray touch never does harm.

Out of scope for the first version: listening to the guitar, recording, notation,
approving Claude permission requests from a pad, and more than one controller.

## 2. Hardware

| Control | Assumption | Checked? |
|---|---|---|
| Keys | 25 small keys, velocity sensitive | From memory |
| Pads | One row of 8, two banks (1-8 and 9-16) | From memory |
| Knobs | 16 encoders; 1 and 9 also click | From memory |
| Knob mode | Absolute 0-127 by default; relative mode set in Arturia's software | Search result only |
| Strips | Pitch bend and modulation | From memory |
| Pad colour | `F0 00 20 6B 7F 42 02 00 10 7n cc F7`, `n` = pad 0-F | Forum post only |
| Colours | black 00, red 01, green 04, yellow 05, blue 10, magenta 11, cyan 14, white 7F | Forum post only |

Milestone 0 tests every row on the real device. It must also answer
three questions. Do colours survive a bank switch or a pad press? Does a bank switch
send any MIDI? How fast can colours change? Blinking is done in software.

The bank answer blocks every use of pads 9-16. If banks turn out to be unreliable,
those controls stay on screen and pads 1-8 are unaffected.

Run environment: Bazzite (Fedora Kinoite, KDE, PipeWire) with a USB sound card.
macOS is a second target.

## 3. Modes

There are three modes: **Jam**, **Code** and **Call**. Lessons are part of Jam.

- **Switching:** hold the click on knob 1 for 0.5 s. The mode menu opens on screen and
  pads 1-3 show the choices. Press one within 2 s, or the menu closes. If M0 shows
  knob 1 can't do this, hold pad 16 for 1 s instead. Modes also switch on screen.
- **Release on switch:** changing mode sends note-off for every sounding note and
  cancels any armed action.
- **Isolation:** only the active mode receives events. Keys never trigger actions.
- **Start-up:** the last mode used, unless that was Call; then Code.

| Control | Jam | Code | Call |
|---|---|---|---|
| Pads 1-8 | 6 chords, turn wheel left, turn wheel right | One Claude session each | Mute, push-to-talk, note marks |
| Pads 9-16 | Beats, fill, start/stop, tap tempo | Quick actions | Unused |
| Knob 1 | Turn the wheel | Select session | Mic level |
| Knob 2 | Tempo | Master volume | Call volume |
| Knobs 3-4 | Synth sound, volume | Unused | Volume of other apps, such as Spotify |
| Keys | Play | Quiet practice | Silent |

Knob values are treated as changes, not positions. In absolute mode a change of
mode must not make a value jump: the knob takes effect only once it moves, and
uses the difference between readings.

### 3.1 Lights always match the screen

Every pad has one on-screen card, and both are drawn from the same pad state. Nothing
sets a light or a card directly, so they cannot disagree.

| Card | Light |
|---|---|
| Coloured | Same colour, on |
| Blinking | Blinks in step |
| Dim: empty or not available now | Off |

- Pressing a pad or clicking its card does the same thing and changes both.
- The app sends a pad's colour again after each press and release, in case the
  MiniLab changes it itself, and redraws all pads on a mode change or reconnect.
- Only the outline around the selected session is screen-only.

| Mode | Lights |
|---|---|
| Jam | Majors yellow, home magenta, minors cyan, turn pads blue. The ringing chord is white |
| Code, pads 1-8 | Session state (6.1) |
| Code, pads 9-16 | White when the action can be sent, yellow blinking when armed, otherwise off |
| Call | Mute red or green; push-to-talk off, green while held; marks yellow, magenta, cyan |

## 4. Jam

### 4.1 The wheel

The circle of fifths is a line of note names, F C G D A E B, continuing with
sharps to the right and flats to the left. F is position 0. For home key at position `n`:

| Pad | Chord | Position | In G |
|---|---|---|---|
| 1 | IV | n-1 | C |
| 2 | I (home) | n | G |
| 3 | V | n+1 | D |
| 4 | ii minor | n+2 | Am |
| 5 | vi minor | n+3 | Em |
| 6 | iii minor | n+4 | Bm |
| 7 | Turn one step anticlockwise | | to C |
| 8 | Turn one step clockwise | | to D |

Twelve home keys are used, D♭ to F♯ (positions -4 to 7), wrapping at the ends.
Working with positions rather than semitones gives correct spelling, for example
G♭ in D♭ major but F♯ in D major.

### 4.2 Playing

- **Chord pads latch:** a chord rings until the next one. Pressing the same pad
  again stops it. A setting changes this to hold-to-play.
- **Voicing:** each chord uses the inversion closest to the last one, plus a bass root.
- **Turning the wheel** changes the pads at once. The ringing chord continues until
  the next chord press.
- **Safe notes:** on by default in Jam and off in lessons. Only the home key's major
  pentatonic sounds; every other key is silent. These are the five wheel positions
  `n` to `n+4`, so in G: G, D, A, E, B. The same notes are E minor pentatonic, which
  many guitarists know.
- **Keyboard overlay:** the screen names the scale and draws all 25 keys. Live keys
  are bright and carry their note name; silent keys are dim. The home note is pink
  and live notes in the current chord are yellow. It updates as the wheel turns.
- Safe notes follow the home key, not the chord. The pads always play full chords,
  including notes outside the pentatonic, such as F♯ in D.
- **Turning the wheel mid-note:** a held key keeps sounding until released, and its
  note-off releases the pitch its note-on started. A key that was silent when
  pressed stays silent until pressed again.
- **Beat:** four patterns, 60-160 BPM. Turning tempo takes effect on the next beat.

### 4.3 The shared screen

Readable from two metres. It shows the wheel, the current chord in large type, the
six available chords, the player's keys, and the guitarist's chord shape.

**Capo hint:** the app picks from the open shapes C, G, D, A and E, taking the
lowest fret. A♭ becomes "capo 1, G shapes". Keys that need no capo show none.

A second device can open the screen read-only (see 8).

## 5. Lessons

A song is a small YAML file: title, key, tempo, and sections with chords per bar.
Lyrics and melodies of copyrighted songs are never shipped. The user's own songs
live in `~/.local/share/fifthwheel/songs`, outside the repository.

1. **Pads:** one finger per chord, first waiting for the player, then in time.
2. **Keys:** three-note chords, any inversion accepted.
3. **Smooth changes:** the shown inversion is required.
4. **Bass:** left-hand root notes while the pads hold chords. Melody is offered
   only when the user's song file contains one.

A chord counts when the held notes contain all its pitch classes and no others for
80 ms. Timing within 150 ms of the beat is good; outside that is shown as early or
late. The app loops the two bars with the most misses. A step is complete after two
clean passes. The browser judges timing, because it owns the beat (section 8). There are no streaks or lost lives.

First songs, simplified and to be checked by ear: Three Little Birds, Knockin' on
Heaven's Door, Stand By Me, Let It Be.

**Practice breaks:** in Code mode, when a session starts work, the screen offers a
90-second exercise. It never switches mode by itself. If a session needs the user,
a banner appears and the exercise can finish its current loop.

## 6. Code

### 6.1 Session lights

Claude Code hooks send HTTP POSTs to the app. Event names, `agent_id` and `prompt_id`
come from the [hooks reference](https://code.claude.com/docs/en/hooks), read on
2026-12-24. M2 confirms each one, and `SubagentStop`, against the installed version.

| State | Pad | Set by |
|---|---|---|
| Working | Blue, steady | `UserPromptSubmit`, `PostToolUse` |
| Needs you | Yellow, blinking | `PermissionRequest`; `Notification` of type `permission_prompt`, `elicitation_dialog`, `agent_needs_input` |
| Done | Green, steady | `Stop` |
| Error | Red, blinking | `StopFailure` |
| Unknown | White, steady | No event for 10 minutes while Working |
| Empty | Off | `SessionEnd`, or no session |

- Events with an `agent_id` come from subagents. They may set Needs you, but never Done.
- **Leaving Needs you:** the app tracks who is waiting, per session and `agent_id`. That
  wait ends at the next `PostToolUse`, `Stop` or `SubagentStop` from the same agent, or
  a `UserPromptSubmit`. The light changes when nobody is left waiting.
- **Ordering:** hooks carry no sequence number, so events apply in arrival order, with
  one guard: a `PostToolUse` within 2 s after `Stop` and with the same `prompt_id` is
  late and ignored. After 2 s it means the session resumed.
- **Silent endings:** interrupting Claude or refusing a request may send no event. M2
  records what happens. A session's card can always be cleared by hand, and a tmux
  session whose pane has closed is removed within 30 s.
- Done and Needs you do not expire, since both can be true for hours.
- A session keeps its pad until it ends. With more than eight, the oldest Done
  session gives up its pad; the screen lists them all.
- Blinking and on-screen words carry the state too, so colour is never the only cue.
- After an app restart, sessions reappear at their next event, on the pad they had
  before if it is free. The session-to-pad map is saved.
- If the app is not running, Claude must be unaffected. Hooks use a 1 s timeout and
  never return a decision. The app replies before processing; the target is under 10 ms.

### 6.2 Jumping to a session

HTTP hooks can put named environment variables in headers. The hooks send
`TMUX_PANE`, and pressing a session pad selects that pane in tmux. Sessions outside
tmux still get a light; pressing the pad only shows their card.

### 6.3 Quick actions

Defaults: continue, run tests, review the diff, summarise, commit. Actions are plain
prompts in a config file.

1. First press **arms** the action: the pad blinks and the screen shows the exact
   text and target session.
2. A second press within 3 s sends it. Anything else cancels.

Sending is one locked operation, the only code that types into tmux. It refuses, and
says why on screen, unless all of these are true at that moment:

- the session is Done;
- the pane has the same id and process as when the session was linked, and runs Claude;
- the visible Claude prompt is empty, so a half-typed draft is never submitted. If the
  app can't tell, it refuses.

The text goes in as one bracketed paste followed by Enter, in a single tmux command. A
failure disarms the action and is never retried. A tiny gap between check and send
remains, so the default prompts are ones that do little harm if they arrive late.

An action is never sent to a session that is working or waiting on a dialog, where
Enter could approve something. Without tmux, the action pads stay off and the screen
gives the reason.

## 7. Call

- **Which mic:** the source the call app is recording from, tracked by name, or the
  default source if no app is recording. If it changes while muted, the new one is
  muted too.
- **Mute sets a state, it does not toggle blindly.** A press reads the real state, asks
  for the opposite, and reads it back. The card and light change only when PipeWire
  confirms. Red is muted, green is live, white blinking is unknown.
- **The call app's own mute is separate.** PipeWire cannot see it, and its icon does not
  follow ours. The screen says so.
- **Push-to-talk** works only while muted: it unmutes while held and always returns to
  muted. A disconnect also mutes. The app runs as a systemd user service whose stop
  step mutes the mic if the app died while the pad was held.
- **Synth:** silent in Call mode. Keys do nothing.
- **Note marks:** pads for action item, decision and question add a timestamped line
  to a local Markdown file. A few words can be typed after it on screen.
- **Suggestion:** when an app starts recording the mic, the screen offers Call mode.
- Camera and raise hand need per-app support and come later.

## 8. Architecture

```
MiniLab ── MIDI ──> Python app ── WebSocket ──> browser screen (UI + sound)
        <─ colours ─    │  ^
                        │  └── HTTP ── Claude Code hooks
                        ├── tmux
                        └── PipeWire
```

- **Python app** (asyncio, installed with uv): owns the MIDI device, the state and
  the mode router. Session lights and mute work with no browser open.
- **`theory`**, **`sessions`** and **`modes`** are pure modules: events in, commands
  out. Adapters for MIDI, tmux, PipeWire and hooks sit at the edges.
- **Browser screen:** draws state it receives. It also makes the sound with Web
  Audio.
- **One clock:** the browser owns the beat. It schedules sound on the audio clock,
  stamps each note as it arrives, and judges lessons against that clock, less the input
  delay measured in M0. Python never compares times with it.
- **One sound host:** the first screen where someone presses "Enable sound". If it
  disconnects, the beat stops and the other screens offer to take over. They show the
  same state without sound.
- **Why sound in the browser:** nothing to install on an image-based OS, and the same
  code on macOS. The cost is delay. M0 measures it: the target is under 30 ms from
  pad to sound. If missed, a FluidSynth adapter replaces it behind the same interface.
- **Why not Web MIDI only:** lights and mute must work with the page closed.
- **Reconnect:** the app finds the MiniLab by name, retries every 2 s, and redraws
  all pads after connecting.

### Security

The app can type into a terminal, so local web pages must not be able to drive it.

- It listens on 127.0.0.1 only and checks `Host` and `Origin` on every request,
  including the WebSocket handshake.
- All text from hooks is shown as plain text, never as HTML.
- Hooks and the screen each need a random token, stored with mode 0600.
- Hook payloads can contain code and secrets. The app keeps only session id, folder
  name, state, tool name and pane, in memory. Payloads are never logged.
- A local log records state changes, sends and mute results: time, session id, action
  and outcome only.
- The second screen for a phone or tablet is off by default. Turning it on opens a
  separate read-only listener with a pairing code. It shows Jam only.
- `fifthwheel hooks install` shows the change to `~/.claude/settings.json`, asks,
  and makes a backup. `hooks remove` undoes it.
- Claude on another machine reaches the app through an SSH tunnel. Hook tokens can only
  report events; typing needs the screen's token. Jumping and quick actions work only
  for sessions on the app's own machine.

## 9. Milestones

| | Delivers | Done when |
|---|---|---|
| M0 | Hardware check | Section 2 is filled in from the device, including bank behaviour; sound delay is measured |
| M1 | Wheel jam | Six chords, turning, one beat and the shared screen work for a real jam; lights match cards |
| M2 | Session lights | Two live sessions show correct states; stopping the app does not affect Claude |
| M3 | Quick actions and Call mode | Arm-and-send works; mute pad matches PipeWire after outside changes |
| M4 | Lessons | One song can be learned from pads to keys |
| M5 | Practice breaks, second screen, macOS | |

## 10. Tests

- `theory`: spelling, chords and safe notes for all 12 keys, capo for all 12 keys, voicing range.
- Lights: for every mode and state, the colours sent equal the colours on the cards.
- `modes`: note-offs after a mode switch or wheel turn; no action from a stray press.
- `sessions`: every state change, subagent events, out-of-order events, a ninth session.
- Quick actions: refused when Working, when Needs you, with a draft in the prompt, and
  when the pane or state changes between arming and sending.
- Mute: outside changes, a new default mic, push-to-talk release, disconnect and crash.
- HTTP: wrong token, `Host` or `Origin` is refused.
- A fake MiniLab lets all of this run without hardware. Colours, delay and feel are
  checked by hand on the device.

## 11. Open questions

1. Which call app, and are calls taken on Linux or the Mac?
2. Are Claude sessions run in tmux? Jumping and quick actions depend on it.

## 12. Review log

Vornik `companion-architectural-review`, 2026-12-24. First verdict: not green. It
confirmed the chord positions, key range and capo rule. It reviewed the version before
safe notes (4.2) and matching lights (3.1) were added.

| Finding | Outcome |
|---|---|
| Quick actions: race, unsent drafts, two-step send | Fixed in 6.3 |
| Session states: ordering, leaving Needs you, pad after restart | Fixed in 6.1 |
| Mute as a toggle; push-to-talk release; mic changes | Fixed in 7 |
| Lesson timing crosses two clocks | Fixed in 8: the browser owns the clock, instead of the suggested clock sync |
| Escaped text, WebSocket origin, tunnel scope | Fixed in 8 |
| tmux optional, pad banks unproven | Fallbacks in 6.3 and 2 |
| Mode gesture, start-up wording, call volume, logging | Fixed in 3 and 8 |
| Sequence numbers on events; expiry for every state | Not adopted: hooks send no sequence, and Done can be true for hours |
| Fire-and-forget hook script | Not adopted: background hooks could arrive out of order. The app replies at once instead |
