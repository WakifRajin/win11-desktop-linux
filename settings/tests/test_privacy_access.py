"""Accessibility, privacy, firewall, device security, Remote Desktop, developers and About, without changing anything.

Settings live in memory, commands that change something are only noted down, and services are made up.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HOME = tempfile.mkdtemp(prefix="win11-privacy-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8", USER="tess")
os.environ.pop("SSH_CONNECTION", None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtTest import QTest

from settle import settle  # noqa: E402
from winsettings import devtools, firewalls, grd, machine, secinfo, system
from winsettings.app import create_app
from winsettings.system import INTERFACE, G


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


# ------------------------------------------------------------------ a made-up computer
firewalls.UFW_CONF = put(HOME + "/ufw/ufw.conf", "# comment\nENABLED=no\n")
firewalls.UFW_DEFAULT = put(HOME + "/ufw/default", 'DEFAULT_INPUT_POLICY="DROP"\n')
firewalls.UFW_APPS = HOME + "/ufw/apps"
put(firewalls.UFW_APPS + "/openssh-server", "[OpenSSH]\ntitle=Secure shell\ndescription=x\nports=22/tcp\n")
put(firewalls.UFW_APPS + "/broken", "no section here\n")
HAS = {"ufw": True, "firewalld": False}
firewalls.ufw_there = lambda: HAS["ufw"]
firewalls.firewalld_there = lambda: HAS["firewalld"]

ADDED = """Added user rules (see 'ufw status' for running firewall):
ufw allow 22/tcp
ufw allow from 192.168.1.0/24 to any port 80 proto tcp comment 'web server'
ufw allow 'Nginx Full'
ufw route allow in on eth0 out on eth1
"""
SECRET = []             # what the keyring holds
STORE = {("background", "background"): {"org.example.Sync": ["yes"]}, ("screencast", "token-1"): {"org.example.Cast": []}, ("devices", "camera"): {"org.example.Cam": ["yes"]},
         ("location", "location"): {"org.example.Map": ["EXACT", "0"]}}
UNITS = "ssh.service disabled enabled\nsshd.service alias -\nssh.socket enabled enabled\n"
LSBLK = {"blockdevices": [{"name": "nvme0n1", "type": "disk", "mountpoint": None, "children": [
    {"name": "p3", "type": "part", "mountpoint": None, "children": [{"name": "root", "type": "crypt", "mountpoint": "/"}]}]}]}
PROPS = {
    "org.freedesktop.NetworkManager": {"ConnectivityCheckAvailable": True, "ConnectivityCheckEnabled": True},
    "org.gnome.RemoteDesktop.Rdp.Server": {"Enabled": False, "Port": -1, "TlsCert": "/var/lib/gnome-remote-desktop/x.crt"},
    "org.freedesktop.bolt1.Device": {"Uid": "u-9", "Name": "Dock", "Vendor": "Acme", "Status": "connected", "Stored": False, "Type": "peripheral"},
}


def service_list(args):
    if "list-unit-files" in args:
        return UNITS
    if "apport" in args:
        return "active\ninactive\ninactive\n"
    return "active\n" if "firewalld" in args or "gnome-remote-desktop.service" in args else "inactive\n"


def lookup(args):
    if args not in STORE:
        return ({}, None)
    return (STORE[args], None)


system.fakes.update({
    "systemctl": service_list, "pkexec": lambda a: ADDED if a[1:4] == ["ufw", "show", "added"] else "ABC123\n" if a[1] == "cat" else "",
    "ss": lambda a: "", "lsblk": lambda a: json.dumps(LSBLK), "openssl": lambda a: "", "grdctl": lambda a: "", "sshd": lambda a: "",
    "ssh-keygen": lambda a: "256 SHA256:abcdef root@pc (ED25519)\n",
    "ip": lambda a: json.dumps([{"ifname": "wlan0", "operstate": "UP", "addr_info": [{"local": "fd00::5", "scope": "global"}, {"local": "192.168.1.5", "scope": "global"}]},
                                {"ifname": "docker0", "operstate": "UP", "addr_info": [{"local": "172.17.0.1", "scope": "global"}]}]),
    "org.freedesktop.impl.portal.PermissionStore.Lookup": lookup,
    "org.freedesktop.impl.portal.PermissionStore.List": lambda a: (sorted(e for t, e in STORE if t == a[0]),),
    "org.freedesktop.DBus.Properties.GetAll": lambda a: (PROPS.get(a[0], {}),),
    "org.freedesktop.DBus.Properties.Get": lambda a: ("HSI:3! (v2.0.20)",),
    "org.freedesktop.fwupd.GetHostSecurityAttrs": lambda a: ([{"Name": "TPM v2.0", "Flags": 1, "Description": "A chip."}, {"Name": "Linux swap", "Flags": 9216, "Description": "Swap."},
                                                              {"Name": "Old", "Flags": 2}],),
    "org.freedesktop.bolt1.Manager.ListDevices": lambda a: (["/org/freedesktop/bolt/devices/u9"],),
    "org.freedesktop.Secret.Service.SearchItems": lambda a: (["/item/1"] if SECRET else [], []),
    "org.freedesktop.Secret.Service.OpenSession": lambda a: ("", "/session/1"),
    "org.freedesktop.Secret.Service.Unlock": lambda a: (a[0], "/"),
    "org.freedesktop.Secret.Item.GetSecret": lambda a: (("/session/1", b"", list(SECRET[0]), "text/plain"),),
    "org.freedesktop.Secret.Collection.CreateItem": lambda a: (SECRET.__setitem__(slice(None), [bytes(a[1][2])]), ("/item/1", "/"))[1],
    "org.gnome.Mutter.DisplayConfig.GetCurrentState": lambda a: (1, [(("eDP-1", "a", "b", "c"), [], {"privacy-screen-state": (False, False)})], [], {}),
})

app = create_app(["settings"])
errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
G(INTERFACE).set("enable-animations", False)

from winsettings.controls import DropButton, Row, Slider, Switch  # noqa: E402
from winsettings.widgets import FluentDialog, PushButton  # noqa: E402
from winsettings.window import SettingsWindow  # noqa: E402

win = SettingsWindow("home")
win.show()
win.resize(1220, 900)


def answer(*steps):
    """Each step is for one window that opens: a dict fills a form, text presses the button with that name."""
    left, seen = list(steps), []

    def look():
        d = next((w for w in app.topLevelWidgets() if isinstance(w, FluentDialog) and w.isVisible() and w not in seen), None)
        if d is None or not d.windowHandle() or not d.windowHandle().isExposed():
            return QTimer.singleShot(20, look)
        seen.append(d)
        step = left.pop(0)
        try:
            for _ in range(3):
                app.processEvents(QEventLoop.ExcludeUserInputEvents)
            if os.environ.get("SHOTS"):
                d.grab().save(os.path.join(os.environ["SHOTS"], f"{d.windowTitle()}-{len(seen)}.png"))
            if isinstance(step, dict):
                for key, value in step.items():
                    w = d.fields[key][1]
                    w._pick(value) if isinstance(w, DropButton) else w.setText(value) if hasattr(w, "setText") else w.setChecked(value)
                assert d.go.isEnabled(), d.wrong.text()
                d.go.click()
            else:
                next(b for b in d.findChildren(PushButton) if b.text() == step).click()
        except Exception as e:      # an open window would block the test for good
            errors.append(f"{d.windowTitle()}: {e!r}")
            d.reject()
        if left:
            QTimer.singleShot(20, look)
    QTimer.singleShot(0, look)


def go(name):
    system.log.clear()
    win.go("home")
    win.go(name)
    settle(60)
    return win.pages[name]


def row(page, title):
    return next(r for r in page.sheet.findChildren(Row) if r.a.text() == title)


def titles(page):
    return [r.a.text() for r in page.sheet.findChildren(Row) if r.isVisibleTo(page)]


def button(where, text):
    return next(b for b in where.findChildren(PushButton) if b.text() == text)


def commands():
    return [x for x in system.log if "." not in x[0]]


def calls(method):
    return [x for x in system.log if x[0].endswith("." + method)]


class Pieces(unittest.TestCase):
    def test_what_is_typed(self):
        self.assertEqual([firewalls.port(x) for x in ("80", " 6000-6010 ", "0", "70000", "9:1", "80;ls", "١")], ["80", "6000:6010", None, None, None, None, None])
        self.assertEqual([firewalls.address(x) for x in ("", "10.0.0.5", "10.0.0.5/24", "fe80::1%eth0", "host", "1.2.3.4 ")], ["", "10.0.0.5", "10.0.0.0/24", None, None, "1.2.3.4"])
        self.assertEqual(firewalls.ufw_rule("allow", "port", "8080", "tcp", ""), ["allow", "8080/tcp"])
        self.assertEqual(firewalls.ufw_rule("deny", "port", "80", "", "10.0.0.1"), ["deny", "from", "10.0.0.1", "to", "any", "port", "80"])
        self.assertEqual(firewalls.ufw_rule("allow", "app", "Nginx Full", "", "10.0.0.0/8"), ["allow", "from", "10.0.0.0/8", "to", "any", "app", "Nginx Full"])
        for bad in (("allow", "port", "6000:6001", "", ""), ("allow", "app", "-x", "", ""), ("allow", "port", "80", "icmp", ""), ("drop", "port", "80", "tcp", ""), ("allow", "port", "80", "tcp", "x")):
            self.assertRaises(ValueError, firewalls.ufw_rule, *bad)
        self.assertEqual(firewalls.fwd_rule("allow", "app", "ssh", "", ""), ("service", "ssh"))
        self.assertEqual(firewalls.fwd_rule("allow", "port", "90:99", "udp", ""), ("port", "90-99", "udp"))
        self.assertEqual(firewalls.fwd_rule("deny", "app", "ssh", "", "fd00::1"), ("rich", 'rule family="ipv6" source address="fd00::1" service name="ssh" reject'))
        self.assertRaises(ValueError, firewalls.fwd_rule, "allow", "app", 'a" drop', "", "")

    def test_ufw_files(self):
        self.assertEqual((firewalls.ufw_on(), firewalls.ufw_policy(), firewalls.ufw_apps()), (False, "deny", {"OpenSSH": ("Secure shell", "22/tcp")}))
        rules = firewalls.ufw_added(ADDED)
        self.assertEqual(rules[1], "allow from 192.168.1.0/24 to any port 80 proto tcp".split())
        self.assertEqual(rules[2], ["allow", "Nginx Full"])
        self.assertEqual(firewalls.ufw_delete(rules[0]), ["ufw", "delete", "allow", "22/tcp"])
        self.assertEqual(firewalls.ufw_delete(rules[3])[:3], ["ufw", "route", "delete"])
        self.assertEqual(firewalls.rule_text(rules[1]), ("Allow incoming: port 80/tcp", "From 192.168.1.0/24"))
        self.assertEqual(firewalls.ufw_added("(None)\nufw allow $(x)\n"), [])

    def test_security_facts(self):
        self.assertEqual(secinfo.encrypted(json.dumps(LSBLK)), (True, True))
        self.assertEqual(secinfo.encrypted('{"blockdevices": [{"type": "part", "mountpoint": "/"}]}'), (False, False))
        self.assertIsNone(secinfo.encrypted("nonsense"))
        self.assertEqual([secinfo.level(x) for x in ("HSI:3! (v2)", "HSI:0 (v1)", "HSI:INVALID:x", "")], [(3, True), (0, False), None, None])
        self.assertEqual(secinfo.open_weaknesses([("a", "Vulnerable"), ("b", "Mitigation: x"), ("c", "KVM: Vulnerable"), ("d", "Not affected")]), ["a", "c"])

    def test_remote_desktop_pieces(self):
        self.assertEqual(grd.unpack(grd.pack("me", "p'w\"d")), ("me", "p'w\"d"))
        self.assertEqual(grd.unpack("rubbish"), ("", ""))
        self.assertTrue(grd.good_words("a", "b\n"))
        pem = put(HOME + "/c.pem", "-----BEGIN CERTIFICATE-----\naGVsbG8=\n-----END CERTIFICATE-----\n")
        self.assertTrue(grd.fingerprint(pem).startswith("2c:f2:4d:ba"))
        self.assertEqual(grd.fingerprint(HOME + "/none"), "")
        self.assertEqual(grd.addresses("broken"), [])
        self.assertNotIn("/CN=a;b", " ".join(grd.openssl_args("k", "c", "a;b")))

    def test_developer_files(self):
        found = devtools.units(UNITS)
        self.assertEqual((found, devtools.unit_to_start(found)), ({"ssh.service": "disabled", "ssh.socket": "enabled"}, "ssh.socket"))
        self.assertEqual(devtools.unit_to_start({"sshd.service": "disabled"}), "sshd.service")
        put(devtools.explorer_file(), '{"theme": "dark"}')
        devtools.explorer_set("show_hidden", True)
        with open(devtools.explorer_file()) as f:
            self.assertEqual(json.load(f), {"theme": "dark", "show_hidden": True})
        put(devtools.terminal_list(), "# mine\na.desktop\nb.desktop\n")
        devtools.set_default_terminal("b.desktop")
        self.assertEqual(devtools.default_terminal(), "b.desktop")

    def test_computer_facts(self):
        put(HOME + "/block/sda/size", "1000\n")
        put(HOME + "/block/sda/device/model", "Disk\n")
        put(HOME + "/block/loop0/size", "1000\n")
        self.assertEqual(machine.drives(HOME + "/block"), [("Disk", 512000)])
        self.assertIn(machine.processor(), machine.processor_line())


class Pages(unittest.TestCase):
    def tearDown(self):
        self.assertEqual(errors, [])

    def test_firewall_ufw(self):
        HAS.update(ufw=True, firewalld=False)
        page = go("firewall")
        self.assertEqual(commands(), [], "opening asks for no password")
        page.on.setChecked(True)        # as if it were on
        answer("Cancel")
        page.on.click()
        settle(60)
        self.assertEqual(([x for x in commands() if x[0] == "pkexec"], page.on.isChecked()), ([], True))
        page.on.setChecked(False)
        page.on.click()         # no remote session and no server: no question
        settle(60)
        self.assertIn(["pkexec", "ufw", "--force", "enable"], system.log)
        button(page.list, "Show rules").click()
        settle(60)
        self.assertIn("Allow incoming: port 22/tcp", titles(page))
        answer("Remove")
        button(row(page, "Allow incoming: port 22/tcp"), "Remove").click()
        settle(60)
        self.assertIn(["pkexec", "ufw", "delete", "allow", "22/tcp"], system.log)
        self.assertNotIn("Allow incoming: port 22/tcp", titles(page))
        answer({"action": "deny", "what": "port", "port": "25", "from": "10.0.0.9"})
        button(page, "Add a rule").click()
        settle(60)
        self.assertIn("pkexec ufw prepend deny from 10.0.0.9 to any port 25 proto tcp".split(), system.log)
        self.assertIn("Block incoming: port 25/tcp", titles(page))
        answer("Allow")
        page.policy._pick("allow")
        settle(60)
        self.assertIn(["pkexec", "ufw", "default", "allow", "incoming"], system.log)

    def test_firewall_warns_and_fails_quietly(self):
        HAS.update(ufw=True, firewalld=False)
        page = go("firewall")
        G("org.gnome.desktop.remote-desktop.rdp").set("enable", True)
        real, told = system.as_admin, []
        system.as_admin = lambda args, done: done("", system.Failed("no luck"))
        win.complain = lambda e, what="": e and told.append((what, str(e)))
        try:
            answer("Turn on")
            page.on.click()
            settle(80)
            self.assertEqual((told, page.on.isChecked()), ([("The firewall was not changed.", "no luck")], False))
        finally:
            system.as_admin = real
            del win.complain
            G("org.gnome.desktop.remote-desktop.rdp").reset("enable")

    def test_remote_ports(self):
        apps = {"Secure": ("Secure shell", "22/tcp")}
        for words, want in ((["allow", "22/tcp"], {22}), (["deny", "Secure"], {22}), (["allow", "from", "10.0.0.22", "to", "any", "port", "3389"], {3389}),
                            (["allow", "20:30/tcp"], {22}), (["allow", "22/udp"], set()), (["allow", "80"], set())):
            self.assertEqual(firewalls.remote_ports(words, apps), want, words)
        self.assertEqual(firewalls.remote_ports_fwd(("service", "ssh")), {22})
        self.assertEqual(firewalls.remote_ports_fwd(("rich", 'rule port port="3389" protocol="tcp" reject')), {3389})

    def test_closing_a_way_in_use_asks(self):
        HAS.update(ufw=True, firewalld=False)
        real = system.fakes["ss"], firewalls.ufw_on, os.environ.pop("SSH_CONNECTION", None)
        system.fakes["ss"] = lambda a: "0 0 192.168.1.5:22 192.168.1.9:50000\n"
        firewalls.ufw_on = lambda: True
        try:
            page = go("firewall")
            before = len(system.log)
            answer({"action": "deny", "what": "port", "port": "22"}, "Cancel")
            button(page, "Add a rule").click()
            settle(120)
            self.assertFalse([x for x in system.log[before:] if x[0] == "pkexec"])
            from winsettings.pages import connection
            real_change, changed = connection.change, []
            connection.change = lambda *a: changed.append(a[2])
            view = type("V", (), {"win": win, "con": "/c", "kind": "wifi", "dev": type("D", (), {"con": "/c"})(), "values": lambda self, s: {},
                                  "sync": lambda self: changed.append("back")})()
            try:
                answer("Cancel")
                connection.ConnectionView.set_zone(view, "drop")
                settle(120)
                self.assertEqual(changed, ["back"])
            finally:
                connection.change = real_change
            page = go("developers")
            page.ssh.setChecked(False)
            answer("Cancel")
            page.turn_ssh(False)
            settle(120)
            self.assertTrue(page.ssh.isChecked())
            self.assertFalse([x for x in system.log[before:] if x[0] == "pkexec"])
            answer("Turn off")
            page.turn_ssh(False)
            settle(120)
            self.assertIn(["pkexec", "systemctl", "disable", "--now"], [x[:4] for x in system.log[before:]])
        finally:
            system.fakes["ss"], firewalls.ufw_on = real[0], real[1]
            if real[2] is not None:
                os.environ["SSH_CONNECTION"] = real[2]

    def test_firewalld(self):
        fwd = "org.fedoraproject.FirewallD1"
        system.fakes.update({
            fwd + ".zone.getZones": lambda a: (["home", "public"],), fwd + ".getDefaultZone": lambda a: ("public",), fwd + ".queryPanicMode": lambda a: (False,),
            fwd + ".zone.getActiveZones": lambda a: ({"public": {"interfaces": ["wlan0"]}},), fwd + ".listServices": lambda a: (["ssh", "http"],),
            fwd + ".zone.getZoneSettings2": lambda a: ({"target": "default", "services": ["ssh"], "ports": [("80", "tcp")], "rules_str": []},),
            fwd + ".config.getZoneByName": lambda a: ("/org/fedoraproject/FirewallD1/config/zone/1",),
        })
        HAS.update(ufw=False, firewalld=True)
        try:
            win.go("home")
            old = win.pages.pop("firewall", None)
            old and old.hide()
            page = go("firewall")
            self.assertIn("Allow service ssh", titles(page))
            self.assertEqual(row(page, "Zone shown below").b.text(), "In use — public: wlan0")
            answer({"what": "app", "app": "http"})
            button(page, "Add a rule").click()
            settle(80)
            self.assertEqual([x[2] for x in calls("addService")], [("public", "http", 0), ("http",)], "now and after a restart")
            answer("Remove")
            button(row(page, "Allow port 80/tcp"), "Remove").click()
            settle(80)
            self.assertEqual([x[2] for x in calls("removePort")], [("public", "80", "tcp"), ("80", "tcp")])
            answer("Block")
            page.panic.click()
            settle(60)
            self.assertTrue(calls("enablePanicMode"))
        finally:
            HAS.update(ufw=True, firewalld=False)

    def test_no_firewall(self):
        HAS.update(ufw=False, firewalld=False)
        try:
            page = go("firewall")
            self.assertNotIn("Firewall", titles(page))
            self.assertEqual(go("privacy").firewall.b.text(), "No firewall is installed")
        finally:
            HAS.update(ufw=True)

    def test_privacy_general(self):
        page = go("privacy")
        self.assertEqual(page.firewall.b.text(), "Turned off (ufw)")
        self.assertTrue(page.checking.isChecked())
        page.checking.click()
        settle(40)
        self.assertEqual(calls("Set")[-1][2][:2], ("org.freedesktop.NetworkManager", "ConnectivityCheckEnabled"))

    def test_permissions(self):
        page = go("location")
        next(c for c in page.rows["org.example.Map"].controls).click()
        settle(40)
        self.assertEqual(calls("SetPermission")[-1][2][3:], ("org.example.Map", ["NONE", "0"]))
        page = go("other-permissions")
        self.assertEqual(sorted(t for t in titles(page) if t.startswith("org.")), [], "the lists are closed at first")
        card = page.cards["background"]
        card.set_open(True)
        next(w for w in card.body.findChildren(Switch)).click()
        settle(40)
        self.assertEqual(calls("SetPermission")[-1][2], ("background", True, "background", "org.example.Sync", ["no"]))
        button(page.cards["screencast"], "Remove").click()
        settle(40)
        self.assertEqual(calls("DeletePermission")[-1][2], ("screencast", "token-1", "org.example.Cast"))
        answer("Remove")
        page.cards["screencast"].clear_button.click()
        settle(40)
        self.assertEqual(calls("Delete")[-1][2], ("screencast", "token-1"))
        self.assertFalse(page.cards["usb"].clear_button.isVisible())

    def test_screen_lock_and_reports(self):
        page = go("screen-lock")
        self.assertIn("Privacy screen", titles(page))
        self.assertIn("Apport", row(go("diagnostics"), "Crash reporting on this PC").b.text())

    def test_device_security(self):
        page = go("device-security")
        self.assertIn("On: the system drive is encrypted", row(page, "Device encryption").b.text())
        self.assertIn("Level 3 of 4 (HSI) · 1 of 2 checks passed", page.firmware.head.b.text())
        button(page.thunder_card, "Always allow").click()
        settle(40)
        self.assertEqual(calls("EnrollDevice")[-1][2], ("u-9", "auto", ""))

    def test_remote_desktop(self):
        s = G("org.gnome.desktop.remote-desktop.rdp")
        SECRET.clear()
        page = go("remote-desktop")
        self.assertEqual(commands(), [], "opening changes nothing")
        self.assertIn("192.168.1.5, fd00::5", page.address.b.text())
        answer("Turn on")
        page.on.click()
        settle(150)
        self.assertTrue(s.get("enable"))
        self.assertTrue(s.get("tls-cert").endswith("rdp-tls.crt"))
        name, password = grd.unpack(SECRET[0].decode())
        self.assertEqual((name, len(password)), ("tess", 12))
        self.assertIn(["systemctl", "--user", "enable", "--now", "gnome-remote-desktop.service"], system.log)
        self.assertFalse([x for x in commands() if password in " ".join(x)], "the password is never part of a command")
        self.assertEqual(page.pass_row.b.text(), "•" * 8)
        page.eye.click()
        self.assertEqual(page.pass_row.b.text(), password)
        answer({"name": "bob", "password": "new words"})
        page.change.click()
        settle(80)
        self.assertEqual(grd.unpack(SECRET[0].decode()), ("bob", "new words"))
        page.on.click()
        settle(60)
        self.assertFalse(s.get("enable"))
        self.assertIn(["systemctl", "--user", "disable", "--now", "gnome-remote-desktop.service"], system.log)

    def test_remote_login(self):
        page = go("remote-desktop")
        self.assertIn("Remote login", titles(page))
        answer({"name": "far", "password": "secret words"})
        page.login.click()
        settle(150)
        self.assertEqual(calls("SetCredentials")[-1][2], ({"username": "far", "password": "secret words"},))
        self.assertIn(["pkexec", "grdctl", "--system", "rdp", "enable"], system.log)
        self.assertFalse([x for x in commands() if "secret words" in x])

    def test_developers(self):
        page = go("developers")
        self.assertEqual((page.ssh.isChecked(), page.command), (False, "ssh tess@192.168.1.5"))
        self.assertIn("starts with this PC", page.ssh_row.b.text())
        answer("Turn on")
        page.ssh.click()
        settle(80)
        self.assertIn(["pkexec", "systemctl", "enable", "--now", "ssh.socket"], system.log)
        page.hidden.click()
        self.assertIn(["explorer", "show_hidden", page.hidden.isChecked()], system.log)

    def test_about(self):
        page = go("about")
        settle(600)
        self.assertIn("Processor", [k for k, _ in page.facts["device"]])
        if "Serial number" in titles(page):
            button(row(page, "Serial number"), "Show").click()
            settle(80)
            self.assertIn(("Serial number", "ABC123"), page.facts["device"])

    def test_system_overview(self):
        page = go("system")
        want = ["Display", "Sound", "Notifications", "Focus", "Power & battery", "Storage", "Multitasking", "For developers", "Remote Desktop", "About"]
        self.assertEqual([t for t in titles(page) if t in want], want)
        self.assertEqual([r.link for r in page.sheet.findChildren(Row) if r.a.text() == "Remote Desktop"], ["page"])

    def test_accessibility(self):
        go("magnifier")
        zoom = G("org.gnome.desktop.a11y.magnifier")
        page = win.pages["magnifier"]
        if zoom.has("brightness-red"):
            next(c for c in row(page, "Brightness").controls if isinstance(c, Slider)).chosen.emit(25)
            self.assertEqual([zoom.get(f"brightness-{c}") for c in ("red", "green", "blue")], [.25] * 3)
        mice = G("org.gnome.desktop.a11y.mouse")
        page = go("a11y-mouse")
        if mice.has("dwell-mode"):
            single = row(page, "Single click")
            self.assertTrue(single.isHidden())
            mice.set("dwell-mode", "gesture")
            settle(30)
            self.assertFalse(single.isHidden())
        for name in ("accessibility", "pointer", "narrator", "a11y-audio", "a11y-keyboard", "visual-effects", "contrast", "text-size"):
            go(name)
            self.assertEqual(commands(), [], name)


if __name__ == "__main__":
    print("platform:", app.platformName(), flush=True)
    ok = unittest.main(exit=False, verbosity=1).result.wasSuccessful() and not errors
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
