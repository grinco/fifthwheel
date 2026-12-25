// Where a Slack huddle keeps its buttons. This is the only file that knows Slack.
//
// Slack has no public interface for this. The data-qa values and labels come from other projects
// that control huddles; README.md names them. When nothing matches, the state is unknown, and
// nothing is pressed.
//
// The huddle has a window of its own, which starts as about:blank and is filled by the Slack tab.
// The manifest needs match_about_blank to reach it.
const site = {
  name: "Slack",
  // All of these must be there. The Slack tab shows a leave button for the same huddle, but no
  // microphone or camera. Without the second line one huddle would count as two calls. Either of
  // the two is enough, so that a lost one is unknown and not the end of the call. The preview
  // before a huddle has no leave button.
  inCall: [
    '[data-qa="huddle_toolbar__leave_button"]',
    '[data-qa="segmented-mute-button-main"], [data-qa="huddle_camera_huddle_toolbar"]',
  ],
  leave: '[data-qa="huddle_toolbar__leave_button"]',
  // The label says what a press would do, so "Mute microphone" means that it is on. Slack has
  // nothing better that is known for sure, so in another language the state is unknown.
  controls: {
    mic: {
      button: '[data-qa="segmented-mute-button-main"]',
      attribute: "aria-label",
      on: "Mute microphone",
      off: "Unmute microphone",
    },
    camera: {
      button: '[data-qa="huddle_camera_huddle_toolbar"]',
      attribute: "aria-label",
      on: "Turn off camera",
      off: "Turn on camera",
    },
    // No hand: in Slack that is a sticker from a menu, not a button.
  },
  attributes: ["data-qa", "aria-label"], // a change in one is worth a look
};
