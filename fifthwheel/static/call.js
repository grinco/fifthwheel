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
    make("p", "call-meeting", ...state.next_meeting.map((text) => make("span", "", text))),
    make("div", "call-parts", marks, timer));

  const output = make("div", "call-output", make("h2", "", "Sound device and its volume, dial 1"));
  if (state.output.text) output.append(make("p", "", state.output.text));
  if (state.output.message) output.append(make("p", "call-warning", state.output.message));
  output.append(make("ul", "", ...state.output.devices.map((device) => make("li", device.state && "marked",
    make("strong", "", device.name), make("span", "", device.volume), make("span", "", device.state)))));

  sign.setAttribute("role", "status");
  root.classList.add("call");
  root.replaceChildren(make("div", "call-main", sign, output), side);
}
