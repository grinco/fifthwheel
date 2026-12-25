# The Chrome extension for calls in Google Meet and Slack

It lets Fifthwheel mute you, switch the camera, raise your hand (Meet only) and leave, and it
reports the state of those buttons back.

**It has never been tried on a real Meet call or a real huddle.** The tests use made-up pages with
the same button markings.

It runs only on `meet.google.com`, on `app.slack.com` and in empty windows that Slack opens. It talks only to Fifthwheel on this computer (port 8765), and
sends only button states and the name of the site, one set for each open call. It never reads names, titles, chat or links.

## Install

It is not in the Chrome Web Store yet, so Chrome loads it from a folder.

1. In the `fifthwheel` folder, copy the extension to your Documents:

   ```sh
   from="$(uv run fifthwheel --extension)"
   mkdir -p ~/Documents/fifthwheel-extension
   cp "$from/manifest.json" ~/Documents/fifthwheel-extension && cp -R "$from/." ~/Documents/fifthwheel-extension
   ```

2. In Chrome, open `chrome://extensions` and switch on **Developer mode**, at the top right.
3. Press **Load unpacked** and choose `fifthwheel-extension` in Documents.
4. Check that the id is `jphjjoehlmdeiimngkaokbaaaglidhbk`. Fifthwheel accepts no other.
5. Reload every open Meet and Slack tab.

Keep the folder: Chrome reads it at every start.

**After an update of Fifthwheel,** do step 1 again, press the round arrow on the extension's card, and
reload the Meet and Slack tabs.

**Why a copy?** Chrome as a Flatpak sees Documents and Downloads, but not the rest of your home
folder. `flatpak info --show-permissions com.google.Chrome` lists what it sees. Any other Chrome can
load the folder that `uv run fifthwheel --extension` prints, without a copy.

## First real test in Meet

Use a call with nobody else in it, or with one person who knows. Have the mouse ready.

- [ ] In the lobby, Fifthwheel shows no call. After joining, it shows one.
- [ ] Mute and camera match Meet, both when pressed on the pads and when clicked in Meet.
- [ ] They still match after Meet has hidden its row of buttons, with the call in the small
      floating window, and while you present.
- [ ] Hold to talk opens the microphone, and letting go mutes. Try quick taps too.
- [ ] While holding to talk, switch off the extension in `chrome://extensions`. Meet mutes.
      Switch it on again and reload the tab before going on.
- [ ] While holding to talk, stop Fifthwheel. Meet mutes.
- [ ] With the Meet tab hidden behind another tab for ten minutes, unplug the MiniLab while
      holding to talk. Meet mutes within 3 s.
- [ ] Raise hand works and matches. Leave works.
- [ ] With two calls open, mute acts on both and unmute does nothing.
- [ ] Nothing stays unknown for longer than about 3 s.

## First real test in a Slack huddle

Slack must be open in Chrome, in English. Use a huddle with nobody else in it, or with one person
who knows. Have the mouse ready.

- [ ] In the window before "Start Huddle", Fifthwheel shows no call. After it, it shows one call, not two.
- [ ] Mute and camera match Slack, both when pressed on the pads and when clicked in Slack.
- [ ] Hold to talk opens the microphone, and letting go mutes. Try quick taps too.
- [ ] While holding to talk, stop Fifthwheel. Slack mutes.
- [ ] With the huddle window minimised for ten minutes, unplug the MiniLab while holding to talk.
      Slack mutes within 3 s.
- [ ] With Spotify playing, it goes down when the huddle starts, and the huddle itself stays as loud as before.
      Call mode opens, and the top of the page counts the minutes.
- [ ] Close the huddle window without leaving. If the huddle goes on in the Slack tab, see whether
      pad 1 still matches it. Fifthwheel then sees no call: Spotify comes back, and Call mode closes.
- [ ] The same with a second Slack tab open: still one call.
- [ ] Leave works, and no warning about a lost extension appears.
- [ ] With a Meet call open too, mute acts on both and unmute does nothing.

## What it looks for in Meet

Meet has no public interface for this, so a redesign can break it. If a button is not found, its
state is unknown and it is never pressed. All of it is in [meet.js](meet.js).

| Button | Found by | State in | How sure |
|---|---|---|---|
| Leave, which also means "in a call" | `jsname="CQylAd"` | | Good: at least six other projects use it, with test pages in four languages |
| Microphone | `jsname="hw0c9"` | `data-is-muted` | Fair: from [one other extension](https://github.com/ChrisRegado/streamdeck-googlemeet), last changed in July 2026 |
| Camera | `jsname="psRWwc"` | `data-is-muted` | Fair: the same source |
| Raise hand | `jsname="FpSaz"` | `aria-pressed` | Fair: the same source |

Meet's keyboard shortcuts are not used. They switch without showing which way.

## What it looks for in Slack

Slack has no public interface for this either. All of it is in [slack.js](slack.js). It was read in
these projects in December 2026, and never seen on the real page:
[openmeetings](https://github.com/wanderingstan/openmeetings/blob/main/packages/calls/providers/slack-selectors.js),
[huddlewire](https://github.com/tarik02/huddlewire/blob/main/internal/slack/js/page-status.js),
[somatic](https://github.com/tonymccallie/somatic/blob/main/src/slack-actions.ts),
[yab](https://github.com/yetanotherbrowser/yab/blob/main/Sources/Fast/WebKitCalls.swift),
[OpenClaw](https://github.com/openclaw/openclaw/pull/177357) and
[Pipit](https://github.com/Neeeser/Pipit/pull/242). No code was copied.

| What | Found by | State in | How sure |
|---|---|---|---|
| The huddle's own window | Starts as `about:blank`, opened by the Slack tab | | Good: Pipit tried this way in with real huddles in Chrome, and four of the others describe the same window |
| Leave | `data-qa="huddle_toolbar__leave_button"` | | Good: all but yab's file name it |
| Microphone | `data-qa="segmented-mute-button-main"` | `aria-label`: "Mute microphone" when on, "Unmute microphone" when off | Good: five projects use it |
| Camera | `data-qa="huddle_camera_huddle_toolbar"` | `aria-label`: "Turn off camera" when on, "Turn on camera" when off | Fair: two projects, openmeetings and yab |
| In a huddle | Leave, plus the microphone or camera, in one window. The Slack tab has only leave | | Fair: yab says so, and OpenClaw found no microphone button in the tab |

The state is read from English labels, so in another language it is unknown. Slack's shortcuts are
not used, for the same reason as Meet's. Raising a hand is a sticker from a menu in Slack, so it is
not supported.
