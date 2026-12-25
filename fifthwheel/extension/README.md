# The Chrome extension for calls in Google Meet and Slack

It lets Fifthwheel mute you, switch the camera, raise your hand (Meet only) and leave, and it
reports the state of those buttons back.

**The camera, raise hand and Leave have worked in a real Meet call. A real huddle has never been tried.** The tests use made-up pages with
the same button markings.

It runs only on `meet.google.com`, on `app.slack.com` and in empty windows that Slack opens. It talks only to Fifthwheel on this computer (port 8765), and
sends only button states and the name of the site, one set for each open call. It never reads names, titles, chat or links.

## Install

It is not in the Chrome Web Store yet, so Chrome loads it from a folder.

1. In the `fifthwheel` folder, run this. It copies the extension to your Documents, into `fifthwheel-extension`:

   ```sh
   uv run fifthwheel --extension
   ```

2. In Chrome, open `chrome://extensions` and switch on **Developer mode**, at the top right.
3. Press **Load unpacked** and choose `fifthwheel-extension` in Documents.
4. Check that the id is `jphjjoehlmdeiimngkaokbaaaglidhbk`. Fifthwheel accepts no other.

You do this once. Keep the folder, because Chrome reads it at every start, and leave Developer mode on.

**It updates itself.** On Linux, Fifthwheel brings the folder up to date each time it starts. The extension then
loads itself again, but never during a call. It does so when a Meet or Slack tab is open, and that
tab needs no reload. The version is on its card in `chrome://extensions`.

**From a version before 0.4.0,** do step 1 again and press the round arrow on the extension's card, one last time.

**On a Mac** the folder is not kept up to date yet: do step 1 again after an update of Fifthwheel.

**Why a copy?** Chrome as a Flatpak sees Documents and Downloads, but not the rest of your home
folder. `flatpak info --show-permissions com.google.Chrome` lists what it sees.

## Does it work?

Click the extension's icon in Chrome. If it is not there, click the puzzle piece and pin it. A small
window says in words whether Fifthwheel is connected, whether a call is open, and for each button
what its state is, or that it was not found. It follows every change while it is open, and only shows.

| It says | Do this |
|---|---|
| "No Google Meet or Slack tab has reported" | Reload the tab. A tab from before the installation has no script yet |
| "Not connected to Fifthwheel" | Start Fifthwheel |
| "no call found", but you are in one | Reload the tab. If that does not help, the site may have changed its buttons |
| "Not found", "Found 2 times", or "not clear if it is on" | The site has changed that button, and Fifthwheel does not press it. For the hand, first see that Meet is in English. Else [open an issue](https://github.com/grinco/fifthwheel/issues) and name the button |
| "Not in Slack" | Nothing: Slack has no button for raising a hand |

## First real test in Meet

Use a call with nobody else in it, or with one person who knows. Have the mouse ready.

- [ ] In the lobby, Fifthwheel shows no call. After joining, it shows one.
- [ ] After joining, click the extension's icon. It says that Fifthwheel is connected and a call is open, and
      gives a state for the microphone and the camera. If not, stop here and note what it says. The hand may be
      "not clear" if Meet is not in English.
- [ ] Mute and camera match Meet, both when pressed on the pads and when clicked in Meet.
- [ ] They still match after Meet has hidden its row of buttons, with the call in the small
      floating window, and while you present.
- [ ] Hold to talk opens the microphone, and letting go mutes. Try quick taps too.
- [ ] While holding to talk, switch off the extension in `chrome://extensions`. Meet mutes.
      Switch it on again and reload the tab before going on.
- [ ] While holding to talk, stop Fifthwheel. Meet mutes.
- [ ] With the Meet tab hidden behind another tab for ten minutes, unplug the MiniLab while
      holding to talk. Meet mutes within 3 s.
- [ ] Raise hand works and matches, with Meet in English. In another language the pad is dark, says "Unknown" and presses nothing.
- [ ] Leave works.
- [ ] With two calls open, mute acts on both and unmute does nothing.
- [ ] Nothing stays unknown for longer than about 3 s.

## First real test in a Slack huddle

Slack must be open in Chrome, in English. Use a huddle with nobody else in it, or with one person
who knows. Have the mouse ready.

- [ ] In the window before "Start Huddle", Fifthwheel shows no call. After it, it shows one call, not two.
- [ ] In the huddle, click the extension's icon in the Slack tab. It says "Slack: a call is open", with a state for the
      microphone and the camera. If not, stop here and note what it says.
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
| Leave, which also means "in a call" | `jsname="CQylAd"` | | Good: many projects use it, with test pages in four languages. Two saw it on the real page in autumn 2026 |
| Microphone | `jsname="hw0c9"` | `data-is-muted` | Good: [one project](https://github.com/Eden7600/sound_snoofer/blob/main/openspec/changes/google-meet-controls/observations.md) measured it in a real call in October 2026, and [others](https://github.com/ChrisRegado/streamdeck-googlemeet) use it |
| Camera | `jsname="psRWwc"` | `data-is-muted` | Good: the same sources |
| Raise hand | `jsname="FpSaz"` | `aria-label`: "Lower hand" when it is up, "Raise hand" when it is down | Good for the button. `aria-pressed`, tried first, was not there in a real call on 25 December 2026. [megingjord](https://github.com/ralphm/megingjord/blob/main/extension/meet.js) and [SIPMediaGW](https://github.com/Renater/SIPMediaGW/blob/main/browsing/assets/googlemeet.js) read the label on the real page. Only in English: in another language the hand is unknown and never pressed |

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
