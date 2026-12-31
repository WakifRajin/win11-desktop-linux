"""One connection with everything that can be set for it: the properties page of a Wi-Fi network, and Ethernet."""
from gi.repository import GLib
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import catalog, firewalls, nmedit, system
from ..controls import GAP, Expander, Row, Switch, ask_text
from ..forms import Facts, Form
from ..net import AP, ETHERNET, WIFI, N, addresses
from ..nmedit import V
from ..widgets import FlatButton, FluentMenu
from .firewall import careful
from .netbase import NetPage, change, discard, dns_form, dns_text, drop_list, ip_form, ip_text, push, routes_form, show_key, sign_in_form

PRIORITY = [(100, "Highest"), (10, "High"), (0, "Normal"), (-10, "Low")]
ZONES = {"public": "Public network", "home": "Private network (home)", "work": "Private network (work)", "trusted": "Trusted: lets everything in", "block": "Blocked: refuses everything",
         "drop": "Blocked: answers nothing", "internal": "Internal network", "external": "External network", "dmz": "DMZ"}
SAVES = "Some apps might work differently to reduce data usage when you're connected to this network"
_zones = []         # of firewalld, where it runs


def look_for_zones(then):
    """Only the firewall of Fedora and openSUSE tells public from private networks."""
    name = "org.fedoraproject.FirewallD1"

    def there(v, e):
        if v and v[0]:
            system.call(system.SYSTEM, name, "/org/fedoraproject/FirewallD1", name + ".zone", "getZones", None, lambda v, e: v and (_zones.__setitem__(slice(None), v[0]), then()))
    if _zones:
        then()
    else:
        system.call(system.SYSTEM, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (name,)), there)


def zone_name(zone):
    return ZONES.get(zone, zone[:1].upper() + zone[1:])


class ConnectionView(QWidget):
    """The cards for one connection. set(con, device) says which; the device may be None."""

    def __init__(self, win, kind):
        """kind: wifi, wired or vpn"""
        super().__init__()
        self.win, self.kind, self.con, self.dev = win, kind, None, None
        self.main = {"wifi": nmedit.WIFI, "wired": nmedit.WIRED}.get(kind)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(GAP)
        self.auto = self._switch("Connect automatically when in range" if kind == "wifi" else "Connect automatically", "", "connection", "autoconnect", "b", True, "wifi" if kind == "wifi" else "plug")
        self.zone = drop_list([], "", self.set_zone)
        self.zone_row = self._add(Row("shield", "Network profile type", "What the firewall lets in while you are connected to this network", self.zone))
        self.zone_row.hide()
        self.sign = self._add(Row("key", "Sign-in settings" if kind == "wifi" else "Authentication settings", "", push("Edit", self.edit_sign_in)))
        self.meter = Switch()
        self.meter.clicked.connect(lambda v: self.put({"connection": {"metered": V("i", 1 if v else 2)}}))
        self.meter_row = self._add(Row("rate", "Metered connection", SAVES, self.meter))
        self.random = drop_list(nmedit.RANDOM, "", self.set_random)
        self.random_row = self._add(Row("shield", "Random hardware addresses", "Help protect your privacy by making it harder for people to track your device location when you connect to this network. "
                                        "A change takes effect the next time you connect.", self.random))
        self.ip = self._add(Row("ethernet", "IP assignment", "", push("Edit", self.edit_ip)))
        self.dns = self._add(Row("globe", "DNS server assignment", "", push("Edit", self.edit_dns)))
        self.key = self._add(Row("key", "View Wi-Fi security key", "Also as a QR code to share the network", push("View", lambda: show_key(win, self.con))))
        self.card = self._add(Expander("info", "Properties", "", open_=True))
        self.facts = Facts()
        self.card.add(self.facts)
        self._more()
        if kind == "vpn":
            for w in (self.random_row, self.sign, self.meter_row):
                w.hide()
        if kind != "wifi":
            self.key.hide()
            self.random_row.hide()      # More options has it for a cable
        look_for_zones(lambda: self.sync())

    def _add(self, w):
        self.lay.addWidget(w)
        return w

    def _switch(self, title, text, section, key, sort, default, icon="", into=None, invert=False):
        s = Switch()
        s.read = lambda: bool(self.values(section).get(key, default)) != invert
        s.clicked.connect(lambda v: self.put({section: {key: V(sort, v != invert)}}))
        r = into.row(title, text, s) if into else self._add(Row(icon, title, text, s))
        self.switches = getattr(self, "switches", [])
        self.switches.append(s)
        r.sw = s
        return r

    def _more(self):
        m = self.more = self._add(Expander("sliders", "More options", "Priority, IPv6, routes and other details"))
        self.name = m.row("Name", "", push("Rename", self.rename))
        self.order = drop_list(PRIORITY, 0, lambda v: self.put({"connection": {"autoconnect-priority": V("i", v)}}, False))
        m.row("Priority", "Of the networks in reach, this PC joins the one with the highest priority" if self.kind == "wifi" else "The connection with the highest priority is used first", self.order)
        if self.kind == "wifi":
            self._switch("Connect even if this network is not broadcasting its name", "", nmedit.WIFI, "hidden", "b", False, into=m)
            self.band = drop_list([], "", lambda v: self.put({nmedit.WIFI: {"band": V("s", v) if v else None, "channel": None}}))
            self.band_row = m.row("Network band", "", self.band)
            self.lock = Switch()
            self.lock.clicked.connect(self.set_lock)
            self.lock_row = m.row("Use only this access point", "Do not switch to another one of the same network", self.lock)
            self.saving = drop_list([(0, "As the system is set"), (3, "On"), (2, "Off")], 0, lambda v: self.put({nmedit.WIFI: {"powersave": V("u", v)}}))
            m.row("Wi-Fi power saving", "Uses less power, and may make the connection slower", self.saving)
        if self.main:
            self.mac = m.row("Hardware address", "", push("Edit", self.edit_mac))
        self.v6 = drop_list([("auto", "Automatic"), ("manual", "Manual"), ("link-local", "Only within this network"), ("disabled", "Off")], "auto", self.set_v6)
        m.row("IPv6", "", self.v6)
        self.private = drop_list([(-1, "As the system is set"), (2, "On"), (0, "Off")], -1, lambda v: self.put({"ipv6": {"ip6-privacy": V("i", v)}}))
        m.row("Temporary IPv6 addresses", "Websites see an address that changes, which makes it harder to follow you", self.private)
        self.only = Switch()
        self.only.clicked.connect(lambda v: self.put({n: {"never-default": V("b", v)} for n in ("ipv4", "ipv6")}))
        m.row("Use only for resources on this network", "Internet traffic takes another connection", self.only)
        self.routes = m.row("Routes", "", push("Edit", self.edit_routes))
        if self.main:
            self.mtu = m.row("Largest packet (MTU)", "", push("Edit", self.edit_mtu))
        self.shared = Switch()
        self.shared.clicked.connect(self.set_shared)
        m.row("Other users of this PC can use this connection", "", self.shared)

    # -- values
    def values(self, section):
        return N.saved.get(self.con, {}).get(section, {})

    def set(self, con, dev):
        self.con, self.dev = con, dev
        self.sync()

    def put(self, changes, apply=True):
        change(self.win, self.con, changes, apply)

    def sync(self):
        s = N.saved.get(self.con)
        self.setEnabled(bool(s))
        if not s:
            return
        c, radio = s["connection"], self.values(nmedit.WIFI)
        for sw in self.switches:
            sw.setChecked(sw.read())
        self.zone_row.setVisible(bool(_zones))
        self.zone.set_choices([("", "Default")] + [(z, zone_name(z)) for z in sorted(_zones, key=lambda z: (z not in ("public", "home", "work"), z))], c.get("zone", ""))
        signed = nmedit.X in s
        self.sign.setVisible(self.kind == "wired" or signed)
        eap = dict(nmedit.EAP).get((s.get(nmedit.X, {}).get("eap") or [""])[0], "")
        self.sign.set_text(f"{eap}, {s[nmedit.X].get('identity', '')}".strip(", ") if signed else "Turned off")
        self.meter.setChecked(c.get("metered", 0) in (1, 3))
        kind = nmedit.address_kind(self.values(self.main)) if self.main else ""
        self.random.set_choices(nmedit.RANDOM + ([] if any(k == kind for k, _ in nmedit.RANDOM) else [(kind, "Set by hand")]), kind)
        self.ip.set_text(ip_text(s))
        self.dns.set_text(dns_text(s))
        self.key.setVisible(self.kind == "wifi" and not signed)
        locked = nmedit.KEYS in s and s[nmedit.KEYS].get("key-mgmt") != "owe"
        self.key.set_title("View Wi-Fi security key" if locked else "Share this network")
        self.key.set_text("Also as a QR code to share the network" if locked else "As a QR code for phones")
        self._sync_more(s, c, radio, kind)
        pairs = self.dev.facts() if self.dev and self.dev.con == self.con and self.kind != "vpn" else self.of_vpn() if self.kind == "vpn" else []
        self.card.setVisible(bool(pairs))
        self.facts.set_pairs(pairs)

    def of_vpn(self):
        active = next((a for a in N.tree.all("org.freedesktop.NetworkManager.Connection.Active").values() if a.get("Connection") == self.con and a.get("State") == 2), None)
        return addresses(N.tree, active) if active else []

    def _sync_more(self, s, c, radio, mac):
        self.name.set_text(c.get("id", ""))
        order = c.get("autoconnect-priority", 0)
        self.order.set_choices(PRIORITY + ([] if any(v == order for v, _ in PRIORITY) else [(order, f"Custom ({order})")]), order)
        if self.kind == "wifi":
            can = N.bands() or {2, 5}
            self.band.set_choices([("", "Automatic")] + ([("bg", "2.4 GHz")] if 2 in can else []) + ([("a", "5 GHz")] if 5 in can else []), radio.get("band", ""))
            self.band_row.setVisible(len(can & {2, 5}) > 1)
            fixed = radio.get("bssid")
            self.lock.setChecked(bool(fixed))
            here = bool(self.dev and self.dev.on and self.dev.con == self.con)
            self.lock_row.setVisible(bool(fixed) or here)
            self.lock_row.set_text(":".join(f"{b:02X}" for b in fixed) if fixed else "Do not switch to another one of the same network")
            self.saving.set_value(radio.get("powersave", 0) if radio.get("powersave", 0) in (0, 2, 3) else 0)
        if self.main:
            self.mac.set_text({"": "Of the adapter", "stable": "Random, the same each time for this network", "random": "Random, a new one each time"}.get(mac, mac))
            mtu = self.values(self.main).get("mtu", 0)
            self.mtu.set_text(f"{mtu} bytes" if mtu else "Automatic")
        six, four = s.get("ipv6", {}), s.get("ipv4", {})
        way = six.get("method", "auto")
        self.v6.set_value(way if way in ("manual", "link-local") else "disabled" if way in ("disabled", "ignore") else "auto")
        privacy = six.get("ip6-privacy", -1)
        self.private.set_value(privacy if privacy in (-1, 0) else 2)
        self.only.setChecked(bool(four.get("never-default")))
        routes = nmedit.routes_of(four) + nmedit.routes_of(six)
        self.routes.set_text(", ".join(r[0] for r in routes) or "Automatic")
        self.shared.setChecked(not c.get("permissions"))

    # -- changes
    def rename(self):
        name = ask_text(self.win, "Rename this connection", "The name in the list of connections. The network itself keeps its name.", self.values("connection").get("id", ""), "Save")
        if name:
            self.put({"connection": {"id": V("s", name)}}, False)

    def set_zone(self, zone):
        con = self.con
        in_use = bool(self.dev and self.dev.con == con) or bool(self.of_vpn() if self.kind == "vpn" else ())
        closes = zone in ("block", "drop") or (self.values("connection").get("zone") == "trusted" and zone != "trusted")
        careful(self.win, firewalls.REMOTE if in_use and closes else (),
                lambda: change(self.win, con, {"connection": {"zone": V("s", zone) if zone else None}}, True), self.sync)

    def set_random(self, kind):
        self.put({self.main: nmedit.own_address(kind)}, False)

    def edit_mac(self):
        now = nmedit.address_kind(self.values(self.main))
        by_hand = nmedit.good_mac(now)
        f = Form(self.win, "Hardware address", text="The address other devices of the network see. A change takes effect the next time you connect.",
                 check=lambda v: "Enter an address such as 02:1A:2B:3C:4D:5E." if v["how"] == "hand" and not nmedit.good_mac(v["mac"]) else "",
                 shape=lambda v: f.show_only(mac=v["how"] == "hand"))
        f.choice("how", "Address", [("", "Of the adapter"), ("stable", "Random, the same each time"), ("random", "Random, a new one each time"), ("hand", "Set by hand")], "hand" if by_hand else now)
        f.field("mac", "Hardware address", now if by_hand else "", hint="02:1A:2B:3C:4D:5E")
        v = f.run()
        if v:
            self.set_random(v["mac"].upper() if v["how"] == "hand" else v["how"])

    def edit_mtu(self):
        now = self.values(self.main).get("mtu", 0)
        f = Form(self.win, "Largest packet (MTU)", text="In bytes. Leave it empty to let the system choose.",
                 check=lambda v: "" if not v["mtu"] or v["mtu"].isdigit() and 576 <= int(v["mtu"]) <= 9216 else "Enter a number from 576 to 9216.")
        f.field("mtu", "Size", now or "", hint="1500")
        v = f.run()
        if v:
            self.put({self.main: {"mtu": V("u", int(v["mtu"] or 0))}})

    def set_v6(self, way):
        if way == "manual":
            self.edit_ip()
            self.sync()
            return
        self.put({"ipv6": {"method": V("s", way), "address-data": None, "gateway": None, **({"dns-data": None, "route-data": None} if way == "disabled" else {})}})

    def set_lock(self, on):
        spot = N.tree.get(N.tree.get(self.dev.path, WIFI).get("ActiveAccessPoint", ""), AP) if self.dev else {}
        raw = bytes(int(x, 16) for x in spot.get("HwAddress", "").split(":")) if spot.get("HwAddress") else b""
        self.put({nmedit.WIFI: {"bssid": V("ay", raw) if on and raw else None}}, False)

    def set_shared(self, on):
        self.put({"connection": {"permissions": V("as", [] if on else [f"user:{GLib.get_user_name()}:"])}}, False)

    def edit_ip(self):
        got = ip_form(self.win, N.saved.get(self.con, {}))
        if got:
            self.put(got)

    def edit_dns(self):
        got = dns_form(self.win, N.saved.get(self.con, {}))
        if got:
            self.put(got)

    def edit_routes(self):
        got = routes_form(self.win, N.saved.get(self.con, {}))
        if got:
            self.put(got)

    def edit_sign_in(self):
        con = self.con

        def go(kept, error):
            if error and not str(error):
                return
            got = sign_in_form(self.win, "Edit sign-in settings", nmedit.sign_in_of({**self.values(nmedit.X), **kept}) if self.values(nmedit.X) else None, can_be_off=self.kind == "wired")
            if got is not None:
                change(self.win, con, {nmedit.X: None} if not got else {nmedit.X: {**{k: None for k in ("phase2-autheap", *self.values(nmedit.X)) if k not in got}, **got}})
        if self.values(nmedit.X):
            N.secrets(con, nmedit.X, go)
        else:
            go({}, None)


# ------------------------------------------------------------------------------- pages
def open_properties(win, con):
    """The page of one connection."""
    s = N.saved.get(con)
    if not s:
        return
    if s["connection"].get("type") == nmedit.WIRED:
        win.go("ethernet")
        return
    page = win.make("wifi-properties")
    page.show_one(con)
    win.go("wifi-properties")


class Properties(NetPage):
    """Of one Wi-Fi network: the one that was clicked, or the one in use."""

    def build(self):
        self.con = None
        self.none = self.row("wifi", "Not connected to a Wi-Fi network", "Choose one under Known networks to see its properties.")
        self.state = self.row("wifi", "", "")
        self.toggle, self.forget = push("Connect", self.flip, True), push("Forget", self.drop)
        self.state.put(self.toggle)
        self.state.put(self.forget)
        self.view = self.add(ConnectionView(self.win, "wifi"))
        self.watch()

    def show_one(self, con):
        self.con = con
        self.sync()

    def sync(self):
        dev = N.wifi()
        if self.con not in N.saved:
            self.con = dev.con if dev and dev.con in N.saved else None
        s = N.saved.get(self.con)
        self.none.setVisible(not s)
        self.state.setVisible(bool(s))
        self.view.setVisible(bool(s))
        name = s["connection"].get("id", "") if s else ""
        if catalog.called.get("wifi-properties", "") != name:
            catalog.called["wifi-properties"] = name
            if self.win.current == "wifi-properties":
                self.win.crumbs.set_path(catalog.parents("wifi-properties"))
        if not s:
            return
        self.up = N.active_of(self.con)
        spot = next((x for x in N.spots() if x.saved == self.con), None)
        self.state.set_title(name)
        self.state.set_icon(spot.icon if spot else "wifi")
        self.state.set_text(("Connected" if self.up == 2 else "Connecting" if self.up else "Not connected") + (f", {'secured' if spot.locked else 'open'}" if spot else "" if self.up else ", out of range"))
        self.toggle.setText("Disconnect" if self.up else "Connect")
        self.toggle.accent = not self.up
        self.toggle.updateGeometry()
        self.toggle.setEnabled(bool(self.up or spot))
        self.view.set(self.con, dev)

    def flip(self):
        dev = N.wifi()
        if self.up:
            N.deactivate(self.con, self.tell)
        elif dev:
            N.activate(self.con, self.tell, dev.path)

    def drop(self):
        name = N.saved[self.con]["connection"].get("id", "")
        if self.win.ask("Forget this network?", f"To use “{name}” again you will need its security key.", yes="Forget"):
            N.forget(self.con, self.tell)
            self.con = None
            self.win.go("known-networks", remember=False)


class Ethernet(NetPage):
    """Every wired adapter with the connection it uses."""

    def build(self):
        self.none = self.row("ethernet", "No Ethernet adapter", "This PC has no socket for a network cable, or no driver for it.")
        self.parts = {}
        self.section("Saved connections")
        self.list = self.expander("ethernet", "Network profiles", "Settings for different places. One of them is used at a time.", push("Add", self.add_profile))
        self.watch()

    def profiles(self, dev):
        return [(p, s) for p, s in N.connections(nmedit.WIRED) if s["connection"].get("interface-name", "") in ("", dev.iface)]

    def sync(self):
        devs = {d.path: d for d in N.devices(ETHERNET)}
        for gone in set(self.parts) - set(devs):
            for w in self.parts.pop(gone):
                discard(w)
        for path, d in devs.items():
            if path not in self.parts:
                head, view = Row("ethernet", "", ""), ConnectionView(self.win, "wired")
                head.go = push("Connect", lambda p=path: self.flip(p), True)
                head.put(head.go)
                self.parts[path] = (head, view)
                at = self.col.indexOf(self.none)
                self.col.insertWidget(at, head)
                self.col.insertWidget(at + 1, view)
            head, view = self.parts[path]
            own = self.profiles(d)
            con = d.con if d.con in N.saved else own[0][0] if own else None
            head.con = con
            head.set_title("Ethernet" + (f" ({d.iface})" if len(devs) > 1 else ""))
            head.set_text(d.status() + (f", {N.saved[con]['connection'].get('id', '')}" if con else ""))
            head.go.setText("Disconnect" if d.on or d.connecting else "Connect")
            head.go.accent = not (d.on or d.connecting)
            head.go.updateGeometry()
            head.go.setEnabled(d.state != 20 and bool(con or own))
            view.setVisible(bool(con))
            view.set(con, d)
        self.none.setVisible(not devs)
        self._list()

    def _list(self):
        have = N.connections(nmedit.WIRED)
        seen = [(p, s["connection"].get("id"), N.active_of(p)) for p, s in have]
        if seen == getattr(self, "seen", None):
            return
        self.seen = seen
        self.list.clear()
        for path, s in have:
            up = N.active_of(path)
            more = FlatButton("more", "", "More options", mono=True, pad=8)
            more.attach_menu(lambda p=path: self.menu(p))
            self.list.row(s["connection"].get("id", ""), "In use" if up else "", more)
        if not have:
            self.list.row("No saved connections", "One is made when you plug in a cable.")

    def menu(self, path):
        m = FluentMenu(self)
        dev = next((d for d in N.devices(ETHERNET)), None)
        m.item("Use this connection", lambda: N.activate(path, self.tell, dev.path), icon="check", enabled=bool(dev and dev.state > 20 and not N.active_of(path)))
        m.item("Remove", lambda: self.remove(path), icon="delete")
        return m

    def remove(self, path):
        name = N.saved[path]["connection"].get("id", "")
        if self.win.ask("Remove this connection?", f"The settings of “{name}” will be deleted.", yes="Remove"):
            N.forget(path, self.tell)

    def add_profile(self):
        names = {s["connection"].get("id") for _, s in N.connections(nmedit.WIRED)}
        name = ask_text(self.win, "Add a connection", "Name of the new wired connection. Its addresses can be changed after it was added.", "", "Add",
                        check=lambda t: "There is one with this name already." if t in names else "")
        if name:
            N.add({**nmedit.new(name, nmedit.WIRED), nmedit.WIRED: {}, "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}},
                  lambda p, e: self.tell(e, "The connection was not added."))

    def flip(self, path):
        d = next((x for x in N.devices(ETHERNET) if x.path == path), None)
        if d and (d.on or d.connecting):
            N.disconnect(d, self.tell)
        elif d and self.parts[path][0].con:
            N.activate(self.parts[path][0].con, self.tell, d.path)
