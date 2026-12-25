# The extension in the Chrome Web Store

**It is not published yet.** This page has the steps for the owner, the texts for the store and the
[privacy policy](#privacy-policy). The rules were read in Chrome's documentation on 25 December 2026.

## Steps for the owner

1. **Try the extension on a real call** with the
   [checklist](../fifthwheel/extension/README.md#first-real-test). Take a screenshot of Call mode
   during it, 1280 x 800 pixels, with no names in it. The store needs at least one.
2. [Register as a developer](https://developer.chrome.com/docs/webstore/register). It has a one-time
   fee, and the email address of the account cannot be changed later.
3. Run `uv run tools/pack_extension.py`. In the
   [dashboard](https://chrome.google.com/webstore/devconsole), press **Add new item** and upload the
   zip it names. **Do not submit it yet.**
4. **Take over the store's id.** It exists only after this first upload.
   1. In the dashboard, open **Package**, then **View public key**. Put the text between the `BEGIN`
      and `END` lines, as one line, in `"key"` in `fifthwheel/extension/manifest.json`.
   2. The dashboard shows the item's id, 32 letters, below its name. Put it in `ORIGIN` in `fifthwheel/meet.py`, and in step 4 of the
      [install steps](../fifthwheel/extension/README.md#install).
   3. Run `uv run pytest tests/test_meet.py tests/test_pack.py`. It fails if the three do not match.
   4. Merge these three changes, and update Fifthwheel everywhere before anyone installs the store version.
   5. In Chrome, remove the old folder version. Fifthwheel no longer accepts its id.
5. Fill in the texts below. For visibility, start with **Unlisted**: only people with the link
   find it.
6. Submit it for review.

The public key is not a secret. No private key is needed, and none belongs in this repository.

**For each new version,** raise `version` in the manifest, pack it again and upload it. The zip
never contains `key`, because the store can refuse it. So load the folder in developer mode, not the
unpacked zip: without the key it gets another id, and Fifthwheel does not let it in.

## Store listing

| Field | Text |
|---|---|
| Name | `Fifthwheel for calls`, from the manifest |
| Short description | From the manifest, at most 132 characters |
| Category | Tools |
| Language | English |
| Icon | `fifthwheel/extension/icons/icon128.png` |
| Homepage | `https://github.com/grinco/fifthwheel` |
| Support | `https://github.com/grinco/fifthwheel/issues` |

**About the name:** Google allows its trademarks in a name
[only with permission](https://developer.chrome.com/docs/webstore/branding), and Slack does not want
to [seem to endorse](https://slack.com/terms-of-service/slack-brand) an app. So the name and the icon
use neither. The description may say what it works with.

**To change the icon,** edit `icon.svg` in `fifthwheel/extension/icons`, and run this there. The store
wants a round icon to be about 112 of the 128 pixels wide.

```sh
for s in 16 32 48 128; do magick -background none -density 768 icon.svg -resize ${s}x$s -strip PNG32:icon$s.png; done
```

Detailed description:

```text
Control your video call with the pads of an Arturia MiniLab MkII: mute, hold to talk, switch the
camera, raise your hand and leave. The pads light up to show what is on.

You need two more things: the free program Fifthwheel, running on the same Linux computer, and the
MiniLab. Without them the extension does nothing.

Works with Google Meet™ and with Slack huddles in Chrome (Slack in English; raising a hand is only in
Google Meet).

What it reads and sends: whether a call is open, and whether your microphone and camera are on and
your hand is raised, and which of the two sites it is. It sends this only to Fifthwheel on your own computer. It does not read names,
chat, meeting titles or links, and it does not hear or see the call.

Click its icon to see whether it works: a small window says whether Fifthwheel is connected, whether a
call is open and which buttons were found.

A redesign of the call page can break it. It then shows "unknown" and presses nothing.

Free and open source: https://github.com/grinco/fifthwheel

Google Meet is a trademark of Google LLC. Use of this trademark is subject to Google Permissions.
Slack is a trademark of Slack Technologies, LLC. This extension is not made or endorsed by Google,
Slack or Arturia.
```

## Privacy practices

**Single purpose**

```text
Lets a MiniLab controller press and show the call buttons (mute, camera, raise hand, leave) of a
call that is open in Chrome.
```

**Reason for each permission**

`scripting`: to give the script to Meet and Slack tabs that were open before the extension was installed or updated, so that
nobody has to reload them. It needs the two sites below under `host_permissions` too. These are the same two that the
scripts run on, so it can reach no more pages than before.

The update from a folder is only for the unpacked extension. Before the store version is used, no longer set `app.link.newest`
in `serve()` of `app.py`: the store updates by itself, and its version may differ.

It runs scripts on these sites only:

| Site | Reason |
|---|---|
| `https://meet.google.com/*` | To find the call buttons in Google Meet, read whether each is on, and press the one the player asked for. A call can be at any address on this site |
| `https://app.slack.com/*` | The same for a Slack huddle, which has no hand button. The huddle is in an empty window that Slack opens, so the script also runs in empty windows opened by this site |

If the dashboard asks about the connection to `127.0.0.1`:

```text
The extension talks to the program Fifthwheel on the same computer, at ws://127.0.0.1:8765. That
program reads the controller. The connection never leaves the computer.
```

**Remote code:** No. All code is in the package. What arrives from Fifthwheel is one of a few fixed
commands, never code.

**Data usage:** tick **Website content**, because the extension reads the state of buttons on the
page. Chrome's rules count [data that stays on the computer](https://developer.chrome.com/docs/webstore/program-policies/user-data-faq)
too. Tick nothing else in that list. All three statements below it are true: no selling, no
unrelated use, no use for credit.

**Not settled: consent. Decide this before submitting.** Chrome's rules want people to be told what is read and to
[agree to it first](https://developer.chrome.com/docs/webstore/program-policies/disclosure-requirements). The
[FAQ](https://developer.chrome.com/docs/webstore/program-policies/user-data-faq) says how: in the product itself, with "a
specific action clearly agreeing", before any data is handled. The text in the store does not count, and data that
stays on the computer is not exempt.

- **What there is:** the window behind the icon says what is read and where it goes. It asks nothing, and nobody
  has to open it. So the extension does not meet this rule as it is written.
- **What would:** a page that opens by itself after the installation, says the same and has an "I agree" button. Until
  that is pressed, the extension reads nothing and does not connect. The answer must be remembered, so something is saved.

**Privacy policy:** `https://github.com/grinco/fifthwheel/blob/main/docs/CHROME-STORE.md#privacy-policy`

**Test instructions**

```text
A click on the icon opens a small window that says whether Fifthwheel is connected, whether a call is
open and which buttons were found. The extension needs the program Fifthwheel on Linux and an
Arturia MiniLab MkII. Without them it changes nothing on the page. The source code has an automatic test
with a made-up call page: "uv run pytest tests/test_extension.py".
https://github.com/grinco/fifthwheel
```

## Privacy policy

This is the policy of the Chrome extension "Fifthwheel for calls".

**What it reads.** On `meet.google.com` and `app.slack.com`, and in the huddle window that Slack opens, it
looks for up to four buttons: microphone, camera, raise hand (Google Meet only) and leave. It reads whether each of the first three is on, off or unknown. The leave button tells it that a
call is open. It does not read names, chat, meeting titles or links, and it does not use the
microphone or camera.

**What it sends, and where.** It sends the state of those buttons and the name of the site for each open
call, and so also how many calls are open. It sends this only to `127.0.0.1:8765`, which is the same computer, where the
program Fifthwheel listens. It connects while a tab of either site is open, even without a call.
Nothing goes to the makers of Fifthwheel or to anyone else. The window behind the extension's icon shows the same
states, and how many of each button were found. That number stays in the extension.

**What it receives.** Fifthwheel tells it which button to press.

**What it keeps.** Nothing is saved. The states are in memory until the tab closes.

**What it is used for.** Only to show the state of your call and to press its buttons. Nothing is
sold, shared or used for anything else. The use of this information complies with the Chrome Web Store
User Data Policy, including the Limited Use requirements.

**To stop it,** remove the extension in `chrome://extensions`.

Questions: [open an issue](https://github.com/grinco/fifthwheel/issues). Issues are public. A change
to this policy is a change to this page, and its history is public too.

## When a site is added

`tools/pack_extension.py` needs no change. In this page, add the site to the description, its trademark line, the
table of sites and the first paragraph of the privacy policy. `popup.html` and `popup.js` name the sites
too. If the extension sends anything new, such as the name of the site, add it to the second paragraph and to "What it reads and sends".
Chrome asks everyone who has the extension to accept the new site.
