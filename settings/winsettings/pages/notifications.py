"""System > Notifications."""
from gi.repository import Gio
from PyQt5.QtGui import QIcon

from ..controls import Page, Switch
from ..system import NOTIFICATIONS, G

APP = "org.gnome.desktop.notifications.application"


def app_icon(icon):
    """picture= for a row, from an icon name or file."""
    def make(size, dpr):
        i = QIcon(icon) if icon.startswith("/") else QIcon.fromTheme(icon, QIcon.fromTheme("application-x-executable"))
        return i.pixmap(size, size)
    return make


class Notifications(Page):
    def build(self):
        s = G(NOTIFICATIONS)
        self.switch("bell", "Notifications", "Show a banner when something arrives from apps and the system", s, "show-banners")
        # The desktop has one switch for both: without banners it is in do not disturb.
        dnd = Switch()
        self.bind(s, "show-banners", lambda v: dnd.setChecked(not v))
        dnd.clicked.connect(lambda v: s.set("show-banners", not v))
        e = self.expander("moon", "Do not disturb", "Notifications will be sent directly to the notification center", dnd)
        e.row("How it works", "Turning on do not disturb is the same as turning notifications off above. The bell beside the clock shows it, and urgent alerts still appear.")
        self.switch("lock", "Show notifications on the lock screen", "", s, "show-in-lock-screen")
        self.section("Notifications from apps and other senders")
        self.rows = {}
        s.changed.connect(lambda k: k == "application-children" and self.load())
        self.none = self.row("apps", "No senders yet", "Apps are listed here once they have sent a notification.")
        self.load()

    def load(self):
        s = G(NOTIFICATIONS)
        shown = 0
        entries = []
        for child in s.get("application-children", []):
            c = G(APP, f"/org/gnome/desktop/notifications/application/{child}/")
            try:
                info = Gio.DesktopAppInfo.new(c.get("application-id") or child + ".desktop")
            except TypeError:
                info = None
            if info:
                entries.append((info.get_display_name(), child, c, info))
        for name, child, c, info in sorted(entries, key=lambda x: x[0].casefold()):
            shown += 1
            if child in self.rows:
                continue
            icon = info.get_icon()
            e = self.expander("", name, "", self.switch_for(c, "enable"), picture=app_icon(icon.to_string() if icon else ""))
            self.rows[child] = e
            self.col.insertWidget(self.col.indexOf(self.none), e)
            self.bind(c, "enable", lambda v, c=c, e=e: e.set_text(self.describe(c)))
            for key in ("show-banners", "enable-sound-alerts"):
                self.bind(c, key, lambda v, c=c, e=e: e.set_text(self.describe(c)))
            self.switch("", "Show notification banners", "", c, "show-banners", into=e)
            self.switch("", "Play a sound when a notification arrives", "", c, "enable-sound-alerts", into=e)
            self.switch("", "Show notifications on the lock screen", "", c, "show-in-lock-screen", into=e)
            self.switch("", "Show message contents on the lock screen", "Otherwise only the name of the app is shown", c, "details-in-lock-screen", into=e)
        self.none.setVisible(not shown)

    @staticmethod
    def describe(c):
        if not c.get("enable", True):
            return "Off"
        on = [w for k, w in (("show-banners", "Banners"), ("enable-sound-alerts", "Sounds")) if c.get(k)]
        return ", ".join(on) or "Notification center only"

