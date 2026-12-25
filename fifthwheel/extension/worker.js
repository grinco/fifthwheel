// Passes button states from the call pages to Fifthwheel, and commands back. It decides nothing.

const ADDRESS = "ws://127.0.0.1:8765/extension";
const KEEPALIVE_MS = 20_000; // Chrome stops a worker that is quiet for 30 s
const RECONNECT_MS = 2000;
const GATHER_MS = 1500; // after a restart, time for every page to report before Fifthwheel hears

const calls = new Map(); // one entry for each Meet or Slack page: its button states, or null outside a call
let socket = null;

function send() {
  if (socket?.readyState !== WebSocket.OPEN) return;
  socket.send(JSON.stringify({ calls: [...calls.values()].filter((call) => call !== null) }));
}

function tell(message) {
  for (const port of calls.keys()) port.postMessage(message);
}

function connect() {
  if (socket || calls.size === 0) return;
  socket = new WebSocket(ADDRESS);
  socket.onopen = send;
  socket.onmessage = (event) => tell(JSON.parse(event.data));
  socket.onclose = () => {
    socket = null;
    tell({ do: "hold", phase: "end" });
    setTimeout(connect, RECONNECT_MS);
  };
}

chrome.runtime.onConnect.addListener((port) => {
  calls.set(port, null);
  port.onMessage.addListener((state) => {
    calls.set(port, state);
    send();
  });
  port.onDisconnect.addListener(() => {
    calls.delete(port);
    send();
    if (calls.size === 0) socket?.close();
  });
  setTimeout(connect, GATHER_MS);
});

setInterval(send, KEEPALIVE_MS);
