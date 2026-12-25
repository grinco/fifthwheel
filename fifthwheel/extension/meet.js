// Where Google Meet keeps its buttons. This is the only file that knows Meet.
//
// Meet has no public interface for this. The jsname values come from other extensions that
// control Meet, and do not depend on its language. A redesign can change them. Then nothing
// matches, the state is unknown, and nothing is pressed.
const site = {
  name: "Google Meet",
  // Only a call has this button. The lobby does not.
  inCall: ['[jsname="CQylAd"]'],
  leave: '[jsname="CQylAd"]',
  // Each button shows its state in an attribute, "true" or "false".
  controls: {
    mic: { button: '[jsname="hw0c9"]', attribute: "data-is-muted", on: "false", off: "true" },
    camera: { button: '[jsname="psRWwc"]', attribute: "data-is-muted", on: "false", off: "true" },
    hand: { button: '[jsname="FpSaz"]', attribute: "aria-pressed", on: "true", off: "false" },
  },
  attributes: ["jsname", "data-is-muted", "aria-pressed"], // a change in one is worth a look
};
