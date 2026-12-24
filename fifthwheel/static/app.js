// Draws the state Fifthwheel sends. It works nothing out and sends nothing back.
"use strict";

const $ = (id) => document.getElementById(id);

function el(tag, className, ...children) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  e.append(...children);
  return e;
}

function svg(tag, attributes, text) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}

function point(radius, degrees) {
  const t = ((degrees - 90) * Math.PI) / 180;
  return [radius * Math.cos(t), radius * Math.sin(t)].map((x) => x.toFixed(1));
}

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

// Fills `id` with a chart of strings and frets, and returns the fret it starts at.
function drawFrets(id, shape, names = []) {
  const frets = [...shape].map((c) => (c === "x" ? -1 : Number(c)));
  const highest = Math.max(...frets);
  const first = highest > 4 ? Math.min(...frets.filter((f) => f > 0)) : 1;
  const right = 20 + (frets.length - 1) * 28;
  const lines = [0, 1, 2, 3, 4].map((i) => `M20 ${26 + i * 34}H${right}`)
    .concat(frets.map((_, i) => `M${20 + i * 28} 26V162`));
  const parts = [svg("path", { stroke: "#c3b6d1", "stroke-width": 2, fill: "none", d: lines.join("") })];
  let named = 0;
  frets.forEach((fret, i) => {
    const x = 20 + i * 28;
    const note = fret >= 0 && names.length ? names[named++] : "";
    const y = 26 + (fret - first + 0.5) * 34;
    if (fret > 0) {
      parts.push(svg("circle", { cx: x, cy: y, r: note ? 13 : 11, fill: "#ffd24a" }));
      parts.push(svg("text", { x, y, "text-anchor": "middle", "dominant-baseline": "central", "font-size": 14, "font-weight": 700, fill: "#231a2e" }, note));
    } else parts.push(svg("text", { x, y: 16, "text-anchor": "middle", "font-size": 16, fill: "#f8f3ff" }, fret < 0 ? "×" : note || "○"));
  });
  $(id).replaceChildren(...parts);
  return first > 1 ? `, fret ${first}` : "";
}

function drawGuitar(guitar, bass) {
  $("capo").textContent = guitar.capo;
  const at = drawFrets("frets", guitar.frets);
  $("shape").textContent = `${guitar.ringing ? "Play" : "Up next:"} ${guitar.shape}${at}`;
  const bassAt = drawFrets("bass", bass.frets, bass.notes);
  $("bass-notes").textContent = `${bass.notes.join(" and ")}${bassAt}`;
}

function drawKeys(keys) {
  const naturals = [0, 2, 4, 5, 7, 9, 11];
  let count = 0;
  $("keys").replaceChildren(...keys.map((key, i) => {
    const natural = naturals.includes(i % 12);
    const e = el("div", `key ${natural ? "natural" : "sharp"} ${key.kind}${key.held ? " held" : ""}`, key.name);
    if (natural) count += 1;
    else e.style.left = `${(count * 100) / 15 - 2.1}%`;
    return e;
  }));
}

function drawDial(dial) {
  const at = -135 + 270 * dial.value;
  const arc = (to) => `M${point(27, -135)} A27 27 0 ${to + 135 > 180 ? 1 : 0} 1 ${point(27, to)}`;
  const face = svg("svg", { viewBox: "-32 -32 64 64", "aria-hidden": "true" });
  face.append(
    svg("path", { d: arc(135), fill: "none", stroke: "#6a5a78", "stroke-width": 6, "stroke-linecap": "round" }),
    svg("path", { d: arc(Math.max(at, -134.9)), fill: "none", stroke: "#ffd24a", "stroke-width": 6, "stroke-linecap": "round" }),
    svg("circle", { r: 17, fill: "#f8f3ff" }),
    svg("path", { d: `M${point(7, at)} L${point(14, at)}`, stroke: "#231a2e", "stroke-width": 4, "stroke-linecap": "round" }));
  return el("div", "dial", face, el("div", "", el("span", "", `${dial.number} ${dial.label}`), el("strong", "", dial.text)));
}

function drawPad(pad) {
  return el("div", `pad ${pad.colour}${pad.label.length > 4 ? " long" : ""}`, el("span", "", pad.role), el("strong", "", pad.label));
}

function draw(state) {
  if (!state.home) return;
  setStatus(state.connected ? "MiniLab connected" : "MiniLab not found. Plug it in.", !state.connected);
  $("mic").textContent = `Mic ${state.mic}`;
  $("mic").className = { live: "green", muted: "red", unknown: "off" }[state.mic];
  drawWheel(state);
  $("chord").textContent = state.chord ?? "Pick a chord";
  const length = state.chord?.length ?? 0;
  $("chord").className = !state.chord ? "none" : length > 4 ? "longest" : length > 2 ? "long" : "";
  drawGuitar(state.guitar, state.bass);
  $("scale").textContent = `${state.home} ${state.scale_name}: ${state.scale.join(" ")}`;
  drawKeys(state.keys);
  $("beat").replaceChildren(el("strong", "", state.style), ` style, ${state.beat.name} beat, `, el("strong", "", `${state.beat.bpm} BPM`), `, ${state.beat.playing ? "playing" : "stopped"}. ${state.chord_mode}`);
  $("dials").style.setProperty("--count", state.dials.length);
  $("dials").replaceChildren(...state.dials.map(drawDial));
  $("pads").replaceChildren(...state.pads.slice(0, 8).map(drawPad));
  $("pads2").replaceChildren(...state.pads.slice(8).map(drawPad));
}

function setStatus(text, bad) {
  $("status").textContent = text;
  $("status").className = bad ? "bad" : "";
}

let lost = false;

function connect() {
  const socket = new WebSocket(`ws://${location.host}/state`);
  socket.onmessage = (event) => draw(JSON.parse(event.data));
  // Fifthwheel was restarted, maybe as a newer version with a different page.
  socket.onopen = () => lost && location.reload();
  socket.onclose = () => {
    lost = true;
    setStatus("Fifthwheel is not running", true);
    setTimeout(connect, 1000);
  };
}

connect();
