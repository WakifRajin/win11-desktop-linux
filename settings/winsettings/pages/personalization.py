"""Personalization: background, colors, lock screen, taskbar."""
import os

from PyQt5.QtCore import QDateTime, QLocale, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QColorDialog, QFileDialog, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from .. import looks, system
from ..common import ScreenPicture
from ..controls import DropButton, Flow, InfoBar, Label, Page, Row, Swatch, Tile, clear_layout
from ..pictures import path_of, thumb, wallpaper
from ..system import BACKGROUND, INTERFACE, NOTIFICATIONS, G
from ..theme import T
from ..widgets import PushButton, rounded


class Panel(QWidget):
    """A plain card that holds anything."""

    def paintEvent(self, _):
        rounded(QPainter(self), self.rect(), 5, T.card, T.card_border)


class Previews(QWidget):
    """Backgrounds to choose with one click."""

    def __init__(self, page, count, size=(104, 66), columns=3):
        super().__init__()
        self.count, self.size_, self.columns, self.tiles = count, size, columns, []
        self.grid = QGridLayout(self) if columns else Flow(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        if columns:
            self.grid.setSpacing(8)
            self.grid.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        G(BACKGROUND).changed.connect(lambda _: self.mark())
        T.changed.connect(self.mark)

    def load(self):
        now = wallpaper()[0]
        paths = looks.recent(self.count, now if os.path.isfile(now) else "")
        if set(paths) == {t.path for t in self.tiles}:
            self.mark()
            return
        clear_layout(self.grid)
        self.tiles = []
        for i, path in enumerate(paths):
            t = Tile(self.size_, os.path.splitext(os.path.basename(path))[0].replace("_", " "))
            t.path = path
            t.clicked.connect(lambda _, p=path: looks.set_picture(p))
            thumb(path, self.size_, t.set_picture)
            if self.columns:
                self.grid.addWidget(t, i // self.columns, i % self.columns)
            else:
                self.grid.addWidget(t)
            self.tiles.append(t)
        self.mark()

    def mark(self):
        now = wallpaper()[0]
        for t in self.tiles:
            t.setChecked(t.path == now)


class Personalization(Page):
    def build(self):
        top = self.add(Panel())
        lay = QHBoxLayout(top)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(28)
        lay.addWidget(self.only_wide(ScreenPicture(290, 180, desktop=True), 800), 0, Qt.AlignTop)
        side = QVBoxLayout()
        side.addWidget(Label("Select a theme to apply", 14, weight=QFont.DemiBold))
        side.addSpacing(6)
        from ..themecards import ThemeCards
        self.themes = ThemeCards(most=6, size=(124, 104))
        side.addWidget(self.themes)
        side.addStretch(1)
        lay.addLayout(side, 1)
        self.link("picture", "Background", "Background image, color", "background")
        self.link("palette", "Colors", "Accent color, light and dark mode", "colors")
        self.link("brush", "Themes", "Ready looks, icons, mouse cursor", "themes")
        self.link("lock", "Lock screen", "Lock screen images, notifications", "lockscreen")
        self.link("windows", "Start", "Pinned apps, layout, recent files", "start")
        self.link("taskbar", "Taskbar", "Taskbar behaviors, system icons", "taskbar")
        self.link("text", "Fonts", "Install and manage fonts", "fonts")
        self.section("More")
        self.link("scale", "Text size", "Text size that appears throughout the desktop and your apps", "text-size")
        self.link("sparkle", "Visual effects", "Animations, scroll bars", "visual-effects")

    def opened(self):
        self.themes.load()


class Background(Page):
    def build(self):
        s = G(BACKGROUND)
        self.add(ScreenPicture(290, 180, desktop=True))
        self.col.itemAt(0).setAlignment(Qt.AlignLeft)
        self.kind = DropButton([("picture", "Picture"), ("solid", "Solid color")])
        self.col.addSpacing(12)
        card = self.expander("picture", "Personalize your background", "A picture or solid color background applies to your current desktop", self.kind, open_=True)
        self.recent = Row("", "Recent images", "", inside=True)
        self.previews = Previews(self, 8, (118, 74), 0)
        self.recent.words.addWidget(self.previews)
        self.recent.words.insertSpacing(2, 6)
        self.recent.lay.setContentsMargins(52, 14, 16, 14)
        card.add(self.recent)
        browse = PushButton("Browse photos")
        browse.clicked.connect(self.browse)
        self.choose = card.row("Choose a photo", "", browse)
        self.fit = self.choice("", "Choose a fit for your desktop image", "", s, "picture-options", looks.FITS, into=card)
        self.colours = Row("", "Choose your background color", "", inside=True)
        self.colours.lay.setContentsMargins(52, 14, 16, 14)
        box = QWidget()
        flow = Flow(box, 4)
        flow.setContentsMargins(0, 6, 0, 0)
        self.swatches = []
        for c in looks.SOLID:
            w = Swatch(c, c)
            w.clicked.connect(lambda _, c=c: looks.set_solid(c))
            flow.addWidget(w)
            self.swatches.append(w)
        self.colours.words.addWidget(box)
        card.add(self.colours)
        custom = PushButton("View colors")
        custom.clicked.connect(self.custom)
        self.own = card.row("Custom colors", "", custom)
        self.kind.chosen.connect(self._kind)
        s.changed.connect(lambda k: self.sync())
        T.changed.connect(self.sync)
        self.section("Related settings")
        self.link("palette", "Colors", "Accent color, light and dark mode", "colors")
        self.link("lock", "Lock screen", "Shows the same picture, blurred", "lockscreen")
        self.sync()

    def sync(self):
        solid = G(BACKGROUND).get("picture-options") == "none"
        self.kind.set_value("solid" if solid else "picture")
        for r in (self.recent, self.choose, self.fit):
            r.setVisible(not solid)
        for r in (self.colours, self.own):
            r.setVisible(solid)
        now = G(BACKGROUND).get("primary-color", "").upper()
        for w in self.swatches:
            w.setChecked(solid and w.fill.name().upper() == now)

    def _kind(self, v):
        s = G(BACKGROUND)
        if v == "solid":
            colour = s.get("primary-color", "#000000")
            looks.set_solid(colour if colour != "#000000" else "#0063B1")
        elif os.path.isfile(wallpaper_file()):
            s.set("picture-options", "zoom")
        else:
            have = looks.recent(1)
            if have:
                looks.set_picture(have[0])

    def browse(self):
        from ..disk import HOME, user_folder
        path, _ = QFileDialog.getOpenFileName(self.win, "Choose a photo", user_folder("PICTURES") or HOME, "Pictures (*" + " *".join(looks.PICTURES) + ")")
        if path:
            looks.set_picture(path)
            self.previews.load()

    def custom(self):
        c = QColorDialog.getColor(QColor(G(BACKGROUND).get("primary-color", "#000000")), self.win, "Background color")
        if c.isValid():
            looks.set_solid(c.name())

    def opened(self):
        self.previews.load()


def wallpaper_file():
    return path_of(G(BACKGROUND).get("picture-uri", ""))


class Colors(Page):
    def build(self):
        s = G(INTERFACE)
        self.add(ScreenPicture(290, 180, desktop=True))
        self.col.itemAt(0).setAlignment(Qt.AlignLeft)
        self.col.addSpacing(12)
        mode = DropButton([(False, "Light"), (True, "Dark")])
        self.row("brush", "Choose your mode", "Change the colors that appear on the taskbar and in your apps", mode)
        self.bind(s, "color-scheme", lambda v: mode.set_value(v == "prefer-dark"))
        mode.chosen.connect(looks.set_dark)
        bar = system.taskbar()
        if bar.has("transparency") and system.taskbar_on():
            self.switch("transparency", "Transparency effects", "Windows and surfaces appear translucent", bar, "transparency")
        self.names, now = looks.accents()
        self.swatches = {}
        if self.names:
            card = self.expander("palette", "Accent color", "Used by apps for buttons, selections and folders", open_=True)
            r = Row("", "Colors", "", inside=True)
            r.lay.setContentsMargins(52, 14, 16, 14)
            box = QWidget()
            flow = Flow(box, 4)
            flow.setContentsMargins(0, 6, 0, 0)
            for key, name, colour in self.names:
                w = Swatch(colour, name)
                w.clicked.connect(lambda _, k=key: looks.set_accent(k))
                flow.addWidget(w)
                self.swatches[key] = w
            r.words.addWidget(box)
            card.add(r)
            card.row("Where it is used", "In apps of the desktop, such as Files and Text Editor. The Windows 11 taskbar and its apps keep the blue of Windows.")
            s.changed.connect(lambda k: self.sync() if k in ("gtk-theme", "accent-color") else None)
            self.sync()
        self.section("Related settings")
        self.link("contrast", "Contrast", "Color themes for low vision and light sensitivity", "contrast")
        self.link("moon", "Night light", "Warmer colors in the evening", "night-light")

    def sync(self):
        now = looks.accents()[1]
        for k, w in self.swatches.items():
            w.setChecked(k == now)


class LockPicture(ScreenPicture):
    """The picture as the lock screen shows it: blurred, darker, with the time."""

    def _desktop(self, p, r):
        p.fillRect(r, QColor(0, 0, 0, 90))
        now = QDateTime.currentDateTime()
        p.setPen(QColor("white"))
        p.setFont(T.font(38, QFont.DemiBold))
        long = G(INTERFACE).get("clock-format") == "24h"
        p.drawText(QRectF(r.x(), r.y() + 26, r.width(), 50), Qt.AlignCenter, now.toString("HH:mm") if long else now.toString("h:mm AP").split(" ")[0])
        p.setFont(T.font(12))
        p.drawText(QRectF(r.x(), r.y() + 74, r.width(), 20), Qt.AlignCenter, QLocale().toString(now, "dddd, MMMM d"))

    def _have(self, pm):
        # Made small and drawn large again: a cheap blur.
        small = pm.scaled(26, 18, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        super()._have(small.scaled(pm.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))


class LockScreen(Page):
    def build(self):
        self.add(LockPicture(290, 180, desktop=True))
        self.col.itemAt(0).setAlignment(Qt.AlignLeft)
        self.col.addSpacing(12)
        self.link("picture", "Lock screen picture", "The lock screen always shows your desktop background, blurred. Change it under Background.", "background")
        self.switch("bell", "Notifications on the lock screen", "Show what arrives while the screen is locked", G(NOTIFICATIONS), "show-in-lock-screen")
        self.switch("person", "Show your name on the lock screen", "", G("org.gnome.desktop.privacy"), "show-full-name-in-top-bar")
        self.section("Related settings")
        self.link("clock", "Screen timeout", "When the screen turns off", "power")
        self.link("lock", "Screen lock", "When the password is needed", "screen-lock")
        self.link("sun", "Night light", "", "night-light")


class TaskbarPage(Page):
    def build(self):
        t = system.taskbar()
        self.off = self.add(InfoBar())
        if not t:
            self.off.say("The Windows 11 taskbar is not installed. These settings belong to it.", "caution")
            return
        if not system.taskbar_on():
            on = PushButton("Turn on")
            on.clicked.connect(self.turn_on)
            self.off.layout().addWidget(on)
            self.off.say("The Windows 11 taskbar is turned off.", "info")
            G("org.gnome.shell").changed.connect(lambda k: self.off.setVisible(not system.taskbar_on()))
        items = self.expander("taskbar", "Taskbar items", "Show or hide buttons that appear on the taskbar", open_=True)
        self.switch("", "Search", "", t, "show-search", into=items)
        self.switch("", "Task view", "", t, "show-task-view", into=items)
        self.icons = self.expander("chev_up", "Other system tray icons", "Show or hide additional system tray icons")
        t.changed.connect(lambda k: self.tray() if k in ("tray-known", "tray-visible", "tray-left") else None)
        self.tray()
        how = self.expander("sliders", "Taskbar behaviors", "Taskbar alignment, multiple displays, notifications", open_=True)
        self.choice("", "Taskbar alignment", "", t, "alignment", [("center", "Center"), ("left", "Left")], into=how)
        self.switch("", "Show my taskbar on all displays", "", t, "all-displays", into=how)
        self.switch("", "Show only windows of the desktop I'm using", "", t, "isolate-workspaces", into=how)
        self.switch("", "Show notification banners above the clock", "At the bottom right, as on Windows", t, "banners-bottom-right", into=how)
        self.section("Related settings")
        self.link("windows", "Start", "Pinned apps, layout, the Windows key", "start")
        self.link("clock", "Date & time", "Clock format, seconds, week numbers", "time")
        self.link("snap", "Multitasking", "Snap windows, Alt + Tab, desktops", "multitasking")

    def turn_on(self):
        s = G("org.gnome.shell")
        s.set("disabled-extensions", [x for x in s.get("disabled-extensions", []) if x != system.TASKBAR])
        s.set("enabled-extensions", [x for x in s.get("enabled-extensions", []) if x != system.TASKBAR] + [system.TASKBAR])

    def tray(self):
        t = system.taskbar()
        known = sorted(t.get("tray-known", {}).items(), key=lambda x: x[1].casefold())
        self.icons.setVisible(bool(known))
        places = [("", "Behind the arrow"), ("tray-visible", "On the taskbar"), ("tray-left", "At the far left")]
        if getattr(self, "seen", None) != known:
            self.seen, self.where = known, {}
            self.icons.clear()
            for key, name in known:
                d = DropButton(places)
                d.chosen.connect(lambda v, k=key: self.put_tray(k, v))
                self.icons.row(name or key, "", d)
                self.where[key] = d
        for key, d in self.where.items():
            d.set_value(next((p for p in ("tray-visible", "tray-left") if key in t.get(p, [])), ""))

    @staticmethod
    def put_tray(key, place):
        t = system.taskbar()
        for p in ("tray-visible", "tray-left"):
            rest = [x for x in t.get(p, []) if x != key]
            t.set(p, rest + [key] if p == place else rest)

