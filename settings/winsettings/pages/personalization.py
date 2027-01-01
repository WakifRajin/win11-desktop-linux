"""Personalization: background, colors, lock screen, taskbar."""
import os

from PyQt5.QtCore import QDateTime, QLocale, QRectF, Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import QColorDialog, QFileDialog, QGridLayout, QWidget

from .. import looks, prefs, system
from ..common import ScreenPicture
from ..controls import DropButton, Flow, InfoBar, Page, Row, Swatch, Switch, Tile, clear_layout
from ..pictures import path_of, thumb, wallpaper
from ..system import BACKGROUND, INTERFACE, NOTIFICATIONS, G
from ..theme import T
from ..widgets import PushButton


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
        from ..themecards import ThemePanel
        self.themes = self.add(ThemePanel()).themes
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
        self.held(self.kind, s, "picture-options")
        for w in (self.previews, browse):
            self.held(w, s, "picture-uri", "picture-uri-dark")
        for w in (box, custom):
            self.held(w, s, "primary-color", "picture-options")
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
        self.bind(s, "color-scheme", lambda v: mode.set_value(v == "prefer-dark"), mode)
        mode.chosen.connect(looks.set_dark)
        bar = system.taskbar()
        if bar.has("transparency") and system.taskbar_on():
            self.switch("transparency", "Transparency effects", "Windows and surfaces appear translucent", bar, "transparency")
        self.names, now = looks.accents()
        self.bar = bar if bar.has("accent-everywhere") and system.taskbar_on() else None
        self.swatches, self.palette = {}, {}
        if self.names or self.bar:
            card = self.expander("palette", "Accent color", "Used for buttons, selections and folders", open_=True)
            if self.bar:
                self.switch("", "Use it everywhere", "In the taskbar, Start and the Windows 11 apps too. Turned off, they keep the blue of Windows", bar, "accent-everywhere", into=card)
                self.how = self.choice("", "How it is chosen", "", bar, "accent-auto", [(False, "Manual"), (True, "Automatic, from the background")], into=card)
                self.recent = self._colours(card, "Recent colors")
                self.windows = self._colours(card, "Windows colors")
                self._fill(self.windows, [("#" + c, "#" + c) for c in looks.WINDOWS], looks.set_windows_accent, self.palette, 12)
                view = PushButton("View colors")
                view.clicked.connect(self.custom)
                self.own = card.row("Custom colors", "", view)
                for w in (self.recent, self.windows.box, view):
                    self.held(w, bar, "accent-color", "accent-auto")
                bar.changed.connect(lambda k: self.sync() if k.startswith("accent-") else None)
            self.plain = self._colours(card, "Colors")
            self._fill(self.plain, [(c, name, key) for key, name, c in self.names], looks.set_accent, self.swatches)
            self.held(self.plain.box, s, "accent-color" if s.has("accent-color") else "gtk-theme")
            s.changed.connect(lambda k: self.sync() if k in ("gtk-theme", "accent-color") else None)
            if self.bar:
                self.on_bar = self.switch("", "Show accent color on Start and taskbar", "In dark mode", bar, "accent-on-bar", into=card)
            self.sync()
        self.section("Related settings")
        self.link("contrast", "Contrast", "Color themes for low vision and light sensitivity", "contrast")
        self.link("moon", "Night light", "Warmer colors in the evening", "night-light")

    def _colours(self, card, title):
        r = Row("", title, "", inside=True)
        r.lay.setContentsMargins(52, 14, 16, 14)
        r.box = QWidget()
        r.words.addWidget(r.box, 0, Qt.AlignLeft if title != "Colors" else Qt.Alignment())
        card.add(r)
        return r

    def _fill(self, row, colours, chosen, keep, columns=0):
        """colours: (colour, name[, id])"""
        flow = Flow(row.box, 4)
        flow.setContentsMargins(0, 6, 0, 0)
        if columns:
            row.box.setFixedWidth(columns * 44)
        for colour, name, *key in colours:
            key = key[0] if key else colour.lower()
            w = Swatch(colour, name)
            w.clicked.connect(lambda _, k=key: chosen(k))
            flow.addWidget(w)
            keep[key] = w

    def sync(self):
        everywhere = bool(self.bar) and looks.everywhere()
        now = looks.accents()[1]
        for k, w in self.swatches.items():
            w.setChecked(k == now)
        self.plain.setVisible(bool(self.names) and not everywhere)
        if not self.bar:
            return
        auto = self.bar.get("accent-auto")
        self.how.setVisible(everywhere)
        self.on_bar.setVisible(everywhere)
        for r in (self.windows, self.own):
            r.setVisible(everywhere and not auto)
        now = (self.bar.get("accent-color") or "").lower()
        for k, w in self.palette.items():
            w.setChecked(k == now)
        recent = [c for c in prefs.load().get("accents", []) if isinstance(c, str)]
        self.recent.setVisible(everywhere and not auto and bool(recent))
        if recent != getattr(self, "shown", None):
            self.shown, self.last = recent, {}
            words = self.recent.words
            old, self.recent.box = self.recent.box, QWidget()
            words.replaceWidget(old, self.recent.box)
            old.hide()
            old.deleteLater()
            self._fill(self.recent, [(c, c) for c in recent], looks.set_windows_accent, self.last)
        for k, w in self.last.items():
            w.setChecked(k == now)

    def custom(self):
        c = QColorDialog.getColor(QColor(self.bar.get("accent-color")), self.win, "Accent color")
        if c.isValid():
            looks.set_windows_accent(c.name())


class LockPicture(ScreenPicture):
    """The picture as the lock screen shows it, with the time: sharp on that of Windows, blurred and darker on GNOME's."""
    windows = False

    def _desktop(self, p, r):
        if not self.windows:
            p.fillRect(r, QColor(0, 0, 0, 90))
        now = QDateTime.currentDateTime()
        p.setPen(QColor("white"))
        p.setFont(T.font(38, QFont.DemiBold))
        long = G(INTERFACE).get("clock-format") == "24h"
        p.drawText(QRectF(r.x(), r.y() + 26, r.width(), 50), Qt.AlignCenter, now.toString("HH:mm") if long else now.toString("h:mm AP").split(" ")[0])
        p.setFont(T.font(12))
        p.drawText(QRectF(r.x(), r.y() + 74, r.width(), 20), Qt.AlignCenter, QLocale().toString(now, "dddd, MMMM d"))

    def _have(self, pm):
        if self.windows:
            super()._have(pm)
            return
        # Made small and drawn large again: a cheap blur.
        small = pm.scaled(26, 18, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        super()._have(small.scaled(pm.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))


class LockScreen(Page):
    ABOUT = "The clock and sign-in screen of Windows. Turned off, you have GNOME's own"

    def build(self):
        self.picture = self.add(LockPicture(290, 180, desktop=True))
        self.col.itemAt(0).setAlignment(Qt.AlignLeft)
        self.col.addSpacing(12)
        self.lock = system.lock_screen()
        if self.lock:
            self.on = Switch(False)
            self.on.clicked.connect(self.turn)
            self.held(self.on, G("org.gnome.shell"), "enabled-extensions")
            self.on_row = self.row("lock", "Windows 11 lock screen", self.ABOUT, self.on)
            card = self.own = self.expander("picture", "Personalize your lock screen", "", open_=True)
            self.kind = DropButton([("", "Same as the desktop"), ("own", "Picture")])
            self.kind.chosen.connect(lambda v: self.browse() if v else self.lock.set("picture", ""))
            card.row("Lock screen picture", "", self.kind)
            view = PushButton("Browse photos")
            view.clicked.connect(self.browse)
            for w in (self.kind, view):
                self.held(w, self.lock, "picture")
            self.choose = card.row("Choose a photo", "", view)
            self.switch("", "Show the lock screen background picture on the sign-in screen", "", self.lock, "picture-on-sign-in", into=card)
            self.lock.changed.connect(lambda _: self.sync())
            G("org.gnome.shell").changed.connect(lambda _: self.sync())
        self.plain = self.link("picture", "Lock screen picture", "GNOME's lock screen always shows your desktop background, blurred. Change it under Background.", "background")
        self.sync()
        self.switch("bell", "Notifications on the lock screen", "Show what arrives while the screen is locked", G(NOTIFICATIONS), "show-in-lock-screen")
        self.switch("person", "Show your name on the lock screen", "", G("org.gnome.desktop.privacy"), "show-full-name-in-top-bar")
        self.section("Related settings")
        self.link("clock", "Screen timeout", "When the screen turns off", "power")
        self.link("lock", "Screen lock", "When the password is needed", "screen-lock")
        self.link("sun", "Night light", "", "night-light")


    def sync(self):
        on = bool(self.lock) and system.taskbar_on(system.LOCK)
        own = self.lock.get("picture") if on else ""
        own = own if own and os.path.isfile(own) else ""
        if self.lock:
            self.on.setChecked(on)
            self.on.setEnabled(True)
            self.own.setVisible(on)
            self.kind.set_value("own" if own else "")
            self.choose.setVisible(bool(own))
            self.choose.set_text(os.path.basename(own))
        self.plain.setVisible(not on)
        self.picture.windows = on
        self.picture.show_picture(own)

    def turn(self, on):
        self.on.setEnabled(False)

        def done(said, error):
            self.on_row.set_text(error or ("Sign out and in again to start it" if "Log out" in (said or "") else self.ABOUT))
            self.sync()
        system.switch_part("lock-screen", on, done)

    def browse(self):
        from ..disk import HOME, user_folder
        path, _ = QFileDialog.getOpenFileName(self.win, "Choose a photo", user_folder("PICTURES") or HOME, "Pictures (*" + " *".join(looks.PICTURES) + ")")
        if path:
            self.lock.set("picture", path)
        self.sync()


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
            self.held(on, G("org.gnome.shell"), "enabled-extensions")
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

