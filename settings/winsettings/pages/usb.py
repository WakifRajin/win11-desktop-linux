"""Bluetooth & devices > USB."""
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import system, usbdevices
from ..controls import Expander, Page, Row, clear_layout
from ..forms import Facts
from ..system import PRIVACY, G

ICONS = {"Camera": "camera", "Bluetooth": "bluetooth", "Audio": "headphones", "Storage": "drive", "Printer": "printer", "Keyboard": "keyboard", "Mouse": "mouse",
         "Phone or scanner": "phone", "Security key or card reader": "key", "Network": "ethernet", "Wireless": "wifi"}


class Usb(Page):
    def build(self):
        self.seen, self.cards = None, {}
        self.section("Connected USB devices")
        holder = QWidget()
        self.box = QVBoxLayout(holder)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(4)
        self.add(holder)
        self.waiting = self.row("plug", "Looking for devices")
        # The choice itself is on Device security, shown there under the same conditions.
        if (system.tool("usbguard") or "usbguard" in system.fakes) and G(PRIVACY).has("usb-protection"):
            self.section("Related settings")
            self.link("shield", "USB protection", "Block new USB devices while the screen is locked", "device-security")
        self.timer = QTimer(self, interval=2000, timeout=self.check)

    def opened(self):
        self.seen = None
        self.check()
        self.timer.start()

    def closed(self):
        self.timer.stop()

    def check(self):
        now = usbdevices.names()
        if now != self.seen:
            self.seen = now
            system.work(usbdevices.devices, self.have)

    def have(self, found, error):
        self.waiting.hide()
        found = found or []
        if found == getattr(self, "found", None):
            return
        self.found = found
        was = {port for port, card in self.cards.items() if card.is_open}
        clear_layout(self.box)
        self.cards = {}
        for d in found:
            text = ", ".join(d["kinds"]) + ("  |  Built in" if d["built_in"] else "")
            card = self.cards[d["port"]] = Expander(ICONS.get(d["kinds"][0], "plug"), d["name"], text, open_=d["port"] in was)
            facts = Facts()
            facts.set_pairs([(k, v) for k, v in (
                ("Type", ", ".join(d["kinds"])), ("Manufacturer", d["maker"]), ("Speed", d["speed"]), ("Power use", d["power"]), ("Power saving", d["saving"]),
                ("Driver", ", ".join(d["drivers"]) or "None"), ("Serial number", d["serial"]), ("ID", ":".join(d["ids"])), ("Port", d["port"])) if v])
            card.add(facts)
            self.box.addWidget(card)
        if not found:
            self.box.addWidget(Row("plug", "No USB devices are connected", "Devices appear here when you plug them in."))
