"""Home, and System with the way to its pages."""
import json
import os

from PyQt5.QtCore import QEvent, QObject, Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import QApplication, QBoxLayout, QHBoxLayout, QVBoxLayout, QWidget

from .. import catalog, disk, looks, prefs, system
from ..common import DeviceHeader, ScreenPicture
from ..controls import DropButton, Label, Page, Row, Segments, Switch
from ..machine import size_text
from ..system import INTERFACE, G
from ..themecards import ThemeCards

# Pages worth recommending: icon and what one does there.
USUAL = {
    "display": ("display", "Brightness, night light, resolution, scale"), "sound": ("sound", "Volume levels, output, input"),
    "background": ("picture", "Pictures and colors for your desktop"), "installed-apps": ("apps", "Sort, search and uninstall"),
    "night-light": ("moon", "Warmer colors in the evening"), "power": ("power", "Sleep, battery, power mode"), "notifications": ("bell", "Alerts and do not disturb"),
    "storage": ("drive", "Free up space"), "wifi": ("wifi", "Networks around you"), "network": ("globe", "Wi-Fi, Ethernet, VPN"), "devices": ("bluetooth", "Add and manage devices"),
    "colors": ("palette", "Light and dark mode, accent color"), "themes": ("brush", "Ready looks, icons, mouse cursor"), "start": ("windows", "Pinned apps, layout"),
    "taskbar": ("taskbar", "Alignment, items, system icons"), "fonts": ("text", "Install and manage fonts"), "lockscreen": ("lock", "What the lock screen shows"),
    "mouse": ("mouse", "Pointer speed, buttons, scrolling"), "touchpad": ("touchpad", "Taps and scrolling"), "printers": ("printer", "Add and manage printers"),
    "default-apps": ("defaults", "Which app opens what"), "startup": ("startup", "Apps that start when you sign in"), "time": ("clock", "Clock, time zone"),
    "language": ("language", "Display language, formats"), "typing": ("keyboard", "Keyboards and key repeat"), "shortcuts": ("keyboard", "Key combinations"),
    "text-size": ("text", "Make text larger"), "multitasking": ("snap", "Snap windows, desktops"), "vpn": ("vpn", "Private networks"),
    "volume-mixer": ("mixer", "Volume of each app"), "about": ("info", "Device specifications"), "remote-desktop": ("remote", "Connect to this PC from elsewhere"),
    "firewall": ("shield", "Block unwanted connections"), "update": ("update", "Check for updates"),
}
FIRST = ["display", "sound", "background", "installed-apps"]


def _recent_file():
    return os.path.join(os.path.dirname(prefs.FILE), "recent.json")


def recent():
    """Pages opened lately, the latest first."""
    try:
        with open(_recent_file(), encoding="utf-8") as f:
            return [p for p in json.load(f) if p in USUAL]
    except (OSError, ValueError, TypeError):
        return []


def remember(page):
    if page not in USUAL:
        return
    pages = ([page] + [p for p in recent() if p != page])[:8]
    try:
        os.makedirs(os.path.dirname(_recent_file()), exist_ok=True)
        with open(_recent_file(), "w", encoding="utf-8") as f:
            json.dump(pages, f)
    except OSError:
        pass


class Visits(QObject):
    """Notes which pages are shown, for the recommendations."""

    def eventFilter(self, w, e):
        if e.type() == QEvent.Show and isinstance(w, Page) and w.id:
            remember(w.id)
        return False


class Card(QWidget):
    """A card of Home: a title, what belongs to it, and lines below."""

    def __init__(self, title, control=None):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(1, 1, 1, 1)
        self.lay.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(15, 12, 12, 8)
        head.addWidget(Label(title, 14, weight=QFont.DemiBold), 1)
        if control:
            head.addWidget(control)
        self.lay.addLayout(head)

    def add(self, widget):
        self.lay.addWidget(widget)
        return widget

    def row(self, icon, title, text="", control=None, link=""):
        r = Row(icon, title, text, control, link=link, inside=True)
        r.lay.setContentsMargins(52 if icon else 16, 8, 42 if link else 12, 8)
        return self.add(r)

    def paintEvent(self, _):
        from PyQt5.QtGui import QPainter

        from ..theme import T
        from ..widgets import rounded
        rounded(QPainter(self), self.rect(), 7, T.card, T.card_border)


class Columns(QWidget):
    """Two columns of cards side by side, or one below the other when narrow."""
    WIDE = 700

    def __init__(self):
        super().__init__()
        self.box = QBoxLayout(QBoxLayout.TopToBottom, self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(8)
        self.sides = []
        for _ in range(2):
            side = QVBoxLayout()
            side.setSpacing(8)
            holder = QVBoxLayout()
            holder.addLayout(side)
            holder.addStretch(1)
            self.box.addLayout(holder, 1)
            self.sides.append(side)

    def resizeEvent(self, e):
        way = QBoxLayout.LeftToRight if self.width() >= self.WIDE else QBoxLayout.TopToBottom
        if way != self.box.direction():
            self.box.setDirection(way)


class Home(Page):
    def build(self):
        app = QApplication.instance()
        self.visits = Visits(self)
        app.installEventFilter(self.visits)
        self.add(DeviceHeader(self))
        cols = self.add(Columns())
        left, right = cols.sides

        self.wanted = Card("Recommended settings")
        left.addWidget(self.wanted)
        self.shown = []

        from ..bt import B
        self.bt = Switch()
        self.bt.clicked.connect(B.power)
        self.bt.setAccessibleName("Bluetooth")
        self.bt_card = Card("Bluetooth devices", self.bt)
        left.addWidget(self.bt_card)
        self.bt_lines = self.bt_card.add(QWidget())
        QVBoxLayout(self.bt_lines).setContentsMargins(0, 0, 0, 0)
        self.bt_lines.layout().setSpacing(0)
        B.changed.connect(self.devices)
        B.start()
        self.devices()

        self.disk_card = Card("Storage")
        left.addWidget(self.disk_card)
        self.disk_row = self.disk_card.row("drive", "This PC", "Looking", link="page")
        self.disk_row.clicked.connect(lambda: self.win.go("storage"))
        self.usage = Segments()
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(16, 4, 16, 14)
        lay.addWidget(self.usage)
        self.disk_card.add(box)

        look = Card("Personalize your device")
        right.addWidget(look)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(16, 2, 16, 14)
        lay.setSpacing(12)
        lay.addWidget(ScreenPicture(236, 146, desktop=True), 0, Qt.AlignHCenter)
        self.themes = ThemeCards(most=6, size=(112, 98))
        lay.addWidget(self.themes)
        look.add(inner)
        mode = DropButton([(False, "Light"), (True, "Dark")])
        look.row("brush", "Color mode", "", mode)
        self.bind(G(INTERFACE), "color-scheme", lambda v: mode.set_value(v == "prefer-dark"), mode)
        mode.chosen.connect(looks.set_dark)
        r = look.row("palette", "Browse more themes", "Backgrounds, colors, icons", link="page")
        r.clicked.connect(lambda: self.win.go("themes"))

        self.glance = Card("Sound and network")
        right.addWidget(self.glance)
        from .. import net
        from ..audio import A
        from .sound import Volume
        self.net_row = self.glance.row("wifi", "Network", "", link="page")
        self.net_row.clicked.connect(lambda: self.win.go("network"))
        net.N.changed.connect(self.network)
        net.N.start()
        self.network()
        self.volume = Volume("Volume", icon="", inside=True)
        self.volume.lay.setContentsMargins(16, 8, 8, 8)
        self.glance.add(self.volume)
        r = self.glance.row("sound", "Sound settings", "", link="page")
        r.clicked.connect(lambda: self.win.go("sound"))
        A.changed.connect(self.sound)
        self.listening = False

    def recommend(self):
        pages = list(dict.fromkeys(recent()[:4] + FIRST))[:4]
        if pages == self.shown:
            return
        self.shown = pages
        for r in getattr(self, "rec_rows", []):
            r.hide()
            r.setParent(None)
            r.deleteLater()
        self.rec_rows = []
        for p in pages:
            icon, text = USUAL[p]
            r = self.wanted.row(icon, catalog.title(p), text, link="page")
            r.clicked.connect(lambda p=p: self.win.go(p))
            self.rec_rows.append(r)

    def devices(self):
        from ..bt import B
        self.bt_card.setVisible(B.there)
        if not B.there:
            return
        self.bt.setChecked(B.on)
        mine = [d for d in B.devices() if d.paired] if B.on else []
        now = [(d.path, d.name, d.connected, d.battery) for d in mine] + [B.on]
        if now == getattr(self, "seen", None):
            return
        self.seen = now
        lay = self.bt_lines.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for d in mine[:3]:
            state = "Connected" if d.connected else "Not connected"
            lay.addWidget(Row(d.icon, d.name, state + (f", battery {d.battery}%" if d.battery is not None else ""), inside=True))
        more = Row("add", "View all devices" if mine else "Add device", "", link="page", inside=True)
        more.clicked.connect(lambda: self.win.go("devices"))
        lay.addWidget(more)

    def network(self):
        from .. import net
        name, state = net.N.summary()
        self.net_row.set_title(name)
        self.net_row.set_text(state)
        self.net_row.set_icon("ethernet" if name == "Ethernet" else "wifi")

    def sound(self):
        from ..audio import A
        self.volume.show_node(A.output)
        self.volume.set_text(A.output.title if A.output else "No output device" if A.ready else "Looking for devices")

    def storage(self):
        def got(value, error):
            if error:
                self.disk_row.set_text("The disk could not be read")
                return
            total, used, free = value
            self.disk_row.set_text(f"{size_text(used)} used of {size_text(total)}, {size_text(free)} free")
            self.usage.set_parts([(used / total if total else 0, QColor("#E0483E" if free < total * .05 else "#0F8BDE"))])
        system.work(disk.space, got)

    def opened(self):
        from ..audio import A
        self.recommend()
        self.themes.load()
        self.storage()
        if not self.listening:
            self.listening = True
            A.open()
        self.sound()

    def closed(self):
        from ..audio import A
        if self.listening:
            self.listening = False
            A.close()


class System(Page):
    def build(self):
        self.add(DeviceHeader(self))
        self.link("display", "Display", "Monitors, brightness, night light, display profile", "display")
        self.link("sound", "Sound", "Volume levels, output, input, sound devices", "sound")
        self.link("bell", "Notifications", "Alerts from apps and system, do not disturb", "notifications")
        self.link("moon", "Focus", "Reduce distractions, do not disturb", "focus")
        self.link("power", "Power & battery", "Sleep, battery usage, power mode", "power")
        self.link("drive", "Storage", "Storage space, drives, cleanup", "storage")
        self.link("wifi", "Nearby sharing", "Share files and media with other devices", "sharing")
        self.link("windows", "Multitasking", "Snap windows, desktops, task switching", "multitasking")
        self.link("chip", "For developers", "Remote access over SSH and other settings for developers", "developers")
        self.link("sliders", "Troubleshoot", "What went wrong, and what can be restarted", "troubleshoot")
        self.link("history", "Recovery", "Advanced startup, snapshots, system kernels", "recovery")
        self.link("remote", "Remote Desktop", "Remote Desktop users, connection permissions", "remote-desktop")
        self.link("clipboard", "Clipboard", "Copy and paste history, clear", "clipboard")
        self.link("info", "About", "Device specifications, rename PC, system specifications", "about")
