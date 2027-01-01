"""Personalization > Start: the settings of the Start menu that the taskbar brings."""
from gi.repository import Gio
from PyQt5.QtCore import QRectF
from PyQt5.QtGui import QColor

from .. import system
from ..cards import Card, Cards
from ..controls import InfoBar, Page, PickDialog, Row, clear_layout
from ..icons import art, theme_icon
from ..system import PRIVACY, G
from ..theme import T
from ..widgets import FlatButton, PushButton, rounded

SHELL = "org.gnome.shell"
VIEWS = [("category", "Category"), ("grid", "Grid"), ("list", "List")]


def layout_picture(kind):
    """A small Start menu showing this way of listing all apps."""
    def draw(p, r):
        p.fillRect(r, T.inset)
        tile = QColor("#8FA3B8")
        w, h = r.width(), r.height()
        box = QRectF(r.x() + w * .08, r.y() + 6, w * .84, h - 6)
        rounded(p, box, 4, T.card, T.control_border)
        x, y, w = box.x() + 8, box.y() + 7, box.width() - 16
        rounded(p, QRectF(x, y, w * .4, 4), 2, T.text3)
        y += 11
        if kind == "category":
            cw, ch = (w - 12) / 3, (box.bottom() - y - 10) / 2
            for i in range(6):
                c = QRectF(x + i % 3 * (cw + 6), y + i // 3 * (ch + 5), cw, ch)
                rounded(p, c, 3, T.control, T.control_border)
                for k in range(4):
                    side = min(cw, ch) * .3
                    rounded(p, QRectF(c.center().x() - side - 1 + k % 2 * (side + 2), c.center().y() - side - 1 + k // 2 * (side + 2), side, side), 1.5, T.accent if k == 0 else tile)
        elif kind == "grid":
            cw = w / 6
            for i in range(18):
                rounded(p, QRectF(x + i % 6 * cw + (cw - 10) / 2, y + i // 6 * 17, 10, 10), 2.5, T.accent if i % 7 == 0 else tile)
        else:
            for i in range(5):
                rounded(p, QRectF(x, y + i * 11, 8, 8), 2, T.accent if i == 0 else tile)
                rounded(p, QRectF(x + 14, y + 2 + i * 11, w * (.5 - .06 * (i % 3)), 4), 2, T.text3)
    return draw


def installed():
    """{id: app} of all apps that have a place in menus."""
    return {a.get_id(): a for a in Gio.AppInfo.get_all() if a.get_id() and a.should_show()}


def app_picture(app):
    icon = app.get_icon() if app else None
    name = icon.to_string() if icon else ""

    def picture(size, dpr):
        return theme_icon(name, size, dpr) or art("exe", size, dpr)
    return picture


class StartPage(Page):
    def build(self):
        t = system.taskbar()
        self.off = self.add(InfoBar())
        if not t:
            self.off.say("The Windows 11 taskbar is not installed. Its Start menu has the layout and pinned app settings.", "caution")
        elif not system.taskbar_on():
            self.off.say("The Windows 11 taskbar is turned off. These settings apply once it is turned on, on the Taskbar page.", "info")
            G(SHELL).changed.connect(lambda k: self.off.setVisible(not system.taskbar_on()))
        self.views = {}
        if t.has("start-view"):
            self.section("Layout of all apps")
            cards = self.add(Cards())
            for key, name in VIEWS:
                c = cards.add(Card(name, layout_picture(key), (134, 118), f"{name} view"))
                c.clicked.connect(lambda _, k=key: t.set("start-view", k))
                self.views[key] = c
            self.bind(t, "start-view", lambda v: [c.setChecked(k == v) for k, c in self.views.items()], cards)
        elif t:
            self.off.say("This version of the taskbar has one layout for all apps. A newer version lets you choose.", "info")
        self.section("Show in Start")
        p = G(PRIVACY)
        self.switch("history", "Show recently opened files", "In the Recommended section of Start. Also turns the history of recent files on or off for apps.", p, "remember-recent-files")
        self.switch("star", "Show most used apps", "Keeps track of which apps you use, so that Start can list them first", p, "remember-app-usage")
        self.switch("windows", "Open Start with the Windows key", "", t, "super-opens-start")
        self.apps = None
        if t.has("start-pinned"):
            self.section("Pinned apps")
            self.apps = installed()
            self.pins = self.expander("apps", "Pinned apps", "", open_=True)
            self.add_button = PushButton("Add app")
            self.add_button.clicked.connect(self.add_app)
            self.pins.head.lay.insertWidget(self.pins.head.lay.count() - 1, self.add_button)
            self.pins.head.controls.append(self.add_button)
            self.reset = self.button_row("refresh", "Reset pinned apps", "Start picks them again from your taskbar and most used apps", "Reset", lambda: t.reset("start-pinned"))
            for w in (self.add_button, self.reset.button):
                self.held(w, t, "start-pinned")
            t.changed.connect(lambda k: self.fill() if k == "start-pinned" else None)
        self.section("Related settings")
        self.link("taskbar", "Taskbar", "Alignment and buttons beside Start", "taskbar")
        self.link("history", "File history & trash", "Clear the list of recent files", "file-history")

    def opened(self):
        if self.apps is not None:
            self.apps = installed()
            self.fill()

    def pinned(self):
        return [i for i in system.taskbar().get("start-pinned", [])]

    def fill(self):
        ids = self.pinned()
        known = [i for i in ids if i in self.apps]
        self.pins.clear()
        self.reset.button.setEnabled(bool(ids))
        self.add_button.setVisible(bool(ids))
        if not ids:
            self.pins.set_text("Picked automatically")
            own = PushButton("Edit the list")
            own.clicked.connect(self.take_over)
            self.held(own, system.taskbar(), "start-pinned")
            self.pins.row("Start chooses the pinned apps", "It uses the apps on your taskbar and the ones you use most. To choose them yourself, start from your taskbar apps.", own)
            return
        self.pins.set_text(f"{len(known)} app{'s' * (len(known) != 1)}")
        for n, key in enumerate(known):
            app = self.apps[key]
            name = app.get_display_name()
            buttons = []
            for glyph_name, tip, fn in (("chev_up", "Move up", lambda _, k=key: self.move(k, -1)), ("chev_down", "Move down", lambda _, k=key: self.move(k, 1)),
                                        ("close", "Unpin", lambda _, k=key: self.unpin(k))):
                b = FlatButton(glyph_name, "", f"{tip} {name}", size=12, height=32, mono=True, pad=10)
                b.clicked.connect(fn)
                buttons.append(self.held(b, system.taskbar(), "start-pinned"))
            buttons[0].setEnabled(n > 0)
            buttons[1].setEnabled(n < len(known) - 1)
            r = Row("", name, "", buttons, inside=True, picture=app_picture(app))
            r.lay.setSpacing(2)
            r.lay.setContentsMargins(52, 4, 10, 4)
            r.setMinimumHeight(48)
            self.pins.add(r)

    def take_over(self):
        favourites = G(SHELL).get("favorite-apps", [])
        ids = [i for i in favourites if i in self.apps]
        for i in ("win11-settings.desktop", "org.gnome.Settings.desktop", "org.gnome.Calculator.desktop", "org.gnome.Calendar.desktop"):
            if i in self.apps and i not in ids and not (i == "org.gnome.Settings.desktop" and "win11-settings.desktop" in ids):
                ids.append(i)
        if not ids:
            self.add_app()
            return
        system.taskbar().set("start-pinned", ids)

    def move(self, key, by):
        ids = self.pinned()
        shown = [i for i in ids if i in self.apps]
        n = shown.index(key)
        other = shown[max(0, min(len(shown) - 1, n + by))]
        a, b = ids.index(key), ids.index(other)
        ids[a], ids[b] = ids[b], ids[a]
        system.taskbar().set("start-pinned", ids)

    def unpin(self, key):
        system.taskbar().set("start-pinned", [i for i in self.pinned() if i != key])

    def add_app(self):
        have = set(self.pinned())
        items = sorted(((k, a.get_display_name(), "") for k, a in self.apps.items() if k not in have), key=lambda x: x[1].casefold())
        d = PickDialog(self.win, "Pin an app to Start", items, ok="Pin")
        key = d.run()
        if key:
            system.taskbar().set("start-pinned", self.pinned() + [key])
