"""NetworkManager: adapters, networks in reach, saved connections. Passwords go over D-Bus only, never into a command."""
from gi.repository import GLib
from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from . import nmedit, system
from .machine import read, size_text
from .nmagent import Agent
from .nmedit import V, bad_password  # noqa: F401 (pages take it from here)

NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
DEV, WIFI, WIRED, AP, ACTIVE, CON, MODEM = (NM + x for x in (".Device", ".Device.Wireless", ".Device.Wired", ".AccessPoint", ".Connection.Active", ".Settings.Connection",
                                                          ".Device.Modem"))
IP4, IP6 = NM + ".IP4Config", NM + ".IP6Config"
ETHERNET, WLAN, BROADBAND = 1, 2, 8
# Adapters that exist only as software; what they are for the user.
VIRTUAL = {10: "Bond", 11: "Virtual LAN", 13: "Bridge", 14: "Virtual adapter", 15: "Team", 16: "Tunnel", 17: "Tunnel", 18: "Virtual LAN", 19: "Virtual LAN", 20: "Virtual Ethernet",
           22: "Virtual adapter", 29: "WireGuard tunnel", 31: "Virtual router"}
OFF, NO_CABLE = 10, 20
# Why an adapter gave up, in words. The numbers are NetworkManager's.
WHY = {5: "The network did not give this PC an address.", 6: "The network did not give this PC an address.", 7: "The network security key isn't correct. Please try again.",
       8: "The network did not answer.", 9: "The network refused the security settings.", 10: "Signing in to the network failed.", 12: "The program for dial-up connections (ppp) could not be started.",
       13: "The provider ended the connection.", 14: "The provider did not accept the connection. Check the user name and password.", 11: "The network took too long to answer.",
       15: "The network did not give this PC an address.", 16: "The network did not give this PC an address.", 17: "The network did not give this PC an address.",
       34: "The SIM card is not ready.", 53: "The network is out of range.", 54: "A connection this one depends on failed."}
GAVE_UP = {6: "The connection took too long.", 7: "The VPN service did not start in time.", 8: "The VPN service could not be started.", 9: "No password was given.",
           10: "The user name or password was not accepted.", 12: "A connection this one depends on failed."}


def _text(ssid):
    return bytes(ssid or b"").decode("utf-8", "replace")


class Device:
    def __init__(self, net, path, p):
        self.net, self.path, self.p = net, path, p
        self.type, self.state, self.iface = p.get("DeviceType"), p.get("State", 0), p.get("Interface", "")

    on = property(lambda s: s.state == 100)
    connecting = property(lambda s: 40 <= s.state < 100)
    active = property(lambda s: s.net.tree.get(s.p.get("ActiveConnection", ""), ACTIVE))
    con = property(lambda s: s.active.get("Connection"))
    name = property(lambda s: s.active.get("Id", ""))
    off = property(lambda s: s.state == OFF)
    kind = property(lambda s: {ETHERNET: "Ethernet", WLAN: "Wi-Fi", BROADBAND: "Cellular"}.get(s.type) or VIRTUAL.get(s.type, "Adapter"))
    icon = property(lambda s: {ETHERNET: "ethernet", WLAN: "wifi", BROADBAND: "cellular"}.get(s.type, "vpn" if s.type in (16, 29) else "displays"))

    def status(self):
        if self.off:        # by the user, or because another service looks after it
            return "Managed by another service" if read(f"/sys/class/net/{self.iface}/operstate") == "up" else "Disabled"
        if self.on:
            return "Connected"
        return "Connecting" if self.connecting else "Network cable unplugged" if self.type == ETHERNET and self.state == NO_CABLE else "Not connected"

    def ip(self):
        return addresses(self.net.tree, self.p)

    def counters(self):
        """Bytes received and sent since the adapter was started, or None."""
        got = [read(f"/sys/class/net/{self.iface}/statistics/{f}") for f in ("rx_bytes", "tx_bytes")]
        return tuple(map(int, got)) if all(g.isdigit() for g in got) else None

    def traffic(self):
        got = self.counters()
        return f"{size_text(got[0])} received, {size_text(got[1])} sent since this PC started" if got else ""

    def facts(self):
        """What the properties card shows: (label, value)."""
        out, t = [], self.net.tree
        w, e = t.get(self.path, WIFI), t.get(self.path, WIRED)
        spot = t.get(w.get("ActiveAccessPoint", ""), AP)
        if spot and self.on:
            s = Spot("", spot)
            out += [("SSID", s.ssid), ("Security type", s.security), ("Network band (channel)", f"{s.band} ({channel(s.freq)})"), ("Signal strength", f"{s.strength}%")]
        speed = w.get("Bitrate", 0) / 1000 if w else e.get("Speed", 0)
        if speed and self.on:
            out.append(("Link speed", f"{speed:.0f} Mbps"))
        return out + self.ip() + self.hardware()

    def hardware(self):
        w, e = self.net.tree.get(self.path, WIFI), self.net.tree.get(self.path, WIRED)
        mac = self.p.get("HwAddress") or w.get("HwAddress") or e.get("HwAddress")
        real = w.get("PermHwAddress") or e.get("PermHwAddress")
        maker, name = hardware_name(self.iface)
        out = [("Manufacturer", maker), ("Description", name), ("Driver", self.p.get("Driver")), ("Driver version", self.p.get("DriverVersion")),
               ("Firmware version", self.p.get("FirmwareVersion")), ("Physical address (MAC)", mac), ("Permanent physical address", real if real and real != mac else ""),
               ("Interface", self.iface), ("MTU", str(self.p.get("Mtu") or ""))]
        return [(k, v) for k, v in out if v and v != "N/A"]


def addresses(tree, p):
    """(label, value) for the addresses of an adapter or a VPN."""
    out = []
    for cfg, iface, word in (("Ip4Config", IP4, "IPv4"), ("Ip6Config", IP6, "IPv6")):
        c = tree.get(p.get(cfg, ""), iface)
        for a in c.get("AddressData", []):
            link = str(a.get("address", "")).startswith("fe80")
            out.append((f"{'Link-local ' if link else ''}{word} address", f"{a.get('address')}/{a.get('prefix')}"))
        if c.get("Gateway"):
            out.append((f"{word} default gateway", c["Gateway"]))
        dns = [d.get("address", "") for d in c.get("NameserverData", [])] or nmedit.dns_of({"dns": c.get("Nameservers", [])}, word.lower())
        if dns:
            out.append((f"{word} DNS servers", ", ".join(dns)))
        if c.get("Domains"):
            out.append((f"{word} DNS domains", ", ".join(c["Domains"])))
    return out


def hardware_name(iface):
    """(manufacturer, model) from the hardware database, by the files udev keeps."""
    try:
        import socket
        entry = read(f"/run/udev/data/n{socket.if_nametoindex(iface)}")
    except OSError:
        return "", ""
    got = dict(line[2:].split("=", 1) for line in entry.splitlines() if line.startswith("E:") and "=" in line)
    return got.get("ID_VENDOR_FROM_DATABASE", ""), got.get("ID_MODEL_FROM_DATABASE", "")


def channel(freq):
    if freq == 2484:
        return 14
    return (freq - 5950) // 5 if freq >= 5925 else (freq - 5000) // 5 if freq >= 4900 else (freq - 2407) // 5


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
        self.owe = bool(keys & 0x1800)
        self.strict = bool(keys & 0x2000)       # WPA3-Enterprise with 192 bits
        self.enterprise = self.enterprise or self.strict
        self.locked = self.enterprise or bool(keys & 0x500) or self.wep
        self.active, self.saved = False, None

    @property
    def security(self):
        if self.enterprise:
            return "WPA3-Enterprise 192-bit" if self.strict else "WPA2-Enterprise"
        return "WPA3-Personal" if self.sae and not self.psk else "WPA2/WPA3-Personal" if self.sae else "WPA2-Personal" if self.psk else "WEP" if self.wep else "Enhanced Open" if self.owe else "Open"

    @property
    def kind(self):
        """One of nmedit.KINDS. A network that offers both WPA2 and WPA3 is joined as WPA2; NetworkManager then takes the better one."""
        return ("eap192" if self.strict else "eap") if self.enterprise else "psk" if self.psk else "sae" if self.sae else "wep" if self.wep else "owe" if self.owe else "open"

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
        self.joining, self.reasons, self.started = set(), {}, False
        self.agent = Agent(lambda con: con in self.joining)

    def start(self):
        if self.started:
            return
        self.started = True
        self.tree.on(CON, "Updated", lambda path, _: self.learn(path))
        self.tree.on(DEV, "StateChanged", lambda path, v: v[0] == 120 and self.reasons.update({path: v[2]}))
        self.tree.on(ACTIVE, "StateChanged", lambda path, v: v[0] == 4 and self.reasons.update({path: v[1]}))
        self.tree.start()
        self.agent.start()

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
            if v and path in self.tree.all(CON):        # it can be removed while the answer is on its way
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
        return sorted((d for d in out if (d.type == kind if kind else d.type in (ETHERNET, WLAN)) and not d.off), key=lambda d: d.iface)

    def adapters(self):
        """All that are hardware, also those that are switched off."""
        out = [Device(self, p, d) for p, d in self.tree.all(DEV).items()]
        return sorted((d for d in out if d.type in (ETHERNET, WLAN, BROADBAND)), key=lambda d: ((ETHERNET, WLAN, BROADBAND).index(d.type), d.iface))

    def virtual(self):
        out = [Device(self, p, d) for p, d in self.tree.all(DEV).items()]
        return sorted((d for d in out if d.type in VIRTUAL and not d.off), key=lambda d: d.iface)

    def wifi(self):
        return next(iter(self.devices(WLAN)), None)

    def device_of(self, con):
        return next((d for d in (Device(self, p, x) for p, x in self.tree.all(DEV).items()) if con and d.con == con), None)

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
        devs = sorted(self.devices() + self.devices(BROADBAND), key=lambda d: (not d.on, d.type))
        d = next((d for d in devs if d.on), None)
        if d:
            full = self.manager.get("Connectivity", 4)
            state = {2: "Action needed, sign in", 3: "No internet"}.get(full, "Connected")
            if d.type == WLAN:
                s = next((s for s in self.spots() if s.active), None)
                return (s.ssid if s else d.name), state + (", secured" if s and s.locked and state == "Connected" else ", open" if s and state == "Connected" else "")
            return ("Ethernet" if d.type == ETHERNET else d.name or "Cellular"), state
        if any(d.connecting for d in devs):
            return next(d for d in devs if d.connecting).name or "Network", "Connecting"
        return "Network", "Not connected" if self.there or self.tree.ready else "Checking"

    # -- changes
    def set_wifi(self, on):
        self.tree.put(ROOT, NM, "WirelessEnabled", "b", on)

    def set_wwan(self, on):
        self.tree.put(ROOT, NM, "WwanEnabled", "b", on)

    def scan(self):
        dev = self.wifi()
        if dev and self.wifi_on:
            self.tree.method(dev.path, WIFI, "RequestScan", GLib.Variant("(a{sv})", ({},)), None)

    def activate(self, con, done, dev=None, ap="/"):
        """done(error) once the connection is up, or has failed."""
        def begun(v, e):
            self.follow(con, v[0], dev, done) if v and not e else done(e)
        self.tree.method(ROOT, NM, "ActivateConnection", GLib.Variant("(ooo)", (con, dev or "/", ap)), begun, 90000)

    def follow(self, con, active, dev, done, limit=120000):
        """NetworkManager answers when it begins to connect. This waits for how it ends."""
        self.joining.add(con)
        self.agent.wrong.discard(con)
        self.reasons.pop(dev, None)
        self.reasons.pop(active, None)
        seen, over = [False], [False]

        def end(error):
            if not over[0]:
                over[0] = True
                self.tree.changed.disconnect(look)
                clock.stop()
                self.joining.discard(con)
                done(error)

        def look():
            now = self.tree.get(active, ACTIVE)
            seen[0] = seen[0] or bool(now)
            if now.get("State") == 2:
                end(None)
            elif now.get("State") == 4 or (seen[0] and not now) or active in self.reasons:
                end(self.why(con, active, dev))
        clock = QTimer(self, singleShot=True, interval=limit, timeout=lambda: end(system.Failed("The network took too long to answer.")))
        clock.start()
        self.tree.changed.connect(look)
        QTimer.singleShot(self.tree.LAG, lambda: over[0] or look())

    def why(self, con, active, dev):
        if con in self.agent.wrong:
            return system.Failed(WHY[7])
        reason = self.reasons.get(active)
        if reason == 2:
            return system.Failed("")        # the user ended it
        return system.Failed(WHY.get(self.reasons.get(dev)) or GAVE_UP.get(reason) or "The connection was ended before it was ready.")

    def disconnect(self, dev, done):
        self.tree.method(dev.path, DEV, "Disconnect", None, lambda v, e: done(e))

    def deactivate(self, con, done):
        path = next((p for p, a in self.tree.all(ACTIVE).items() if a.get("Connection") == con), None)
        if path:
            self.tree.method(ROOT, NM, "DeactivateConnection", GLib.Variant("(o)", (path,)), lambda v, e: done(e))
        else:
            done(None)

    def add_and_activate(self, parts, dev, ap, done):
        """A connection that does not work is not kept."""
        def begun(v, e):
            if e or not v:
                done(e)
                return
            con = v[0]
            self.follow(con, v[1], dev, lambda error: (error and self.forget(con, lambda _: None), done(error)))
        self.tree.method(ROOT, NM, "AddAndActivateConnection", GLib.Variant("(a{sa{sv}}oo)", (parts, dev, ap)), begun, 90000)

    def join(self, spot, password, auto, done, who=None):
        """A network that has not been used before. who: how to sign in to a network of a company or school (nmedit.sign_in)."""
        dev = self.wifi()
        if not dev:
            done(system.Failed("The Wi-Fi adapter is no longer there."))
            return
        parts = {**nmedit.new(spot.ssid, nmedit.WIFI, auto), **nmedit.security(spot.kind, password)}
        if who:
            parts[nmedit.X] = who
        self.add_and_activate(parts, dev.path, spot.path, done)

    def join_hidden(self, name, kind, password, auto, done, who=None):
        dev = self.wifi()
        if not dev:
            done(system.Failed("The Wi-Fi adapter is no longer there."))
            return
        parts = {**nmedit.new(name, nmedit.WIFI, auto), **nmedit.security(kind, password), nmedit.WIFI: {"ssid": V("ay", name.encode()), "hidden": V("b", True)}}
        if who:
            parts[nmedit.X] = who
        self.add_and_activate(parts, dev.path, "/", done)

    def add(self, parts, done):
        """done(path or None, error)"""
        self.tree.method(ROOT + "/Settings", NM + ".Settings", "AddConnection", GLib.Variant("(a{sa{sv}})", (parts,)), lambda v, e: done(v[0] if v else None, e))

    def forget(self, con, done):
        self.tree.method(con, CON, "Delete", None, lambda v, e: done(e if con in self.tree.all(CON) else None))     # gone is gone

    def edit(self, con, changes, done, secrets=()):
        """Changes some values (see nmedit.merge) and leaves all others as they are.

        Without any secret in what is sent, NetworkManager keeps those it has. With one, it takes them for all there are,
        so whoever changes a secret names the sections whose other secrets have to go along.
        """
        def got(v, e):
            if e or not v:
                done(e or system.Failed("This network was removed in the meantime."))
                return
            collect(nmedit.typed(v.get_child_value(0)), list(secrets))

        def collect(parts, left):
            if not left:
                self.tree.method(con, CON, "Update", GLib.Variant("(a{sa{sv}})", (nmedit.merge(parts, changes),)), lambda _, e: (self.learn(con), done(e)))
                return
            name = left.pop()

            def more(v, e):
                if v and not isinstance(v, tuple):
                    for key, value in nmedit.typed(v.get_child_value(0)).get(name, {}).items():
                        parts.setdefault(name, {})[key] = value
                collect(parts, left)
            self.tree.method(con, CON, "GetSecrets", GLib.Variant("(s)", (name,)), more, raw=True)
        if con not in self.saved:
            done(system.Failed("This network was removed in the meantime."))
            return
        system.call(system.SYSTEM, NM, con, CON, "GetSettings", None, got, raw=True)

    def secrets(self, con, section, done):
        """done({key: value}, error)"""
        self.tree.method(con, CON, "GetSecrets", GLib.Variant("(s)", (section,)), lambda v, e: done((v[0] if v else {}).get(section, {}), e))

    def key(self, con, done):
        """The key of a Wi-Fi network: done(text, error)."""
        self.secrets(con, nmedit.KEYS, lambda s, e: done(s.get("psk") or s.get("wep-key0") or "", e))

    def refresh(self, con, done):
        """Brings changed settings into effect. That works without a break for most of them, and with a short one otherwise."""
        dev = self.device_of(con)
        if not dev:
            if self.active_of(con):         # a VPN
                self.deactivate(con, lambda e: done(e) if e else QTimer.singleShot(700, lambda: self.activate(con, done)))
            else:
                done(None)
            return
        self.tree.method(dev.path, DEV, "Reapply", GLib.Variant("(a{sa{sv}}tu)", ({}, 0, 0)), lambda v, e: self.activate(con, done, dev.path) if e else done(None))

    def enable(self, dev, on, done):
        self.tree.put(dev.path, DEV, "Managed", "b", on, lambda v, e: done(e))

    # -- sharing this PC's connection
    def hotspot(self):
        return next(((p, s) for p, s in self.connections("802-11-wireless") if s.get("802-11-wireless", {}).get("mode") == "ap"), (None, None))

    def save_hotspot(self, name, password, band, done):
        """band: "", "bg" (2.4 GHz) or "a" (5 GHz)."""
        old, s = self.hotspot()
        radio = {"ssid": V("ay", name.encode()), "mode": V("s", "ap"), "band": V("s", band) if band else None}
        lock = {"key-mgmt": V("s", "wpa-psk"), "psk": V("s", password), "proto": V("as", ["rsn"]), "pairwise": V("as", ["ccmp"])}
        if old:
            self.edit(old, {nmedit.WIFI: {**radio, "channel": None}, nmedit.KEYS: lock}, lambda e: done(old, e))
            return
        parts = {**nmedit.new("Hotspot", nmedit.WIFI, False), nmedit.WIFI: {k: v for k, v in radio.items() if v is not None}, nmedit.KEYS: lock,
                 "ipv4": {"method": V("s", "shared")}, "ipv6": {"method": V("s", "ignore")}}
        self.add(parts, done)

    def bands(self):
        """What the adapter can do, as far as it says: a set of 2, 5 and 6."""
        caps = self.tree.get(self.wifi().path, WIFI).get("WirelessCapabilities", 0) if self.wifi() else 0
        return {n for bit, n in ((0x200, 2), (0x400, 5), (0x800, 6)) if caps & bit} if caps & 0x100 else set()

    def can_share(self):
        """False when the adapter says it cannot be an access point."""
        caps = self.tree.get(self.wifi().path, WIFI).get("WirelessCapabilities", 0x40) if self.wifi() else 0
        return bool(caps & 0x40)


N = Net()
AIR = None


def airplane():
    """Live properties of the desktop's radio switch."""
    global AIR
    AIR = AIR or system.Props(system.SESSION, "org.gnome.SettingsDaemon.Rfkill", "/org/gnome/SettingsDaemon/Rfkill", "org.gnome.SettingsDaemon.Rfkill")
    return AIR
