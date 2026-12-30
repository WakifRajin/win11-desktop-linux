"""Advanced network settings: every adapter, data usage, hardware details and the network reset."""
from PyQt5.QtCore import QTimer

from .. import nmedit, usage
from ..controls import Bar, Switch, ask_text
from ..forms import Facts
from ..net import BROADBAND, ETHERNET, WLAN, N
from ..nmedit import V
from ..system import G
from ..widgets import Check, FluentDialog
from .netbase import NetPage, change, discard, drop_list, ip_form, ip_text, push


class Advanced(NetPage):
    def build(self):
        self.head = self.section("Network adapters")
        self.none = self.row("displays", "No network adapters", "")
        self.cards = {}
        self.virtual = self.expander("displays", "Virtual adapters", "Made by programs such as VPNs, containers and virtual machines")
        self.section("More settings")
        self.link("rate", "Data usage", "What was sent and received", "data-usage")
        self.link("chip", "Hardware and connection properties", "Every detail of all adapters", "hardware")
        self.link("globe", "Proxy", "Proxy server for Wi-Fi and Ethernet connections", "proxy")
        self.row("search", "Check the internet connection", "Asks a server of your system whether it can be reached. This also finds sign-in pages of hotels and airports.", self._check_switch())
        self.link("refresh", "Network reset", "Reset all network adapters to factory settings", "network-reset")
        self.watch()

    def _check_switch(self):
        self.asks = Switch()
        self.asks.clicked.connect(lambda v: N.tree.put("/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", "ConnectivityCheckEnabled", "b", v,
                                                       lambda _, e: (self.win.complain(e), e and self.sync())))
        return self.asks

    def sync(self):
        m = N.manager
        self.asks.parentWidget().setVisible(bool(m.get("ConnectivityCheckAvailable")))
        self.asks.setChecked(bool(m.get("ConnectivityCheckEnabled")))
        devs = {d.path: d for d in N.adapters()}
        for gone in set(self.cards) - set(devs):
            discard(self.cards.pop(gone))
        base = self.col.indexOf(self.none) - len(self.cards)
        for i, (path, d) in enumerate(devs.items()):
            card = self.cards.get(path)
            if not card:
                card = self.cards[path] = self.make_card(path, d)
            if self.col.indexOf(card) != base + i:
                self.col.insertWidget(base + i, card)
            card.dev = d
            same = [x for x in devs.values() if x.type == d.type]
            card.set_title(d.kind + (f" ({d.iface})" if len(same) > 1 else ""))
            maker = next((v for k, v in d.hardware() if k == "Description"), "")
            card.set_text(" | ".join(x for x in (d.status() + (f", {d.name}" if d.on and d.name else ""), maker) if x))
            other = d.status().startswith("Managed")
            card.flip.setText("Enable" if d.off else "Disable")
            card.flip.updateGeometry()
            card.flip.setVisible(not other)
            card.name.setVisible(d.con in N.saved)
            card.name.set_text(d.name)
            card.ip.setVisible(d.con in N.saved)
            card.ip.set_text(ip_text(N.saved.get(d.con, {})))
            card.used.set_text(d.traffic() or "Not known")
        self.none.setVisible(not devs)
        self._virtual()

    def _virtual(self):
        have = [(d.iface, d.kind, tuple(v for k, v in d.ip() if k.endswith("address"))) for d in N.virtual()]
        self.virtual.setVisible(bool(have))
        if have != getattr(self, "seen", None):
            self.seen = have
            self.virtual.clear()
            for iface, kind, where in have:
                self.virtual.row(iface, ", ".join((kind, *where)))

    def make_card(self, path, d):
        flip = push("Disable", lambda: self.flip(path))
        c = self.expander(d.icon, d.kind, "", flip)
        c.flip = flip
        c.used = c.row("Data usage", "")
        c.ip = c.row("IP assignment", "", push("Edit", lambda: self.edit_ip(c.dev.con)))
        c.name = c.row("Rename this connection", "", push("Rename", lambda: self.rename(c.dev.con)))
        self.inner_link(c, "View additional properties", "Everything this connection can be set to", lambda: self.open(c.dev)).link = "page"
        return c

    def open(self, d):
        from .connection import open_properties
        if d.con in N.saved:
            open_properties(self.win, d.con)
        else:
            self.win.go({ETHERNET: "ethernet", WLAN: "wifi", BROADBAND: "cellular"}[d.type])

    def flip(self, path):
        d = self.cards[path].dev
        if not d.off and d.on and not self.win.ask(f"Disable {d.kind}?", "The connection ends, and the adapter stays off until you enable it here or restart this PC.", yes="Disable"):
            return
        N.enable(d, d.off, lambda e: self.win.complain(e, "The adapter could not be switched."))

    def edit_ip(self, con):
        got = ip_form(self.win, N.saved.get(con, {}))
        if got:
            change(self.win, con, got)

    def rename(self, con):
        name = ask_text(self.win, "Rename this connection", "", N.saved[con]["connection"].get("id", ""), "Save")
        if name:
            change(self.win, con, {"connection": {"id": V("s", name)}}, False)


class Hardware(NetPage):
    """The details of each adapter to read and copy."""

    def build(self):
        self.none = self.row("displays", "No network adapters", "")
        self.cards = {}
        self.watch()

    def sync(self):
        devs = {d.path: d for d in N.adapters()}
        for gone in set(self.cards) - set(devs):
            discard(self.cards.pop(gone))
        for path, d in devs.items():
            card = self.cards.get(path)
            if not card:
                card = self.cards[path] = self.expander(d.icon, "", "", open_=True)
                card.facts = Facts()
                card.add(card.facts)
                self.col.insertWidget(self.col.indexOf(self.none), card)
            card.set_title(d.kind + (f" ({d.name})" if d.on and d.name else ""))
            card.set_text(d.status())
            card.facts.set_pairs(d.facts())
        self.none.setVisible(not devs)


class Usage(NetPage):
    def build(self):
        self.days, self.iface = None, None
        self.pick = drop_list([], None, self.choose)
        self.row("ethernet", "Adapter", "", self.pick)
        self.now = self.row("rate", "Since this PC started", "")
        self.card = self.expander("history", "Last 30 days", "", open_=True)
        self.tick = QTimer(self, interval=3000, timeout=self.sync)
        self.watch()

    def opened(self):
        self.tick.start()

        def got(days):
            self.days = days
            self.list_days()
        usage.look(got)

    def closed(self):
        self.tick.stop()

    def choose(self, iface):
        self.iface = iface
        self.sync()
        self.list_days()

    def sync(self):
        devs = N.adapters() + N.virtual()
        choices = [(d.iface, f"{d.kind} ({d.iface})") for d in devs]
        if self.iface not in [c for c, _ in choices]:
            self.iface = next((d.iface for d in devs if d.on), choices[0][0] if choices else None)
            self.list_days()
        if choices != self.pick.choices or self.pick.value != self.iface:
            self.pick.set_choices(choices, self.iface)
        self.now.set_text(usage.words(*usage.since_start(self.iface)) if self.iface else "No network adapters")

    def list_days(self):
        self.card.clear()
        days = (self.days or {}).get(self.iface) or []
        self.card.set_text(usage.words(sum(d[1] for d in days), sum(d[2] for d in days)) if days else "")
        most = max([a + b for _, a, b in days] or [1]) or 1
        for day, a, b in reversed(days):
            r = self.card.row(day, usage.words(a, b), Bar((a + b) / most, 6, width=160))
            r.setMinimumHeight(48)
        if not days:
            self.card.row("Nothing is known about earlier days", "Your system only counts since it was started. With the program vnStat installed, the last 30 days appear here.")


class Reset(NetPage):
    """Forgets everything. It says exactly what, and asks twice."""
    WIFI, VPN = ("802-11-wireless",), ("vpn", "wireguard")

    def build(self):
        self.note("This will remove all networks, passwords and VPN connections that this PC knows, and set the network back to how it was at first. "
                  "You will be disconnected, and you need the security key to join a Wi-Fi network again. Networks of containers and virtual machines stay.")
        self.what = self.expander("info", "What will be removed", "", open_=True)
        self.lines = {k: self.what.row(k) for k in ("Wi-Fi networks", "Wired connections", "VPN connections", "Dial-up connections", "Mobile hotspot", "Cellular connections", "Proxy")}
        self.lines["Wired connections"].set_text("")
        self.button = push("Reset now", self.reset)
        self.main = self.row("refresh", "Network reset", "", self.button)
        self.watch()

    def sync(self):
        n = {"Wi-Fi networks": len(N.known()), "Wired connections": len(N.connections("802-3-ethernet")), "VPN connections": len(N.connections(*self.VPN)),
             "Mobile hotspot": int(bool(N.hotspot()[0])), "Cellular connections": len(N.connections("gsm", "cdma")), "Dial-up connections": len(N.connections("pppoe"))}
        for k, v in n.items():
            self.lines[k].set_text({"Wired connections": f"{v}, replaced by one that gets its addresses automatically", "Mobile hotspot": "Name and password" if v else "Not set up"}.get(k, str(v)))
        for k in ("Cellular connections", "Dial-up connections"):
            self.lines[k].setVisible(bool(n[k]))
        self.lines["Proxy"].set_text("Is turned off" if G("org.gnome.system.proxy").get("mode", "none") != "none" else "Not used")

    def reset(self):
        d = FluentDialog("Network reset", self.win, width=440)
        d.text("Are you sure you want to reset your network settings? This cannot be undone.")
        sure = Check("I know the security key of my Wi-Fi network")
        d.body.addWidget(sure)
        go = d.button("Reset", True)
        go.setEnabled(False)
        sure.toggled.connect(go.setEnabled)
        d.button("Cancel", accent=True)
        if d.run():
            self.button.setEnabled(False)
            reset_all(self.over)

    def over(self, failed):
        self.button.setEnabled(True)
        if failed:
            self.win.tell("Network reset", f"{len(failed)} connections could not be removed.", str(failed[0]))
        else:
            self.win.tell("Network reset", "The network was reset. Choose a Wi-Fi network to connect again.")


def reset_all(done):
    """One after the other. Settings of a cable come last and are replaced, or the adapter would stay without any."""
    wired = N.connections("802-3-ethernet")
    left = [p for p, _ in N.connections("802-11-wireless", "vpn", "wireguard", "pppoe", "gsm", "cdma")] + [p for p, _ in wired]
    failed = []

    def step():
        if left:
            N.forget(left.pop(0), lambda e: (e and failed.append(e), step()))
        elif wired:
            N.add({**nmedit.new("Wired connection", nmedit.WIRED), nmedit.WIRED: {}, "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}},
                  lambda p, e: (e and failed.append(e), done(failed)))
        else:
            done(failed)
    G("org.gnome.system.proxy").set("mode", "none")
    step()
