// The view Effects: the equaliser's curve, or what another effect does. Its pads and dials are drawn by app.js.
"use strict";

function effectsTitle(state) {
  const failed = state.on && state.all_on && state.failed;
  const heard = state.on && state.all_on && !failed;
  const pad = state.pad ?? 1;
  const hint = failed ? "You hear the normal sound." : heard ? `Pad ${pad} turns it off, to compare.`
    : `You hear the normal sound. Pad ${state.all_on ? pad : 7} turns ${state.all_on ? "it" : "all effects"} on.`;
  return el("div", "effects-title", el("h1", "", state.effect), el("strong", heard ? "effects-on" : "effects-off", failed ? "Does not work" : heard ? "On" : state.on ? "On, but all effects are off" : "Off"), el("strong", "", state.curve_name), el("span", "", hint), el("span", "effects-back", "Back: hold dial 1, then pad 8"));
}

const CURVE = { left: 80, right: 1190, top: 10, bottom: 300, most: 18 }; // dB at the top

function drawEffects(root, state) {
  if (state.inputs) {
    root.replaceChildren(effectsTitle(state), ...tuning(state), el("p", "", state.message));
    return;
  }
  if (!state.bands) {
    root.replaceChildren(effectsTitle(state), el("p", "effects-about", state.about), el("p", "", state.path), el("p", "", state.message));
    return;
  }
  const { left, right, top, bottom, most } = CURVE;
  const x = (at) => left + at * (right - left);
  const y = (gain) => (top + bottom) / 2 - (Math.max(-most, Math.min(most, gain)) / most) * ((bottom - top) / 2);
  const failed = state.on && state.all_on && state.failed;
  const heard = state.on && state.all_on && !failed;
  const chart = svg("svg", { viewBox: "0 0 1200 356", role: "img",
    "aria-label": `Curve: ${state.bands.map((band) => `${band.name} ${band.gain} dB`).join(", ")}` });
  for (const [gain, text] of [[12, "+12 dB"], [0, "Flat"], [-12, "-12 dB"]]) {
    chart.append(svg("path", { d: `M${left} ${y(gain)}H${right}`, stroke: gain ? "#6a5a78" : "#c3b6d1", "stroke-width": gain ? 1 : 2, "stroke-dasharray": gain ? "6 6" : "" }),
      svg("text", { x: left - 8, y: y(gain), class: "chart-side" }, text));
  }
  const line = state.curve.map(([at, gain]) => `${x(at).toFixed(1)} ${y(gain).toFixed(1)}`).join("L");
  if (heard) chart.append(svg("path", { d: `M${x(0)} ${y(0)}L${line}L${x(1)} ${y(0)}Z`, fill: "#ffd24a", opacity: 0.25 }));
  chart.append(svg("path", { d: `M${line}`, fill: "none", stroke: heard ? "#ffd24a" : "#c3b6d1", "stroke-width": 5, "stroke-dasharray": heard ? "" : "12 10" }));
  state.bands.forEach((band, i) => chart.append(
    svg("circle", { cx: x(band.at), cy: y(band.gain), r: 11, fill: band.gain ? "#f8f3ff" : "#231a2e", stroke: "#f8f3ff", "stroke-width": 3 }),
    svg("text", { x: x(band.at), y: 324, class: "chart-name" }, `${i + 1} ${band.name}`),
    svg("text", { x: x(band.at), y: 348, class: "chart-hertz" }, band.hertz)));
  root.replaceChildren(
    effectsTitle(state),
    chart,
    el("p", failed ? "effects-failed" : "", failed ? state.state : state.message));
}

function tuning(state) {
  const inputs = ["Off", ...state.inputs].map((name) => el("li", name === state.input ? "chosen" : "", name === state.input ? `${name}, chosen` : name));
  return [
    el("div", "tuning", el("div", "", el("h2", "", "Input, dial 1"), el("ul", "inputs", ...inputs)),
      el("div", "", el("h2", "", "Notes, dial 2"), el("p", "", state.about))),
    el("p", "tuning-next", state.next)];
}
