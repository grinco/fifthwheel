"""The program that shows the icon in a Mac's menu bar. Fifthwheel starts it (icon_mac.py).

It reads "connected" or "not connected", and writes "open" or "quit". It ends when Fifthwheel does,
however that happens, because the pipe between them closes then.
"""

import os
import sys
import threading
from pathlib import Path

from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSEventMaskLeftMouseUp,
    NSEventMaskRightMouseUp,
    NSEventModifierFlagControl,
    NSEventTypeRightMouseUp,
    NSImage,
    NSMenu,
    NSObject,
    NSOperationQueue,
    NSSquareStatusItemLength,
    NSStatusBar,
)

PICTURE = Path(__file__).parent / "static/icon-192.png"
POINTS = 18  # the size that Apple advises for the menu bar


class Icon(NSObject):  # type: ignore[misc]
    """What a click does. `item` is the icon in the menu bar, and `menu` belongs to it."""

    def clicked_(self, button: object) -> None:
        """As on Linux: a left click opens the page, a right click or Control-click the menu."""
        event = NSApplication.sharedApplication().currentEvent()
        right = event and event.type() == NSEventTypeRightMouseUp
        if not right and not (event and event.modifierFlags() & NSEventModifierFlagControl):
            self.open_(button)
            return
        self.item.setMenu_(self.menu)  # with a menu, macOS shows that and asks us nothing
        self.item.button().performClick_(None)  # returns when the menu has closed
        self.item.setMenu_(None)

    def open_(self, _sender: object) -> None:
        print("open", flush=True)

    def quit_(self, _sender: object) -> None:
        print("quit", flush=True)


def show() -> Icon:
    icon: Icon = Icon.alloc().init()
    icon.menu = NSMenu.alloc().init()
    # The first line has no action, so it is grey and only says something.
    for label, action in (("", None), ("Open Fifthwheel", "open:"), ("Quit Fifthwheel", "quit:")):
        line = icon.menu.addItemWithTitle_action_keyEquivalent_(label, action, "")
        line.setTarget_(icon)
    picture = NSImage.alloc().initWithContentsOfFile_(str(PICTURE))
    # Not a "template", which macOS would draw in one colour: the wheel would be a plain disc.
    # Its dark disc and light rim show on a light and on a dark menu bar.
    picture.setSize_((POINTS, POINTS))
    icon.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSSquareStatusItemLength)
    button = icon.item.button()
    button.setImage_(picture)
    button.setAccessibilityLabel_("Fifthwheel")
    button.setTarget_(icon)
    button.setAction_("clicked:")
    button.sendActionOn_(NSEventMaskLeftMouseUp | NSEventMaskRightMouseUp)
    tell(icon, "not connected")
    return icon


def tell(icon: Icon, state: str) -> None:
    icon.menu.itemAtIndex_(0).setTitle_(f"MiniLab {state}")
    icon.item.button().setToolTip_(f"Fifthwheel: MiniLab {state}")


def listen(icon: Icon) -> None:
    for line in sys.stdin:
        state = line.strip()
        # Only the main thread may change what is shown.
        NSOperationQueue.mainQueue().addOperationWithBlock_(lambda state=state: tell(icon, state))
    os._exit(0)  # from this thread, so that an open menu cannot hold it up


def main() -> None:
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)  # not in the Dock
    icon = show()
    threading.Thread(target=listen, args=[icon], daemon=True).start()
    app.run()


if __name__ == "__main__":
    main()
