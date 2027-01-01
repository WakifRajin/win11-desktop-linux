"""Bluetooth & devices: pairing and the paired devices, mouse, touchpad, and what happens with new drives."""
import os
import time

from gi.repository import Gio, GLib
from PyQt5.QtCore import QRectF, QSize, Qt
from PyQt5.QtGui import QFont, QFontMetrics, QPainter, QPixmap
from PyQt5.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from .. import bt, gestures, inputs, machine, system
from ..bt import B
from ..controls import DropButton, InfoBar, Label, Page, Row, Scroll, Slider, Spinner, Switch, ask_text
from ..forms import Facts
from ..icons import glyph
from ..system import MOUSE, TOUCHPAD, G
from ..theme import T
from ..widgets import FlatButton, FluentDialog, FluentMenu, PushButton, message, rounded

MEDIA = "org.gnome.desktop.media-handling"
TRACKBALL = "org.gnome.desktop.peripherals.trackball"
STICK = "org.gnome.desktop.peripherals.pointingstick"


def parse_tablets(text):
    """[(name, vendor, product)] of the drawing tablets in the kernel's list of input devices."""
    return [(t.name, t.vendor, t.product) for t in inputs.tablets(inputs.devices(text))]


def wayland_session():
    return os.environ.get("XDG_SESSION_TYPE") == "wayland"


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


def push(text, fn, accent=False):
    b = PushButton(text, accent)
    b.clicked.connect(lambda: fn())
    return b


class Devices(Page):
    def build(self):
        self.info = self.add(InfoBar())
        self.sw = Switch()
        self.sw.clicked.connect(lambda v: B.power(v, lambda _, e: self.failed(e, "Bluetooth could not be switched.")))
        self.power = self.row("bluetooth", "Bluetooth", "", self.sw)
        self.add_row = self.row("add", "Add device", "Pair headphones, a mouse, a keyboard, a phone or another device", push("Add device", self.add_device, True))

        self.more = self.expander("sliders", "More Bluetooth settings", "Let others find this PC, and its name")
        self.find = Switch()
        self.find.clicked.connect(lambda v: B.visible(v, lambda _, e: self.failed(e, "That could not be changed.")))
        self.find_row = self.more.row("Let other devices find this PC", "", self.find)
        self.name_row = self.more.row("Bluetooth name", "", push("Rename", self.rename_pc))
        if bt.receives_files():
            self.inner_link(self.more, "Received files", "Files that devices send to this PC are saved in Downloads", self.open_received)

        self.title = self.section("Devices")
        self.rows = {}
        self.spot = self.add(Label("", 12, "text2"))
        self.spot.hide()
        self.section("More")
        self.link("printer", "Printers & scanners", "Add printers, see what is printing", "printers")
        self.link("camera", "Cameras", "Connected cameras, picture settings", "cameras")
        self.link("mouse", "Mouse", "Buttons, mouse pointer speed, scrolling", "mouse")
        self.touchpad_row = self.link("touchpad", "Touchpad", "Taps, gestures, scrolling", "touchpad")
        self.pen_row = self.link("brush", "Pen & touch", "Drawing tablets, pens and touchscreens", "pen")
        self.link("keyboard", "Typing", "Keyboards, repeat rate", "typing")
        self.link("play_disc", "AutoPlay", "What happens when you connect a drive", "autoplay")
        self.link("plug", "USB", "Connected USB devices", "usb")
        self.look_for_hardware()
        B.changed.connect(self.sync)
        B.start()
        self.sync()

    def opened(self):
        self.look_for_hardware()
        self.sync()

    def look_for_hardware(self):
        """Rows for hardware that is not here are left out, as Windows does."""
        found = inputs.devices()
        self.touchpad_row.setVisible(bool(inputs.touchpads(found)))
        self.pen_row.setVisible(bool(inputs.tablets(found) or inputs.touchscreens(found)))

    def open_received(self):
        system.open_path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or os.path.expanduser("~/Downloads"))

    def failed(self, error, what):
        self.win.complain(error, what)
        self.sync()         # a switch goes back to what is true

    def sync(self):
        there, block = B.there, bt.radio_block()
        ready = B.tree.ready
        if not ready:
            self.info.say("")
        elif block == "hard":
            self.info.say("Bluetooth is switched off by a switch or key on this PC. Use it to turn Bluetooth on.", "caution")
        elif not there and block == "soft":
            self.info.say("Bluetooth is turned off. Turn it on to use your devices.")
        elif not there and block == "":
            self.info.say("The Bluetooth service is not running, so devices cannot be used.", "caution")
        elif not there:
            self.info.say("This PC has no Bluetooth adapter. Plug one in to use Bluetooth devices.")
        else:
            self.info.say("")
        usable = there or block == "soft"       # some adapters vanish while they are switched off
        self.sw.setChecked(B.on)
        self.sw.setEnabled(block != "hard")
        self.power.setVisible(usable)
        self.add_row.setVisible(there)
        self.more.setVisible(there and B.on)
        visible = B.on and bool(B.adapter.get("Discoverable"))
        name = B.adapter.get("Alias") or machine.host()
        self.power.set_text(f"Discoverable as “{name}”" if visible else "Turned on" if B.on else "Turned off")
        self.add_row.setEnabled(B.on)
        self.find.setChecked(visible)
        seconds = B.adapter.get("DiscoverableTimeout", 0)
        self.find_row.set_text("Devices can find this PC until you turn this off" if not seconds else
                               f"Turns off again by itself after {round(seconds / 60)} minutes" if seconds >= 90 else f"Turns off again by itself after {seconds} seconds")
        self.name_row.set_text(name)

        mine = [d for d in B.devices() if d.paired] if B.on else []
        self.title.setVisible(bool(mine))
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
        d = self.rows[path].d
        m = FluentMenu(self)
        m.item("Properties", lambda: self.properties(path), icon="info")
        m.item("Rename", lambda: self.rename(path), icon="rename")
        if d.takes_files and bt.can_send():
            m.item("Send files", lambda: bt.send_files(d), icon="copy")
        m.item("Remove device", lambda: self.remove(path), icon="delete")
        return m

    def properties(self, path):
        DeviceWindow(self, path).run()
        self.sync()

    def rename(self, path, parent=None):
        d = B.device(path)
        if not d:
            return
        name = ask_text(parent or self.win, "Rename device", f"The name of “{d.name}” on this PC.", value=d.name, ok="Rename", hint=d.own_name)
        if name and name.strip() and name.strip() != d.name:
            B.set_alias(d, name.strip(), lambda _, e: self.failed(e, "The device was not renamed."))

    def rename_pc(self):
        now = B.adapter.get("Alias") or machine.host()
        name = ask_text(self.win, "Bluetooth name", "Other devices see this PC under this name.", value=now, ok="Rename")
        if name and name.strip() and name.strip() != now:
            B.rename_adapter(name.strip(), lambda _, e: self.failed(e, "The name was not changed."))

    def remove(self, path):
        d = B.device(path)
        if d and self.win.ask("Remove device", f"“{d.name}” will have to be paired again before you can use it.", yes="Remove"):
            B.remove(d, lambda e: self.win.complain(e, "The device was not removed."))
            return True
        return False

    def add_device(self):
        AddDevice(self.win).run()
        self.sync()


class DeviceWindow(FluentDialog):
    """What is known about one paired device, and what can be set for it."""

    def __init__(self, page, path):
        d = B.device(path)
        super().__init__(d.name if d else "Device", page.win, width=560)
        self.page, self.path = page, path
        self.name = self.text("", 20, QFont.DemiBold)
        self.facts = Facts()
        self.facts.inside = False
        self.facts.layout().setContentsMargins(16, 12, 12, 14)
        self.body.addWidget(self.facts)
        line = QHBoxLayout()
        line.addWidget(Label("Connect automatically", wrap=True), 1)
        self.auto = Switch()
        self.auto.setAccessibleName("Connect automatically")
        self.auto.clicked.connect(self.set_auto)
        line.addWidget(self.auto)
        self.body.addLayout(line)
        self.text("The device may connect to this PC again without asking first.", 12, colour="text2")
        acts = QHBoxLayout()
        acts.addWidget(push("Rename", lambda: (self.page.rename(self.path, self), self.sync())))
        self.send = push("Send files", lambda: bt.send_files(B.device(self.path)))
        acts.addWidget(self.send)
        acts.addStretch(1)
        self.body.addLayout(acts)
        self.button("Remove device", fn=self.remove)
        self.button("Close", accent=True)
        B.changed.connect(self.sync)
        self.sync()

    def sync(self):
        d = B.device(self.path)
        if self.done_flag:
            return
        if not d:
            self.finish(None)
            return
        self.name.setText(d.name)
        pairs = [("Status", "Connected" if d.connected else "Not connected"), ("Kind", d.kind), ("Address", d.address)]
        if d.own_name and d.own_name != d.name:
            pairs.append(("Name of the device", d.own_name))
        if d.connected and d.battery is not None:
            pairs.append(("Battery", f"{d.battery}%"))
        self.facts.set_pairs(pairs)
        self.auto.setChecked(d.trusted)
        self.send.setVisible(d.takes_files and bt.can_send())

    def set_auto(self, on):
        d = B.device(self.path)
        if d:
            B.set_trusted(d, on, lambda _, e: (self.page.win.complain(e, "That could not be changed."), self.sync()))

    def remove(self):
        if self.page.remove(self.path):
            self.finish(None)

    def finish(self, value):
        try:
            B.changed.disconnect(self.sync)
        except TypeError:
            pass
        super().finish(value)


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
        self.was_visible = bool(B.adapter.get("Discoverable"))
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
        if self.busy:
            B.cancel_pairing()
        B.discover(False)
        if not self.was_visible:
            B.visible(False)
        super().finish(value)

    def sync(self):
        found = {d.path: d for d in B.devices() if d.named}
        for path, d in found.items():
            if d.paired or path in self.rows:
                continue
            r = Row(d.icon, d.name, "", link="page")
            r.clicked.connect(lambda d=d: self.pair(d))
            self.list.insertWidget(self.list.count() - 2, r)
            self.rows[path] = r
        for gone in set(self.rows) - set(found):
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()

    def pair(self, d):
        if self.busy:
            return
        self.busy = True
        self.rows[d.path].set_text("Connecting")

        def done(e):
            self.busy = False
            if self.done_flag or d.path not in self.rows:
                return
            if e:
                self.rows[d.path].set_text("Try connecting your device again." if str(e) else "Cancelled")
                self.status.setText("")
                return
            self.status.setText(f"Your device is ready to go: {d.name}")
            self.end.setText("Done")
            self.rows[d.path].set_text("Connected")
        B.pair(d, done)

    def asked(self, kind, code, answer):
        if kind == "over":          # the device gave up: a question that is still open no longer counts
            self.status.setText("")
            for window in self.findChildren(FluentDialog):
                window.finish(None)
        elif kind == "show":
            self.status.setText(f"Type this code on the device: {code}")
        elif kind == "same":
            answer(True if message(self, "Compare the code", f"Does the device show {code}?", "question", (("Yes", True, True), ("No", False, False))) else None)
        elif kind == "number":
            answer(ask_text(self, "Enter the code", "Type the number that the device shows or that is in its manual.", ok="Connect",
                            check=lambda t: "" if t.isdigit() and len(t) <= 6 else "Type up to six digits."))
        else:
            answer(ask_text(self, "Enter the code", "Type the code that the device shows or that is in its manual.", ok="Connect"))


class ClickTest(QWidget):
    """A folder that opens and closes on a double-click as quick as the setting asks for."""

    def __init__(self, delay):
        super().__init__()
        self.delay, self.last, self.open = delay, None, False
        self.setFixedSize(44, 32)
        self.setAccessibleName("Test your double-click speed")
        T.changed.connect(self.update)

    def sizeHint(self):
        return QSize(44, 32)

    def click(self, at):
        """at: seconds"""
        if self.last is not None and at - self.last <= self.delay() / 1000:
            self.open, self.last = not self.open, None
            self.update()
        else:
            self.last = at

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.click(time.monotonic())

    mouseDoubleClickEvent = mousePressEvent

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rounded(p, self.rect(), 4, T.control, T.card_border)
        p.drawPixmap(12, 6, glyph("open" if self.open else "folder", 20, T.accent if self.open else T.text, self.devicePixelRatioF(), True))


class Mouse(Page):
    def build(self):
        s = G(MOUSE)
        self.choice("mouse", "Primary mouse button", "", s, "left-handed", [(False, "Left"), (True, "Right")])
        self.speed(s)
        self.accel(s, "Enhance pointer precision", "The pointer moves further when the mouse moves faster")
        self.section("Scrolling")
        self.choice("rate", "Scrolling direction", "", s, "natural-scroll", [(False, "Down motion scrolls down"), (True, "Down motion scrolls up")])
        self.section("Clicking")
        if self.slider("clock", "Double-click speed", "The longest time between the two clicks", s, "double-click", 100, 1000, 50,
                       label=lambda v: f"{v / 1000:.2f} s", live=False):
            self.test = ClickTest(lambda: s.get("double-click", 400))
            self.row("folder", "Test your double-click speed", "Double-click the folder to open and close it", self.test)
        self.switch("mouse", "Press both buttons for a middle click", "", s, "middle-click-emulation")
        self.slider("cursor", "Drag distance", "How far the pointer moves with the button held before something is dragged", s, "drag-threshold", 1, 30, 1,
                    label=lambda v: f"{v:.0f} px", live=False)
        found = inputs.devices()
        if any(d.trackball for d in found):
            self.trackball()
        if any(d.pointing_stick for d in found):
            self.pointing_stick()
        self.section("Related settings")
        self.link("cursor", "Mouse pointer", "Pointer size, find the pointer", "pointer")
        self.link("access", "Mouse keys and clicking", "Move the pointer with the numeric keypad", "a11y-mouse")

    def trackball(self):
        s = G(TRACKBALL)
        if not s:
            return
        self.section("Trackball")
        self.choice("mouse", "Hold a button to scroll with the ball", "", s, "scroll-wheel-emulation-button",
                    [(0, "Off"), (2, "Middle button"), (3, "Right button"), (8, "Back button"), (9, "Forward button")])
        self.switch("rotate", "Click once to start and once to stop scrolling", "Instead of holding the button down", s, "scroll-wheel-emulation-button-lock")
        self.accel(s, "Enhance pointer precision for the trackball", "")
        self.switch("mouse", "Press both buttons for a middle click on the trackball", "", s, "middle-click-emulation")

    def pointing_stick(self):
        s = G(STICK)
        if not s:
            return
        self.section("Pointing stick")
        self.speed(s, "Pointing stick speed")
        self.accel(s, "Enhance pointing stick precision", "")
        self.choice("rate", "Scrolling with the pointing stick", "", s, "scroll-method",
                    [("default", "Chosen by the device"), ("on-button-down", "Hold the middle button"), ("none", "Off")])

    def speed(self, s, title="Mouse pointer speed"):
        """Windows counts from 1 to 20, the desktop from -1 to 1."""
        if not s.has("speed"):
            return None
        w = Slider(1, 20, 10)
        self.bind(s, "speed", lambda v: w.set_value(round((v + 1) / 2 * 19) + 1), w)
        w.moved.connect(lambda v: s.set("speed", (v - 1) / 19 * 2 - 1))
        return self.row("cursor", title, "", w)

    def accel(self, s, title, text, into=None):
        if not s.has("accel-profile"):
            return None
        w = Switch()
        self.bind(s, "accel-profile", lambda v: w.setChecked(v != "flat"), w)
        w.clicked.connect(lambda v: s.set("accel-profile", "default" if v else "flat"))
        return into.row(title, text, w) if into else self.row("speed", title, text, w)


class Touchpad(Mouse):
    def build(self):
        s = self.s = G(TOUCHPAD)
        found = inputs.touchpads()
        self.pressable = not found or any(d.has_prop(inputs.PROP_BUTTONPAD) for d in found)        # separate buttons need no click method
        self.none = self.add(InfoBar("No touchpad was found on this PC. These settings count for one that you connect."))
        self.none.setVisible(not found)

        self.on = None
        if s.has("send-events"):
            self.on = Switch()
            self.on.clicked.connect(lambda v: s.set("send-events", ("enabled" if self.keep.isChecked() else "disabled-on-external-mouse") if v else "disabled"))
            self.row("touchpad", "Touchpad", "", self.on)
            self.keep = Switch()
            self.keep.clicked.connect(lambda v: s.set("send-events", "enabled" if v else "disabled-on-external-mouse"))
            self.keep_row = self.row("mouse", "Leave touchpad on when a mouse is connected", "", self.keep)
            self.bind(s, "send-events", self.sent, self.on, self.keep)
        self.speed(s, "Cursor speed")

        self.section("Gestures & interaction")
        if s.has("tap-to-click"):
            taps = self.expander("touchpad", "Taps", "Tap with your fingers instead of pressing", self.switch_for(s, "tap-to-click"), open_=True)
        else:
            taps = self.expander("touchpad", "Taps", "Pressing and tapping", open_=True)
        self.drag = self.switch("", "Tap twice and drag to select or move", "", s, "tap-and-drag", into=taps)
        self.lock = self.switch("", "Keep dragging after you lift your finger", "Tap once more, or wait a moment, to let go", s, "tap-and-drag-lock", into=taps)
        self.fingers = self.choice("", "Tapping with more than one finger", "", s, "tap-button-map",
                                   [("default", "Chosen by the device"), ("lrm", "Two right-click, three middle-click"), ("lmr", "Two middle-click, three right-click")], into=taps)
        if self.pressable:
            self.choice("", "Pressing the touchpad to right-click", "", s, "click-method",
                        [("default", "Chosen by the device"), ("fingers", "Press with two fingers"), ("areas", "Press the lower right corner"), ("none", "No right-click")], into=taps)
        scroll = self.expander("sliders", "Scroll & zoom", "Two-finger scrolling and direction", open_=True)
        self.switch("", "Drag two fingers to scroll", "", s, "two-finger-scrolling-enabled", into=scroll)
        self.switch("", "Drag at the right edge to scroll", "Used when two-finger scrolling is off", s, "edge-scrolling-enabled", into=scroll)
        self.choice("", "Scrolling direction", "", s, "natural-scroll", [(False, "Down motion scrolls down"), (True, "Down motion scrolls up")], into=scroll)
        if wayland_session():
            scroll.row("Pinch to zoom", "Works in apps that support it")
        keys = self.expander("mouse", "Buttons & pointer", "Primary button, precision, typing")
        self.choice("", "Primary button", "", s, "left-handed", [("mouse", "Same as the mouse"), ("right", "Left"), ("left", "Right")], into=keys)
        self.switch("", "Press both buttons for a middle click", "", s, "middle-click-emulation", into=keys)
        self.accel(s, "Enhance pointer precision", "The pointer moves further when your finger moves faster", into=keys)
        self.switch("", "Ignore the touchpad while typing", "So that the palm of your hand does not move the pointer", s, "disable-while-typing", into=keys)

        self.swipes()
        self.section("Related settings")
        self.link("mouse", "Mouse", "Buttons, mouse pointer speed, scrolling", "mouse")
        s.changed.connect(lambda _: self.depend())
        self.depend()

    # -- three and four fingers
    def swipes(self):
        if not wayland_session():
            self.section("Three- and four-finger gestures")
            self.row("touchpad", "Swipes need a Wayland session", "On X11 the desktop is not told about them. You can choose the session when you sign in.")
            return
        self.section("Three- and four-finger gestures")
        out = PushButton("Sign out")
        out.clicked.connect(lambda: system.start(["gnome-session-quit", "--logout"]))        # asks first
        self.again = self.add(InfoBar("Your gestures start working after you sign in again.", button=out))
        self.again.hide()
        self.ways, self.parts = gestures.load(), {}
        for n, word, title in ((3, "three", "Three-finger gestures"), (4, "four", "Four-finger gestures")):
            pick = DropButton([(k, t) for k, t, _ in gestures.PRESETS] + [("custom", "Custom")], "custom")
            pick.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)        # cut short in a narrow window
            card = self.expander("touchpad", title, f"What happens when you swipe with {word} fingers", pick, open_=True)
            each = {}
            for way, name in gestures.NAMES.items():
                d = each[way] = DropButton(gestures.ACTIONS, "nothing")
                d.chosen.connect(lambda v, n=n, way=way: self.swipe(n, {**self.ways[n], way: v}))
                card.row(name, "", d)
            pick.chosen.connect(lambda v, n=n: self.preset(n, v))
            self.parts[n] = (card, pick, each)
        self.show_swipes()

    def preset(self, n, key):
        ways = next((w for k, _, w in gestures.PRESETS if k == key), None)
        if ways:
            self.swipe(n, dict(ways))
        else:           # custom: begins with what there is
            self.parts[n][0].set_open(True)
            self.show_swipes()

    def swipe(self, n, ways):
        try:
            gestures.save({**self.ways, n: ways})
            self.ways[n] = ways
        except OSError as e:
            self.win.complain(e.strerror, "The gestures were not saved.")
        self.show_swipes()

    def show_swipes(self):
        for n, (_, pick, each) in self.parts.items():
            pick.set_value(gestures.preset_of(self.ways[n]))
            for way, d in each.items():
                d.set_value(self.ways[n][way])
        if self.ways == gestures.USUAL:
            self.again.hide()
        else:
            gestures.running(lambda on: self.again.setVisible(not on and self.ways != gestures.USUAL))

    def sent(self, value):
        self.on.setChecked(value != "disabled")
        if value != "disabled":          # while it is off, what was chosen about mice is remembered
            self.keep.setChecked(value != "disabled-on-external-mouse")
        self.keep_row.setEnabled(value != "disabled")

    def depend(self):
        """What belongs to tapping is off while tapping is."""
        tap = bool(self.s.get("tap-to-click", True))
        drag = tap and bool(self.s.get("tap-and-drag", True))
        for row, on in ((self.drag, tap), (self.lock, drag), (self.fingers, tap)):
            if row:
                row.setEnabled(on)


# ------------------------------------------------------------------------------- AutoPlay
MEDIA_KINDS = (("x-content/audio-cdda", "Music CD", "music"), ("x-content/video-dvd", "DVD movie", "video"), ("x-content/video-bluray", "Blu-ray movie", "video"),
               ("x-content/image-dcf", "Camera or memory card with photos", "camera"), ("x-content/audio-player", "Music player", "headphones"),
               ("x-content/unix-software", "Disc or drive with software", "apps"))
LISTS = {"ignore": "autorun-x-content-ignore", "folder": "autorun-x-content-open-folder", "app": "autorun-x-content-start-app"}


def apps_for(kind):
    """[(id, name)] of the installed apps that say they can open this kind of media."""
    out = {}
    for app in Gio.AppInfo.get_recommended_for_type(kind):
        if app.get_id():
            out.setdefault(app.get_id(), app.get_display_name())
    return list(out.items())


def default_app(kind):
    app = Gio.AppInfo.get_default_for_type(kind, False)
    return app.get_id() if app else None


def make_default_app(app_id, kind):
    if system.DRY:
        system.log.append(["default-app", kind, app_id])
        return
    for app in Gio.AppInfo.get_all_for_type(kind):
        if app.get_id() == app_id:
            try:
                app.set_as_default_for_type(kind)
            except GLib.Error as e:
                raise system.Failed(e.message)


class AutoPlay(Page):
    def build(self):
        s = self.s = G(MEDIA)
        self.switch("play_disc", "Use AutoPlay for all media and devices", "Ask what to do, or do what you have chosen", s, "autorun-never", on=False, off=True)
        self.drops = {}
        if all(s.has(k) for k in LISTS.values()):
            self.section("Choose AutoPlay defaults")
            for kind, title, icon in MEDIA_KINDS:
                d = self.drops[kind] = DropButton([("ask", "Ask me every time")], "ask", most=320)
                d.chosen.connect(lambda v, kind=kind: self.set(kind, v))
                self.row(icon, title, "", d)
                self.held(d, s, *LISTS.values())
        self.section("When you connect a drive")
        self.switch("drive", "Make drives ready to use", "Connect drives and discs without asking", s, "automount")
        self.switch("folder", "Open a window for new drives", "", s, "automount-open")
        s.changed.connect(lambda _: self.sync())
        self.sync()

    def opened(self):
        self.sync()

    def current(self, kind):
        if kind in self.s.get(LISTS["app"], []):
            app = default_app(kind)
            return f"app:{app}" if app else "ask"
        for value in ("ignore", "folder"):
            if kind in self.s.get(LISTS[value], []):
                return value
        return "ask"

    def sync(self):
        off = bool(self.s.get("autorun-never"))
        for kind, d in self.drops.items():
            apps = apps_for(kind)
            now = self.current(kind)
            choices = [("ask", "Ask me every time"), ("ignore", "Take no action"), ("folder", "Open folder")] + [(f"app:{i}", f"Open with {name}") for i, name in apps]
            if now not in [c for c, _ in choices]:
                choices.append((now, f"Open with {now[4:].removesuffix('.desktop')}"))
            d.set_choices(choices, now)
            d.setEnabled(not off)

    def set(self, kind, value):
        """A kind of media is in one of the three lists at most; in none, the system asks."""
        want = "app" if value.startswith("app:") else value
        if want == "app":
            try:
                make_default_app(value[4:], kind)
            except system.Failed as e:
                self.win.complain(e, "The app could not be chosen.")
                self.sync()
                return
        for name, key in LISTS.items():
            have = [x for x in self.s.get(key, []) if x != kind]
            self.s.set(key, have + [kind] if name == want else have)
        self.sync()
