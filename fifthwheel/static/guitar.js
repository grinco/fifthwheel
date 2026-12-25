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

// What the page shows of Jam. Lessons sends the same by itself, as `stand`.
function fromJam(jam) {
  const now = jam.guitarist;
  // A chord can ring on after the key has changed.
  const capo = jam.guitar.capo === now.capo ? "" : `Next: ${jam.guitar.capo}`;
  return {
    ...now,
    key: `Key of ${jam.home}`,
    style: jam.style,
    beat: `${jam.beat.name} beat, ${jam.beat.version}, ${jam.drums ? "" : "drums off, "}${jam.bass_line ? "with bass, " : ""}${jam.beat.bpm} BPM, ${jam.beat.playing ? "playing" : "stopped"}`,
    notice: capo,
    title: STATES[now.state],
    after: jam.repeat,
    chords: now.chords.map((chord) => ({ ...chord, mark: MARKS[chord.state] ?? "" })),
  };
}

function draw(state) {
  const stand = { Jam: () => fromJam(state.view), Lessons: () => state.view.stand }[state.mode]?.();
  if (state.away) { // on a tablet, which does not hear what else goes on
    say("Not in Jam or Lessons", "The chords come back here by themselves.");
    return;
  }
  if (!stand) {
    say(`${state.mode} mode`, `The chords come back here in Jam and Lessons. ${state.recording}`);
    return;
  }
  $("message").hidden = true;
  $("stand").hidden = false;

  $("key").textContent = stand.key;
  $("style").textContent = stand.style;
  $("beat").textContent = stand.beat;
  $("notice").textContent = state.connected ? stand.notice ?? "" : "MiniLab not found. Plug it in.";
  $("recording").textContent = state.recording;
  document.body.className = stand.state;
  $("state").textContent = stand.title;
  $("repeat").textContent = stand.after;
  $("chord").textContent = stand.chord;
  $("chord").className = stand.chord.length > 4 ? "longest" : stand.chord.length > 2 ? "long" : "";
  $("shape").textContent = `${stand.shape} shape${drawFrets("frets", stand.frets)}`;
  $("capo").textContent = stand.capo;
  $("bass-notes").textContent = stand.bass.notes.join(" and ");
  $("bass-at").textContent = drawFrets("bass", stand.bass.frets, stand.bass.notes).replace(", ", "From ");
  // The tab of a song says more than the root and the fifth, so it takes their place.
  $("tab").hidden = !stand.tab;
  $("root-fifth").hidden = Boolean(stand.tab);
  document.querySelector("main").className = stand.tab ? "song" : "";
  if (stand.tab) drawTab("tab-strings", stand.tab);
  $("chords").className = stand.chords.length > 8 ? "many" : stand.chords.length > 6 ? "eight" : "";
  $("chords").replaceChildren(...stand.chords.map((chord) =>
    el("li", `${chord.state}${chord.name.length > 4 ? " long" : ""}`, el("strong", "", chord.name), el("span", "", chord.mark))));
}

let lost = false;

function connect() {
  const socket = new WebSocket(new URL("state", location.href).href.replace(/^http/, "ws"));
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
