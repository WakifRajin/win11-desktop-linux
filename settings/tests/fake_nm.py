"""A made-up NetworkManager on a private bus. It behaves like the real one where the app depends on it, and touches nothing.

In a test:  bus = FakeNM.bus(); nm = FakeNM()       (before anything of winsettings is imported)
By itself:  fake_nm.py COMMAND...                   runs a program that sees only this NetworkManager
"""
import os
import subprocess
import sys

from gi.repository import Gio, GLib

V = GLib.Variant
NM, ROOT = "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager"
DEV, WIFI, WIRED, AP, ACTIVE, CON = (NM + x for x in (".Device", ".Device.Wireless", ".Device.Wired", ".AccessPoint", ".Connection.Active", ".Settings.Connection"))
IP4, IP6 = NM + ".IP4Config", NM + ".IP6Config"
METHODS = {
    NM: 'ActivateConnection:ooo:o DeactivateConnection:o: AddAndActivateConnection:a{sa{sv}}oo:oo',
    NM + ".Settings": 'AddConnection:a{sa{sv}}:o', NM + ".AgentManager": 'Register:s: Unregister::',
    DEV: 'Disconnect:: Reapply:a{sa{sv}}tu:', WIFI: 'RequestScan:a{sv}:', CON: 'GetSettings::a{sa{sv}} GetSecrets:s:a{sa{sv}} Update:a{sa{sv}}: Delete::',
    "org.freedesktop.DBus.ObjectManager": "GetManagedObjects::a{oa{sa{sv}}}", "org.freedesktop.DBus.Properties": "GetAll:s:a{sv} Set:ssv: Get:ss:v"}
SECRET = {("802-11-wireless-security", "psk"), ("802-11-wireless-security", "wep-key0"), ("802-1x", "password"), ("802-1x", "private-key-password"),
          ("wireguard", "private-key"), ("vpn", "secrets"), ("gsm", "password"), ("gsm", "pin"), ("pppoe", "password")}


def types(signature):
    """The single types a signature is made of."""
    out, part, deep = [], "", 0
    for c in signature:
        part += c
        deep += (c in "({") - (c in ")}")
        if not deep and c != "a":
            out.append(part)
            part = ""
    return out


def interface(name):
    said = ""
    for one in METHODS[name].split():
        method, takes, gives = one.split(":")
        said += f'<method name="{method}">' + "".join(f'<arg type="{t}" direction="in"/>' for t in types(takes)) + "".join(f'<arg type="{t}" direction="out"/>' for t in types(gives)) + "</method>"
    return Gio.DBusNodeInfo.new_for_xml(f'<node><interface name="{name}">{said}</interface></node>').interfaces[0]


def typed(variant):
    out = {}
    for i in range(variant.n_children()):
        part = variant.get_child_value(i)
        inner = part.get_child_value(1)
        out[part.get_child_value(0).get_string()] = {inner.get_child_value(n).get_child_value(0).get_string(): inner.get_child_value(n).get_child_value(1).get_variant()
                                                     for n in range(inner.n_children())}
    return out


def refused(parts):
    """What the real library says about these settings, where it is installed."""
    try:
        import gi
        gi.require_version("NM", "1.0")
        from gi.repository import NM as lib
    except (ImportError, ValueError):
        return ""
    try:
        c = lib.SimpleConnection.new_from_dbus(V("a{sa{sv}}", parts))
        c.normalize()
        c.verify()
        return ""
    except GLib.Error as e:
        return e.message


def bss(name, strength, freq=2412, rsn=0x188, flags=1, n=1):
    return {"Ssid": V("ay", name.encode()), "Strength": V("y", strength), "Frequency": V("u", freq), "RsnFlags": V("u", rsn), "WpaFlags": V("u", 0),
            "Flags": V("u", flags), "HwAddress": V("s", f"02:00:00:00:01:{n:02x}"), "MaxBitrate": V("u", 540000)}


def wifi_con(name, uuid, key="correct horse", **more):
    return {"connection": {"id": V("s", name), "uuid": V("s", uuid), "type": V("s", "802-11-wireless"), "timestamp": V("t", 1700000000), **more},
            "802-11-wireless": {"ssid": V("ay", name.encode())}, "802-11-wireless-security": {"key-mgmt": V("s", "wpa-psk"), "psk": V("s", key)},
            "ipv4": {"method": V("s", "auto"), "addresses": V("aau", []), "address-data": V("aa{sv}", [])}, "ipv6": {"method": V("s", "auto")}}


def wired_con(name, uuid, **more):
    return {"connection": {"id": V("s", name), "uuid": V("s", uuid), "type": V("s", "802-3-ethernet"), **more}, "802-3-ethernet": {},
            "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}}


class FakeNM:
    @staticmethod
    def bus():
        """A private bus that stands in for both, so that nothing here can reach the real services."""
        old = {k: os.environ.get(k) for k in ("DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}
        bus = Gio.TestDBus.new(Gio.TestDBusFlags.NONE)
        bus.up()            # takes DISPLAY away
        if old["DISPLAY"]:
            os.environ["DISPLAY"] = old["DISPLAY"]
        for name in ("DBUS_SESSION_BUS_ADDRESS", "DBUS_SYSTEM_BUS_ADDRESS"):
            os.environ[name] = bus.get_bus_address()
        if os.environ.get("WIN11_TASKBAR_TEST"):        # in the test shell (session.sh) the session is a private one already
            os.environ["DBUS_SESSION_BUS_ADDRESS"] = old["DBUS_SESSION_BUS_ADDRESS"]
        return bus

    def __init__(self, address=None):
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        self.con = Gio.DBusConnection.new_for_address_sync(address or os.environ["DBUS_SYSTEM_BUS_ADDRESS"], flags, None, None)
        self.log, self.agents, self.keys, self.count = [], [], {"Cafe": "open sesame", "New net": "a good key"}, 100
        self.fail_next = None       # reason with which the next activation fails
        self.settings = {}          # path -> typed settings with secrets
        self.objects = {}
        self.registered = {}
        self.put(ROOT, NM, WirelessEnabled=V("b", True), WirelessHardwareEnabled=V("b", True), WwanEnabled=V("b", True), WwanHardwareEnabled=V("b", True), NetworkingEnabled=V("b", True),
                 Connectivity=V("u", 4), Version=V("s", "1.46.0"), PrimaryConnection=V("o", "/ac/1"), Metered=V("u", 4))
        self.make(ROOT + "/Settings", NM + ".Settings")
        self.make(ROOT + "/AgentManager", NM + ".AgentManager")
        self.make("/org/freedesktop", "org.freedesktop.DBus.ObjectManager")
        spots = {"/ap/1": bss("Home", 82, 5180, 0x588, n=1), "/ap/2": bss("Home", 60, 2437, n=2), "/ap/3": bss("Cafe", 71, 2462, n=3), "/ap/4": bss("Airport", 55, 5500, 0, 0, 4),
                 "/ap/5": bss("University", 48, 5260, 0x288, n=5), "/ap/6": bss("New net", 38, 5975, 0x488, n=6), "/ap/7": bss("", 30, 2412, n=7), "/ap/8": bss("Library", 22, 2412, 0x800, 0, 8)}
        for path, p in spots.items():
            self.put(path, AP, **p)
        for path, name in (("/con/1", "Home"), ("/con/2", "Office"), ("/con/3", "Old phone")):
            self.keep(path, wifi_con(name, f"00000000-0000-4000-8000-00000000000{path[-1]}"))
        self.keep("/con/4", wired_con("Wired connection 1", "00000000-0000-4000-8000-000000000004"))
        self.keep("/con/5", {"connection": {"id": V("s", "Work VPN"), "uuid": V("s", "00000000-0000-4000-8000-000000000005"), "type": V("s", "vpn"), "autoconnect": V("b", False)},
                             "vpn": {"service-type": V("s", NM + ".openvpn"), "data": V("a{ss}", {"remote": "vpn.example.com", "connection-type": "password", "username": "me",
                                                                                              "ca": "/etc/ssl/ca.pem", "password-flags": "0"}), "secrets": V("a{ss}", {"password": "x"})},
                             "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}})
        self.put("/ip4/1", IP4, AddressData=V("aa{sv}", [{"address": V("s", "192.0.2.23"), "prefix": V("u", 24)}]), Gateway=V("s", "192.0.2.1"),
                 NameserverData=V("aa{sv}", [{"address": V("s", "192.0.2.1")}]), Domains=V("as", ["lan"]))
        self.put("/ip6/1", IP6, AddressData=V("aa{sv}", [{"address": V("s", "2001:db8::17"), "prefix": V("u", 64)}, {"address": V("s", "fe80::17"), "prefix": V("u", 64)}]),
                 Gateway=V("s", "fe80::1"), Nameservers=V("aay", []))
        self.device("/dev/w", 2, "wlan9", 100, "/ac/1", ip=True)
        self.put("/dev/w", WIFI, AccessPoints=V("ao", list(spots)), ActiveAccessPoint=V("o", "/ap/1"), Bitrate=V("u", 866700), WirelessCapabilities=V("u", 0x7FF),
                 HwAddress=V("s", "02:00:00:00:00:09"), PermHwAddress=V("s", "02:00:00:00:00:0A"))
        self.device("/dev/e", 1, "eth9", 20, "/")
        self.put("/dev/e", WIRED, Speed=V("u", 1000), HwAddress=V("s", "02:00:00:00:00:0B"), PermHwAddress=V("s", "02:00:00:00:00:0B"))
        self.active("/ac/1", "/con/1", 2, "/dev/w")
        Gio.bus_own_name_on_connection(self.con, NM, Gio.BusNameOwnerFlags.NONE, None, None)

    # -- what there is
    def device(self, path, kind, iface, state, active, ip=False):
        self.put(path, DEV, DeviceType=V("u", kind), Interface=V("s", iface), State=V("u", state), ActiveConnection=V("o", active), Driver=V("s", "fake"), DriverVersion=V("s", "7.0"),
                 FirmwareVersion=V("s", "1.2"), HwAddress=V("s", "02:00:00:00:00:09" if kind == 2 else "02:00:00:00:00:0B"), Managed=V("b", True), Mtu=V("u", 1500), Real=V("b", True),
                 Ip4Config=V("o", "/ip4/1" if ip else "/"), Ip6Config=V("o", "/ip6/1" if ip else "/"), StateReason=V("(uu)", (state, 0)))

    def active(self, path, con, state, dev, kind="802-11-wireless"):
        vpn = bool(self.settings.get(con, {}).get("vpn"))
        self.put(path, ACTIVE, Connection=V("o", con), Id=V("s", self.settings[con]["connection"]["id"].unpack()), State=V("u", state), Devices=V("ao", [dev] if dev else []),
                 Type=V("s", kind), Vpn=V("b", vpn), Ip4Config=V("o", "/ip4/1" if state == 2 else "/"), Ip6Config=V("o", "/"))

    def keep(self, path, parts):
        new = path not in self.settings
        self.settings[path] = parts
        if new:
            self.put(path, CON, Unsaved=V("b", False), Flags=V("u", 0))
        else:
            self.con.emit_signal(None, path, CON, "Updated", None)

    def plain(self, con):
        return {k: {a: b.unpack() for a, b in v.items()} for k, v in self.settings[con].items()}

    def value(self, path, iface, key):
        return self.objects[path][iface][key].unpack()

    def make(self, path, iface):
        for name in (iface, "org.freedesktop.DBus.Properties"):
            if (path, name) not in self.registered:
                self.registered[path, name] = self.con.register_object(path, interface(name), self.asked, None, None)

    def put(self, path, iface, **values):
        new = path not in self.objects or iface not in self.objects[path]
        self.objects.setdefault(path, {}).setdefault(iface, {}).update(values)
        if new:
            if iface in METHODS:
                self.make(path, iface)
            self.con.emit_signal(None, "/org/freedesktop", "org.freedesktop.DBus.ObjectManager", "InterfacesAdded", V("(oa{sa{sv}})", (path, self.objects[path])))
        else:
            self.con.emit_signal(None, path, "org.freedesktop.DBus.Properties", "PropertiesChanged", V("(sa{sv}as)", (iface, values, [])))

    def drop(self, path):
        faces = list(self.objects.pop(path, {}))
        self.settings.pop(path, None)
        for key in [k for k in self.registered if k[0] == path]:
            self.con.unregister_object(self.registered.pop(key))
        self.con.emit_signal(None, "/org/freedesktop", "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", V("(oas)", (path, faces)))

    # -- what it does
    def next(self, kind):
        self.count += 1
        return f"/{kind}/{self.count}"

    def end(self, path, reason, dev=None, why=0):
        if dev:
            self.con.emit_signal(None, dev, DEV, "StateChanged", V("(uuu)", (120, 50, why)))
            self.put(dev, DEV, State=V("u", 30), ActiveConnection=V("o", "/"))
        self.con.emit_signal(None, path, ACTIVE, "StateChanged", V("(uu)", (4, reason)))
        self.drop(path)

    def bring_up(self, con, dev, spot, caller):
        parts = self.settings[con]
        kind = parts["connection"]["type"].unpack()
        path = self.next("ac")
        if kind == "802-3-ethernet":
            dev = "/dev/e"
        elif kind == "802-11-wireless":
            dev = "/dev/w"
        else:
            dev = None
        self.active(path, con, 1, dev, kind)
        if dev:
            self.put(dev, DEV, State=V("u", 50), ActiveConnection=V("o", path))
        ssid = bytes(parts.get("802-11-wireless", {}).get("ssid", V("ay", b"")).unpack()).decode()
        if dev == "/dev/w" and parts["802-11-wireless"].get("mode", V("s", "")).unpack() != "ap":
            spot = spot if spot != "/" else next((p for p, o in self.objects.items() if AP in o and bytes(o[AP]["Ssid"].unpack()).decode() == ssid), "/")
            self.put(dev, WIFI, ActiveAccessPoint=V("o", spot))
        given = (parts.get("802-11-wireless-security", {}).get("psk") or parts.get("802-1x", {}).get("password") or V("s", "")).unpack()

        def finish():
            if con not in self.settings or path not in self.objects:
                return False
            if self.fail_next is not None:
                why, self.fail_next = self.fail_next, None
                self.end(path, 3, dev, why)
            elif ssid in self.keys and given != self.keys[ssid]:
                self.ask_agent(con, caller, lambda: self.end(path, 9, dev, 7))
            else:
                for other in [p for p, o in self.objects.items() if ACTIVE in o and p != path and dev and self.value(p, ACTIVE, "Devices") == [dev]]:
                    self.drop(other)
                self.active(path, con, 2, dev, kind)
                if dev:
                    self.put(dev, DEV, State=V("u", 100), Ip4Config=V("o", "/ip4/1"), Ip6Config=V("o", "/ip6/1"))
            return False
        GLib.timeout_add(60, finish)
        return path

    def ask_agent(self, con, caller, then):
        """As the real one: a wrong key makes it ask for a new one, first where the connection was started."""
        if caller not in self.agents:
            then()
            return

        def got(c, res):
            try:
                c.call_finish(res)
            except GLib.Error as e:
                self.log.append(("agent", Gio.DBusError.get_remote_error(e).rsplit(".", 1)[1]))
            then()
        parts = {k: {a: b for a, b in v.items() if (k, a) not in SECRET} for k, v in self.settings[con].items()}
        self.con.call(caller, ROOT + "/SecretAgent", NM + ".SecretAgent", "GetSecrets",
                      V("(a{sa{sv}}osasu)", (parts, con, "802-11-wireless-security", [], 7)), None, Gio.DBusCallFlags.NONE, -1, None, got)

    def asked(self, con, sender, path, iface, method, args, call):
        a = args.unpack()
        self.log.append((method, path, a))
        no = NM + ".Failed"
        if method == "GetManagedObjects":
            call.return_value(V("(a{oa{sa{sv}}})", (self.objects,)))
        elif method == "GetAll":
            call.return_value(V("(a{sv})", (self.objects.get(path, {}).get(a[0], {}),)))
        elif method == "Set":
            value = args.get_child_value(2).get_variant()
            self.put(path, a[0], **{a[1]: value})
            if a[1] == "Managed":
                self.put(path, DEV, State=V("u", 30 if a[2] else 10), ActiveConnection=V("o", "/"))
            call.return_value(None)
        elif method == "Register":
            self.agents.append(sender)
            call.return_value(None)
        elif method == "GetSettings":
            call.return_value(V("(a{sa{sv}})", ({k: {x: y for x, y in v.items() if (k, x) not in SECRET} for k, v in self.settings[path].items()},)))
        elif method == "GetSecrets":
            call.return_value(V("(a{sa{sv}})", ({a[0]: {x: y for x, y in self.settings[path].get(a[0], {}).items() if (a[0], x) in SECRET}},)))
        elif method in ("Update", "AddConnection", "AddAndActivateConnection"):
            parts = typed(args.get_child_value(0))
            if method == "AddAndActivateConnection":        # the real one fills in what the network tells
                parts.setdefault("802-11-wireless", {}).setdefault("ssid", self.objects.get(a[2], {}).get(AP, {}).get("Ssid", V("ay", b"")))
            bad = refused(parts)
            if bad:
                self.log.append(("refused", path, bad))
                call.return_dbus_error(no, bad)
                return
            if method == "Update":
                old = self.settings[path]
                if not any((k, x) in SECRET for k, v in parts.items() for x in v):
                    for k, x in SECRET:
                        if x in old.get(k, {}) and k in parts:
                            parts[k][x] = old[k][x]
                self.keep(path, parts)
                call.return_value(None)
                return
            new = self.next("con")
            self.keep(new, parts)
            call.return_value(V("(o)", (new,)) if method == "AddConnection" else V("(oo)", (new, self.bring_up(new, a[1], a[2], sender))))
        elif method == "ActivateConnection":
            call.return_value(V("(o)", (self.bring_up(a[0], a[1], a[2], sender),)))
        elif method == "DeactivateConnection":
            devs = self.value(a[0], ACTIVE, "Devices")
            self.end(a[0], 2, devs[0] if devs else None)
            call.return_value(None)
        elif method == "Disconnect":
            self.end(self.value(path, DEV, "ActiveConnection"), 2, path)
            call.return_value(None)
        elif method == "Delete":
            for p in [p for p, o in self.objects.items() if ACTIVE in o and self.value(p, ACTIVE, "Connection") == path]:
                devs = self.value(p, ACTIVE, "Devices")
                self.end(p, 11, devs[0] if devs else None)
            self.drop(path)
            call.return_value(None)
        else:
            call.return_value(None)


if __name__ == "__main__":
    bus = FakeNM.bus()
    nm = FakeNM()
    loop = GLib.MainLoop()
    child = subprocess.Popen(sys.argv[1:])
    GLib.child_watch_add(GLib.PRIORITY_DEFAULT, child.pid, lambda *a: loop.quit())
    loop.run()
    bus.down()
