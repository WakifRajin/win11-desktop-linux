"""Bluetooth & devices > Pen & touch: drawing tablets, their pens and buttons, and touchscreens.

GNOME keeps these per device, at paths that carry its maker's and its own number, so the schemas are opened here for
what is connected. A pen with a serial number of its own has its own settings, which the pen tells when it touches the
test area.
"""
import re

from PyQt5.QtCore import QEvent, Qt, pyqtSignal
from PyQt5.QtGui import QPainter
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import displays, inputs, system
from ..controls import GAP, DropButton, InfoBar, Page, Slider, clear_layout
from ..theme import T
from ..widgets import PushButton, rounded
from .shortcuts import capture

BASE = "org.gnome.desktop.peripherals."
ROOT = "/org/gnome/desktop/peripherals/"
# The seven curves of GNOME's “pressure feel” slider, from soft to firm.
CURVES = ([0, 75, 25, 100], [0, 50, 50, 100], [0, 25, 75, 100], [0, 0, 100, 100], [25, 0, 100, 75], [50, 0, 100, 50], [75, 0, 100, 25])
FEEL = ("Softest", "Softer", "Soft", "Normal", "Firm", "Firmer", "Firmest")
BUTTON = {"default": "As usual", "middle": "Middle click", "right": "Right-click", "back": "Back", "forward": "Forward",
          "switch-monitor": "Move the pen to the next screen", "keybinding": "Keyboard shortcut"}
PAD = {"none": "Nothing", "help": "Show what the buttons do", "switch-monitor": "Move the pen to the next screen", "keybinding": "Keyboard shortcut"}
STYLUS = (("button-action", "button-keybinding", "Lower button on the pen"), ("secondary-button-action", "secondary-button-keybinding", "Upper button on the pen"),
          ("tertiary-button-action", "tertiary-button-keybinding", "Third button, on pens that have one"))


def push(text, fn):
    b = PushButton(text)
    b.clicked.connect(lambda: fn())
    return b


def allowed(schema, key):
    """The values this GNOME knows for a choice."""
    if not schema.has(key):
        return []
    kind, values = schema.s.get_property("settings-schema").get_key(key).get_range().unpack()
    return list(values) if kind == "enum" else []


def monitor_key(value):
    return "\x1f".join(value)


class TestArea(QWidget):
    """Draws where the pen touches, thicker the harder, and tells which pen it was."""
    pen = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(120)
        self.setAccessibleName("Test your pen")
        self.points, self.pressure = [], None
        T.changed.connect(self.update)

    def tabletEvent(self, e):
        e.accept()          # or a mouse click is made up from it as well
        if e.type() == QEvent.TabletRelease:
            self.points.append(None)
            return
        self.pressure = e.pressure()
        if e.pressure() > 0:
            self.points = (self.points + [(e.posF(), e.pressure())])[-600:]
        self.pen.emit(int(e.uniqueId()))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rounded(p, self.rect(), 4, T.control, T.card_border)
        p.setFont(T.font(12))
        p.setPen(T.text2)
        p.drawText(self.rect().adjusted(10, 6, -10, -6), Qt.AlignLeft | Qt.AlignTop,
                   "Draw here with your pen" if self.pressure is None else f"Pressure {round(self.pressure * 100)}%")
        last = None
        for point in self.points:
            if point and last:
                pen = p.pen()
                pen.setColor(T.accent)
                pen.setWidthF(1 + 8 * point[1])
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.drawLine(last[0], point[0])
            last = point


class Pen(Page):
    def build(self):
        holder = QWidget()
        self.parts = QVBoxLayout(holder)
        self.parts.setContentsMargins(0, 0, 0, 0)
        self.parts.setSpacing(GAP)
        self.add(holder)
        self.shown, self.schemas, self.serials, self.monitors, self.outputs = None, [], [], [], []
        self.test = None

    def schema(self, name, path):
        """A settings object of its own: it and what listens to it go when the page is made again."""
        s = system.Schema(BASE + name, path)
        self.schemas.append(s)
        return s

    def opened(self):
        found = inputs.devices()
        tablets, screens = inputs.tablets(found), inputs.touchscreens(found)
        now = [(t.vendor, t.product, t.buttons, t.name) for t in tablets], screens
        if now != self.shown:
            self.shown, self.tablets, self.screens = now, tablets, screens
            self.fill()
        if tablets:
            system.run(["dconf", "list", ROOT + "stylus/"], self.have_serials)
        if tablets or screens:
            system.call(system.SESSION, displays.NAME, displays.PATH, displays.IFACE, "GetCurrentState", None, self.have_monitors)

    def fill(self):
        clear_layout(self.parts)
        self.schemas, self.outputs, self.test = [], [], None
        self.into = self.parts
        try:
            if not self.tablets and not self.screens:
                self.add(InfoBar("No drawing tablet, pen or touchscreen is connected to this PC. Connect one to see its settings here."))
                return
            for t in self.tablets:
                self.tablet(t)
            if self.tablets:
                self.pens()
            if self.screens:
                self.section("Touch")
                for name, vendor, product in self.screens:
                    s = self.schema("touchscreen", f"{ROOT}touchscreens/{vendor}:{product}/")
                    self.output("display", "Screen that this touchscreen belongs to", name, s)
        finally:
            self.into = self.col
        self.show_monitors()

    # -- the tablet
    def tablet(self, t):
        s = self.schema("tablet", f"{ROOT}tablets/{t.vendor}:{t.product}/")
        self.section(t.name)
        self.choice("brush", "Pen movement", "“Matches the screen”: each place on the tablet is one place on the screen", s, "mapping",
                    [("absolute", "Matches the screen"), ("relative", "Moves like a mouse")])
        if not t.screen:
            self.output("display", "Screen that the pen draws on", "", s)
            self.switch("rotate", "Left-handed use", "Turn the tablet around", s, "left-handed")
            self.switch("scale", "Keep the screen’s proportions", "A part of the tablet may stay unused", s, "keep-aspect")
        if s.has("area"):
            self.edges(s)
        if t.buttons:
            self.pad(t)

    def edges(self, s):
        """Calibration is kept as the parts of the four edges that are not used, each a share of the whole."""
        e = self.expander("resolution", "Active area and calibration", "Leave out parts at the edges, so that the pen lands where you point")
        for n, side in enumerate(("Left", "Right", "Top", "Bottom")):
            w = Slider(0, 25, 0, 1, lambda v: f"{v:.0f}%")

            def put(v, n=n):
                area = list(s.get("area"))
                area[n] = v / 100
                s.set("area", area)
            self.bind(s, "area", lambda v, w=w, n=n: w.set_value(round(v[n] * 100)), w)
            w.moved.connect(put)
            e.row(f"{side} edge", "", w)
        e.row("Use the whole tablet", "", self.held(push("Reset", lambda: s.reset("area")), s, "area"))

    def pad(self, t):
        e = self.expander("apps", "Buttons on the tablet", f"{t.buttons} button{'s' * (t.buttons != 1)}")
        for n in range(min(t.buttons, 26)):
            s = self.schema("tablet.pad-button", f"{ROOT}tablets/{t.vendor}:{t.product}/button{chr(65 + n)}/")
            self.action(e, f"Button {n + 1}", s, "action", "keybinding", PAD)

    def action(self, into, title, s, key, keys_key, words):
        """A choice of what a button does; a keyboard shortcut is pressed once to set it."""
        values = [v for v in allowed(s, key) if v != "keybinding" or s.has(keys_key)]
        if not values:
            return
        d = DropButton([(v, words.get(v, v.replace("-", " ").capitalize())) for v in values])
        change = push("Set keys", lambda: self.set_keys(s, keys_key, title))
        self.held(d, s, key)
        self.held(change, s, keys_key)
        r = into.row(title, "", [d, change] if "keybinding" in values else d)

        def show(_=None):
            now = s.get(key)
            d.set_value(now)
            change.setVisible(now == "keybinding")
            r.set_text((s.get(keys_key) or "No keys set yet") if now == "keybinding" else "")
        d.chosen.connect(lambda v: (s.set(key, v), v == "keybinding" and not s.get(keys_key) and self.set_keys(s, keys_key, title)))
        s.changed.connect(show)
        show()

    def set_keys(self, s, key, title):
        accel = capture(self.win, None, title, s.get(key, ""))
        if accel:
            s.set(key, accel)

    # -- the pens
    def pens(self):
        self.section("Pen")
        area = self.expander("brush", "Test your pen", "Some pens keep their own settings: touch this area with the pen to see them", open_=True)
        self.test = TestArea()
        self.test.pen.connect(self.found_pen)
        hold = QWidget()
        lay = QVBoxLayout(hold)
        lay.setContentsMargins(52, 10, 16, 12)
        lay.addWidget(self.test)
        area.add(hold)
        self.stylus_at = self.into.count()
        self.pen_cards = set()
        for serial in self.serials:
            self.stylus(f"{serial:x}", f"Pen {serial:x}")
        for t in self.tablets:
            self.stylus(f"default-{t.vendor}:{t.product}", f"Pen of {t.name}")

    def stylus(self, folder, title):
        if folder in self.pen_cards:
            return
        self.pen_cards.add(folder)
        s = self.schema("tablet.stylus", f"{ROOT}stylus/{folder}/")
        if not s:
            return
        e = self.expander("brush", title, "Pressure and buttons", open_=True)
        for key, name in (("pressure-curve", "Tip pressure"), ("eraser-pressure-curve", "Eraser pressure")):
            if s.has(key):
                self.pressure(e, s, key, name)
        for key, keys_key, name in STYLUS:
            self.action(e, name, s, key, keys_key, BUTTON)
        return e

    def pressure(self, into, s, key, title):
        w = Slider(1, 7, 4, 1, lambda v: FEEL[int(round(v)) - 1])

        def show(v):
            near = min(range(7), key=lambda i: sum((a - b) ** 2 for a, b in zip(CURVES[i], v)))
            w.set_value(near + 1)
        self.bind(s, key, show, w)
        w.moved.connect(lambda v: s.set(key, CURVES[int(round(v)) - 1]))
        into.row(title, "Soft needs only a light touch; firm needs more force", w)

    def have_serials(self, text, error):
        found = [int(m, 16) for m in re.findall(r"^([0-9a-f]+)/$", text or "", re.M)]
        for serial in found:
            self.found_pen(serial)

    def found_pen(self, serial):
        if serial <= 0 or serial in self.serials or not self.test:
            return
        self.serials.append(serial)
        self.into = self.parts
        try:
            card = self.stylus(f"{serial:x}", f"Pen {serial:x}")
        finally:
            self.into = self.col
        if card:            # a pen's own settings count before those for any pen of the tablet
            self.parts.removeWidget(card)
            self.parts.insertWidget(self.stylus_at, card)

    # -- which screen
    def output(self, icon, title, text, s):
        if not s.has("output"):
            return
        d = DropButton([("", "Automatic")], "", most=320)
        d.chosen.connect(lambda v: s.set("output", v.split("\x1f") if v else ["", "", ""]))
        self.row(icon, title, text, d)
        self.outputs.append((self.held(d, s, "output"), s))
        s.changed.connect(lambda k: k == "output" and self.show_monitors())

    def have_monitors(self, value, error):
        if value:
            self.monitors = displays.State(value).monitors
            self.show_monitors()

    def show_monitors(self):
        names = [m.name for m in self.monitors]
        choices = [("", "Automatic")] + [(monitor_key((m.vendor, m.product, m.serial)), f"{m.name} ({m.connector})" if names.count(m.name) > 1 else m.name)
                                         for m in self.monitors]
        for d, s in self.outputs:
            value = s.get("output", ["", "", ""])
            now = monitor_key(value) if any(value) else ""
            d.set_choices(choices if now in [c for c, _ in choices] else choices + [(now, "A screen that is not connected")], now)
