"""Clipboard: the history of what was copied."""
import time

from .. import system
from ..controls import InfoBar, Page
from ..widgets import PushButton


class Clipboard(Page):
    def build(self):
        t = system.taskbar()
        self.bar = self.add(InfoBar())
        if not t or not t.has("clipboard-panel"):
            self.bar.say("The clipboard history belongs to the Windows 11 taskbar, which is not installed.", "caution")
            return
        self.bar.say("This works while the Windows 11 taskbar is on.", "info")
        system.G("org.gnome.shell").changed.connect(lambda _: self.bar.setVisible(not system.taskbar_on()))
        self.bar.setVisible(not system.taskbar_on())
        self.switch("smile", "Emoji and symbols", "Press the Windows key + . for emoji, kaomoji, symbols and the clipboard. Turned off, both shortcuts do what they did before", t, "clipboard-panel")
        self.history = self.switch("clock", "Clipboard history", "Save multiple items to use later. Press the Windows key + V to view your clipboard history and paste from it", t, "clipboard-history")
        clear = PushButton("Clear")
        clear.clicked.connect(lambda: self.clear(clear, t))
        self.wipe = self.row("delete", "Clear clipboard data", "Clear everything except pinned items", clear)
        self.bind(t, "clipboard-panel", lambda on: [r.setVisible(bool(on)) for r in (self.history, self.wipe)])

    def clear(self, button, t):
        t.set("clipboard-cleared", int(time.time() * 1000))
        button.setText("Cleared \u2713")
