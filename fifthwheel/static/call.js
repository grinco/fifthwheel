// Draws Call mode's section. The pads and dials below it are drawn by app.js.
"use strict";

function drawCall(root, state) {
  const make = (tag, className, ...children) => {
    const e = document.createElement(tag);
    if (className) e.className = className;
    e.append(...children);
    return e;
  };
  const word = { muted: "Muted", live: "Live", unknown: "Unknown" }[state.mic];
  const colour = { muted: "red", live: "green", unknown: "white" }[state.mic];
  const sign = make("div", `call-sign ${colour}`, make("strong", "", word), make("p", "", state.reason));
  if (state.talking) sign.append(make("p", "", "Let go of pad 2 to mute."));
  if (state.microphones.length) sign.append(make("p", "", `Microphone: ${state.microphones.join(", ")}`));
  if (state.camera) sign.append(make("p", "call-camera", `Camera: ${state.camera}`));

  const timer = make("div", "call-timer", make("h1", "", "Meeting timer"), make("p", "", state.meeting.text),
    ...state.meeting.dials.map(drawDial));
  const marks = make("div", "call-marks", make("h1", "", "Latest marks"));
  if (!state.marks.length) marks.append(make("p", "", "None yet. Pads 6, 7 and 8 write down the time and a type."));
  marks.append(make("ul", "", ...state.marks.map((mark) => make("li", "",
    make("span", "", mark.time), make("strong", "", mark.type), make("span", "", mark.saved ? "" : "Not saved")))));
  const side = make("div", "call-side", ...state.warnings.map((text) => make("p", "call-warning", text)),
    make("div", "call-parts", marks, timer));

  sign.setAttribute("role", "status");
  root.classList.add("call");
  root.replaceChildren(sign, side);
}
