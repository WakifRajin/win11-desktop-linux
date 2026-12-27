"""NetworkManager: adapters, networks in reach, saved connections. Passwords go over D-Bus only, never into a command."""
import uuid

from gi.repository import GLib
from PyQt5.QtCore import QObject, pyqtSignal

from . import system
from .machine import size_text

NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
DEV, WIFI, WIRED, AP, ACTIVE, CON = (NM + x for x in (".Device", ".Device.Wireless", ".Device.Wired", ".AccessPoint", ".Connection.Active", ".Settings.Connection"))
ETHERNET, WLAN = 1, 2


def _text(ssid):
    return bytes(ssid or b"").decode("utf-8", "replace")


class Device:
    def __init__(self, net, path, p):
        self.net, self.path, self.p = net, path, p
        self.type, self.state, self.iface = p.get("DeviceType"), p.get("State", 0), p.get("Interface", "")

    on = property(lambda s: s.state == 100)
    connecting = property(lambda s: 40 <= s.state < 100)
    active = property(lambda s: s.net.tree.get(s.p.get("ActiveConnection", ""), ACTIVE))
    name = property(lambda s: s.active.get("Id", ""))

    def ip(self):
        """What the properties card shows: (label, value)."""
        out, t = [], self.net.tree
        w, e = t.get(self.path, WIFI), t.get(self.path, WIRED)
        speed = w.get("Bitrate", 0) / 1000 if w else e.get("Speed", 0)
        if speed and self.on:
            out.append(("Link speed", f"{speed:.0f} Mbps"))
        for cfg, iface, word in (("Ip4Config", NM + ".IP4Config", "IPv4"), ("Ip6Config", NM + ".IP6Config", "IPv6")):
            c = t.get(self.p.get(cfg, ""), iface)
            for a in c.get("AddressData", []):
                link = str(a.get("address", "")).startswith("fe80")
                out.append((f"{'Link-local ' if link else ''}{word} address", f"{a.get('address')}/{a.get('prefix')}"))
            if c.get("Gateway"):
                out.append((f"{word} default gateway", c["Gateway"]))
            dns = [d.get("address", "") for d in c.get("NameserverData", [])] or [str(address_text(n)) for n in c.get("Nameservers", [])]
            if dns:
                out.append((f"{word} DNS servers", ", ".join(dns)))
        mac = self.p.get("HwAddress") or w.get("HwAddress") or e.get("HwAddress")
        if mac:
            out.append(("Physical address (MAC)", mac))
        out.append(("Adapter", f"{self.iface} ({self.p.get('Driver', '')})"))
        return out

    def traffic(self):
        got = []
        for f in ("rx_bytes", "tx_bytes"):
            try:
                with open(f"/sys/class/net/{self.iface}/statistics/{f}", encoding="ascii") as h:
                    got.append(int(h.read()))
            except (OSError, ValueError):
                return ""
        return f"{size_text(got[0])} received, {size_text(got[1])} sent since this PC started"


def address_text(raw):
    import ipaddress
    return ipaddress.IPv6Address(bytes(raw)) if not isinstance(raw, int) else ipaddress.IPv4Address(raw.to_bytes(4, "little"))


class Spot:
    """A Wi-Fi network in reach: the strongest of its access points."""

    def __init__(self, path, p):
        self.path, self.ssid, self.strength = path, _text(p.get("Ssid")), p.get("Strength", 0)
        keys = p.get("RsnFlags", 0) | p.get("WpaFlags", 0)
        self.freq = p.get("Frequency", 0)
        self.enterprise = bool(keys & 0x200)
        self.sae = bool(p.get("RsnFlags", 0) & 0x400)
        self.psk = bool(keys & 0x100)
        self.wep = not keys and bool(p.get("Flags", 0) & 1)
        self.owe = bool(keys & 0x800)
        self.locked = bool(keys & 0x700) or self.wep
        self.active, self.saved = False, None

    @property
    def security(self):
        if self.enterprise:
            return "WPA2/WPA3-Enterprise" if self.sae else "WPA2-Enterprise"
        return "WPA3-Personal" if self.sae and not self.psk else "WPA2/WPA3-Personal" if self.sae else "WPA2-Personal" if self.psk else "WEP" if self.wep else "OWE" if self.owe else "Open"

    @property
    def icon(self):
        return "wifi" if self.strength > 72 else "wifi3" if self.strength > 48 else "wifi2" if self.strength > 25 else "wifi1"

    @property
    def band(self):
        return "6 GHz" if self.freq >= 5925 else "5 GHz" if self.freq >= 4900 else "2.4 GHz"


class Net(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.tree = system.Tree(system.SYSTEM, NM, "/org/freedesktop", self)
        self.tree.changed.connect(self._tree)
        self.saved, self._asking = {}, set()        # path -> settings

    def start(self):
        self.tree.start()

    def _tree(self):
        have = self.tree.all(CON)
        for gone in set(self.saved) - set(have):
            del self.saved[gone]
        for path in set(have) - set(self.saved) - self._asking:
            self.learn(path)
        self.changed.emit()

    def learn(self, path):
        self._asking.add(path)

        def got(v, e):
            self._asking.discard(path)
            if v:
                self.saved[path] = v[0]
            if not self._asking:
                self.changed.emit()
        system.call(system.SYSTEM, NM, path, CON, "GetSettings", None, got)

    # -- what there is
    manager = property(lambda s: s.tree.get(ROOT, NM))
    there = property(lambda s: bool(s.manager))
    wifi_on = property(lambda s: bool(s.manager.get("WirelessEnabled")))
    wifi_blocked = property(lambda s: not s.manager.get("WirelessHardwareEnabled", True))

    def devices(self, kind=None):
        out = [Device(self, p, d) for p, d in self.tree.all(DEV).items()]
        return sorted((d for d in out if (d.type == kind if kind else d.type in (ETHERNET, WLAN)) and d.state != 10), key=lambda d: d.iface)

    def wifi(self):
        return next(iter(self.devices(WLAN)), None)

    def connections(self, *types):
        out = [(p, s) for p, s in self.saved.items() if s.get("connection", {}).get("type") in types]
        return sorted(out, key=lambda x: x[1]["connection"].get("id", "").casefold())

    def known(self):
        return [(p, s) for p, s in self.connections("802-11-wireless") if s.get("802-11-wireless", {}).get("mode") != "ap"]

    def spots(self):
        dev = self.wifi()
        if not dev:
            return []
        w = self.tree.get(dev.path, WIFI)
        now = w.get("ActiveAccessPoint")
        known = {_text(s.get("802-11-wireless", {}).get("ssid")): p for p, s in self.known()}
        best = {}
        for path in w.get("AccessPoints", []):
            p = self.tree.get(path, AP)
            if not p:
                continue
            s = Spot(path, p)
            if not s.ssid:
                continue
            s.active = path == now and (dev.on or dev.connecting)
            s.saved = known.get(s.ssid)
            old = best.get(s.ssid)
            if not old or s.active or (s.strength > old.strength and not old.active):
                best[s.ssid] = s
        return sorted(best.values(), key=lambda s: (not s.active, not s.saved, -s.strength))

    def active_of(self, con):
        """The state of a saved connection: 0 off, 1 connecting, 2 connected."""
        return next((a.get("State", 0) for a in self.tree.all(ACTIVE).values() if a.get("Connection") == con and a.get("State") in (1, 2)), 0)

    def summary(self):
        """Name and state for the header and the network page."""
        devs = sorted(self.devices(), key=lambda d: (not d.on, d.type))
        d = next((d for d in devs if d.on), None)
        if d:
            full = self.manager.get("Connectivity", 4)
            state = {2: "Action needed, sign in", 3: "No internet"}.get(full, "Connected")
            if d.type == WLAN:
                s = next((s for s in self.spots() if s.active), None)
                return (s.ssid if s else d.name), state + (", secured" if s and s.locked and state == "Connected" else ", open" if s and state == "Connected" else "")
            return "Ethernet", state
        if any(d.connecting for d in devs):
            return next(d for d in devs if d.connecting).name or "Network", "Connecting"
        return "Network", "Not connected" if self.there or self.tree.ready else "Checking"

    # -- changes
    def set_wifi(self, on):
        self.tree.put(ROOT, NM, "WirelessEnabled", "b", on)

    def scan(self):
        dev = self.wifi()
        if dev and self.wifi_on:
            self.tree.method(dev.path, WIFI, "RequestScan", GLib.Variant("(a{sv})", ({},)), None)

    def activate(self, con, done, dev=None, ap="/"):
        self.tree.method(ROOT, NM, "ActivateConnection", GLib.Variant("(ooo)", (con, dev or "/", ap)), lambda v, e: done(e), 90000)

    def disconnect(self, dev, done):
        self.tree.method(dev.path, DEV, "Disconnect", None, lambda v, e: done(e))

    def deactivate(self, con, done):
        path = next((p for p, a in self.tree.all(ACTIVE).items() if a.get("Connection") == con), None)
        if path:
            self.tree.method(ROOT, NM, "DeactivateConnection", GLib.Variant("(o)", (path,)), lambda v, e: done(e))

    def join(self, spot, password, auto, done):
        """A network that has not been used before."""
        s = {"connection": {"id": GLib.Variant("s", spot.ssid), "type": GLib.Variant("s", "802-11-wireless"), "autoconnect": GLib.Variant("b", auto)}}
        if not self.wifi():
            done(system.Failed("The Wi-Fi adapter is no longer there."))
            return
        s.update(secrets(spot.sae and not spot.psk, spot.wep, password))
        self.tree.method(ROOT, NM, "AddAndActivateConnection", GLib.Variant("(a{sa{sv}}oo)", (s, self.wifi().path, spot.path)), lambda v, e: done(e), 90000)

    def join_hidden(self, name, password, done):
        s = {"connection": {"id": GLib.Variant("s", name), "type": GLib.Variant("s", "802-11-wireless")},
             "802-11-wireless": {"ssid": GLib.Variant("ay", name.encode()), "hidden": GLib.Variant("b", True)}}
        if not self.wifi():
            done(system.Failed("The Wi-Fi adapter is no longer there."))
            return
        s.update(secrets(False, False, password))
        self.tree.method(ROOT, NM, "AddAndActivateConnection", GLib.Variant("(a{sa{sv}}oo)", (s, self.wifi().path, "/")), lambda v, e: done(e), 90000)

    def forget(self, con, done):
        self.tree.method(con, CON, "Delete", None, lambda v, e: done(e))

    def modify(self, con, changes, done):
        """nmcli keeps the saved passwords when it changes something else."""
        if con not in self.saved:
            done(system.Failed("This network was removed in the meantime."))
            return
        s = self.saved[con]["connection"]["uuid"]
        args = [x for pair in changes for x in pair]
        system.run(["nmcli", "connection", "modify", "uuid", s] + args, lambda _, e: (self.learn(con), done(e)), write=True)

    # -- sharing this PC's connection
    def hotspot(self):
        return next(((p, s) for p, s in self.connections("802-11-wireless") if s.get("802-11-wireless", {}).get("mode") == "ap"), (None, None))

    def save_hotspot(self, name, password, done):
        old, _ = self.hotspot()
        s = {"connection": {"id": GLib.Variant("s", "Hotspot"), "uuid": GLib.Variant("s", str(uuid.uuid4())), "type": GLib.Variant("s", "802-11-wireless"),
                            "autoconnect": GLib.Variant("b", False)},
             "802-11-wireless": {"ssid": GLib.Variant("ay", name.encode()), "mode": GLib.Variant("s", "ap")},
             "802-11-wireless-security": {"key-mgmt": GLib.Variant("s", "wpa-psk"), "psk": GLib.Variant("s", password)},
             "ipv4": {"method": GLib.Variant("s", "shared")}, "ipv6": {"method": GLib.Variant("s", "ignore")}}

        def added(v, e):
            if not e and old:
                self.forget(old, lambda _: None)
            done(v[0] if v else None, e)
        self.tree.method(ROOT + "/Settings", NM + ".Settings", "AddConnection", GLib.Variant("(a{sa{sv}})", (s,)), added)


def secrets(sae, wep, password):
    if not password:
        return {}
    if wep:
        return {"802-11-wireless-security": {"key-mgmt": GLib.Variant("s", "none"), "wep-key0": GLib.Variant("s", password)}}
    return {"802-11-wireless-security": {"key-mgmt": GLib.Variant("s", "sae" if sae else "wpa-psk"), "psk": GLib.Variant("s", password)}}


def bad_password(text, sae=False):
    if sae or not text:
        return ""
    if len(text) == 64 and all(c in "0123456789abcdefABCDEF" for c in text):
        return ""
    return "" if 8 <= len(text.encode()) <= 63 else "The network security key must have 8 to 63 characters."


N = Net()
AIR = None


def airplane():
    """Live properties of the desktop's radio switch."""
    global AIR
    AIR = AIR or system.Props(system.SESSION, "org.gnome.SettingsDaemon.Rfkill", "/org/gnome/SettingsDaemon/Rfkill", "org.gnome.SettingsDaemon.Rfkill")
    return AIR
