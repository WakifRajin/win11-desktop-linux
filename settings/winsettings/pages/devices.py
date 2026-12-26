"""Bluetooth & devices: pairing, mouse, touchpad, and what happens with new drives."""
import re

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QFont, QFontMetrics, QPainter, QPixmap
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import machine, system
from ..bt import B
from ..controls import DropButton, InfoBar, Label, Page, Row, Scroll, Slider, Spinner, Switch, ask_text
from ..icons import glyph
from ..system import MOUSE, TOUCHPAD, G
from ..theme import T
from ..widgets import FlatButton, FluentDialog, FluentMenu, PushButton, message, rounded

MEDIA = "org.gnome.desktop.media-handling"
TABLET = "org.gnome.desktop.peripherals.tablet"
TABLET_PATH = "/org/gnome/desktop/peripherals/tablets/{}:{}/"


def parse_tablets(text):
    """[(name, vendor, product)] of the drawing tablets in the kernel's list of input devices."""
    out = {}
    for block in text.split("\n\n"):
        name = re.search(r'N: Name="(.*)"', block)
        ids = re.search(r"Vendor=(\w+) Product=(\w+)", block)
        if not name or not ids or re.search("touchpad|trackpad|tablet mode|touchscreen", name.group(1), re.I):
            continue
        if re.search(r"wacom|huion|xp-?pen|ugee|gaomon|\btablet\b|\bpen\b", name.group(1), re.I):
            out.setdefault(ids.groups(), re.sub(r" (Pen|Pad|Finger|Stylus)$", "", name.group(1)))
    return [(name, *ids) for ids, name in out.items()]


def device_tile(icon, on):
    """The picture of a paired device: its glyph on a square, tinted while it is connected."""
    def draw(size, dpr):
        size = 32
        pm = QPixmap(round(size * dpr), round(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        rounded(p, QRectF(0, 0, size, size), 6, T.accent if on else T.control)
        p.drawPixmap(8, 8, glyph(icon, 16, T.on_accent if on else T.text, dpr, True))
        p.end()
        return pm
    return draw


class Battery(QWidget):
    """A small cell filled as far as the battery is, with the number."""

    def __init__(self):
        super().__init__()
        self.level = None
        self.setFixedSize(QFontMetrics(T.font(12)).horizontalAdvance("100%") + 30, 20)
        T.changed.connect(self.update)

    def set_level(self, level):
        self.level = level
        self.setVisible(level is not None)
        self.setAccessibleName("" if level is None else f"Battery {level}%")
        self.update()

    def paintEvent(self, _):
        if self.level is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rounded(p, QRectF(.5, 5.5, 20, 9), 2.5, None, T.text2)
        rounded(p, QRectF(21.5, 8, 2, 4), 1, T.text2)
        rounded(p, QRectF(2.5, 7.5, max(1.5, 16 * self.level / 100), 5), 1, T.danger if self.level <= 15 else T.text)
        p.setFont(T.font(12))
        p.setPen(T.text2)
        p.drawText(self.rect(), Qt.AlignRight | Qt.AlignVCenter, f"{self.level}%")


class Devices(Page):
    def build(self):
        self.none = self.add(InfoBar("This PC has no Bluetooth, or its adapter is turned off by a hardware switch.", "info"))
        self.none.hide()
        self.sw = Switch()
        self.sw.clicked.connect(lambda v: B.power(v, lambda _, e: self.win.complain(e, "Bluetooth could not be switched.")))
        self.power = self.row("bluetooth", "Bluetooth", "", self.sw)
        self.add_row = self.row("add", "Add device", "Pair headphones, a mouse, a keyboard, a phone or another device", self._add_button())
        self.title = self.section("Devices")
        self.rows = {}
        self.spot = self.add(Label("", 12, "text2"))
        self.section("More")
        have = machine.input_devices()
        self.link("printer", "Printers & scanners", "Add printers, see what is printing", "printers")
        self.link("mouse", "Mouse", "Buttons, mouse pointer speed, scrolling", "mouse")
        if have["touchpad"]:
            self.link("touchpad", "Touchpad", "Taps, gestures, scrolling", "touchpad")
        self.link("keyboard", "Typing", "Keyboards, repeat rate", "typing")
        self.link("play_disc", "AutoPlay", "What happens when you connect a drive", "autoplay")
        self.pen(parse_tablets(machine.read("/proc/bus/input/devices")))
        B.changed.connect(self.sync)
        B.start()
        self.sync()

    def pen(self, tablets):
        """The settings of each drawing tablet; the system keeps the buttons and the calibration."""
        for name, vendor, product in tablets:
            s = G(TABLET, TABLET_PATH.format(vendor, product))
            e = self.expander("brush", "Pen & tablet", name, open_=False)
            self.switch("", "Left-handed use", "Turn the tablet around", s, "left-handed", into=e)
            self.choice("", "Pen movement", "", s, "mapping", [("absolute", "Matches the screen"), ("relative", "Moves like a mouse")], into=e)
            self.switch("", "Keep the screen’s proportions", "A part of the tablet may stay unused", s, "keep-aspect", into=e)
        if system.has("gnome-control-center"):
            self.link("brush", "Tablet buttons and calibration" if tablets else "Pen & tablet",
                      "" if tablets else "Drawing tablets", lambda: system.gnome_panel("wacom"))

    def _add_button(self):
        b = PushButton("Add device", True)
        b.clicked.connect(self.add_device)
        return b

    def sync(self):
        there = B.there
        self.none.setVisible(not there and B.tree.ready)
        self.sw.setChecked(B.on)
        for w in (self.power, self.add_row):
            w.setVisible(there)
        self.power.set_text(f"Discoverable as “{B.adapter.get('Alias', machine.host())}”" if B.on and B.adapter.get("Discoverable") else "Turned on" if B.on else "Turned off")
        self.add_row.setEnabled(B.on)
        mine = [d for d in B.devices() if d.paired] if B.on else []
        self.title.setVisible(bool(mine))
        self.spot.hide()
        have = {d.path: d for d in mine}
        for gone in set(self.rows) - set(have):
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for path, d in have.items():
            r = self.rows.get(path)
            if not r:
                more = FlatButton("more", "", "More options", mono=True, pad=8)
                r = Row("", d.name, "", more, picture=device_tile(d.icon, d.connected))
                r.battery = Battery()
                r.lay.insertWidget(r.lay.count() - 1, r.battery)
                r.go = PushButton("Connect")
                r.lay.insertWidget(r.lay.count() - 1, r.go)
                r.go.clicked.connect(lambda _, p=path: self.toggle(p))
                more.attach_menu(lambda p=path: self.menu(p))
                self.col.insertWidget(self.col.indexOf(self.spot), r)
                self.rows[path] = r
                r.busy = ""
            r.d = d
            r.set_title(d.name)
            r.set_text(r.busy or ("Connected" if d.connected else "Not connected"))
            r.battery.set_level(d.battery if d.connected else None)
            r.picture = device_tile(d.icon, d.connected)
            r.update()
            r.go.setText("Disconnect" if d.connected else "Connect")
            r.go.updateGeometry()
            r.go.setEnabled(not r.busy)

    def toggle(self, path):
        r = self.rows[path]
        r.busy = "Disconnecting" if r.d.connected else "Connecting"

        def done(e):
            if path in self.rows:
                self.rows[path].busy = ""
                self.sync()
            self.win.complain(e and Exception("Make sure the device is turned on and near this PC."), "That did not work. Try connecting your device again.")
        (B.disconnect_from if r.d.connected else B.connect_to)(r.d, done)
        self.sync()

    def menu(self, path):
        m = FluentMenu(self)
        m.item("Remove device", lambda: self.remove(path), icon="delete")
        return m

    def remove(self, path):
        d = self.rows[path].d
        if self.win.ask("Remove device", f"“{d.name}” will have to be paired again before you can use it.", yes="Remove"):
            B.remove(d, lambda e: self.win.complain(e, "The device was not removed."))

    def add_device(self):
        AddDevice(self.win).run()
        self.sync()


class AddDevice(FluentDialog):
    """Looks for devices and pairs the chosen one."""

    def __init__(self, win):
        super().__init__("Add a device", win, width=460)
        self.text("Make sure your device is turned on and discoverable. Select a device below to connect.")
        self.area = Scroll()
        self.area.setFixedHeight(300)
        self.sheet = QWidget(objectName="sheet")
        self.list = QVBoxLayout(self.sheet)
        self.list.setContentsMargins(0, 0, 12, 0)
        self.list.setSpacing(4)
        self.look = Row("bluetooth", "Looking for devices", "", Spinner(18))
        self.list.addWidget(self.look)
        self.list.addStretch(1)
        self.area.setWidget(self.sheet)
        self.body.addWidget(self.area)
        self.status = self.text("", weight=QFont.DemiBold)
        self.end = self.button("Cancel")
        self.rows, self.busy = {}, False
        B.changed.connect(self.sync)
        B.question.connect(self.asked)
        B.visible(True)
        B.discover(True)
        self.sync()

    def finish(self, value):
        for signal, slot in ((B.changed, self.sync), (B.question, self.asked)):
            try:
                signal.disconnect(slot)
            except TypeError:
                pass
        B.discover(False)
        B.visible(False)
        super().finish(value)

    def sync(self):
        for d in B.devices():
            if d.paired or not d.named or d.path in self.rows:
                continue
            r = Row(d.icon, d.name, "", link="page")
            r.clicked.connect(lambda d=d: self.pair(d))
            self.list.insertWidget(self.list.count() - 2, r)
            self.rows[d.path] = r

    def pair(self, d):
        if self.busy:
            return
        self.busy = True
        self.rows[d.path].set_text("Connecting")

        def done(e):
            self.busy = False
            if e:
                self.rows[d.path].set_text("Try connecting your device again." if str(e) else "Cancelled")
                self.status.setText("")
                return
            self.status.setText(f"Your device is ready to go: {d.name}")
            self.end.setText("Done")
            self.rows[d.path].set_text("Connected")
        B.pair(d, done)

    def asked(self, kind, code, answer):
        if kind == "over":
            self.status.setText("")
        elif kind == "show":
            self.status.setText(f"Type this code on the device: {code}")
        elif kind == "same":
            answer(True if message(self, "Compare the code", f"Does the device show {code}?", "question", (("Yes", True, True), ("No", False, False))) else None)
        else:
            answer(ask_text(self, "Enter the code", "Type the code that the device shows or that is in its manual.", ok="Connect"))


class Mouse(Page):
    def build(self):
        s = G(MOUSE)
        self.choice("mouse", "Primary mouse button", "", s, "left-handed", [(False, "Left"), (True, "Right")])
        self.speed(s)
        self.accel(s)
        self.section("Scrolling")
        self.choice("rate", "Scrolling direction", "", s, "natural-scroll", [(False, "Down motion scrolls down"), (True, "Down motion scrolls up")])
        self.section("More")
        self.slider("clock", "Double-click speed", "The longest time between the two clicks, in milliseconds", s, "double-click", 100, 1000, 50, live=False)
        self.switch("mouse", "Press both buttons for a middle click", "", s, "middle-click-emulation")
        self.link("cursor", "Mouse pointer", "Pointer size, find the pointer", "pointer")
        self.link("access", "Mouse keys and clicking", "Move the pointer with the numeric keypad", "a11y-mouse")

    def speed(self, s, title="Mouse pointer speed"):
        """Windows counts from 1 to 20, the desktop from -1 to 1."""
        w = Slider(1, 20, 10)
        self.bind(s, "speed", lambda v: w.set_value(round((v + 1) / 2 * 19) + 1))
        w.moved.connect(lambda v: s.set("speed", (v - 1) / 19 * 2 - 1))
        return self.row("cursor", title, "", w)

    def accel(self, s):
        d = DropButton([("default", "On"), ("flat", "Off")])
        if s.has("accel-profile"):
            self.bind(s, "accel-profile", lambda v: d.set_value("flat" if v == "flat" else "default"))
            d.chosen.connect(lambda v: s.set("accel-profile", v))
            self.row("speed", "Enhance pointer precision", "The pointer moves further when the mouse moves faster", d)


class Touchpad(Mouse):
    def build(self):
        s = G(TOUCHPAD)
        self.switch("touchpad", "Touchpad", "", s, "send-events", on="enabled", off="disabled")
        self.section("Gestures & interaction")
        self.speed(s, "Cursor speed")
        taps = self.expander("touchpad", "Taps", "Tap with one or more fingers instead of pressing", self.switch_for(s, "tap-to-click"), open_=True)
        self.switch("", "Tap twice and drag to select or move", "", s, "tap-and-drag", into=taps)
        self.choice("", "Pressing the touchpad", "", s, "click-method",
                    [("default", "Chosen by the device"), ("fingers", "Two fingers to right-click"), ("areas", "Lower right corner to right-click")], into=taps)
        scroll = self.expander("sliders", "Scroll & zoom", "Two-finger scrolling, direction", open_=True)
        self.switch("", "Drag two fingers to scroll", "", s, "two-finger-scrolling-enabled", into=scroll)
        self.switch("", "Scroll at the right edge", "", s, "edge-scrolling-enabled", into=scroll)
        self.choice("", "Scrolling direction", "", s, "natural-scroll", [(False, "Down motion scrolls down"), (True, "Down motion scrolls up")], into=scroll)
        self.switch("keyboard", "Ignore the touchpad while typing", "", s, "disable-while-typing")


class AutoPlay(Page):
    def build(self):
        s = G(MEDIA)
        self.switch("play_disc", "Use AutoPlay for all media and devices", "Ask what to do, or do what you have chosen", s, "autorun-never", on=False, off=True)
        self.section("When you connect a drive")
        self.switch("drive", "Make drives ready to use", "Connect drives and discs without asking", s, "automount")
        self.switch("folder", "Open a window for new drives", "", s, "automount-open")
        self.link("defaults", "Choices for music, photos and discs", "Open removable media settings of GNOME", lambda: system.gnome_panel("applications"))

