"""Network & internet: the overview, airplane mode and the proxy."""
import re

from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from ..controls import InfoBar, Label, Page, Switch
from ..forms import SecretField
from ..icons import art
from ..net import BROADBAND, ETHERNET, N, airplane
from ..system import G
from ..usage import since_start
from ..machine import size_text
from ..widgets import TextField
from .connection import open_properties
from .hotspot import turn_hotspot
from .netbase import NetPage, push
from ..common import Panel

PROXY = "org.gnome.system.proxy"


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
        self.name = Label("", 20, weight=QFont.DemiBold, wrap=True)
        self.state = Label("", 12, "text2", wrap=True)
        words.addWidget(self.name)
        words.addWidget(self.state)
        lay.addLayout(words, 1)
        self.used = push("Data usage", lambda: self.win.go("data-usage"))
        self.props = push("Properties", self.open_now)
        lay.addWidget(self.only_wide(self.used, 620))
        lay.addWidget(self.props)
        self.wifi = Switch()
        self.wifi.clicked.connect(N.set_wifi)
        self.wifi_row = self.link("wifi", "Wi-Fi", "Connect, manage known networks, metered network", "wifi")
        self.wifi_row.put(self.wifi)
        self.cable = self.link("ethernet", "Ethernet", "Authentication, IP and DNS settings, metered network", "ethernet")
        self.mobile = self.link("cellular", "Cellular", "Mobile network, roaming, access point", "cellular")
        self.link("vpn", "VPN", "Add, connect, manage", "vpn")
        self.spot = Switch()
        self.spot.clicked.connect(self.toggle_hotspot)
        self.spot_row = self.link("hotspot", "Mobile hotspot", "Share your internet connection", "hotspot")
        self.spot_row.put(self.spot)
        self.link("dial", "Dial-up", "Set up a dial-up internet connection", "dialup")
        self.air = Switch()
        self.air_row = self.link("airplane", "Airplane mode", "Stop all wireless communication", "airplane")
        self.air_row.put(self.air)
        follow_airplane(self, self.air, self.air_row)
        self.link("globe", "Proxy", "Proxy server for Wi-Fi and Ethernet connections", "proxy")
        self.link("displays", "Advanced network settings", "View all network adapters, network reset", "network-status")
        self.watch()

    def now(self):
        """The adapter that carries the internet connection."""
        first = N.manager.get("PrimaryConnection")
        devs = [d for d in N.adapters() if d.on]
        return next((d for d in devs if d.p.get("ActiveConnection") == first), devs[0] if devs else None)

    def open_now(self):
        d = self.now()
        if d and d.type == BROADBAND:
            self.win.go("cellular")
        elif d:
            open_properties(self.win, d.con)

    def sync(self):
        self.gone.setVisible(N.tree.ready and not N.there)
        name, state = N.summary()
        self.name.setText(name)
        d = self.now()
        self.state.setText(state)
        self.pic.setPixmap(art("network", 48, self.devicePixelRatioF()))
        self.props.setVisible(bool(d))
        self.used.setVisible(bool(d) and self.width() >= 620)
        if d:
            self.used.setText(f"Data usage: {size_text(sum(since_start(d.iface)))}")
            self.used.updateGeometry()
        w = N.wifi()
        self.wifi_row.setVisible(bool(w))
        self.spot_row.setVisible(bool(w) and N.can_share())
        self.wifi.setChecked(N.wifi_on)
        self.wifi.setEnabled(not N.wifi_blocked)
        self.wifi_row.set_text("Turned off by a switch on this PC" if N.wifi_blocked else "Connect, manage known networks, metered network")
        self.cable.setVisible(bool(N.devices(ETHERNET)))
        self.mobile.setVisible(bool(N.devices(BROADBAND)))
        con, _ = N.hotspot()
        self.spot.setChecked(bool(con and N.active_of(con)))

    def toggle_hotspot(self, on):
        self.spot.setChecked(not on)
        if not N.hotspot()[0]:
            self.win.go("hotspot")
            return
        turn_hotspot(self.win, on)


def follow_airplane(page, switch, row):
    air, text = airplane(), row.b.text()
    switch.clicked.connect(lambda v: air.set("AirplaneMode", "b", v, lambda _, e: page.tell(e, "Airplane mode could not be switched.")))

    def flying():
        # A PC without any radio has nothing to switch.
        row.setVisible(bool(air.get("HasAirplaneMode")))
        switch.setChecked(bool(air.get("AirplaneMode")))
        switch.setEnabled(not air.get("HardwareAirplaneMode"))
        row.set_text("Turned on by a switch on this PC" if air.get("HardwareAirplaneMode") else text)
    air.changed.connect(flying)
    flying()


class Airplane(NetPage):
    def build(self):
        self.air = Switch()
        self.air_row = self.row("airplane", "Airplane mode", "Turn this on to stop all wireless communication", self.air)
        follow_airplane(self, self.air, self.air_row)
        self.head = self.section("Wireless devices")
        self.wifi, self.blue, self.wwan = Switch(), Switch(), Switch()
        self.wifi_row = self.row("wifi", "Wi-Fi", "", self.wifi)
        self.blue_row = self.row("bluetooth", "Bluetooth", "", self.blue)
        self.wwan_row = self.row("cellular", "Cellular", "", self.wwan)
        self.none = self.row("info", "No wireless devices", "This PC has no Wi-Fi, Bluetooth or cellular adapter.")
        from ..bt import B
        self.bt = B
        self.wifi.clicked.connect(N.set_wifi)
        self.blue.clicked.connect(lambda v: B.power(v, lambda _, e: self.win.complain(e)))
        self.wwan.clicked.connect(N.set_wwan)
        B.changed.connect(self.sync)
        B.start()
        self.watch()

    def sync(self):
        has = bool(N.wifi()), self.bt.there, bool(N.devices(BROADBAND))
        for row, on in zip((self.wifi_row, self.blue_row, self.wwan_row), has):
            row.setVisible(on)
        self.none.setVisible(not any(has))
        self.wifi.setChecked(N.wifi_on)
        self.wifi.setEnabled(not N.wifi_blocked)
        self.wifi_row.set_text(N.summary()[0] if N.wifi() and N.wifi().on and N.summary()[0] != "Ethernet" else "")
        self.blue.setChecked(self.bt.on)
        self.wwan.setChecked(bool(N.manager.get("WwanEnabled")))


class Proxy(Page):
    def build(self):
        s = G(PROXY)
        self.section("Automatic proxy setup")
        find = Switch()

        def finds(*_):
            find.setChecked(s.get("mode") == "auto" and not s.get("autoconfig-url"))
        self.bind(s, "mode", finds, find)
        self.bind(s, "autoconfig-url", finds, find)
        find.clicked.connect(lambda v: (v and s.set("autoconfig-url", ""), s.set("mode", "auto" if v else "none")))
        self.row("search", "Automatically detect settings", "The network tells this PC which proxy to use", find)
        auto = Switch()

        def scripted(*_):
            auto.setChecked(s.get("mode") == "auto" and bool(s.get("autoconfig-url")))

        def script(on):
            if on and not url.text().strip():
                auto.setChecked(False)
                card.set_open(True)
                url.setFocus()
                return
            s.set("autoconfig-url", url.text().strip())
            s.set("mode", "auto" if on else "none")
        auto.clicked.connect(script)
        card = self.expander("globe", "Use setup script", "Enter its address, then turn it on", auto, open_=True)
        url = TextField(s.get("autoconfig-url", ""))
        url.setFixedWidth(300)
        url.setPlaceholderText("Script address")
        self.bind(s, "mode", scripted, auto)
        self.bind(s, "autoconfig-url", lambda v: (v and url.text() != v and url.setText(v), scripted()), auto, url)
        url.editingFinished.connect(lambda: s.get("mode") == "auto" and s.get("autoconfig-url") and url.text().strip() and s.set("autoconfig-url", url.text().strip()))
        card.row("Script address", "", url)
        self.section("Manual proxy setup")
        manual = Switch()
        self.bind(s, "mode", lambda v: manual.setChecked(v == "manual"), manual)
        manual.clicked.connect(lambda v: s.set("mode", "manual" if v else "none"))
        card = self.expander("ethernet", "Use a proxy server", "Use a proxy server for Ethernet and Wi-Fi connections", manual, open_=True)
        for kind, name in (("http", "HTTP"), ("https", "HTTPS"), ("socks", "SOCKS")):
            self.server(card, G(f"{PROXY}.{kind}"), name)
        http = G(f"{PROXY}.http")
        if http.has("use-authentication"):
            card.row("Sign in to the HTTP proxy", "The password is kept in the settings of the desktop, where other programs can read it", self.switch_for(http, "use-authentication"))
            who, word = TextField(http.get("authentication-user", "")), SecretField(http.get("authentication-password", ""))
            for f, name in ((who, "User name"), (word, "Password")):
                f.setFixedWidth(210)
                f.setAccessibleName(f"{name} for the HTTP proxy")
            who.editingFinished.connect(lambda: http.set("authentication-user", who.text().strip()))
            word.editingFinished.connect(lambda: http.set("authentication-password", word.text()))
            self.held(who, http, "authentication-user")
            self.held(word, http, "authentication-password")
            lines = [card.row("User name", "", who), card.row("Password", "", word)]
            self.bind(http, "use-authentication", lambda v: [r.setVisible(bool(v)) for r in lines])
        skip = TextField(", ".join(s.get("ignore-hosts", [])))
        skip.setFixedWidth(300)
        self.bind(s, "ignore-hosts", lambda v: skip.hasFocus() or skip.setText(", ".join(v)), skip)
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
        self.bind(s, "host", lambda v: where.hasFocus() or where.setText(v), where)
        self.bind(s, "port", lambda v: port.hasFocus() or port.setText(str(v or "")), port)
        where.editingFinished.connect(lambda: s.set("host", where.text().strip()))

        def put():
            v = port.text().strip()
            if v.isdigit() and int(v) < 65536 or not v:
                s.set("port", int(v or 0))
            else:
                port.setText(str(s.get("port") or ""))
        port.editingFinished.connect(put)
        card.row(name + " proxy", "", [where, port])
