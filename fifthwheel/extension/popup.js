// The small window behind the extension's icon. It only shows what the worker says.

const RECONNECT_MS = 500;

const CONNECTION = {
  checking: "Checking...",
  connected: "Connected to Fifthwheel.",
  trying: "Looking for Fifthwheel...",
  failed: "Not connected to Fifthwheel. Is it running on this computer?",
  // It connects only while a page needs it, so nothing is known about Fifthwheel then.
  none: "No Google Meet or Slack tab has reported. If one is open, reload it.",
};
const BUTTONS = {
  mic: ["Microphone", { on: "On", off: "Muted" }],
  camera: ["Camera", { on: "On", off: "Off" }],
  hand: ["Raise hand", { on: "Raised", off: "Down" }],
  leave: ["Leave", {}],
};

function element(tag, text = "") {
  const made = document.createElement(tag);
  made.textContent = text;
  return made;
}

// Whether a button was found, and its state.
function words(name, { site, state, found }) {
  if (state[name] === "none") return `Not in ${site}`;
  if (found[name] === 0) return "Not found";
  if (found[name] > 1) return `Found ${found[name]} times, so not used`;
  if (name === "leave") return "Found";
  return BUTTONS[name][1][state[name]] ?? "Found, but not clear if it is on";
}

function showCall(page) {
  const table = element("table");
  for (const [name, [label]] of Object.entries(BUTTONS)) {
    const row = element("tr");
    const head = element("th", label);
    head.scope = "row";
    row.append(head, element("td", words(name, page)));
    table.append(row);
  }
  return [element("h2", `${page.site}: a call is open`), table];
}

function showNoCall(site) {
  const help = `Are you in one now? Reload its tab. If that does not help, ${site} may have changed its buttons.`;
  return [element("h2", `${site}: no call found`), element("p", help)];
}

function show({ connection, pages }) {
  document.getElementById("connection").textContent = CONNECTION[connection];
  const calls = pages.filter((page) => page.state);
  // A Slack huddle is in a window of its own, so its tab without a call says nothing new.
  const others = new Set(pages.map((page) => page.site));
  for (const call of calls) others.delete(call.site);
  document
    .getElementById("pages")
    .replaceChildren(...calls.flatMap(showCall), ...[...others].flatMap(showNoCall));
}

function connect() {
  const port = chrome.runtime.connect({ name: "popup" });
  port.onMessage.addListener(show);
  port.onDisconnect.addListener(() => {
    show({ connection: "checking", pages: [] }); // the worker stopped, so nothing is known
    setTimeout(connect, RECONNECT_MS);
  });
}
connect();
