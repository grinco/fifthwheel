// Drawing helpers for every page. Load this before the page's own script.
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

// Fills `id` with a bass tab: four strings, and the fret to play on each half beat.
function drawTab(id, rows) {
  const count = rows[0].frets.length;
  const width = 40 + count * 34;
  const parts = [];
  rows.forEach(({ string, frets }, i) => {
    const y = 20 + i * 34;
    parts.push(svg("text", { x: 10, y, "text-anchor": "middle", "dominant-baseline": "central", "font-size": 22, fill: "#c3b6d1" }, string));
    parts.push(svg("path", { d: `M26 ${y}H${width}`, stroke: "#c3b6d1", "stroke-width": 2 }));
    frets.forEach((fret, half) => {
      if (!fret) return;
      const x = 44 + half * 34;
      parts.push(svg("circle", { cx: x, cy: y, r: 15, fill: "#ffd24a" }));
      parts.push(svg("text", { x, y, "text-anchor": "middle", "dominant-baseline": "central", "font-size": 22, "font-weight": 700, fill: "#231a2e" }, fret));
    });
  });
  for (let half = 0; half < count; half += 2) parts.push(svg("text", { x: 44 + half * 34, y: 153, "text-anchor": "middle", "font-size": 22, fill: "#c3b6d1" }, half / 2 + 1));
  $(id).setAttribute("viewBox", `0 0 ${width} 162`);
  $(id).replaceChildren(...parts);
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
    } else parts.push(svg("text", { x, y: 16, "text-anchor": "middle", "font-size": 22, fill: "#f8f3ff" }, fret < 0 ? "×" : note || "○"));
  });
  $(id).replaceChildren(...parts);
  return first > 1 ? `, fret ${first}` : "";
}
