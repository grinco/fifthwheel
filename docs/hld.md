# Fifthwheel: high-level design

Status: reviewed twice, fixes applied (section 10). No code exists yet.

Fifthwheel turns an Arturia MiniLab MkII into a jam instrument for a beginner and a desk
controller for Claude Code sessions and calls. This version runs on one Linux desktop and
nothing else. It replaces an earlier, larger
[design](https://github.com/grinco/fifthwheel/blob/f4f1845/docs/design.md), which remains
useful for detail but is no longer the plan.

## 1. Goals

1. A beginner and a guitarist can jam within a minute of starting, with no wrong notes on
   the keys.
2. A glance at the pads shows which Claude Code sessions are working, waiting or done.
3. One pad mutes the microphone, and its light always shows the real state.
4. Every pad light matches its card on the screen, and the dials are useful in every mode.
5. A stray touch never does harm.

**Not in this version:** laptop or Mac support, SSH, browser extensions, a second screen,
control of the mute button inside Meet or Slack, tmux, practice breaks, recording. See
section 9.

## 2. Shape

One Python program does everything. A browser page shows what it is doing.

```
MiniLab  <── MIDI ──>  Fifthwheel  ── notes ──>  FluidSynth ──> PipeWire ──> sound card
                         │  ^  │
        display page <───┘  │  └──> wpctl (mute, volumes), GNU screen (quick actions)
                            │
                   Claude Code hooks (HTTP)
```

| Part | Job |
|---|---|
| Device | Finds the MiniLab, reads pads, keys and dials, sets pad lights, reconnects |
| Modes | Decides what each control does now. Pure logic: events in, commands out |
| Music | Chords, safe notes and capo. Pure logic |
| Sound | FluidSynth as a library in the same process. Its own sequencer plays the beat |
| Sessions | Turns hook events into one state per Claude session |
| Desktop | Reads and sets mute and volumes; types quick actions into GNU screen |
| Display | Serves one local page and pushes state to it |

- **The page only displays.** It has no buttons and accepts no commands, so everything is
  done on the MiniLab and works with the page closed. The separate clickable mock-ups are
  demos; the real page has no buttons.
- **One state object** per pad holds colour, on or off, blinking and label. Both the light
  and the card are drawn from it, so they cannot disagree by design.
- **It runs as a systemd user service** in the desktop session. Python packages come from
  uv, FluidSynth from Homebrew. A freely licensed SoundFont is downloaded at setup.

## 3. Modes

Hold the click on dial 1 for half a second, then press pad 1, 2 or 3. The menu closes after
2 s. Opening the menu ends push-to-talk. A mode change stops all notes and cancels anything
armed. If stage 0 shows dial 1 cannot do this, section 8 gives the replacement.

| Control | Jam | Code | Call |
|---|---|---|---|
| Pads 1-8 | 6 chords, turn the wheel left or right | One Claude session each | Mute, push-to-talk, 3 note marks |
| Pads 9-16 | 4 beats, fill, start/stop, tap tempo | Quick actions | Off |
| Keys | Safe notes only | Quiet playing | Silent |
| Dial 1 | Turn the wheel | Select session | Mic level |
| Dial 2 | Tempo | Focus timer | Call volume |
| Dial 3 | Drum volume | Other apps' volume | Other apps' volume |
| Dial 4 | Chord volume | "Needs you" alert volume | Headset or speakers |
| Dial 5 | Keys volume | Focus break length | Meeting timer |
| Dial 6 | Tone | Quick action set | Wrap-up warning |
| Dial 7 | Strum speed | Page brightness | Page brightness |
| Dial 8 | Bare, full or seventh chords | Keys volume | Type of the last mark |

Dials 9-15 are unused. Dial 16 is master volume for Fifthwheel's own sound. Dials never
send, delete or change the mute state. Mic level and mute are separate settings in PipeWire;
the mic level stops at 5%, so a live light never hides a silent mic.

The focus timer in Code counts down on the page and plays the alert sound at the end, then
does the same for the break. The meeting timer does the same in Call, with an on-page warning
a set number of minutes before the end.

## 4. Jam

- **Wheel:** pads 1-6 play IV, I, V, ii, vi and iii of the home key. On the line of fifths
  with home at `n`, these sit at `n-1`, `n`, `n+1`, `n+2`, `n+3` and `n+4`. Pads 7 and 8
  move home one step.
- **Chords ring** until the next chord. Pressing the same pad again stops it.
- **Safe notes:** only the home key's major pentatonic sounds, positions `n` to `n+4`.
  In G that is G, A, B, D, E. Every other key is silent.
- **Turning the wheel** changes the pads and safe notes at once. Notes already sounding
  finish normally.
- **Display:** the wheel, the current chord in large type, a keyboard with live keys
  bright and named, and the guitarist's chord shape with a capo hint.

## 5. Code

Claude Code hooks report events to Fifthwheel over local HTTP.

| State | Pad | Hook event |
|---|---|---|
| Working | Blue | Prompt submitted, or a tool finished |
| Needs you | Yellow, blinking | Permission or question waiting |
| Done | Green | Claude stopped |
| Error | Red, blinking | Claude stopped on a failure |
| Unknown | White | Was working, but no event for 10 minutes |
| Empty | Off | No session, or it ended |

- Hooks never affect Claude: they have a 1 s limit, return no decision, and fail quietly
  if Fifthwheel is not running.
- The next event for a session replaces Error or Unknown.
- Events apply in the order they arrive. A "tool finished" event just after Done is late and
  ignored; stage 3 measures how long "just after" is.
- Subagent events can set Needs you, even after Done, because a background agent may still
  ask. They never set Done.
- No hook event was found that reports an approval, so the pad may stay yellow until the
  approved command finishes.
- Pressing a session pad selects it and brings its GNU screen window forward.

**Quick actions** are saved prompts such as "continue" or "run the tests". The first press
arms: the pad blinks and the page shows the exact text and target. A second press within
3 s sends.

It is sent only if the session is Done, its window still runs the same Claude process as when
the action was armed, and its prompt is empty. All three are checked again immediately before
typing. If any cannot be confirmed, it refuses and says why. A gap of a few milliseconds
between check and typing remains, so saved prompts must be harmless if they land in a shell.
This is the only code that types into a terminal.

## 6. Call

- **Mute** switches the microphone off in PipeWire, for every app at once. It acts on the
  microphone the call is recording from, or the default one if nothing is recording. The page
  names it. If the call switches microphone while muted, the new one is muted too.
- The pad and page show what PipeWire reports, including changes made elsewhere: red is
  muted, green is live, blinking white is unknown.
- **What the call shows:** Meet and Slack have their own mute buttons, which this does not
  move. Stage 0 checks whether either app shows a notice when the system mic is muted.
  Until then, the Fifthwheel page and pad are the confirmation.
- **Push-to-talk** works only while muted, and mutes again on release. It also mutes if the
  MiniLab disconnects or the mode menu opens while the pad is held. A small marker file is written before the mic
  opens and removed after it is muted. If Fifthwheel stops or crashes, the service's stop step
  mutes when it finds the marker, and so does the next start.
- **Marks** add a time and a type (action item, decision, question) to a local Markdown
  file. If the file cannot be written, the pad blinks red and the page says the mark was not
  saved.

## 7. Safety and privacy

- The server listens on 127.0.0.1 only and rejects requests with another `Host` or a
  foreign `Origin`. Hook requests must carry a custom header, which a web page cannot add
  without permission from the server.
- The network can only report session events and read the display. Nothing sent to the
  server can type, unmute or change a setting. This assumes other programs run by the same
  user are trusted.
- From hooks it keeps only session id, folder name, state, tool name and window, in memory.
  Prompts and code are dropped and never logged. Text is displayed as plain text.
- Setup shows the change to `~/.claude/settings.json`, asks first, and keeps a backup.

## 8. Stages

Each stage is usable on its own. The order can change after stage 1.

| Stage | Delivers | Done when |
|---|---|---|
| 0. Hardware check | A small test script | The table below is answered on the real device |
| 1. Jam | Chords, wheel, safe notes, one beat, display | Used in a real jam; lights match cards |
| 2. Call | Mute, push-to-talk, marks, volumes | Pad and PipeWire agree whichever changes first; a crash or mode change during push-to-talk leaves the mic muted |
| 3. Code | Session lights, then quick actions | Two live sessions show correct states; every refusal rule is tested |
| 4. Lessons | One song, from pads to real chords | The song can be learned start to finish |

| Stage 0 question | If the answer is bad |
|---|---|
| Is pad-to-sound delay under 30 ms? | Tune PipeWire and FluidSynth buffers; otherwise try another synth |
| Does the pad colour message work, how fast, and do colours survive a press? | Resend colours or blink more slowly; if it fails completely, the page alone shows state |
| Do both pad banks send distinct notes? | Beats move to dials 9-12; quick actions to dial 9, which picks one, and its click, which arms and sends |
| Does the dial 1 click send press and release? | Hold pad 8 for half a second to open the menu; a shorter press does its normal job on release |
| Do dials report relative turns? | Use the difference between absolute readings |
| Can a systemd user service reach PipeWire and the MiniLab? | Start it from the desktop login instead |
| Do Meet and Slack show a system mute? | Rely on the pad and page; see section 9 |

The pad colour message comes from a forum post and the control layout from memory, so
neither is trusted until stage 0.

**Tests:** music, modes and sessions are pure logic and tested without hardware. A fake
MiniLab checks that lights equal cards in every state. Timing, colour and feel are checked
by hand.

## 9. Later, if wanted

Mute inside Meet and Slack; calls and sessions on the laptop; Mac support; a second screen
for the guitarist; tmux; practice breaks while Claude works. None of these shape the first
version.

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
