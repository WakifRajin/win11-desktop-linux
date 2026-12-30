"""Mobile hotspot: this PC as a Wi-Fi network for other devices."""
import re

from PyQt5.QtCore import QTimer

from .. import nmedit, system
from ..controls import Switch
from ..forms import Form
from ..machine import host, read
from ..net import ETHERNET, N, bad_password
from .netbase import NetPage, push, show_key

FAILED = "We can't set up mobile hotspot."
BANDS = [("", "Any available"), ("bg", "2.4 GHz"), ("a", "5 GHz")]


def turn_hotspot(win, on):
    con, _ = N.hotspot()
    dev = N.wifi()
    if not on:
        N.deactivate(con, lambda e: win.complain(e))
        return
    if dev and dev.on and not any(d.on for d in N.devices(ETHERNET)):
        if not win.ask("Turn on the hotspot?", "This PC has one Wi-Fi adapter. It will leave the network it is connected to now, so there is no internet to share until you connect a cable or another adapter.",
                       yes="Turn on"):
            return
    N.activate(con, lambda e: win.complain(e, FAILED), dev.path if dev else None)


def guests(stations, arp):
    """[(hardware address, IP address)] of what is connected: from iw, and the kernel's table of neighbours."""
    where = {m.group(2).casefold(): m.group(1) for m in re.finditer(r"^(\S+)\s+0x\S+\s+0x\S+\s+(\S+)", arp, re.M)}
    return [(mac.upper(), where.get(mac.casefold(), "")) for mac in re.findall(r"^Station (\S+)", stations, re.M)]


class Hotspot(NetPage):
    def build(self):
        self.sw = Switch()
        self.sw.clicked.connect(self.toggle)
        self.main = self.row("hotspot", "Mobile hotspot", "", self.sw)
        self.source = self.row("globe", "Share my internet connection from", "")
        self.card = self.expander("info", "Properties", "Network properties", push("Edit", self.edit), open_=True)
        self.name, self.secure, self.band = self.card.row("Name"), self.card.row("Security", "WPA2-Personal"), self.card.row("Network band")
        self.word = self.card.row("Password", "Also as a QR code for phones", push("View", lambda: show_key(self.win, N.hotspot()[0])))
        self.who = self.expander("phone", "Connected devices", "", open_=True)
        self.people = []
        self.ask = QTimer(self, interval=4000, timeout=self.look)
        self.watch()

    def opened(self):
        self.ask.start()
        self.look()

    def closed(self):
        self.ask.stop()

    def sync(self):
        con, s = N.hotspot()
        dev = N.wifi()
        good = bool(dev) and N.can_share()
        self.main.setEnabled(good)
        self.main.set_text("Share your internet connection with other devices over Wi-Fi" if good or not N.tree.ready else
                           "The Wi-Fi adapter of this PC cannot be a hotspot" if dev else "This PC has no Wi-Fi adapter")
        self.on = bool(con and N.active_of(con))
        self.sw.setChecked(self.on)
        first = N.tree.get(N.manager.get("PrimaryConnection", ""), "org.freedesktop.NetworkManager.Connection.Active")
        kind = {"802-3-ethernet": "Ethernet", "802-11-wireless": "Wi-Fi", "gsm": "Cellular"}.get(first.get("Type"), "")
        own = first.get("Connection") == con
        self.source.set_text(f"{kind or first.get('Id', '')}{': ' + first.get('Id', '') if kind else ''}" if first and not own else "This PC is not connected to the internet")
        self.name.set_text(bytes(s[nmedit.WIFI]["ssid"]).decode("utf-8", "replace") if s else "Not set up yet")
        self.band.set_text(dict(BANDS).get(s[nmedit.WIFI].get("band", "") if s else "", "Any available"))
        self.word.setEnabled(bool(s))
        self.who.setVisible(self.on and bool(system.tool("iw")))
        if self.on and not self.who.isHidden() and not self.who.lines.count():
            self.look()

    def look(self):
        if not self.on or not N.wifi():
            return

        def got(text, e):
            people = guests(text, read("/proc/net/arp"))
            if people == self.people and self.who.lines.count():
                return
            self.people = people
            self.who.set_text(f"{len(people)} connected")
            self.who.clear()
            for mac, ip in people:
                self.who.row(ip or "Getting an address", mac)
            if not people:
                self.who.row("No devices are connected")
        system.run([system.tool("iw"), "dev", N.wifi().iface, "station", "dump"], got)

    def toggle(self, on):
        self.sw.setChecked(not on)
        if on and not N.hotspot()[0]:
            self.edit(lambda: turn_hotspot(self.win, True))
        else:
            turn_hotspot(self.win, on)

    def edit(self, then=None):
        con, s = N.hotspot()

        def show(key, e):
            if e and not str(e):
                return

            def check(v):
                if not v["name"] or len(v["name"].encode()) > 32:
                    return "Enter a name of up to 32 characters."
                return bad_password(v["word"]) if v["word"] else "Enter a password of at least 8 characters."
            f = Form(self.win, "Edit network info", check=check, text="Change the network name and password that other people use for your shared connection.")
            f.field("name", "Network name", bytes(s[nmedit.WIFI]["ssid"]).decode("utf-8", "replace") if s else host())
            f.field("word", "Network password (at least 8 characters)", key, secret=True)
            can = N.bands() or {2, 5}
            f.choice("band", "Network band", [b for b in BANDS if b[0] == "" or (2 if b[0] == "bg" else 5) in can], s[nmedit.WIFI].get("band", "") if s else "")
            v = f.run()
            if not v:
                return

            def done(path, e):
                self.win.complain(e, "The hotspot was not saved.")
                if path and not e:
                    QTimer.singleShot(600, then if callable(then) else lambda: self.on and N.refresh(path, lambda e: self.win.complain(e, FAILED)))
            N.save_hotspot(v["name"], v["word"], v["band"], done)
        N.key(con, show) if con else show("", None)
