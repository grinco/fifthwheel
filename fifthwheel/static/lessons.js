// Lessons: the song, its steps and chords, and what to press now.
"use strict";

// Fills `root` from what Lessons.view() returns.
function drawLessons(root, state) {
  const make = (tag, className, ...children) => {
    const e = document.createElement(tag);
    e.className = className;
    e.append(...children);
    return e;
  };
  const { song } = state;

  const steps = state.steps.map((step) =>
    make("li", { "Done": "done", "You are here": "here" }[step.state] ?? "", make("strong", "", `${step.done ? "✓ " : ""}${step.name}`), make("span", "", step.state)));
  const chords = state.chords.map((chord) =>
    make("li", { done: "done", now: "here" }[chord.state] ?? "", make("strong", chord.name.length > 3 ? "long" : "", chord.name), make("span", "", chord.note)));

  let naturals = 0;
  const keys = state.keys.map((key, i) => {
    const natural = [0, 2, 4, 5, 7, 9, 11].includes(i % 12);
    const e = make("div", `key ${natural ? "natural" : "sharp"} ${key.kind}${key.held ? " held" : ""}`, key.name);
    if (natural) naturals += 1;
    else e.style.left = `${(naturals * 100) / 15 - 2.1}%`;
    return e;
  });
  const keyboard = make("div", "lesson-keys", ...keys);
  const named = state.keys.filter((key) => key.name).map((key) => key.name).join(", ");
  keyboard.setAttribute("role", "img");
  keyboard.setAttribute("aria-label", named ? `Keyboard, marked keys: ${named}` : "Keyboard");
  const marked = state.keys.find((key) => key.name)?.kind;
  const caption = state.practising ? "All keys sound. The marked ones are the chord"
    : { press: "Press the marked keys", sounds: "The notes you hear" }[marked] ?? "";

  // The count, large. The current beat is filled in and the others are outlines.
  const count = state.count && make("div", "lesson-count",
    make("p", `lesson-next${state.count.left ? "" : " due"}`, make("strong", "", state.count.next), state.count.left ? ` in ${state.count.left}` : " now"),
    make("span", "", state.count.label),
    make("ol", "", ...Array.from({ length: state.count.beats }, (_, i) => make("li", i + 1 === state.count.beat ? "here" : "", String(i + 1)))));

  // What is wrong in the player's own songs. One at a time, so that the rest of the page still fits.
  const [mistake, ...more] = state.mistakes;
  const warning = mistake ? [make("p", "lesson-mistake", mistake + (more.length ? ` And ${more.length} more after this.` : ""))] : [];

  const say = make("h2", "", state.say);
  say.setAttribute("aria-live", "polite");
  root.replaceChildren(...warning,
    make("div", "lesson-song", make("h1", "", song.title), make("span", "", `${song.artist ? `${song.artist}. ` : ""}Key of ${song.key}, simplified. Song ${song.place}${song.finished ? ". ✓ Finished" : ""}`)),
    make("ol", "lesson-steps", ...steps),
    make("ol", `lesson-chords${chords.length > 8 ? " many" : ""}`, ...chords),
    make("div", `lesson-now${count ? " counting" : ""}`,
      make("div", "", ...(count ? [count] : []), say, make("p", "", state.hint), make("strong", "", state.feedback)),
      make("div", "", keyboard, make("p", "", caption), ...(state.practising ? [band(make, state.stand)] : []))));
  if (state.practising) {
    drawFrets("band-guitar", state.stand.frets);
    drawTab("band-bass", state.stand.tab);
  }
}

// In Practice, the same chord for others who play along. Filled once it is on the page.
function band(make, stand) {
  const chart = (id, box, label) => {
    const drawing = svg("svg", { id, viewBox: box, role: "img", "aria-label": label });
    return make("div", "", make("span", "", label), drawing);
  };
  return make("div", "lesson-band", chart("band-guitar", "0 0 180 170", `Guitar now: ${stand.chord}`), chart("band-bass", "0 0 312 162", `Bass now: ${stand.chord}`));
}
