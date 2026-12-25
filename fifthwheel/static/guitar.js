// The page for a guitarist or bass player. It draws the state Fifthwheel sends and sends nothing.
"use strict";

const STATES = { playing: "Playing now", last: "Stopped. Last chord:", next: "Not playing. Starts from:" };
const MARKS = { playing: "Playing", last: "Last", next: "Home" };

function say(title, detail) {
  $("message-title").textContent = title;
  $("message-detail").textContent = detail;
  $("message").hidden = false;
  $("stand").hidden = true;
}

function draw(state) {
  if (state.mode !== "Jam") {
    say(`${state.mode} mode`, `The chords come back here in Jam mode. ${state.recording}`);
    return;
  }
  $("message").hidden = true;
  $("stand").hidden = false;

  const jam = state.view;
  const now = jam.guitarist;
  $("key").textContent = `Key of ${jam.home}`;
  $("style").textContent = jam.style;
  $("beat").textContent = `${jam.beat.name} beat, ${jam.beat.version}, ${jam.drums ? "" : "drums off, "}${jam.bass_line ? "with bass, " : ""}${jam.beat.bpm} BPM, ${jam.beat.playing ? "playing" : "stopped"}`;

  // A chord can ring on after the key has changed.
  const capo = jam.guitar.capo === now.capo ? "" : `Next: ${jam.guitar.capo}`;
  $("notice").textContent = state.connected ? capo : "MiniLab not found. Plug it in.";

  $("recording").textContent = state.recording;
  document.body.className = now.state;
  $("state").textContent = STATES[now.state];
  $("repeat").textContent = jam.repeat;
  $("chord").textContent = now.chord;
  $("chord").className = now.chord.length > 4 ? "longest" : now.chord.length > 2 ? "long" : "";
  $("shape").textContent = `${now.shape} shape${drawFrets("frets", now.frets)}`;
  $("capo").textContent = now.capo;
  $("bass-notes").textContent = now.bass.notes.join(" and ");
  $("bass-at").textContent = drawFrets("bass", now.bass.frets, now.bass.notes).replace(", ", "From ");
  $("chords").replaceChildren(...now.chords.map((chord) =>
    el("li", `${chord.state}${chord.name.length > 4 ? " long" : ""}`, el("strong", "", chord.name), el("span", "", MARKS[chord.state] ?? ""))));
}

let lost = false;

function connect() {
  const socket = new WebSocket(`ws://${location.host}/state`);
  socket.onmessage = (event) => draw(JSON.parse(event.data));
  // Fifthwheel was restarted, maybe as a newer version with a different page.
  socket.onopen = () => lost && location.reload();
  socket.onclose = () => {
    lost = true;
    say("Fifthwheel is not running", "This page comes back by itself when it starts.");
    setTimeout(connect, 1000);
  };
}

connect();
