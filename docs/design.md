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
| Dials | 16 encoders in two rows of 8; 1 and 9 also click | From memory |
| Dial mode | Absolute 0-127 by default; relative mode set in Arturia's software, which needs the Mac once | Search result only |
| Dial lights | None, so the screen shows dial values | From memory |
| Strips | Pitch bend and modulation | From memory |
| Pad colour | `F0 00 20 6B 7F 42 02 00 10 7n cc F7`, `n` = pad 0-F | Forum post only |
| Colours | black 00, red 01, green 04, yellow 05, blue 10, magenta 11, cyan 14, white 7F | Forum post only |

Milestone 0 tests every row on the real device. It must also answer
three questions. Do colours survive a bank switch or a pad press? Does a bank switch
send any MIDI? How fast can colours change? Blinking is done in software.

The bank answer blocks every use of pads 9-16. If banks turn out to be unreliable,
those controls stay on screen and pads 1-8 are unaffected. The colour rate decides how
often lights can be resent (3.1).

Run environment: Bazzite (Fedora Kinoite, KDE, PipeWire) with a USB sound card.
macOS is a second target.

## 3. Modes

There are three modes: **Jam**, **Code** and **Call**. Lessons are part of Jam.

- **Switching:** hold the click on dial 1 for 0.5 s. The mode menu opens on screen and
  pads 1-3 show the choices. Press one within 2 s, or the menu closes. If M0 shows
  dial 1 can't do this, hold pad 16 for 1 s instead. Modes also switch on screen.
- **Release on switch:** changing mode sends note-off for every sounding note and
  cancels any armed action.
- **Isolation:** the mode menu sees input first; everything else goes only to the active
  mode. Keys never trigger actions.
- **Start-up:** the last mode used, unless that was Call; then Code.

| Control | Jam | Code | Call |
|---|---|---|---|
| Pads 1-8 | 6 chords, turn wheel left, turn wheel right | One Claude session each | Mute, push-to-talk, note marks |
| Pads 9-16 | Beats, fill, start/stop, tap tempo | Quick actions | Unused |
| Keys | Play | Quiet practice | Silent |

Dials have their own map in 3.2.

### 3.1 Lights always match the screen

Every pad has one on-screen card. Light and card are both drawn from one pad-state
object: colour, on or off, blinking, label. Session state, the call's mute state and a held pad all
change that object, never a light or card directly.

| Card | Light |
|---|---|
| Coloured | Same colour, on |
| Blinking | Blinks in step, from one clock in the Python app |
| White, blinking, "Unknown" | The same |
| Dim: empty or not available now | Off |

- Pressing a pad or clicking its card does the same thing and changes both.
- The app sends a pad's colour again after each press and release, in case the
  MiniLab changes it itself, and redraws all pads on a mode change or reconnect. If M0
  shows this is too slow, it sends only changes, plus a full redraw every 2 s.
- Only the outline around the selected session is screen-only.

| Mode | Lights |
|---|---|
| Jam, pads 1-8 | Majors yellow, home magenta, minors cyan, turn pads blue. The ringing chord is white, and returns to its colour when stopped |
| Jam, pads 9-16 | Chosen beat white, other beats yellow, fill cyan while playing, start green or stop red, tap tempo blue, pad 16 off |
| Lessons | The chord to play now in its Jam colour, white while it rings, other chords off. Pads 7 and 8 (restart, play in time) blue |
| Mode menu open | Pads 1-3: Jam magenta, Code blue, Call green. Others off |
| Code, pads 1-8 | Session state (6.1) |
| Code, pads 9-16 | White when the action can be sent, yellow blinking when armed, otherwise off |
| Call | Mute red or green; push-to-talk off, green while held; marks yellow, magenta, cyan |

### 3.2 Dials

| Dial | Jam | Lessons | Code | Call |
|---|---|---|---|---|
| 1 | Turn the wheel | Song | Select session | Mic level |
| 2 | Tempo | Speed, 40-100% | Focus timer | Call volume |
| 3 | Drum volume | Loop start | Music volume | Other apps' volume |
| 4 | Chord volume | Loop length | "Needs you" alert volume | Output: headset or speakers |
| 5 | Keys volume | Hints: none, next chord, all notes | Practice break length | Meeting timer |
| 6 | Tone: warm to bright | Backing volume | Action set | Wrap-up warning |
| 7 | Strum: together to slow | Your volume | Screen brightness | Screen brightness |
| 8 | Colour: bare, full, sevenths | Click volume | Quiet keys volume | Type of the last mark |
| 9 | Synth sound | Synth sound | Browse saved prompts | Browse marks |
| 10 | Echo | Free | Free | Free |
| 11 | Room | Free | Free | Free |
| 12 | Swing | Free | Free | Free |
| 13-15 | Free for the user to assign | Free | Free | Free |
| 16 | Master volume | Master volume | Master volume | Master volume |

- **Same place, same idea:** dial 1 makes the main choice and dial 16 is always master.
- **On screen:** dials 1-8 are always shown with their values. Turning any dial shows it
  large for a second, including 9-16.
- **Dials adjust or choose. They never send, delete or unmute.** The mic level cannot
  change the mute state.
- **Clicks:** holding dial 1 opens the mode menu. In Code, clicking dial 9 arms the
  prompt being browsed and a second click sends it, under the same rules as 6.3.
- **No jumps:** relative mode is preferred. In absolute mode, each move applies the
  difference between readings, so changing mode never makes a value leap. At the end of
  its range an absolute dial must be turned back before it can go further.
- **Slow choices:** output device and song change 0.5 s after the dial stops.

**Colour** changes only the chord pads: bare is root and fifth, sevenths adds the
seventh that belongs to the key. Pad names and safe notes stay the same.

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
- **Beat:** slow rock, pop, ballad and driving, 60-160 BPM. Turning tempo takes effect on the next beat.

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
short exercise (90 seconds unless dial 5 says otherwise). Only a `UserPromptSubmit`
received while in Code mode makes an offer; offers are not saved up. It never switches
mode by itself. If a session needs the user,
a banner appears and the exercise can finish its current loop.

## 6. Code

### 6.1 Session lights

Claude Code hooks send HTTP POSTs to the app. Event names, `agent_id` and `prompt_id`
come from the [hooks reference](https://code.claude.com/docs/en/hooks), read on
2026-12-24. M2 confirms each one, and `SubagentStop`, against the installed version.

| State | Pad | Set by |
|---|---|---|
| Working | Blue, steady | `UserPromptSubmit`, `PostToolUse`, `PostToolUseFailure` |
| Needs you | Yellow, blinking | `PermissionRequest`; `Notification` of type `permission_prompt`, `elicitation_dialog`, `agent_needs_input` |
| Done | Green, steady | `Stop` |
| Error | Red, blinking | `StopFailure` |
| Unknown | White, steady | No event for 10 minutes while Working |
| Empty | Off | `SessionEnd`, or no session |

- Events with an `agent_id` come from subagents. They may set Needs you, but never Done.
- **Leaving Needs you:** the app tracks who is waiting, per session and `agent_id`. That
  wait ends at the next `PostToolUse`, `PostToolUseFailure`, `Stop`, `StopFailure` or
  `SubagentStop` from the same agent, or a `UserPromptSubmit`. The light changes when nobody is left waiting.
- **Ordering:** hooks carry no sequence number, so events apply in arrival order, with
  one guard: a `PostToolUse` within 2 s after `Stop` and with the same `prompt_id` is
  late and ignored. After 2 s it means the session resumed. A `UserPromptSubmit` always
  sets Working and ends the guard. M2 measures real hook delay and sets the window from
  it, and confirms that `PostToolUse` carries `prompt_id`.
- **Known limit:** no event was found for "the user approved this". A long command may
  stay yellow after approval until it finishes. M2 looks for a better signal.
- **Silent endings:** interrupting Claude or refusing a request may send no event. M2
  records what happens. A session's card can always be cleared by hand, and a session
  whose terminal window has closed is removed within 30 s.
- Done and Needs you do not expire, since both can be true for hours.
- A session keeps its pad until it ends. With more than eight, the oldest Done
  session gives up its pad; the screen lists them all.
- Blinking and on-screen words carry the state too, so colour is never the only cue.
- After an app restart, sessions reappear at their next event, on the pad they had
  before if it is free. The session-to-pad map is saved.
- If the app is not running, Claude must be unaffected. Hooks use a 1 s timeout and
  never return a decision. The app puts the event in a
  queue and replies at once; the target is under 10 ms. One worker applies the queue in
  order.

### 6.2 Jumping to a session

HTTP hooks can put named environment variables in headers. The hooks send `STY` and
`WINDOW` for GNU screen, and `TMUX_PANE` for tmux. Pressing a session pad selects that
window.

**GNU screen comes first**, because that is what runs Claude on this machine (checked
2026-12-24). tmux is a second adapter behind the same interface. Sessions in neither
still get a light; pressing the pad only shows their card.

### 6.3 Quick actions

Defaults: continue, run tests, review the diff, summarise, commit. Actions are plain
prompts in a config file.

1. First press **arms** the action: the pad blinks and the screen shows the exact
   text and target session.
2. A second press within 3 s sends it. Anything else cancels.

Sending is one locked operation, the only code that types into a terminal. It refuses, and
says why on screen, unless all of these are true at that moment:

- the session is Done;
- the window has the same id and process as when the session was linked, and runs Claude;
- the visible Claude prompt is empty, so a half-typed draft is never submitted. If the
  app can't tell, it refuses. M3 tests this with greyed-out suggestions showing.

The text goes in as one bracketed paste followed by Enter, in a single command
(`screen -X stuff`, or tmux paste). M3 confirms that Enter right after a paste submits.
A failure disarms the action and is never retried. A tiny gap between check and send
remains, so the default prompts are ones that do little harm if they arrive late.

An action is never sent to a session that is working or waiting on a dialog, where
Enter could approve something. If the session leaves Done, or its
window closes, an armed action is cancelled at once and the screen says why. Without
screen or tmux, the action pads stay off and the reason is shown.

## 7. Call

Calls are on Google Meet and Slack, from this desktop and from a laptop. The mute shown
inside the call must be the real one, so the pad works the app's own mute button.

- **Call extension:** a small Chrome extension, the same on both computers. In a Meet or
  Slack tab it finds the app's mute button, presses it, and watches its state. Neither
  app was found to offer a public API for this, so it depends on their pages and can break when
  they change. All page-specific code sits in one file per app.
- **Slack calls must run in Chrome**, not the Slack desktop app: extensions cannot reach
  that app. Slack in Chrome is unproven until the M3 trial.
- **Mute sets a state, it does not toggle blindly.** The app asks for muted or live. The
  extension presses the button only if the state differs, then reports what the button
  says. Card and light change only on that report. Red is muted, green is live, white
  blinking is unknown. Muting in the call itself changes the pad too.
- **Unknown stays unknown:** if the button is missing, its state can't be read, or no
  report arrives within 1 s, the pad blinks white. It never guesses.
- **Which call:** the tab in a call. With more than one, the screen lists them and the
  pad controls the one chosen there. Until one is chosen, pad 1 mutes all and never unmutes.
- **Laptop calls:** the laptop's extension reaches the app through an SSH tunnel to this
  desktop, as in section 8. The MiniLab stays plugged in here.
- **Push-to-talk** works only while muted: it unmutes while held and always returns to
  muted. The app renews "held" every 250 ms; the extension mutes by itself after 1 s
  without it, so a lost network, a crash or a pulled cable cannot leave the mic live.
- **Fallback, this desktop only:** if the extension cannot control the call, the screen
  offers "Mute this computer's mic" through PipeWire. It is a separate choice, never
  automatic, and the card says "Mic off on this computer. The call may still show you as live."
  While it is on, pad 1 turns it off again before anything else. It follows the source the
  call records from, reads the state back, and the service's stop step leaves the mic muted.
- **Dials:** mic level, call volume, other apps' volume and output act on this desktop only.
  For a laptop call their cards are dim.
- **Synth:** silent in Call mode. Keys do nothing.
- **Note marks:** pads for action item, decision and question add a timestamped line
  to a local Markdown file. A few words can be typed after it on screen.
  Files go in `~/.local/share/fifthwheel/calls`. If a write fails, the screen says so and
  keeps the mark until it can be saved.
- **Suggestion:** when the extension sees a call start, the screen offers Call mode.
- Camera and raise hand can use the same extension and come later.

## 8. Architecture

```
MiniLab ── MIDI ──> Python app ── WebSocket ──> browser screen (UI + sound)
        <─ colours ─    │  ^
                        │  └── HTTP ── Claude Code hooks
                        ├── GNU screen or tmux
                        ├── WebSocket ── Chrome extension (Meet, Slack; desktop or laptop)
                        └── PipeWire (volumes, fallback mute)
```

- **Python app** (asyncio, installed with uv): owns the MIDI device, the state and
  the mode router. Session lights and mute work with the Fifthwheel
  screen closed.
- **`theory`**, **`sessions`** and **`modes`** are pure modules: events in, commands
  out. Adapters for MIDI, terminals, calls, PipeWire and hooks sit at the edges.
- **Browser screen:** draws state it receives. It also makes the sound with Web
  Audio.
- **One clock:** the browser owns the beat. It schedules sound on the audio clock,
  stamps each note as it arrives, and judges lessons against that clock, less the input
  delay measured in M0. Python never compares times with it.
- **One sound host:** the first screen where someone presses "Enable sound". If it
  disconnects, the beat stops and the other screens offer to take over. They show the
  same state without sound.
- **If the sound host goes quiet:** it sends a heartbeat every second. After 3 s without
  one, the state is "No sound": lights, Code and Call keep working, and a lesson pauses
  and drops the unfinished pass.
- **Why sound in the browser:** nothing to install on an image-based OS, and the same
  code on macOS. The cost is delay. M0 measures it: the target is under 30 ms from
  pad to sound. If missed, a FluidSynth adapter replaces it behind the same interface.
  M0 ends with that decision, from the measured number.
- **Why not Web MIDI only:** lights and mute must work with the page closed.
- **Reconnect:** the app finds the MiniLab by name, retries every 2 s, and redraws
  all pads after connecting.

### Security

The app can type into a terminal, so local web pages must not be able to drive it.

- It listens on 127.0.0.1 only and checks `Host` and `Origin` on every request,
  including the WebSocket handshake.
- All text from hooks is shown as plain text, never as HTML.
- Hooks, the screen and each computer's extension need their own random token, stored with
  mode 0600 on this desktop.
- The extension's token can only report call state and receive mute requests. It cannot
  type or read sessions. Its `Origin` must be the extension's own id.
- The extension runs only on Meet and Slack pages. It reads the mute button and whether a
  call is active, and sends nothing else: no names, messages or meeting links.
- Hook payloads can contain code and secrets. The app keeps only session id, folder
  name, state, tool name and pane, in memory. Payloads are never logged.
- A local log records state changes, sends and mute results: time, session id, action
  and outcome only.
- The second screen for a phone or tablet is off by default. Turning it on opens a
  separate read-only listener with a pairing code. It shows Jam only, and "Not jamming" in
  other modes.
- `fifthwheel hooks install` shows the change to `~/.claude/settings.json`, asks,
  and makes a backup. `hooks remove` undoes it.
- Claude on another machine reaches the app through an SSH tunnel. Hook tokens can only
  report events; typing needs the screen's token. Jumping and quick actions work only
  for sessions on the app's own machine.

## 9. Milestones

| | Delivers | Done when |
|---|---|---|
| M0 | Hardware check | Section 2 is filled in from the device, including bank behaviour and dials; sound delay is measured and the sound engine chosen |
| M1 | Wheel jam | Six chords, turning, one beat and the shared screen work for a real jam, with dials 1-8 and 16; lights match cards |
| M2 | Session lights | Two live sessions show correct states; stopping the app does not affect Claude |
| M3 | Quick actions and Call mode | Starts with a one-day trial of the extension in Meet and Slack. Arm-and-send works; pad and in-call mute agree in both apps, on both computers, whichever one is pressed |
| M4 | Lessons | One song can be learned from pads to keys |
| M5 | Practice breaks, second screen, macOS | A tablet pairs and sees Jam only; M0 checks pass on the Mac |

## 10. Tests

- `theory`: spelling, chords and safe notes for all 12 keys, capo for all 12 keys, voicing range.
- Lights: for every mode and state, the colours sent equal the colours on the cards.
- Dials: no jump after a mode change in either dial mode; no dial can send or unmute.
- `modes`: note-offs after a mode switch or wheel turn; no action from a stray press.
- `sessions`: every state change, subagent events, out-of-order events, a ninth session.
- Quick actions: refused when Working, when Needs you, with a draft in the prompt, and
  when the pane or state changes between arming and sending.
- Mute: pressed in the call, pressed on the pad, button missing, two calls at once,
  push-to-talk release, and a lost connection or crash while held.
- Fallback mute: outside changes, a new default mic, and a crash.
- HTTP: wrong token, `Host` or `Origin` is refused.
- A fake MiniLab lets all of this run without hardware. Colours, delay and feel are
  checked by hand on the device.

## 11. Open questions

1. Is Slack in Chrome acceptable for calls? The alternative is the fallback mute.
2. Do session pads need to reach Claude sessions on other machines?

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
| Terminal support optional, pad banks unproven | Fallbacks in 6.3 and 2 |
| Mode gesture, start-up wording, call volume, logging | Fixed in 3 and 8 |
| Sequence numbers on events; expiry for every state | Not adopted: hooks send no sequence, and Done can be true for hours |
| Fire-and-forget hook script | Not adopted: background hooks could arrive out of order. The app replies at once instead |

Second review, same day. Verdict: **not green**, with five high and six medium findings.
They are addressed below; there was no third review. It did not cover dials (3.2) or GNU
screen support (6.2), which were added afterwards.

| Finding | Outcome |
|---|---|
| Sound host can vanish | Fixed in 8: heartbeat, "No sound" state, lesson pauses |
| Lights driven by things other than pad state | Fixed in 3.1: one pad-state object, one blink clock |
| Resending colours may be too slow | Fixed in 3.1: measured in M0, with a fallback |
| Armed action when the session changes | Fixed in 6.3: cancelled at once |
| Late-event window is a guess | Partly fixed in 6.1: new prompts end it; M2 measures the delay |
| Mode menu routing, practice offers, closed windows, note files, M5, hook queue | Fixed in 3, 5, 6, 7, 8 and 9 |

Section 7 was then redesigned around the apps' own mute buttons, at the user's request. No
review covers that version.
