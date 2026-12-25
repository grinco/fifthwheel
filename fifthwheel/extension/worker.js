// Passes button states from the call pages to Fifthwheel, and commands back. It decides nothing.

const ADDRESS = "ws://127.0.0.1:8765/extension";
const KEEPALIVE_MS = 20_000; // Chrome stops a worker that is quiet for 30 s
const RECONNECT_MS = 2000;
const GATHER_MS = 1500; // after a restart, time for every page to report before Fifthwheel hears

const pages = new Map(); // what each Meet or Slack page said last, or null before that
const popups = new Set(); // the extension's own window, while it is open
let socket = null;
let gathered = false; // every page that was there when the worker started has had time to report
let failed = false; // the last try to reach Fifthwheel

function send() {
  if (socket?.readyState !== WebSocket.OPEN) return;
  const calls = [...pages.values()].map((page) => page?.state).filter(Boolean);
  socket.send(JSON.stringify({ calls }));
}

function connection() {
  if (pages.size === 0) return gathered ? "none" : "checking";
  if (socket?.readyState === WebSocket.OPEN) return "connected";
  return failed ? "failed" : "trying";
}

function show() {
  const known = { connection: connection(), pages: [...pages.values()].filter(Boolean) };
  for (const popup of popups) popup.postMessage(known);
}

function tell(message) {
  for (const port of pages.keys()) port.postMessage(message);
}

function connect() {
  if (socket || pages.size === 0) return;
  socket = new WebSocket(ADDRESS);
  socket.onopen = () => {
    failed = false;
    send();
    show();
  };
  socket.onmessage = (event) => tell(JSON.parse(event.data));
  socket.onclose = () => {
    socket = null;
    failed = pages.size > 0; // without a page it was closed on purpose
    tell({ do: "hold", phase: "end" });
    show();
    setTimeout(connect, RECONNECT_MS);
  };
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name === "popup") {
    popups.add(port); // it only listens, and is no reason to connect to Fifthwheel
    port.onDisconnect.addListener(() => popups.delete(port));
    show();
    return;
  }
  pages.set(port, null);
  port.onMessage.addListener((page) => {
    pages.set(port, page);
    send();
    show();
  });
  port.onDisconnect.addListener(() => {
    pages.delete(port);
    send();
    show();
    if (pages.size === 0) socket?.close();
  });
  setTimeout(connect, GATHER_MS);
});

setTimeout(() => {
  gathered = true;
  show();
}, GATHER_MS);
setInterval(send, KEEPALIVE_MS);
