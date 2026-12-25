"""Whether this is a Mac, where some things do not work."""

import sys

MAC = sys.platform == "darwin"
MAC_LACKS = "On a Mac, Fifthwheel cannot change the volume of single apps."
