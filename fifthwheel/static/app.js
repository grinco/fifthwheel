// Draws the state Fifthwheel sends. It works nothing out and sends nothing back.
// Each mode and view draws its own section: "Jam" has <section id="jam">, and drawJam in jam.js.
"use strict";

function point(radius, degrees) {
  const t = ((degrees - 90) * Math.PI) / 180;
  return [radius * Math.cos(t), radius * Math.sin(t)].map((x) => x.toFixed(1));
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
  const card = el("div", `pad ${pad.colour}${pad.label.length > 4 ? " long" : ""}${pad.label.length > 14 ? " longest" : ""}${pad.blink ? " blink" : ""}`, el("span", "", pad.role), el("strong", "", pad.label));
  // Cards are made anew each time, so join the blinking where it is instead of starting over.
  if (pad.blink) card.style.animationDelay = `-${performance.now() % 500}ms`;
  return card;
}

function drawMenu(pads) {
  $("choices").replaceChildren(...pads.map((pad) => el("li", `${pad.colour}${pad.label.length > 8 ? " long" : ""}`,
    el("span", "", `Pad ${pad.number}`), el("strong", "", pad.label), el("span", "", pad.role === "Mode" ? "" : pad.role))));
}

function draw(state) {
  if (state.away) setStatus("Not in Jam or Lessons now. This page comes back by itself", false); // on a tablet
  if (!state.mode) return;
  document.documentElement.style.setProperty("--brightness", state.brightness ?? 1);
  setStatus(state.connected ? "MiniLab connected" : "MiniLab not found. Plug it in.", !state.connected);
  // A tablet gets only the music, so all the rest may be missing.
  const { mic, camera, timer = "", warnings = [] } = state.call ?? {};
  $("call-time").textContent = timer;
  $("mic").textContent = mic && `Mic ${mic}`;
  $("mic").className = { live: "green", muted: "red", unknown: "off" }[mic] ?? "";
  $("camera").textContent = camera && `Camera ${camera}`;
  $("camera").className = { on: "green", off: "red", unknown: "off" }[camera] ?? "";
  $("focus-short").textContent = state.focus?.short;
  $("focus-hint").textContent = state.focus?.hint;
  $("next-meeting").textContent = state.next_meeting ?? "";
  $("claude-news").textContent = state.claude?.news ?? "";
  $("claude-rest").textContent = state.claude?.rest ?? "";
  $("warnings").textContent = warnings.join(" ");
  $("warnings").hidden = !warnings.length || state.mode === "Call"; // Call shows them itself
  $("recording").textContent = state.recording;
  $("recording").hidden = !state.recording;
  $("quiet").textContent = state.quiet;
  $("quiet").hidden = !state.quiet;
  $("dials").style.setProperty("--count", state.dials.length);
  $("dials").replaceChildren(...state.dials.map(drawDial));
  $("pads").replaceChildren(...state.pads.slice(0, 8).map(drawPad));
  $("pads2").replaceChildren(...state.pads.slice(8).map(drawPad));
  $("mode").textContent = state.over ? `${state.mode}: ${state.over.name}` : state.mode;
  $("active-effects").textContent = state.effects;
  $("lacks").textContent = state.lacks; // on a Mac, in place of the hints about dial 9
  $("lacks").hidden = !state.lacks;
  $("network").hidden = !state.network;
  $("network").firstChild.textContent = state.network;
  if (state.network) $("network").firstChild.href = "tablet"; // only then there is such a page
  for (const hint of document.querySelectorAll("#hints .mixer")) hint.hidden = Boolean(state.lacks);
  // A view that lies over the mode, such as Effects, has a section and a script like a mode.
  const name = state.over?.name ?? state.mode;
  const shown = state.menu ? "menu" : name.toLowerCase();
  for (const section of document.querySelectorAll("main > section")) section.hidden = section.id !== shown;
  if (state.menu) drawMenu(state.menu);
  else window[`draw${name}`]($(shown), state.over ?? state.view, state.focus);
  fit();
}

function setStatus(text, bad) {
  $("status").textContent = text;
  $("status").className = bad ? "bad" : "";
}

let lost = false;

function connect() {
  const socket = new WebSocket(new URL("state", location.href).href.replace(/^http/, "ws"));
  socket.onmessage = (event) => draw(JSON.parse(event.data));
  // Fifthwheel was restarted, maybe as a newer version with a different page.
  socket.onopen = () => lost && location.reload();
  socket.onclose = () => {
    lost = true;
    setStatus("Fifthwheel is not running", true);
    fit();
    setTimeout(connect, 1000);
  };
}

connect();
