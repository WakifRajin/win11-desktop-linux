"""Personalization > Themes."""
import os
import shutil
import subprocess
from pathlib import Path

from gi.repository import Gio, GLib
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .. import looks
from ..cards import Card, Cards
from ..common import ScreenPicture
from ..controls import Label, Page, Row, ask_text, draw_cover
from ..icons import art
from ..pictures import thumb
from ..system import BACKGROUND, INTERFACE, G, work
from ..theme import T
from ..themecards import ThemeCards
from ..widgets import PushButton
from ..common import Panel

SAMPLES = ("folder", "user-home", "user-trash", "text-x-generic")


def icon_picture(files):
    pms = []
    for path in files:
        if path:
            pm = QPixmap(path) if path.endswith(".png") else None
            if pm is None:
                from PyQt5.QtGui import QIcon
                pm = QIcon(path).pixmap(64, 64)
            pms.append(pm)

    def draw(p, r):
        p.fillRect(r, T.inset)
        if not pms:
            p.drawPixmap(int(r.center().x()) - 16, int(r.center().y()) - 16, art("exe", 32, 2.0))
            return
        size = min(32.0, (r.width() - 8 - 4 * (len(pms) - 1)) / len(pms))
        x = r.center().x() - (len(pms) * size + (len(pms) - 1) * 4) / 2
        for pm in pms:
            p.drawPixmap(QRectF(x, r.center().y() - size / 2, size, size), pm, QRectF(pm.rect()))
            x += size + 4
    return draw


def pointer_picture(images):
    pms = [QPixmap.fromImage(QImage(data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()) for w, h, data in images if data]

    def draw(p, r):
        # A middle grey shows white and black pointers alike.
        p.fillRect(r, QColor("#5E5E5E" if T.dark else "#C9CDD3"))
        x = r.center().x() - len(pms) * 36 / 2
        for pm in pms:
            k = min(1.0, 32 / max(pm.width(), pm.height()))
            w, h = pm.width() * k, pm.height() * k
            p.drawPixmap(QRectF(x + (36 - w) / 2, r.center().y() - h / 2, w, h), pm, QRectF(pm.rect()))
            x += 36
    return draw


def icons_are_ours():
    """Whether File Explorer is showing the desktop icons."""
    try:
        return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                                                               GLib.Variant("(s)", ("io.github.WakifRajin.Win11DesktopIcons",)), None, 0, 1000, None).unpack()[0]
    except GLib.Error:
        return False


def our_tool(name, folder):
    """The command in PATH, or the one beside this program."""
    beside = Path(__file__).resolve().parents[3] / folder
    return shutil.which(name) or shutil.which(name, path=os.path.expanduser("~/.local/bin")) or (str(beside) if beside.is_file() else None)


def read_icons():
    themes = looks.icon_themes()
    return [(key, name, looks.icon_files(key, SAMPLES, themes)) for key, (name, _) in themes.items()]


def read_pointers():
    out = []
    for key, (name, folder) in looks.cursor_themes().items():
        images = [looks.cursor_image(folder, names) for names in (("left_ptr", "default"), ("hand2", "pointer"), ("xterm", "text"))]
        out.append((key, name, [i for i in images if i]))
    return out


class Themes(Page):
    def build(self):
        self.names, self.seen_saved = {"icon-theme": {}, "cursor-theme": {}}, None
        top = self.add(Panel())
        lay = QHBoxLayout(top)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(24)
        lay.addWidget(self.only_wide(ScreenPicture(250, 156, desktop=True), 700))
        side = QVBoxLayout()
        side.setSpacing(2)
        side.addStretch(1)
        side.addWidget(Label("Current theme", 12, "text2"))
        self.title = Label("", 20, weight=QFont.DemiBold, wrap=True)
        side.addWidget(self.title)
        side.addSpacing(6)
        self.facts = [Label("", 12, "text2", wrap=True) for _ in range(3)]
        for f in self.facts:
            side.addWidget(f)
        side.addSpacing(10)
        save = PushButton("Save theme")
        save.clicked.connect(self.save)
        side.addWidget(save, 0, Qt.AlignLeft)
        side.addStretch(1)
        lay.addLayout(side, 1)
        self.section("Select a theme to apply")
        self.cards = ThemeCards(most=24)
        self.cards.done = self.summary
        self.add(self.cards)
        self.note("Ready themes are made from the wallpapers installed on this PC: picture, light or dark mode and a matching accent color.")
        self.mine = self.expander("star", "Saved themes", "")
        self.section("Icons and pointer")
        self.icons = self.expander("apps", "Icon theme", "")
        self.pointers = self.expander("cursor", "Mouse cursor theme", "")
        self.icon_cards, self.pointer_cards = self.picker(self.icons), self.picker(self.pointers)
        self.section("Related settings")
        self.desktop_icons = self.link("apps", "Desktop icon settings", "", self.choose_icons)
        self.link("picture", "Background", "Background image, color", "background")
        self.link("palette", "Colors", "Accent color, light and dark mode", "colors")
        self.link("sound", "Sounds", "Alert sounds of the system", "sound", where="Alert sounds")
        self.link("contrast", "Contrast", "Color themes for low vision and light sensitivity", "contrast")
        ui = G(INTERFACE)
        self.held(self.icon_cards, ui, "icon-theme")
        self.held(self.pointer_cards, ui, "cursor-theme")
        ui.changed.connect(lambda k: self.sync() if k in ("icon-theme", "cursor-theme", "color-scheme", "accent-color", "gtk-theme") else None)
        G(BACKGROUND).changed.connect(lambda _: self.summary())

    def picker(self, card):
        r = Row("", "", "", inside=True)
        r.a.hide()
        r.lay.setContentsMargins(16, 12, 16, 12)
        cards = Cards()
        r.words.addWidget(cards)
        card.add(r)
        return cards

    def choose_icons(self):
        """The icons belong to File Explorer. Where it does not show them, the window that switches it on helps."""
        tool = ("win11-file-explorer", "file-explorer/file-explorer") if icons_are_ours() else ("win11-desktop", "desktop/win11-desktop")
        command = our_tool(*tool)
        if not command:
            self.win.complain("File Explorer from Windows 11 Desktop is not installed.", "The desktop icons cannot be changed.")
            return
        subprocess.Popen([command] + ["--desktop-icon-settings"] * icons_are_ours(), start_new_session=True, stdin=subprocess.DEVNULL)

    def opened(self):
        self.desktop_icons.set_text("This PC, user's files, Network, Recycle Bin and Control Panel" if icons_are_ours()
                                    else "Turn on Desktop in Windows 11 Desktop first")
        self.cards.load()
        self.saved()
        work(read_icons, lambda v, e: self.fill("icon-theme", self.icon_cards, icon_picture, v or []))
        work(read_pointers, lambda v, e: self.fill("cursor-theme", self.pointer_cards, pointer_picture, v or []))

    def fill(self, key, cards, picture, found):
        names = {k: n for k, n, _ in found}
        if names != self.names[key]:
            self.names[key] = names
            cards.clear()
            for theme, name, sample in found:
                c = cards.add(Card(name, picture(sample), (172, 96)))
                c.theme = theme
                c.clicked.connect(lambda _, k=key, t=theme: G(INTERFACE).set(k, t))
        self.sync()

    def sync(self):
        for key, expander, cards in (("icon-theme", self.icons, self.icon_cards), ("cursor-theme", self.pointers, self.pointer_cards)):
            now = G(INTERFACE).get(key, "")
            for c in cards.all():
                c.setChecked(c.theme == now)
            expander.set_text(self.names[key].get(now, now) if self.names[key] else now or "None found")
        self.summary()

    def summary(self):
        now = looks.current_theme()
        self.title.setText(self.cards.current_name() or "Custom")
        accent = next((n for k, n, _ in looks.accents()[0] if k == now["accent"]), "")
        picture = looks.nice_name(now["picture"]) if now.get("picture") else f"Solid color {now.get('colour', '')}"
        self.facts[0].setText(f"Background: {picture}")
        self.facts[1].setText("Color: " + ", ".join(x for x in ("Dark" if now["dark"] else "Light", accent) if x))
        self.facts[2].setText(f"Cursor: {self.names['cursor-theme'].get(now.get('cursor'), now.get('cursor') or 'Default')}")

    def saved(self):
        themes = looks.saved_themes()
        self.mine.setVisible(bool(themes))
        self.mine.set_text(f"{len(themes)} theme{'s' * (len(themes) != 1)}")
        if themes == self.seen_saved:
            return
        self.seen_saved = themes
        self.mine.clear()
        for theme in themes:
            apply, delete = PushButton("Apply"), PushButton("Delete")
            apply.clicked.connect(lambda _, t=theme: self.cards.apply(t))
            delete.clicked.connect(lambda _, n=theme["name"]: self.delete(n))
            apply.setAccessibleName("Apply " + theme["name"])
            delete.setAccessibleName("Delete " + theme["name"])
            r = self.mine.row(theme["name"], "Dark" if theme.get("dark") else "Light", [apply, delete])
            if theme.get("picture") and not os.path.isfile(theme["picture"]):
                r.set_text("The picture of this theme is gone")

    def save(self):
        taken = {t["name"].casefold() for t in looks.saved_themes()}
        number = 1
        while f"my theme {number}" in taken:
            number += 1
        name = ask_text(self.win, "Save theme", "Saves the background, colors, icons and mouse cursor in use now.", f"My theme {number}", "Save",
                        lambda t: "There is already a theme with this name." if t.strip().casefold() in taken else "" if t.strip() else "Type a name.")
        if name:
            self.store(name.strip())

    def store(self, name):
        try:
            looks.save_theme(name)
        except OSError as e:
            self.win.complain(e, "The theme was not saved.")
        self.saved()
        self.cards.load()

    def delete(self, name):
        if self.win.ask("Delete theme", f"Delete the theme “{name}”?", "The picture and settings in use stay as they are.", "Delete"):
            try:
                looks.delete_theme(name)
            except OSError as e:
                self.win.complain(e, "The theme was not deleted.")
            self.saved()
            self.cards.load()
