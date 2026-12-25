// Code: which Claude Code session needs you, and the quick actions for the selected one.
"use strict";

// Fills `root` from what Code.view() and Focus.view() return.
function drawCode(root, state, focus) {
  const make = (tag, className, ...children) => {
    const e = document.createElement(tag);
    e.className = className;
    e.append(...children);
    return e;
  };
  const { selected, armed } = state;

  const title = make("h1", "", state.title);
  title.setAttribute("aria-live", "polite");
  const actions = state.actions.map((action) =>
    make("li", action.armed ? "armed" : "", make("span", "", `Pad ${action.pad}`), make("strong", "", action.label), make("span", "", action.text)));
  const say = armed
    ? make("p", "armed", make("strong", "", `Press ${armed.label} again to send`), ` “${armed.text}” to ${armed.to}, ${armed.window}`)
    : make("p", "", state.message || "Press an action once to check it, then again to send it.");
  say.setAttribute("role", "status");
  const [mistake, ...more] = state.mistakes;
  const warning = mistake ? [make("p", "code-mistake", mistake + (more.length ? ` And ${more.length} more after this.` : ""))] : [];
  root.replaceChildren(
    ...warning,
    make("div", "code-title", title, make("span", "", state.extra)),
    make("div", "code-focus", make("strong", "", focus.left), make("span", "", focus.say)),
    make("div", "code-selected",
      make("div", "code-name", make("h2", "", selected ? selected.name : "No session selected"), make("span", "", selected ? selected.detail : "")),
      make("h3", "", `Quick actions: ${state.set}${state.own ? ", your own" : ""}. ${state.ready}`),
      say, // above the actions, so that a small window never hides what is about to be sent
      make("ol", "code-actions", ...actions)));
}
