"""Bluetooth & devices > Cameras."""
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import machine, system, v4l
from ..controls import DropButton, Expander, InfoBar, Page, Row, Slider, Switch, clear_layout
from ..widgets import PushButton

APPS = ("snapshot", "gnome-snapshot", "cheese")
NICE = {"Aperture Priority Mode": "Automatic", "Auto Mode": "Automatic", "Manual Mode": "Manual", "Shutter Priority Mode": "Shutter priority"}


class Cameras(Page):
    def build(self):
        self.seen, self.cameras, self.cards = None, [], {}
        self.section("Connected cameras")
        holder = QWidget()
        self.box = QVBoxLayout(holder)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(4)
        self.add(holder)
        self.waiting = self.row("camera", "Looking for cameras")
        self.kept = self.note("The camera itself keeps these settings until it is unplugged or the PC restarts.")
        self.kept.hide()
        self.section("Related settings")
        app = next((a for a in APPS if system.has(a)), None)
        if app:
            self.link("video", "Open camera app", "Try the camera", lambda: system.start([app]))
        self.link("lock", "Camera privacy settings", "Which apps can use the camera", "camera")
        self.timer = QTimer(self, interval=2000, timeout=self.check)

    def opened(self):
        self.seen = None
        self.check()
        self.timer.start()

    def closed(self):
        self.timer.stop()

    def check(self):
        now = v4l.names()
        if now != self.seen:
            self.seen = now
            self.load()

    def load(self):
        system.work(v4l.cameras, self.have)

    def have(self, found, error):
        self.waiting.hide()
        self.cameras = found or []
        shape = [(c["node"], c["name"], c.get("error"), [x["id"] for x in c["controls"]]) for c in self.cameras]
        if shape != getattr(self, "shape", None):
            self.shape = shape
            was = {node for node, card in self.cards.items() if card.is_open}
            clear_layout(self.box)
            self.cards = {}
            for c in self.cameras:
                self.box.addWidget(self.card(c, c["node"] in was or len(self.cameras) == 1))
            if not self.cameras:
                self.box.addWidget(Row("camera", "No camera found", "Connect a camera. Some computers switch the built-in one off with a key."
                                       if machine.is_laptop() else "Connect a camera and it appears here."))
        self.kept.setVisible(any(c["controls"] for c in self.cameras))
        for c in self.cameras:
            self.update_card(c)

    def card(self, c, open_):
        card = Expander("camera", c["name"], c["connection"], open_=open_)
        card.widgets = {}
        if c.get("error"):
            card.row("This camera cannot be opened", c["error"])
        card.private = InfoBar()
        card.add(card.private)
        card.private.hide()
        card.row("Connection", c["connection"])
        if c["driver"]:
            card.row("Driver", c["driver"])
        card.row("Device", f"/dev/{c['node']}")
        if c["size"]:
            w, h = c["size"]
            card.row("Largest resolution", f"{w} × {h} ({w * h / 1e6:.1f} megapixels)")
        node = c["node"]
        usable = [x for x in c["controls"] if x["id"] != v4l.PRIVACY]
        for x in usable:
            card.widgets[x["id"]] = self.control(node, x)
            title, text = v4l.CONTROLS[x["id"]]
            card.row(title, text, card.widgets[x["id"]])
        if usable:
            b = PushButton("Reset")
            b.clicked.connect(lambda: self.change(lambda: v4l.reset(node)))
            card.row("Default settings", "Put the picture settings back", b)
        self.cards[node] = card
        return card

    def control(self, node, x):
        ident = x["id"]
        if x["kind"] == v4l.BOOLEAN:
            w = Switch(bool(x["value"]))
            w.clicked.connect(lambda v: self.change(lambda: v4l.put(node, [(ident, int(v))])))
        elif x["kind"] in (v4l.MENU, v4l.INTEGER_MENU):
            w = DropButton([(i, NICE.get(t, t)) for i, t in x["menu"]], x["value"])
            w.chosen.connect(lambda v: self.change(lambda: v4l.put(node, [(ident, v)])))
        else:
            w = Slider(x["min"], x["max"], x["value"], x["step"], width=220)
            w.chosen.connect(lambda v: self.change(lambda: v4l.put(node, [(ident, int(v))])))
        return w

    def update_card(self, c):
        card = self.cards.get(c["node"])
        if not card:
            return
        for x in c["controls"]:
            if x["id"] == v4l.PRIVACY:
                card.private.say("The camera’s privacy switch is on: it shows nothing." if x["value"] else "", "caution")
                continue
            w = card.widgets[x["id"]]
            if isinstance(w, Switch):
                w.setChecked(bool(x["value"]))
            else:
                w.set_value(x["value"])
            w.setEnabled(not x["flags"] & (v4l.INACTIVE | v4l.GRABBED | v4l.READ_ONLY))

    def change(self, job):
        def done(_, error):
            if error:
                self.win.complain(error, "The camera did not accept this setting.")
            self.load()         # one setting can switch others on or off
        system.work(job, done)
