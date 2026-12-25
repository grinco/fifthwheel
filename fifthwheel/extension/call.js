// Runs in the page of a call: reads and presses the buttons, and ends push-to-talk by itself.
// It never reads anything but the buttons named in the site's own file, meet.js or slack.js.

const CONFIRM_MS = 1000; // a press that shows nothing for this long makes the state unknown
const SETTLE_MS = 3000; // how long a press can still have an effect
const WATCH_MS = 30_000; // how long an unanswered "on" is watched, to mute again if it still comes
const HOLD_MS = 1000; // push-to-talk ends when it is not renewed for this long
const RECONNECT_MS = 500;

const inCall = () => site.inCall.every((button) => document.querySelector(button) !== null);

// The one button that matches, or null when there is none or it is not clear which.
function only(selector) {
  const found = document.querySelectorAll(selector);
  return found.length === 1 ? found[0] : null;
}

class Control {
  constructor(place) {
    Object.assign(this, place); // button, attribute, on and off, from the site's file
    this.wanted = null; // true, false, or null when nothing is asked for
    this.before = null; // what the button showed when it was pressed, until it changes
    this.pressedAt = 0;
    this.late = false; // the last press was not answered in time, and still might be
  }

  read() {
    // A label may end with its keys, as in "Raise hand (ctrl + alt + h)".
    const value = only(this.button)?.getAttribute(this.attribute)?.replace(/ \([^()]*\)$/, "");
    return value === this.on ? true : value === this.off ? false : null;
  }

  set(wanted) {
    this.wanted = wanted;
    this.step();
  }

  // Never presses again while the last press can still have an effect, because the two would
  // cancel each other out. "On" is given up when it fails. "Off" is tried until it works.
  step() {
    const now = performance.now();
    const state = this.read();
    if (state === null) {
      if (this.wanted) this.wanted = null;
      return;
    }
    if (this.before !== null && state === this.before) {
      const age = now - this.pressedAt;
      if (age < CONFIRM_MS) return;
      if (age < SETTLE_MS) {
        this.late = true;
        if (this.wanted) this.wanted = null;
        return;
      }
      this.late = false;
      // The microphone may still open, although nobody wants that any more.
      if (this.wanted === false && state === false && age < WATCH_MS) return;
    }
    this.before = null;
    this.late = false;
    if (this.wanted !== null && state !== this.wanted) this.press(state, now);
    else this.wanted = null;
  }

  press(state, now) {
    const button = only(this.button);
    if (button.disabled || button.getAttribute("aria-disabled") === "true") {
      if (this.wanted) this.wanted = null;
      return;
    }
    this.before = state;
    this.pressedAt = now;
    setTimeout(update, CONFIRM_MS + 10);
    setTimeout(update, SETTLE_MS + 10);
    setTimeout(update, WATCH_MS + 10);
    button.click();
  }

  report() {
    const state = this.late ? null : this.read();
    return state === null ? "unknown" : state ? "on" : "off";
  }
}

const controls = Object.fromEntries(
  Object.entries(site.controls).map(([name, place]) => [name, new Control(place)]),
);

let port = null;
let sent = "";
let holdTimer = null; // set while push-to-talk is open

function hold(phase) {
  if (phase === "start" && holdTimer === null) {
    // Only from muted, or on the way there. Someone who is live stays live on release.
    const mic = controls.mic;
    const muted = mic.wanted === false || (mic.wanted === null && mic.report() === "off");
    if (!muted || !inCall()) return;
    mic.set(true);
  } else if (holdTimer === null) {
    return; // a renewal that comes too late must not open the microphone again
  }
  clearTimeout(holdTimer);
  holdTimer = setTimeout(endHold, HOLD_MS);
}

function endHold() {
  if (holdTimer === null) return;
  clearTimeout(holdTimer);
  holdTimer = null;
  controls.mic.set(false);
  update();
}

function obey(message) {
  if (message.do === "hold") {
    if (message.phase === "end") endHold();
    else hold(message.phase);
  } else if (!inCall()) {
    return;
  } else if (message.do === "leave") {
    only(site.leave)?.click();
  } else if (Object.hasOwn(controls, message.do) && typeof message.on === "boolean") {
    if (message.do === "mic" && !message.on) endHold();
    controls[message.do].set(message.on);
  }
  update();
}

function update() {
  for (const control of Object.values(controls)) control.step();
  const state = inCall()
    ? { site: site.name, hand: "none" } // "none" stands for a site without that button
    : null;
  if (state) for (const [name, control] of Object.entries(controls)) state[name] = control.report();
  // How many of each button there are is only for the extension's own window.
  const found = Object.fromEntries(
    Object.entries({ ...site.controls, leave: { button: site.leave } }).map(([name, { button }]) => [
      name,
      document.querySelectorAll(button).length,
    ]),
  );
  const page = { site: site.name, state, found };
  const text = JSON.stringify(page);
  if (!port || text === sent) return;
  sent = text;
  port.postMessage(page);
}

function connect() {
  if (!chrome.runtime?.id) return; // the extension was removed or reloaded
  port = chrome.runtime.connect();
  port.onMessage.addListener(obey);
  port.onDisconnect.addListener(() => {
    port = null;
    endHold(); // first, because nothing below may work any more
    setTimeout(connect, RECONNECT_MS);
  });
  sent = "";
  update();
}

// The document and not its root element, which a page that fills an empty window can replace.
new MutationObserver(update).observe(document, {
  childList: true,
  subtree: true,
  attributeFilter: [...site.attributes, "disabled", "aria-disabled"],
});
connect();
