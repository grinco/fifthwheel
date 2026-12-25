"""Whether this is a Mac, where only Jam, Lessons and what Chrome and Claude Code report work."""

import sys

MAC = sys.platform == "darwin"
MAC_LACKS = (
    "On a Mac, Fifthwheel cannot see or change the microphone or the volume of other apps, "
    "and cannot show Claude Code's windows or send prompts to it."
)
