"""System > Notifications."""
import re

from gi.repository import Gio
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..controls import DropButton, Expander, Page, Switch
from ..system import NOTIFICATIONS, G
from ..widgets import TextField

APP = "org.gnome.desktop.notifications.application"


def app_icon(icon):
    """picture= for a row, from an icon name or file."""
    def make(size, dpr):
        i = QIcon(icon) if icon.startswith("/") else QIcon.fromTheme(icon, QIcon.fromTheme("application-x-executable"))
        return i.pixmap(size, size)
    return make


def child_name(app_id):
    """What GNOME calls an app in its list of senders."""
    return re.sub(r"[^a-z0-9-]", "-", app_id.removesuffix(".desktop").lower())


def app_settings(child):
    return G(APP, f"/org/gnome/desktop/notifications/application/{child}/")


def installed():
    """Apps that say they send notifications: GNOME lists them before the first one arrives."""
    out = []
    for info in Gio.AppInfo.get_all():
        if info.get_id() and hasattr(info, "get_boolean") and info.get_boolean("X-GNOME-UsesNotifications"):
            out.append(info)
    return out


def look_up(desktop_id):
    try:
        return Gio.DesktopAppInfo.new(desktop_id)
    except TypeError:
        return None


def senders():
    """[(name, child, desktop id, icon)] in the order the desktop keeps them; apps that have sent nothing yet come first."""
    known = G(NOTIFICATIONS).get("application-children", [])
    found = {}
    for info in installed():
        child = child_name(info.get_id())
        if child not in known:
            found[child] = (info, info.get_id())
    for child in known:
        c = app_settings(child)
        wanted = c.get("application-id") or child + ".desktop"
        info = look_up(wanted)
        if info:
            found[child] = (info, wanted)
    return [(info.get_display_name(), child, wanted, info.get_icon().to_string() if info.get_icon() else "") for child, (info, wanted) in found.items()]


def register(child, desktop_id):
    """Writes an app into the list of senders, as the desktop does with the first notification."""
    s = G(NOTIFICATIONS)
    known = s.get("application-children", [])
    if child not in known:
        app_settings(child).set("application-id", desktop_id)
        s.set("application-children", known + [child])


class Notifications(Page):
    def build(self):
        s = G(NOTIFICATIONS)
        self.switch("bell", "Notifications", "Show a banner when something arrives from apps and the system", s, "show-banners")
        # The desktop has one switch for both: without banners it is in do not disturb.
        dnd = Switch()
        self.bind(s, "show-banners", lambda v: dnd.setChecked(not v), dnd)
        dnd.clicked.connect(lambda v: s.set("show-banners", not v))
        self.dnd = self.expander("moon", "Do not disturb", "Notifications will be sent directly to the notification center", dnd)
        self.inner_link(self.dnd, "Turn on do not disturb automatically", "During a focus session", "focus")
        self.dnd.row("What still comes through", "Urgent alerts. The bell beside the clock shows that do not disturb is on.")
        self.switch("lock", "Show notifications on the lock screen", "", s, "show-in-lock-screen")
        self.section("Notifications from apps and other senders")
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(8)
        self.find = TextField()
        self.find.setPlaceholderText("Search apps")
        self.find.setAccessibleName("Search apps")
        self.find.setMaximumWidth(320)
        self.sort = DropButton([("name", "Name (A to Z)"), ("back", "Name (Z to A)"), ("new", "Recently added")], "name")
        self.sort.setAccessibleName("Sort by")
        lay.addWidget(self.find, 1)
        lay.addStretch(1)
        lay.addWidget(self.sort)
        self.bar = self.add(bar)
        self.list = QWidget()
        self.lines = QVBoxLayout(self.list)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setSpacing(4)
        self.add(self.list)
        self.rows, self.order = {}, []
        self.none = self.row("apps", "No senders yet", "Apps are listed here once they have sent a notification.")
        self.find.textChanged.connect(lambda _: self.arrange())
        self.sort.chosen.connect(lambda _: self.arrange())
        s.changed.connect(lambda k: k == "application-children" and self.load())
        self.load()

    def load(self):
        found = senders()
        self.order = [child for _, child, _, _ in found]
        for gone in set(self.rows) - set(self.order):
            e = self.rows.pop(gone)
            e.hide()
            e.setParent(None)
            e.deleteLater()
        for name, child, wanted, icon in found:
            if child not in self.rows:
                self.rows[child] = self.card(name, child, wanted, icon)
        self.arrange()

    def card(self, name, child, wanted, icon):
        c = app_settings(child)
        main = self.switch_for(c, "enable")
        main.clicked.connect(lambda _: register(child, wanted))
        e = Expander("", name, "", main, picture=app_icon(icon))
        e.name, e.settings, e.filled = name, c, False
        for key in ("enable", "show-banners", "enable-sound-alerts"):
            self.bind(c, key, lambda v, c=c, e=e: e.set_text(self.describe(c)))
        unfold = e.set_open

        def set_open(on, animate=True):
            on and self.fill(e, child, wanted)      # the lines are made when first looked at: there can be many apps
            unfold(on, animate)
        e.set_open = set_open
        return e

    def fill(self, e, child, wanted):
        if e.filled:
            return
        e.filled, c, all_apps = True, e.settings, G(NOTIFICATIONS)
        lines, lock = [], []
        for key, title, text, into in (
                ("show-banners", "Show notification banners", "", lines),
                ("force-expanded", "Show the whole message in banners", "Banners open with their full text and buttons", lines),
                ("enable-sound-alerts", "Play a sound when a notification arrives", "", lines),
                ("show-in-lock-screen", "Show notifications on the lock screen", "", lock),
                ("details-in-lock-screen", "Show message contents on the lock screen", "Otherwise only the name of the app is shown", lock)):
            if c.has(key):
                s = self.switch_for(c, key)
                s.clicked.connect(lambda _: register(child, wanted))
                into.append(e.row(title, text, s))

        def usable(*_):
            on = c.get("enable", True)
            for r in lines:
                r.setEnabled(on)
            for r in lock:
                r.setEnabled(on and all_apps.get("show-in-lock-screen", True))
        for schema in (c, all_apps):
            schema.changed.connect(usable)
        usable()

    def arrange(self):
        words = self.find.text().casefold().split()
        by_name = sorted(self.rows, key=lambda k: self.rows[k].name.casefold(), reverse=self.sort.value == "back")
        order = [k for k in reversed(self.order)] if self.sort.value == "new" else by_name
        shown = 0
        for i, child in enumerate(order):
            e = self.rows[child]
            if self.lines.indexOf(e) != i:
                self.lines.insertWidget(i, e)
            wanted = all(w in e.name.casefold() for w in words)
            e.setVisible(wanted)
            shown += wanted
        self.bar.setVisible(bool(self.rows))
        self.none.setVisible(not shown)
        self.none.set_title("No apps found" if self.rows else "No senders yet")
        self.none.set_text("Try another name." if self.rows else "Apps are listed here once they have sent a notification.")

    def opened(self):
        from .focus import clock, ends_at
        ends = ends_at()
        self.dnd.set_text(f"On for your focus session until {clock(ends)}" if ends and not G(NOTIFICATIONS).get("show-banners", True)
                          else "Notifications will be sent directly to the notification center")

    @staticmethod
    def describe(c):
        if not c.get("enable", True):
            return "Off"
        on = [w for k, w in (("show-banners", "Banners"), ("enable-sound-alerts", "Sounds")) if c.get(k)]
        return ", ".join(on) or "Notification center only"
