// The view Tracks: what each track does, the notes of the loop, and the keys.
"use strict";

const PART_WORDS = { now: "Now", next: "Next", done: "Done", "": "" };

function drawLoop(loop) {
  const [width, height] = [1200, 130];
  const bars = Math.max(1, loop.bars);
  const chart = svg("svg", { viewBox: `0 0 ${width} ${height}`, preserveAspectRatio: "none", role: "img",
    "aria-label": loop.size ? `The loop: ${loop.size}` : "The loop is empty" });
  for (let bar = 0; bar < bars; bar += 1) {
    chart.append(svg("rect", { x: (bar * width) / bars + 2, y: 2, width: width / bars - 4, height: height - 4,
      class: bar + 1 === loop.bar ? "bar-now" : "bar" }));
  }
  const keys = loop.notes.map((note) => note.key);
  const [low, high] = [Math.min(...keys, 55), Math.max(...keys, 75)];
  for (const note of loop.notes) {
    chart.append(svg("rect", { x: note.at * width, y: 10 + ((high - note.key) / (high - low)) * (height - 30),
      width: Math.max(6, note.length * width), height: 9, class: "note" }));
  }
  return chart;
}

function drawTracks(root, state) {
  const keys = el("div", "keys");
  keys.setAttribute("role", "img");
  keys.setAttribute("aria-label", "Keyboard, only the safe notes sound");
  drawKeys(keys, state.keys);
  root.replaceChildren(
    el("div", "tracks-title", el("h1", "", "Tracks"), el("strong", "", state.song), el("strong", "", state.chord), el("strong", "tracks-part", state.part), el("span", "", "Back: hold dial 1, then pad 5")),
    el("ol", "parts", ...state.parts.map((part) => el("li", `part-${part.state || "later"}`, el("strong", "", part.name), el("span", "", PART_WORDS[part.state]), el("span", "part-about", part.about)))),
    el("ul", "tracks", ...state.tracks.map((track) => el("li", "", el("span", "", `Pad ${track.pad}`), el("strong", "", track.name), el("span", "track-state", track.state)))),
    el("p", "tracks-next", state.next),
    drawLoop(state.loop),
    el("p", "tracks-size", state.loop.size),
    keys);
}
