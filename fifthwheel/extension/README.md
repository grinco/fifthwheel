# The Chrome extension for calls in Google Meet

It lets Fifthwheel mute you, switch the camera, raise your hand and leave, and it reports the
state of those buttons back.

**It has never been tried on a real Meet call.** The tests use a made-up page with the same
button markings.

It runs only on `meet.google.com`, talks only to Fifthwheel on this computer (port 8765), and
sends only button states, one set for each open call. It never reads names, titles, chat or links.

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
5. Reload every open Meet tab.

Keep the folder: Chrome reads it at every start.

**After an update of Fifthwheel,** do step 1 again, press the round arrow on the extension's card, and
reload the Meet tabs.

**Why a copy?** Chrome as a Flatpak sees Documents and Downloads, but not the rest of your home
folder. `flatpak info --show-permissions com.google.Chrome` lists what it sees. Any other Chrome can
load the folder that `uv run fifthwheel --extension` prints, without a copy.

## First real test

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

## What it looks for

Meet has no public interface for this, so a redesign can break it. If a button is not found, its
state is unknown and it is never pressed. All of it is in [meet.js](meet.js).

| Button | Found by | State in | How sure |
|---|---|---|---|
| Leave, which also means "in a call" | `jsname="CQylAd"` | | Good: at least six other projects use it, with test pages in four languages |
| Microphone | `jsname="hw0c9"` | `data-is-muted` | Fair: from [one other extension](https://github.com/ChrisRegado/streamdeck-googlemeet), last changed in July 2026 |
| Camera | `jsname="psRWwc"` | `data-is-muted` | Fair: the same source |
| Raise hand | `jsname="FpSaz"` | `aria-pressed` | Fair: the same source |

Meet's keyboard shortcuts are not used. They switch without showing which way.
