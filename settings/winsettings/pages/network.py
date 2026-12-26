"""Network & internet: Wi-Fi, Ethernet, VPN, hotspot, airplane mode, proxy, adapter details."""
import ipaddress
import re

from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLineEdit, QVBoxLayout

from .. import system
from ..controls import DropButton, InfoBar, Label, Page, Row, Spinner, Switch, ask_text
from ..icons import art
from ..machine import host
from ..net import ETHERNET, WLAN, N, airplane, bad_password
from ..system import G
from ..tip import Tip
from ..widgets import Check, FlatButton, FluentDialog, FluentMenu, PushButton, TextField
from .personalization import Panel

PROXY = "org.gnome.system.proxy"


class NetPage(Page):
    """Keeps itself up to date with NetworkManager."""

    def watch(self):
        N.changed.connect(self.sync)
        N.start()
        self.sync()

    def sync(self):
        pass

    def tell(self, error, what="Can't connect to this network"):
        self.win.complain(error, what)


class Network(NetPage):
    def build(self):
        self.gone = self.add(InfoBar("The network of this PC is not managed by NetworkManager, so Settings cannot show or change it.", "caution"))
        self.gone.hide()
        self.head = self.add(Panel())
        lay = QHBoxLayout(self.head)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(16)
        self.pic = Label("")
        lay.addWidget(self.pic)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.name = Label("", 20, weight=QFont.DemiBold)
        self.state = Label("", 12, "text2")
        words.addWidget(self.name)
        words.addWidget(self.state)
        lay.addLayout(words, 1)
        self.props_ = PushButton("Properties")
        self.props_.clicked.connect(lambda: self.win.go("network-status"))
        lay.addWidget(self.props_)
        self.wifi = Switch()
        self.wifi.clicked.connect(N.set_wifi)
        self.wifi_row = self.link("wifi", "Wi-Fi", "Connect, manage known networks", "wifi")
        self.wifi_row.put(self.wifi)
        self.cable = self.link("ethernet", "Ethernet", "Authentication, IP and DNS settings", "ethernet")
        self.link("vpn", "VPN", "Add, connect, manage", "vpn")
        self.spot = Switch()
        self.spot.clicked.connect(self.toggle_hotspot)
        self.spot_row = self.link("hotspot", "Mobile hotspot", "Share your internet connection", "hotspot")
        self.spot_row.put(self.spot)
        self.air = Switch()
        self.air_row = self.row("airplane", "Airplane mode", "Stop all wireless communication", self.air)
        air = airplane()
        self.air.clicked.connect(lambda v: air.set("AirplaneMode", "b", v, lambda _, e: self.tell(e, "Airplane mode could not be switched.")))

        def flying():
            self.air_row.setVisible(bool(air.get("HasAirplaneMode")))
            self.air.setChecked(bool(air.get("AirplaneMode")))
            self.air.setEnabled(not air.get("HardwareAirplaneMode"))
            self.air_row.set_text("Turned on by a switch on this PC" if air.get("HardwareAirplaneMode") else "Stop all wireless communication")
        air.changed.connect(flying)
        flying()
        self.link("globe", "Proxy", "Proxy server for Wi-Fi and Ethernet connections", "proxy")
        self.link("displays", "Advanced network settings", "View all network adapters, addresses and data use", "network-status")
        self.watch()

    def sync(self):
        self.gone.setVisible(N.tree.ready and not N.there)
        name, state = N.summary()
        self.name.setText(name)
        self.state.setText(state)
        self.pic.setPixmap(art("network", 48, self.devicePixelRatioF()))
        self.props_.setVisible(state.startswith("Conn") and state != "Connecting")
        w = N.wifi()
        self.wifi_row.setVisible(bool(w))
        self.spot_row.setVisible(bool(w))
        self.wifi.setChecked(N.wifi_on)
        self.wifi.setEnabled(not N.wifi_blocked)
        self.cable.setVisible(bool(N.devices(ETHERNET)))
        con, _ = N.hotspot()
        self.spot.setChecked(bool(con and N.active_of(con)))

    def toggle_hotspot(self, on):
        self.spot.setChecked(not on)
        if not N.hotspot()[0]:
            self.win.go("hotspot")
            return
        turn_hotspot(self.win, on)


def turn_hotspot(win, on):
    con, _ = N.hotspot()
    dev = N.wifi()
    if on and dev and dev.on and not any(d.on for d in N.devices(ETHERNET)):
        if not win.ask("Turn on the hotspot?", "This PC has one Wi-Fi adapter. It will leave the network it is connected to now, so there is no internet to share until you connect a cable or another adapter.", yes="Turn on"):
            return
    if on:
        N.activate(con, lambda e: win.complain(e, "We can't set up mobile hotspot."), dev.path if dev else None)
    else:
        N.deactivate(con, lambda e: win.complain(e))


class Wifi(NetPage):
    def build(self):
        self.sw = Switch()
        self.sw.clicked.connect(N.set_wifi)
        self.power = self.row("wifi", "Wi-Fi", "", self.sw)
        self.now = self.link("info", "Properties", "", "network-status")
        self.list = self.expander("wifi", "Show available networks", "", open_=True)
        self.link("star", "Manage known networks", "Add, remove, and edit networks", "known-networks")
        self.link("chip", "Hardware properties", "View and manage Wi-Fi adapter properties", "network-status")
        self.busy = {}
        self.scan = QTimer(self, interval=10000, timeout=N.scan)
        self.watch()

    def opened(self):
        N.scan()
        self.scan.start()

    def closed(self):
        self.scan.stop()

    def sync(self):
        on, dev = N.wifi_on, N.wifi()
        self.sw.setChecked(on)
        self.sw.setEnabled(bool(dev) and not N.wifi_blocked)
        self.power.set_text("This PC has no Wi-Fi adapter" if N.tree.ready and not dev else "Turned off by a switch on this PC" if N.wifi_blocked else "")
        spots = N.spots() if on and dev else []
        active = next((s for s in spots if s.active), None)
        self.now.setVisible(bool(active))
        if active:
            self.now.set_title(f"{active.ssid} properties")
            self.now.set_text(f"Connected, {'secured' if active.locked else 'open'}" if dev.on else "Connecting")
        self.list.setVisible(on and bool(dev))
        self.list.set_text("" if spots else "Looking for networks")
        state = dev.state if dev else 0
        seen = [(s.ssid, s.icon, s.active, s.saved, s.security) for s in spots] + [state, dict(self.busy)]
        if seen == getattr(self, "seen", None):
            return
        self.seen = seen
        self.list.clear()
        for s in spots:
            self.list.add(self.spot_row(s, dev))
        r = Row("add", "Hidden network", "Connect to a network that does not show its name", self._button("Connect", self.hidden), inside=True)
        self.list.add(r)

    def _button(self, text, fn, accent=False):
        b = PushButton(text, accent)
        b.clicked.connect(lambda: fn())
        return b

    def spot_row(self, s, dev):
        text = "Connected" if s.active and dev.on else "Connecting" if s.active or s.ssid in self.busy else ""
        text += (", " if text else "") + ("secured" if s.locked else "open") + f", {s.band}"
        r = Row(s.icon, s.ssid, text[0].upper() + text[1:], inside=True)
        r.setAccessibleDescription(f"{text}, signal {s.strength}%")
        if s.locked:
            r.setToolTip(s.security)
            Tip.watch(r)
        if s.ssid in self.busy or (s.active and not dev.on):
            r.put(Spinner(18))
        if s.active:
            r.put(self._button("Disconnect", lambda: N.disconnect(dev, self.tell)))
        else:
            r.put(self._button("Connect", lambda: self.join(s)))
        if s.saved:
            more = FlatButton("more", "", "More options", mono=True, pad=8)
            more.attach_menu(lambda: self.menu(s))
            r.put(more)
        return r

    def menu(self, s):
        m = FluentMenu(self)
        m.item("Forget", lambda: N.forget(s.saved, self.tell), icon="delete")
        return m

    def join(self, s):
        def done(e):
            self.busy.pop(s.ssid, None)
            self.tell(e)
            self.sync()
        dev = N.wifi()
        if s.saved:
            self.busy[s.ssid] = 1
            N.activate(s.saved, done, dev.path, s.path)
        elif s.enterprise:
            if self.win.ask(s.ssid, "This network signs in with a user name or certificate. GNOME Settings can set that up.", yes="Open GNOME Settings"):
                system.gnome_panel("wifi")
            return
        else:
            word, auto = "", True
            if s.locked:
                got = ask_key(self.win, s)
                if got is None:
                    return
                word, auto = got
            self.busy[s.ssid] = 1
            N.join(s, word, auto, done)
        self.sync()

    def hidden(self):
        name = ask_text(self.win, "Hidden network", "Enter the network name (SSID)", ok="Next")
        if not name:
            return
        word = ask_text(self.win, name, "Enter the network security key. For a network without one, enter a hyphen.", ok="Connect", password=True,
                        check=lambda t: "" if t == "-" else bad_password(t))
        if word is not None:
            N.join_hidden(name, "" if word == "-" else word, self.tell)


def ask_key(win, spot):
    """(key, connect automatically) or None."""
    d = FluentDialog(spot.ssid, win, width=420)
    d.text("Enter the network security key")
    field = TextField()
    field.setEchoMode(QLineEdit.Password)
    field.setAccessibleName("Network security key")
    see = Check("Show characters")
    see.toggled.connect(lambda on: field.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
    auto = Check("Connect automatically")
    auto.setChecked(True)
    wrong = d.text("", 12, colour="danger")
    for w in (field, wrong, see, auto):
        d.body.addWidget(w)
    go = d.button("Next", accent=True, fn=lambda: d.finish((field.text(), auto.isChecked())))
    d.button("Cancel")

    def look():
        bad = "" if spot.wep else bad_password(field.text(), spot.sae and not spot.psk)
        go.setEnabled(bool(field.text()) and not bad)
        wrong.setText(bad if len(field.text()) > 3 else "")
    field.textChanged.connect(look)
    look()
    field.returnPressed.connect(lambda: go.isEnabled() and go.click())
    QTimer.singleShot(0, field.setFocus)
    return d.run()


class Known(NetPage):
    def build(self):
        self.find = TextField()
        self.find.setPlaceholderText("Search known networks")
        self.find.setMaximumWidth(320)
        self.find.textChanged.connect(self.sync)
        self.add(self.find)
        self.col.addSpacing(8)
        self.none = self.row("wifi", "No known networks", "Networks you connect to are kept here.")
        self.rows = {}
        self.watch()

    def sync(self):
        have = {p: s["connection"] for p, s in N.known()}
        words = self.find.text().casefold()
        for gone in set(self.rows) - set(have):
            e = self.rows.pop(gone)
            e.hide()
            e.deleteLater()
        for path, c in have.items():
            e = self.rows.get(path)
            if not e:
                forget = PushButton("Forget")
                e = self.expander("wifi", c.get("id", ""), "", forget)
                forget.clicked.connect(lambda _, p=path, n=c.get("id", ""): self.forget(p, n))
                e.auto = Switch()
                e.auto.clicked.connect(lambda v, p=path: N.modify(p, [("connection.autoconnect", "yes" if v else "no")], self.tell))
                e.row("Connect automatically when in range", "", e.auto)
                e.meter = Switch()
                e.meter.clicked.connect(lambda v, p=path: N.modify(p, [("connection.metered", "yes" if v else "unknown")], self.tell))
                e.row("Metered connection", "Some apps and updates use less data on this network", e.meter)
                if "802-11-wireless-security" in N.saved.get(path, {}):
                    view = PushButton("View")
                    view.clicked.connect(lambda _, p=path: self.view(p))
                    e.row("View Wi-Fi security key", "", view)
                self.rows[path] = e
                self.col.insertWidget(self.col.indexOf(self.none), e)
            e.auto.setChecked(c.get("autoconnect", True))
            e.meter.setChecked(c.get("metered", 0) == 1)
            e.set_text("Connected" if N.active_of(path) == 2 else "")
            e.setVisible(words in c.get("id", "").casefold())
        self.none.setVisible(not have)

    def forget(self, path, name):
        if self.win.ask("Forget this network?", f"To use “{name}” again you will need its security key.", yes="Forget"):
            N.forget(path, self.tell)

    def view(self, path):
        c = N.saved[path]["connection"]

        def got(text, error):
            key = text.strip()
            if not key:
                self.win.tell("Wi-Fi security key", "The key of this network could not be read.", str(error or ""))
                return
            d = FluentDialog("Wi-Fi security key", self.win, width=420)
            d.text(c.get("id", ""), weight=QFont.DemiBold)
            field = TextField(key)
            field.setReadOnly(True)
            d.body.addWidget(field)
            d.button("Copy", fn=lambda: QApplication.clipboard().setText(key))
            d.button("Close", accent=True)
            d.run()
        system.run(["nmcli", "--show-secrets", "-g", "802-11-wireless-security.psk", "connection", "show", "uuid", c["uuid"]], got)


def ip_dialog(win, con):
    """Automatic or manual addresses of one connection."""
    s = N.saved.get(con, {}).get("ipv4", {})
    d = FluentDialog("Edit IP settings", win, width=420)
    how = DropButton([("auto", "Automatic (DHCP)"), ("manual", "Manual")], "manual" if s.get("method") == "manual" else "auto")
    d.body.addWidget(how)
    first = (s.get("address-data") or [{}])[0]
    fields = {}
    for key, name, value in (("address", "IP address", first.get("address", "")), ("mask", "Subnet prefix length", str(first.get("prefix", 24))), ("gateway", "Gateway", s.get("gateway", "")),
                             ("dns", "DNS servers, separated by commas (empty: automatic)", ", ".join(dns_text(s)))):
        lab, f = Label(name, 12, "text2"), TextField(str(value))
        f.setAccessibleName(name)
        d.body.addWidget(lab)
        d.body.addWidget(f)
        fields[key] = (lab, f)
    wrong = d.text("", 12, colour="danger")
    save = d.button("Save", accent=True, fn=lambda: d.finish(True))
    d.button("Cancel")

    def read():
        return {k: f.text().strip() for k, (_, f) in fields.items()}

    def look(*_):
        manual, v, bad = how.value == "manual", read(), ""
        for k in ("address", "mask", "gateway"):
            for w in fields[k]:
                w.setVisible(manual)
        try:
            for x in filter(None, re.split(r"[,\s]+", v["dns"])):
                ipaddress.ip_address(x)
            if manual:
                ipaddress.ip_interface(f"{v['address']}/{v['mask']}")
                if v["gateway"]:
                    ipaddress.ip_address(v["gateway"])
        except ValueError:
            bad = "Can't save IP settings. Check one or more settings and try again."
        save.setEnabled(not bad)
        wrong.setText(bad if v["address"] or not manual else "")
    how.chosen.connect(look)
    for _, f in fields.values():
        f.textChanged.connect(look)
    look()
    if not d.run():
        return
    v = read()
    dns = ",".join(x for x in re.split(r"[,\s]+", v["dns"]) if x)
    changes = [("ipv4.dns", dns), ("ipv4.ignore-auto-dns", "yes" if dns else "no")]
    if how.value == "manual":
        changes = [("ipv4.addresses", f"{v['address']}/{v['mask']}"), ("ipv4.gateway", v["gateway"]), ("ipv4.method", "manual")] + changes
    else:
        changes = [("ipv4.method", "auto"), ("ipv4.addresses", ""), ("ipv4.gateway", "")] + changes

    def saved(e):
        if e:
            win.complain(e, "Can't save IP settings.")
        elif N.active_of(con):
            dev = next((x for x in N.devices() if x.active.get("Connection") == con), None)
            N.activate(con, lambda e: win.complain(e, "The connection could not be started again."), dev.path if dev else None)
    N.modify(con, changes, saved)


def dns_text(ipv4):
    return ipv4.get("dns-data") or [str(ipaddress.IPv4Address(n.to_bytes(4, "little"))) for n in ipv4.get("dns", [])]


class Adapters(NetPage):
    """Cards with the details of each adapter."""
    kinds = (ETHERNET, WLAN)
    empty = ("displays", "No network adapters", "")

    def build(self):
        self.cards = {}
        self.none = self.row(*self.empty)
        self.after()
        self.watch()

    def after(self):
        pass

    def sync(self):
        devs = {d.path: d for d in N.devices() if d.type in self.kinds}
        for gone in set(self.cards) - set(devs):
            c = self.cards.pop(gone)
            c.hide()
            c.deleteLater()
        for path, d in devs.items():
            card = self.cards.get(path)
            if not card:
                card = self.expander("wifi" if d.type == WLAN else "ethernet", "", "", open_=True)
                card.seen = None
                self.col.insertWidget(self.col.indexOf(self.none), card)
                self.cards[path] = card
            card.set_title(("Wi-Fi" if d.type == WLAN else "Ethernet") + (f" ({d.name})" if d.on and d.name else ""))
            card.set_text("Connected" if d.on else "Connecting" if d.connecting else "Network cable unplugged" if d.type == ETHERNET and d.state == 20 else "Not connected")
            facts, con = d.ip(), d.active.get("Connection")
            method = N.saved.get(con, {}).get("ipv4", {}).get("method", "auto") if con else None
            seen = (facts, d.on, method)
            if seen == card.seen:
                continue
            card.seen = seen
            card.clear()
            if d.on and con:
                edit = PushButton("Edit")
                edit.clicked.connect(lambda _, c=con: ip_dialog(self.win, c))
                card.row("IP assignment", "Manual" if method == "manual" else "Automatic (DHCP)", edit)
            for k, v in facts:
                r = card.row(k)
                lab = Label(v, 14, "text2", wrap=True)
                r.lay.addWidget(lab, 1)
                r.setMinimumHeight(44)
            copy = PushButton("Copy")
            copy.clicked.connect(lambda _, f=facts: QApplication.clipboard().setText("\n".join(f"{k}\t{v}" for k, v in f)))
            card.row("Copy all details", "", copy)
            card.row("Data usage", d.traffic())
        self.none.setVisible(not devs)


class Ethernet(Adapters):
    kinds = (ETHERNET,)
    empty = ("ethernet", "No Ethernet adapter", "This PC has no socket for a network cable, or no driver for it.")


class Advanced(Adapters):
    def after(self):
        self.section("More")
        self.link("globe", "Proxy", "", "proxy")
        if system.has("nm-connection-editor"):
            self.link("sliders", "Edit connections", "Every option of a connection", lambda: system.start(["nm-connection-editor"]))
        self.link("ethernet", "GNOME network settings", "IPv6, routes and network sign-in", lambda: system.gnome_panel("network"))


class Vpn(NetPage):
    def build(self):
        b = PushButton("Add VPN", True)
        b.clicked.connect(self.add_vpn)
        self.row("vpn", "VPN connections", "Connect to a private network through the internet", b)
        self.none = self.row("vpn", "No VPN connections", "Add one from a file of your provider, or enter its details.")
        self.rows, self.busy = {}, set()
        self.watch()

    def sync(self):
        have = dict(N.connections("vpn", "wireguard"))
        for gone in set(self.rows) - set(have):
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for path, s in have.items():
            c = s["connection"]
            r = self.rows.get(path)
            if not r:
                sw, more = Switch(), FlatButton("more", "", "More options", mono=True, pad=8)
                r = self.row("vpn", c.get("id", ""), "", [sw, more])
                r.sw = sw
                sw.clicked.connect(lambda v, p=path: self.toggle(p, v))
                more.attach_menu(lambda p=path: self.menu(p))
                self.col.insertWidget(self.col.indexOf(self.none), r)
                self.rows[path] = r
            state = N.active_of(path)
            r.sw.setChecked(state > 0)
            r.set_text("Connected" if state == 2 else "Connecting" if state == 1 or path in self.busy else "Not connected")
        self.none.setVisible(not have)

    def toggle(self, path, on):
        self.busy.add(path)

        def done(e):
            self.busy.discard(path)
            self.tell(e, "Can't connect to the VPN")
            self.sync()
        (N.activate if on else N.deactivate)(path, done)

    def menu(self, path):
        m = FluentMenu(self)
        name = N.saved[path]["connection"].get("id", "")
        m.item("Advanced options", lambda: system.gnome_panel("network"), icon="gear")
        m.item("Remove", lambda: self.win.ask("Remove this VPN?", f"“{name}” and its sign-in information will be deleted.", yes="Remove") and N.forget(path, self.tell), icon="delete")
        return m

    def add_vpn(self):
        d = FluentDialog("Add a VPN connection", self.win, width=440)
        d.text("Most providers offer a file with everything in it: .ovpn for OpenVPN, .conf for WireGuard.")
        d.button("Import a file", True, accent=True)
        d.button("Enter details", "manual")
        d.button("Cancel")
        how = d.run()
        if how == "manual":
            system.gnome_panel("network")
        elif how is True:
            path, _ = QFileDialog.getOpenFileName(self.win, "Import a VPN file", "", "VPN files (*.ovpn *.conf);;All files (*)")
            if path:
                kind = "openvpn" if path.endswith(".ovpn") else "wireguard"
                system.run(["nmcli", "connection", "import", "type", kind, "file", path], lambda _, e: self.tell(e, "This file could not be imported."), write=True)


class Hotspot(NetPage):
    def build(self):
        self.sw = Switch()
        self.sw.clicked.connect(self.toggle)
        self.main = self.row("hotspot", "Mobile hotspot", "Share your internet connection with other devices over Wi-Fi", self.sw)
        edit = PushButton("Edit")
        edit.clicked.connect(self.edit)
        self.card = self.expander("info", "Properties", "Network properties", edit, open_=True)
        self.name, self.secure = self.card.row("Name"), self.card.row("Security", "WPA2-Personal")
        view = PushButton("View")
        view.clicked.connect(self.view)
        self.word = self.card.row("Password", "", view)
        self.watch()

    def sync(self):
        con, s = N.hotspot()
        dev = N.wifi()
        self.main.setEnabled(bool(dev))
        self.main.set_text("Share your internet connection with other devices over Wi-Fi" if dev or not N.tree.ready else "This PC has no Wi-Fi adapter")
        self.sw.setChecked(bool(con and N.active_of(con)))
        self.name.set_text(bytes(s["802-11-wireless"]["ssid"]).decode("utf-8", "replace") if s else "Not set up yet")
        self.word.setEnabled(bool(s))

    def toggle(self, on):
        self.sw.setChecked(not on)
        if on and not N.hotspot()[0]:
            self.edit(lambda: turn_hotspot(self.win, True))
        else:
            turn_hotspot(self.win, on)

    def edit(self, then=None):
        _, s = N.hotspot()
        name = ask_text(self.win, "Edit network info", "Network name", bytes(s["802-11-wireless"]["ssid"]).decode("utf-8", "replace") if s else host(), "Next",
                        check=lambda t: "The name is too long." if len(t.encode()) > 32 else "")
        if not name:
            return
        word = ask_text(self.win, "Edit network info", "Network password (at least 8 characters)", ok="Save", check=bad_password, password=True)
        if not word:
            return

        def done(path, e):
            self.win.complain(e, "The hotspot was not saved.")
            if path and callable(then):
                N._asking.discard(path)
                QTimer.singleShot(600, then)
        N.save_hotspot(name, word, done)

    def view(self):
        con, s = N.hotspot()
        if s:
            system.run(["nmcli", "--show-secrets", "-g", "802-11-wireless-security.psk", "connection", "show", "uuid", s["connection"]["uuid"]],
                       lambda t, e: self.win.ask("Hotspot password", t.strip() or "The password could not be read.", yes="Close"))


class Proxy(Page):
    def build(self):
        s = G(PROXY)
        self.section("Automatic proxy setup")
        auto = Switch()
        self.bind(s, "mode", lambda v: auto.setChecked(v == "auto"))
        auto.clicked.connect(lambda v: s.set("mode", "auto" if v else "none"))
        card = self.expander("globe", "Use setup script", "Without an address, the network is asked for one", auto, open_=True)
        url = TextField(s.get("autoconfig-url", ""))
        url.setFixedWidth(300)
        url.setPlaceholderText("Script address")
        self.bind(s, "autoconfig-url", lambda v: url.text() != v and url.setText(v))
        url.editingFinished.connect(lambda: s.set("autoconfig-url", url.text().strip()))
        card.row("Script address", "", url)
        self.section("Manual proxy setup")
        manual = Switch()
        self.bind(s, "mode", lambda v: manual.setChecked(v == "manual"))
        manual.clicked.connect(lambda v: s.set("mode", "manual" if v else "none"))
        card = self.expander("ethernet", "Use a proxy server", "Use a proxy server for Ethernet and Wi-Fi connections", manual, open_=True)
        for kind, name in (("http", "HTTP"), ("https", "HTTPS"), ("socks", "SOCKS")):
            self.server(card, G(f"{PROXY}.{kind}"), name)
        skip = TextField(", ".join(s.get("ignore-hosts", [])))
        skip.setFixedWidth(300)
        self.bind(s, "ignore-hosts", lambda v: skip.hasFocus() or skip.setText(", ".join(v)))
        skip.editingFinished.connect(lambda: s.set("ignore-hosts", [x for x in re.split(r"[,;\s]+", skip.text()) if x]))
        card.row("Do not use the proxy server for these addresses", "Separate them with commas", skip)

    def server(self, card, s, name):
        where, port = TextField(s.get("host", "")), TextField(str(s.get("port", 0) or ""))
        where.setFixedWidth(210)
        port.setFixedWidth(78)
        where.setPlaceholderText("Address")
        port.setPlaceholderText("Port")
        where.setAccessibleName(f"{name} address")
        port.setAccessibleName(f"{name} port")
        self.bind(s, "host", lambda v: where.hasFocus() or where.setText(v))
        self.bind(s, "port", lambda v: port.hasFocus() or port.setText(str(v or "")))
        where.editingFinished.connect(lambda: s.set("host", where.text().strip()))

        def put():
            v = port.text().strip()
            if v.isdigit() and int(v) < 65536 or not v:
                s.set("port", int(v or 0))
            else:
                port.setText(str(s.get("port") or ""))
        port.editingFinished.connect(put)
        card.row(name + " proxy", "", [where, port])

