// Jam: the wheel, the chord, the guitar and bass shapes, the keys and the beat.
"use strict";

function drawWheel(state) {
  const parts = [];
  const labels = [];
  state.wheel.forEach((place, i) => {
    const a = i * 30;
    for (const [kind, outer, inner, size] of [["major", 276, 186, 34], ["minor", 184, 104, 23]]) {
      const { name, colour } = place[kind];
      const fill = colour === "far" ? "#46384f" : `var(--${colour})`;
      const [p, q, r, s] = [point(outer, a - 15), point(outer, a + 15), point(inner, a + 15), point(inner, a - 15)];
      parts.push(svg("path", { fill, stroke: "#231a2e", "stroke-width": 5,
        d: `M${p} A${outer} ${outer} 0 0 1 ${q} L${r} A${inner} ${inner} 0 0 0 ${s} Z` }));
      const [x, y] = point((outer + inner) / 2, a);
      labels.push(svg("text", { x, y, "text-anchor": "middle", "dominant-baseline": "central", "font-size": size,
        "font-weight": 700, fill: colour === "far" ? "#d3c8de" : "#231a2e" }, name));
    }
  });
  $("wheel").replaceChildren(...parts, ...labels,
    svg("text", { y: -20, "text-anchor": "middle", "font-size": 19, fill: "#c3b6d1" }, "Key of"),
    svg("text", { y: 30, "text-anchor": "middle", "dominant-baseline": "central", "font-size": 68, "font-weight": 700, fill: "#f8f3ff" }, state.home));
}

function drawGuitar(guitar, bass) {
  $("capo").textContent = guitar.capo;
  const at = drawFrets("frets", guitar.frets);
  $("shape").textContent = `${guitar.ringing ? "Play" : "Up next:"} ${guitar.shape}${at}`;
  const bassAt = drawFrets("bass", bass.frets, bass.notes);
  $("bass-notes").textContent = `${bass.notes.join(" and ")}${bassAt}`;
}

function drawKeys(root, keys) {
  const naturals = [0, 2, 4, 5, 7, 9, 11];
  let count = 0;
  root.replaceChildren(...keys.map((key, i) => {
    const natural = naturals.includes(i % 12);
    const e = el("div", `key ${natural ? "natural" : "sharp"} ${key.kind}${key.held ? " held" : ""}`, key.name);
    if (natural) count += 1;
    else e.style.left = `${(count * 100) / 15 - 2.1}%`;
    return e;
  }));
}

// The section is laid out in index.html, so its parts are found by id.
function drawJam(_root, state) {
  drawWheel(state);
  $("chord").textContent = state.chord ?? "Pick a chord";
  const length = state.chord?.length ?? 0;
  $("chord").className = !state.chord ? "none" : length > 4 ? "longest" : length > 2 ? "long" : "";
  $("repeat").textContent = state.repeat;
  drawGuitar(state.guitar, state.bass);
  $("scale").textContent = `${state.home} ${state.scale_name}: ${state.scale.join(" ")}`;
  drawKeys($("keys"), state.keys);
  $("beat").replaceChildren(el("strong", "", state.style), `: ${state.beat.name}, ${state.beat.version}, ${state.drums ? "" : "drums off, "}${state.bass_line ? "with bass, " : ""}`, el("strong", "", `${state.beat.bpm} BPM`), `, ${state.beat.playing ? "playing" : "stopped"}. ${state.chord_mode}, tap dial 1 to change`);
}
