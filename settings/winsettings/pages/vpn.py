"""VPN: add by hand or from a file, connect, change, remove."""
import os

from PyQt5.QtWidgets import QFileDialog

from .. import nmedit, system
from .. import vpnkinds as kinds
from ..controls import Row, Switch
from ..forms import Form
from ..net import N
from ..nmedit import V
from ..widgets import FluentDialog
from .connection import ConnectionView
from .netbase import NetPage, change, discard, push

CANT = "Can't connect to the VPN"


class Vpn(NetPage):
    def build(self):
        self.row("vpn", "VPN connections", "Connect to a private network through the internet", push("Add VPN", self.add_vpn, True))
        self.none = self.row("vpn", "No VPN connections", "Add one from a file of your provider, or enter its details.")
        self.rows, self.busy = {}, set()
        self.section("Advanced settings for all VPN connections")
        self.row("bell", "Password questions", "When a password is not saved, the desktop asks for it while connecting.")
        if len(kinds.installed()) < 2:
            self.note("This PC can use WireGuard. Other kinds, such as OpenVPN, need a package of your system, for example network-manager-openvpn-gnome.")
        self.watch()

    def sync(self):
        have = dict(N.connections("vpn", "wireguard"))
        for gone in set(self.rows) - set(have):
            discard(self.rows.pop(gone))
        base = self.col.indexOf(self.none) - len(self.rows)
        for i, (path, s) in enumerate(have.items()):
            c, e = s["connection"], self.rows.get(path)
            if not e:
                e = self.rows[path] = self.card(path, s)
            if self.col.indexOf(e) != base + i:
                self.col.insertWidget(base + i, e)
            state = N.active_of(path)
            e.set_title(c.get("id", ""))
            e.set_text(("Connected" if state == 2 else "Connecting" if state == 1 or path in self.busy else "Not connected") + f", {kinds.name(kinds.kind_of(s))}")
            e.go.setText("Disconnect" if state else "Connect")
            e.go.accent = not state
            e.go.updateGeometry()
            e.auto.setChecked(c.get("autoconnect", True))
        self.none.setVisible(not have)

    def card(self, path, s):
        from ..controls import Expander
        go = push("Connect", lambda: self.toggle(path), True)
        e = Expander("vpn", s["connection"].get("id", ""), "", go)
        e.go, e.auto = go, Switch()
        # A plug-in cannot start by itself: NetworkManager only does that for WireGuard, or together with another connection.
        auto = e.row("Connect automatically", "", e.auto)
        auto.setVisible(kinds.kind_of(s) == "wireguard")
        e.auto.clicked.connect(lambda v: change(self.win, path, {"connection": {"autoconnect": V("b", v)}}, False))
        e.row("Connection properties", "Server and sign-in info", push("Edit", lambda: self.edit(path)))
        more = e.add(Row("", "Advanced options", "Addresses, DNS, routes, and what goes through this VPN", link="page", inside=True))
        more.clicked.connect(lambda: self.open(path))
        e.row("Remove this VPN", "", push("Remove", lambda: self.remove(path)))
        return e

    def open(self, path):
        self.win.make("vpn-properties").show_one(path)
        self.win.go("vpn-properties")

    def toggle(self, path):
        if N.active_of(path):
            N.deactivate(path, lambda e: self.tell(e, CANT))
            return
        self.busy.add(path)

        def done(e):
            self.busy.discard(path)
            self.tell(e, CANT)
            self.sync()
        N.activate(path, done)
        self.sync()

    def remove(self, path):
        name = N.saved[path]["connection"].get("id", "")
        if self.win.ask("Remove this VPN?", f"“{name}” and its sign-in information will be deleted.", yes="Remove"):
            N.forget(path, self.tell)

    # -- adding
    def add_vpn(self):
        d = FluentDialog("Add a VPN connection", self.win, width=440)
        d.text("Most providers offer a file with everything in it: .ovpn for OpenVPN, .conf for WireGuard.")
        d.button("Import a file", "file", accent=True)
        d.button("Enter details", "hand")
        d.button("Cancel")
        how = d.run()
        if how == "file":
            path, _ = QFileDialog.getOpenFileName(self.win, "Import a VPN file", "", "VPN files (*.ovpn *.conf *.pcf *.xml);;All files (*)")
            if path:
                import_file(self.win, path)
        elif how == "hand":
            got = [k for k in kinds.installed()]
            f = Form(self.win, "Add a VPN connection", ok="Next", check=lambda v: "" if v["name"] else "Enter a name for this connection.")
            f.choice("kind", "VPN type", [(k, kinds.name(k)) for k in got], got[-1] if len(got) == 2 else got[0])
            f.field("name", "Connection name", hint="Such as Work")
            v = f.run()
            if v:
                self.create(v["kind"], v["name"])

    def create(self, kind, name):
        def added(path, e):
            self.tell(e, "The VPN was not added.")
        if kind == "wireguard":
            v = wireguard_form(self.win, name, {"private": kinds.new_key(), "peers": [{}]})
            if v:
                add_wireguard(name, v, added)
        else:
            v = plugin_form(self.win, name, kind, {}, {})
            if v:
                N.add({**nmedit.new(name, "vpn", False), "vpn": kinds.plugin_part(kind, v), "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}}, added)

    def edit(self, path):
        s = N.saved.get(path)
        if not s:
            return
        kind, name = kinds.kind_of(s), s["connection"].get("id", "")
        what = "The VPN was not changed."

        def wire(kept, e):
            if e and not str(e):
                return
            v = wireguard_form(self.win, name, kinds.wireguard_values(s, kept))
            if v:
                parts = kinds.wireguard_parts(v)
                for n in ("ipv4", "ipv6"):      # what the advanced options say about the way there stays
                    parts[n].pop("dns-search") if parts[n]["dns-search"] is None else None
                change(self.win, path, parts, what=what)

        def plugin(kept, e):
            if e and not str(e):
                return
            old, words = s.get("vpn", {}).get("data", {}), kept.get("secrets", {})
            v = plugin_form(self.win, name, kind, old, words) if kind in kinds.KINDS else raw_form(self.win, name, old)
            if v is None:
                return
            part = kinds.plugin_part(kind, v, old) if kind in kinds.KINDS else {"data": V("a{ss}", v)}
            if kind in kinds.KINDS and words:       # secrets that the form does not show go along, or they would be lost
                shown = {k[1:]: v[k] for k in v if k.startswith("!")}
                all_ = {**{k: x for k, x in words.items() if k not in shown}, **{k: x for k, x in shown.items() if x}}
                part["secrets"] = V("a{ss}", all_) if all_ else None
            change(self.win, path, {"vpn": part}, what=what)
        N.secrets(path, "wireguard" if kind == "wireguard" else "vpn", wire if kind == "wireguard" else plugin)


def add_wireguard(name, v, done):
    taken = {s["connection"].get("interface-name", "") for s in N.saved.values()} | set(os.listdir("/sys/class/net"))
    parts = nmedit.new(name, "wireguard", False)
    parts["connection"]["interface-name"] = V("s", kinds.interface_name(name, taken))
    more = {k: {a: b for a, b in p.items() if b is not None} for k, p in kinds.wireguard_parts(v).items()}
    N.add({**parts, **more}, done)


def import_file(win, path):
    """WireGuard files are read here. The rest is left to the plug-in, which knows its own files."""
    title = os.path.splitext(os.path.basename(path))[0]
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(1 << 20)
    except OSError as e:
        win.complain(e.strerror, "This file could not be read.")
        return
    try:
        v = kinds.read_conf(text)
    except ValueError:
        kind = "openvpn" if path.endswith((".ovpn", ".conf")) else "vpnc" if path.endswith(".pcf") else "openconnect"
        if kind not in kinds.installed():
            win.tell("Import a VPN file", f"This file is for {kinds.name(kind)}, which this system cannot use yet.", f"Install the package for it, for example network-manager-{kind}-gnome.")
            return
        system.run(["nmcli", "connection", "import", "type", kind, "file", path], lambda _, e: win.complain(e, "This file could not be imported."), write=True)
        return
    bad = kinds.bad_wireguard(v)
    if bad:
        win.tell("Import a VPN file", "This file could not be imported.", bad)
        return
    add_wireguard(title, v, lambda p, e: win.complain(e, "This file could not be imported."))


def plugin_form(win, title, kind, data, secrets):
    fields = kinds.KINDS[kind][1]

    def shape(v):
        for key, _, _ in fields:
            f.show_only(**{key: kinds.shown(kind, key, v)})

    def check(v):
        missing = next((label for key, label, sort in fields if sort == "need" and not v[key]), None)
        return f"Enter: {missing.lower()}." if missing else ""
    f = Form(win, title, check=check, shape=shape)
    f.words(kinds.name(kind), "text2")
    for key, label, sort in fields:
        value = secrets.get(key[1:], "") if key.startswith("!") else data.get(key, "")
        if isinstance(sort, list):
            f.choice(key, label, sort, value or sort[0][0])
        elif sort == "yes":
            f.check(key, label, value == "yes" or not data and key in kinds.ON)
        elif sort == "file":
            f.file(key, label, value, kinds.CERTS)
        else:
            f.field(key, label, value, secret=key.startswith("!"), hint="Leave empty to be asked" if key.startswith("!") else "")
    return f.run()


def raw_form(win, title, data):
    """A kind of VPN this app does not know: every value it keeps, under its own name."""
    f = Form(win, title, text="Settings of this VPN, as its plug-in calls them.")
    for key in sorted(data):
        f.field(key, key, data[key])
    v = f.run()
    return None if v is None else {k: x for k, x in v.items() if x}


def wireguard_form(win, title, v):
    peers = v.get("peers") or [{}]

    def read(got):
        return {**{k: got[k] for k in ("private", "address", "dns", "port", "mtu")},
                "peers": [{k: got[f"{k}{i}"] for k in ("public", "shared", "endpoint", "allowed", "alive")} for i in range(len(peers))]}

    def shape(got):
        good = kinds.good_key(got["private"])
        mine.setText(kinds.public_key(got["private"]) if good else "")
        f.show_only(mine=good)
    f = Form(win, title, check=lambda got: kinds.bad_wireguard(read(got)), shape=shape, width=500)
    f.heading("me", "This PC")
    f.field("private", "Private key", v.get("private", ""), secret=True)
    mine = f.field("mine", "Public key, to give to the other side")
    mine.setReadOnly(True)
    f.field("address", "Address in the VPN", v.get("address", ""), hint="10.0.0.2/24")
    f.field("dns", "DNS servers", v.get("dns", ""), hint="Optional")
    f.field("port", "Listening port", v.get("port", ""), hint="Automatic")
    f.field("mtu", "MTU", v.get("mtu", ""), hint="Automatic")
    for i, p in enumerate(peers):
        f.heading(f"head{i}", "Server" if len(peers) == 1 else f"Peer {i + 1}")
        f.field(f"public{i}", "Public key", p.get("public", ""))
        f.field(f"endpoint{i}", "Address and port", p.get("endpoint", ""), hint="vpn.example.com:51820")
        f.field(f"allowed{i}", "Addresses reached through it", p.get("allowed", "0.0.0.0/0, ::/0"))
        f.field(f"shared{i}", "Pre-shared key", p.get("shared", ""), secret=True, hint="Optional")
        f.field(f"alive{i}", "Keep-alive in seconds", p.get("alive", ""), hint="Off")
    got = f.run()
    return read(got) if got else None


class VpnProperties(NetPage):
    def build(self):
        self.con = None
        self.none = self.row("vpn", "No VPN is chosen", "Choose one on the VPN page.")
        self.view = self.add(ConnectionView(self.win, "vpn"))
        self.view.auto.hide()
        self.watch()

    def show_one(self, con):
        self.con = con
        self.sync()

    def sync(self):
        from .. import catalog
        if self.con not in N.saved:
            self.con = next((p for p, _ in N.connections("vpn", "wireguard")), None)
        s = N.saved.get(self.con)
        self.none.setVisible(not s)
        self.view.setVisible(bool(s))
        name = s["connection"].get("id", "") if s else ""
        if catalog.called.get("vpn-properties", "") != name:
            catalog.called["vpn-properties"] = name
            if self.win.current == "vpn-properties":
                self.win.crumbs.set_path(catalog.parents("vpn-properties"))
        if s:
            self.view.set(self.con, None)
