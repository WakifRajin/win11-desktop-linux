"""Wi-Fi, wired, VPN and the rest of the network pages, against a made-up NetworkManager on a private bus."""
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = tempfile.mkdtemp(prefix="win11-network-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", LC_ALL="C.UTF-8")
os.environ.pop("WIN11_SETTINGS_DRY", None)
sys.path[:0] = [HERE, os.path.join(HERE, "..")]
from fake_nm import FakeNM

BUS = FakeNM.bus()
NMX = FakeNM()
os.environ["PATH"] = HOME + "/bin"         # no command of this computer can be reached

from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtTest import QTest

from winsettings import net, nmedit, qr, system
from winsettings.app import create_app
from winsettings.nmedit import V
from winsettings.system import INTERFACE, G

assert not system.DRY and os.environ["DBUS_SYSTEM_BUS_ADDRESS"] == BUS.get_bus_address()
errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
app = create_app(["settings"])
G(INTERFACE).set("enable-animations", False)
N = net.N


def wait(what, seconds=5):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        QTest.qWait(10)
    return what()


def result(start):
    """Runs start(done) and waits for what done is given."""
    box = []
    start(lambda *a: box.append(a))
    assert wait(lambda: box), "no answer"
    return box[0]


N.start()
assert wait(lambda: N.there and len(N.saved) == 5 and N.agent.reg and NMX.agents)


def spot(name):
    return next(s for s in N.spots() if s.ssid == name)


class Pieces(unittest.TestCase):
    def test_masks(self):
        self.assertEqual([nmedit.prefix(t) for t in ("24", "255.255.255.0", "255.255.254.0", "32")], [24, 24, 23, 32])
        for bad in ("255.0.255.0", "33", "0", "x", ""):
            self.assertRaises(ValueError, nmedit.prefix, bad)
        self.assertEqual((nmedit.prefix("64", True), nmedit.mask(20)), (64, "255.255.240.0"))

    def test_qr(self):
        self.assertEqual(nmedit.qr_text('a;b"c', "p:w\\", "psk", True), 'WIFI:T:WPA;S:a\\;b\\"c;P:p\\:w\\\\;H:true;;')
        self.assertEqual(nmedit.qr_text("Open", "", "open"), "WIFI:T:nopass;S:Open;;")
        for n, size in ((14, 21), (26, 25), (150, 49), (180, 53), (213, 57)):
            text = ("WIFI:T:WPA;S:x;P:" + "abc7" * 60)[:n]
            m = qr.matrix(text)
            self.assertEqual({len(m), *map(len, m)}, {size})
            read = scan(m)
            if read is not None:
                self.assertEqual(read, text)
        self.assertRaises(ValueError, qr.matrix, "x" * 214)

    def test_channels(self):
        self.assertEqual([net.channel(f) for f in (2412, 2462, 2484, 5180, 5825, 5955, 6415)], [1, 11, 14, 36, 165, 1, 93])

    def test_addresses(self):
        self.assertTrue(nmedit.good_mac("02:11:22:33:44:55"))
        self.assertFalse(nmedit.good_mac("03:11:22:33:44:55") or nmedit.good_mac("02-11"))
        self.assertEqual(nmedit.address_kind({"assigned-mac-address": "permanent"}), "")
        with self.assertRaises(ValueError):
            nmedit.ip_part(False, "10.0.0.300", "24", "")
        with self.assertRaises(ValueError):
            nmedit.dns_part(True, ["1.1.1.1"])


def scan(matrix):
    """Reads the code with the library that phones' apps use, where it is installed."""
    import ctypes as C
    try:
        z = C.CDLL("libzbar.so.0")
    except OSError:
        return None
    for f in ("zbar_image_scanner_create", "zbar_image_create", "zbar_image_first_symbol"):
        getattr(z, f).restype = C.c_void_p
    z.zbar_symbol_get_data.restype = C.c_char_p
    k, edge = 6, 4
    side = (len(matrix) + 2 * edge) * k
    raw = b"".join(bytes(0 if edge <= x // k < len(matrix) + edge and edge <= y // k < len(matrix) + edge and matrix[y // k - edge][x // k - edge] else 255
                         for x in range(side)) for y in range(side))
    s, i = C.c_void_p(z.zbar_image_scanner_create()), C.c_void_p(z.zbar_image_create())
    z.zbar_image_set_format(i, C.c_ulong(int.from_bytes(b"Y800", "little")))
    z.zbar_image_set_size(i, side, side)
    z.zbar_image_set_data(i, raw, C.c_ulong(len(raw)), None)
    z.zbar_scan_image(s, i)
    found = z.zbar_image_first_symbol(i)
    return z.zbar_symbol_get_data(C.c_void_p(found)).decode() if found else ""


class Joining(unittest.TestCase):
    def setUp(self):
        result(lambda done: N.activate("/con/1", done, "/dev/w"))
        self.before = set(NMX.settings)

    def made(self):
        return set(NMX.settings) - self.before

    def tearDown(self):
        for path in self.made():
            result(lambda done, p=path: N.forget(p, done))
        self.assertTrue(wait(lambda: set(N.saved) == set(NMX.settings)))

    def test_list(self):
        self.assertEqual([(s.ssid, s.kind) for s in N.spots()], [("Home", "psk"), ("Cafe", "psk"), ("Airport", "open"), ("University", "eap"), ("New net", "sae"), ("Library", "owe")])
        self.assertTrue(spot("Home").active)

    def test_right_key(self):
        self.assertEqual(result(lambda done: N.join(spot("Cafe"), "open sesame", False, done)), (None,))
        con, = self.made()
        self.assertEqual(NMX.plain(con)["802-11-wireless-security"], {"key-mgmt": "wpa-psk", "psk": "open sesame"})
        self.assertFalse(NMX.plain(con)["connection"]["autoconnect"])
        self.assertTrue(wait(lambda: spot("Cafe").active))

    def test_wrong_key_is_said_here_and_not_kept(self):
        error, = result(lambda done: N.join(spot("Cafe"), "not the key", True, done))
        self.assertIn("key isn't correct", str(error))
        self.assertIn(("agent", "UserCanceled"), NMX.log, "GNOME Shell must not ask as well")
        self.assertTrue(wait(lambda: not self.made()))

    def test_other_failures(self):
        NMX.fail_next = 17
        error, = result(lambda done: N.join(spot("Airport"), "", True, done))
        self.assertIn("address", str(error))

    def test_every_kind_is_valid(self):
        who = nmedit.sign_in({"eap": "peap", "identity": "me", "password": "pw", "system_ca": True, "domain": "example.org"})
        for name, key, extra in (("Airport", "", None), ("New net", "a good key", None), ("Library", "", None), ("University", "", who)):
            self.assertEqual(result(lambda done: N.join(spot(name), key, True, done, extra)), (None,), name)
        kinds = {NMX.plain(c)["connection"]["id"]: NMX.plain(c).get("802-11-wireless-security", {}).get("key-mgmt") for c in self.made()}
        self.assertEqual(kinds, {"Airport": None, "New net": "sae", "Library": "owe", "University": "wpa-eap"})

    def test_hidden(self):
        for kind, key in (("open", ""), ("psk", "12345678"), ("sae", "x"), ("wep", "abcde")):
            self.assertEqual(result(lambda done: N.join_hidden("Secret " + kind, kind, key, True, done)), (None,), kind)
        self.assertTrue(all(NMX.plain(c)["802-11-wireless"]["hidden"] for c in self.made()))

    def test_sign_in_round_trip(self):
        for v in ({"eap": "ttls", "identity": "me", "inner": "pap", "password": "p", "ca": "/a b.pem", "anonymous": "x"}, {"eap": "pwd", "identity": "me", "password": "p"},
                  {"eap": "tls", "identity": "me", "cert": "/c.pem", "key": "/k.pem", "key_password": "z"}):
            got = nmedit.sign_in_of({k: x.unpack() for k, x in nmedit.sign_in(v).items()})
            self.assertEqual({k: got[k] for k in v}, v)


class Editing(unittest.TestCase):
    def edit(self, con, changes, **more):
        self.assertEqual(result(lambda done: N.edit(con, changes, done, **more)), (None,))
        return NMX.plain(con)

    def test_secrets_stay(self):
        got = self.edit("/con/2", {"connection": {"autoconnect-priority": V("i", 10), "metered": V("i", 1)}})
        self.assertEqual((got["connection"]["autoconnect-priority"], got["802-11-wireless-security"]["psk"], got["connection"]["timestamp"]), (10, "correct horse", 1700000000))
        self.assertTrue(wait(lambda: N.saved["/con/2"]["connection"].get("metered") == 1))

    def test_new_secret_keeps_the_others(self):
        self.edit("/con/2", {"802-11-wireless-security": {"wep-key0": V("s", "abcde")}}, secrets=["802-11-wireless-security"])
        self.assertEqual(NMX.plain("/con/2")["802-11-wireless-security"]["psk"], "correct horse")

    def test_ip(self):
        got = self.edit("/con/2", {"ipv4": {**nmedit.ip_part(False, "10.0.0.5", "255.255.255.0", "10.0.0.1"), **nmedit.dns_part(False, ["1.1.1.1", "9.9.9.9"])},
                                   "ipv6": {**nmedit.ip_part(True, "2001:db8::5", "64", ""), **nmedit.dns_part(True, ["2606:4700:4700::1111"])}})
        self.assertEqual(got["ipv4"], {"method": "manual", "address-data": [{"address": "10.0.0.5", "prefix": 24}], "gateway": "10.0.0.1", "dns-data": ["1.1.1.1", "9.9.9.9"], "ignore-auto-dns": True})
        self.assertEqual(got["ipv6"]["dns-data"], ["2606:4700:4700::1111"])
        lines = [("10.9.0.0/16", "10.0.0.9", "5"), ("10.8.1.1/16", "", "")]
        got = self.edit("/con/2", {"ipv4": {"route-data": nmedit.routes(lines, False)}})
        self.assertEqual(nmedit.routes_of(got["ipv4"]), [("10.9.0.0/16", "10.0.0.9", "5"), ("10.8.0.0/16", "", "")])
        got = self.edit("/con/2", {"ipv4": {**nmedit.ip_auto(False), **nmedit.dns_part(False, [])}, "ipv6": nmedit.ip_auto(True)})
        self.assertNotIn("address-data", got["ipv4"])
        self.assertFalse(got["ipv4"]["ignore-auto-dns"])

    def test_hardware_address(self):
        got = self.edit("/con/2", {"802-11-wireless": nmedit.own_address("stable")})
        self.assertEqual(nmedit.address_kind(got["802-11-wireless"]), "stable")

    def test_what_is_wrong_is_refused(self):
        error, = result(lambda done: N.edit("/con/2", {"ipv4": {"method": V("s", "manual"), "address-data": None}}, done))
        self.assertTrue(str(error))

    def test_hotspot(self):
        path, error = result(lambda done: N.save_hotspot("My PC", "a password", "a", done))
        self.assertIsNone(error)
        self.assertTrue(wait(lambda: N.hotspot()[0] == path))
        self.assertEqual(result(lambda done: N.save_hotspot("Other", "b password", "", done)), (path, None))
        got = NMX.plain(path)
        self.assertEqual((bytes(got["802-11-wireless"]["ssid"]), got["802-11-wireless-security"]["psk"], "band" in got["802-11-wireless"]), (b"Other", "b password", False))
        self.assertEqual(result(lambda done: N.key(path, done)), ("b password", None))
        result(lambda done: N.forget(path, done))


from winsettings.controls import DropButton, Row, Switch  # noqa: E402
from winsettings.forms import FileField  # noqa: E402
from winsettings.widgets import FluentDialog, PushButton  # noqa: E402
from winsettings.window import SettingsWindow  # noqa: E402

win = SettingsWindow("home")
win.show()
win.resize(1220, 900)


def dialog():
    return next((w for w in app.topLevelWidgets() if isinstance(w, FluentDialog) and w.isVisible()), None)


def answer(*steps):
    """Each step is for one window that opens: a dict fills a form, text presses the button with that name. Returns what was seen."""
    left, seen = list(steps), []
    waiting[0] += len(left)

    def look():
        d = dialog()
        if d is None or d in seen or not left or not d.windowHandle() or not d.windowHandle().isExposed():
            if left:
                QTimer.singleShot(20, look)
            return
        seen.append(d)
        step = left.pop(0)
        waiting[0] -= 1
        said.append(d.windowTitle())
        try:
            if isinstance(step, dict):
                for key, value in step.items():
                    w = d.fields[key][1]
                    if isinstance(w, DropButton):
                        w._pick(value)
                    elif isinstance(w, FileField) or hasattr(w, "setText") and not hasattr(w, "setChecked"):
                        w.setText(value)
                    else:
                        (w if hasattr(w, "setChecked") else w.findChild(Switch)).setChecked(value)
                shots.append(photo(d))
                assert d.go.isEnabled(), d.wrong.text()
                d.go.click()
            else:
                shots.append(photo(d))
                next(b for b in d.findChildren(PushButton) if b.text() == step).click()
        except Exception as e:      # an open window would block the test for good
            errors.append(f"{d.windowTitle()}: {e!r}")
            d.reject()
        if left:
            QTimer.singleShot(20, look)
    QTimer.singleShot(0, look)


def photo(d):
    """With SHOTS=folder every window the tests open is also kept as a picture, to look at."""
    for _ in range(3):
        app.processEvents(QEventLoop.ExcludeUserInputEvents)
    picture, folder = d.grab(), os.environ.get("SHOTS")
    if folder:
        photo.n = getattr(photo, "n", 0) + 1
        picture.save(os.path.join(folder, f"{photo.n:02d}.png"))
    return picture


said, shots = [], []
waiting = [0]


def tell(title, text, detail=""):
    """A message nobody expects would block the test, so it is an error at once."""
    if waiting[0]:
        real_tell(title, text, detail)
    else:
        errors.append(f"{text} {detail}")


real_tell, win.tell = win.tell, tell


def row(page, title):
    return next(r for r in win.pages[page].sheet.findChildren(Row) if r.a.text() == title)


def press(page, title, what=PushButton):
    r = row(page, title)
    next(c for c in r.controls if isinstance(c, what)).click()


class Pages(unittest.TestCase):
    """The pages as they are used, with the made-up service behind them."""

    def setUp(self):
        said.clear()
        shots.clear()
        errors.clear()
        waiting[0] = 0
        self.addCleanup(lambda: self.assertEqual(errors, []))
        result(lambda done: N.activate("/con/1", done, "/dev/w"))

    def test_join_in_the_list(self):
        win.go("wifi")
        item = win.pages["wifi"].items["Cafe"]
        item.row.clicked.emit()
        self.assertEqual(item.stage, "connect")
        item.go.click()
        self.assertEqual(item.stage, "key")
        self.assertFalse(item.go.isEnabled())
        item.field.insert("wrong key!")
        item.go.click()
        self.assertEqual(item.stage, "busy")
        self.assertTrue(wait(lambda: item.stage == "key"))
        self.assertIn("isn't correct", item.wrong.text())
        item.field.selectAll()
        item.field.insert("open sesame")
        self.assertTrue(item.go.isEnabled() and not item.wrong.isVisible())
        item.go.click()
        self.assertTrue(wait(lambda: item.stage == "on" and item.go.text() == "Disconnect"))
        self.assertIn(item.go, item.row.controls, "beside the name, not alone below it")
        self.assertFalse(item.box.isVisible())
        self.assertTrue(wait(lambda: not item.share.isHidden()))
        item.go.click()
        self.assertTrue(wait(lambda: item.stage == ""))
        self.assertEqual((said, errors), ([], []))
        result(lambda done: N.forget(spot("Cafe").saved, done))

    def test_typing_survives_a_scan(self):
        win.go("wifi")
        item = win.pages["wifi"].items["Cafe"]
        item.show_stage("key")
        item.field.insert("half a k")
        for strength in (20, 90, 71):
            NMX.put("/ap/3", "org.freedesktop.NetworkManager.AccessPoint", Strength=V("y", strength))
            QTest.qWait(150)
        self.assertIs(win.pages["wifi"].items["Cafe"], item)
        self.assertEqual((item.field.text(), item.stage), ("half a k", "key"))
        item.cancel()

    def test_share_button(self):
        win.go("wifi")
        self.assertTrue(wait(lambda: not win.pages["wifi"].items["Home"].share.isHidden()))
        answer("Close")
        win.pages["wifi"].items["Home"].share.click()
        self.assertTrue(wait(lambda: said))
        self.assertEqual(said, ["Wi-Fi security key"])

    def test_company_network(self):
        win.go("wifi")
        item = win.pages["wifi"].items["University"]
        item.show_stage("connect")
        answer({"identity": "me", "password": "pw"})
        item.go.click()
        self.assertTrue(wait(lambda: item.stage == "on" and item.connected()))
        self.assertTrue(wait(lambda: spot("University").saved))
        con = spot("University").saved
        self.assertEqual({k: NMX.plain(con)["802-1x"][k] for k in ("eap", "identity", "phase2-auth", "system-ca-certs")}, {"eap": ["peap"], "identity": "me", "phase2-auth": "mschapv2", "system-ca-certs": True})
        self.assertTrue(item.share.isHidden())
        result(lambda done: N.forget(con, done))

    def test_properties(self):
        from winsettings.pages.connection import open_properties
        open_properties(win, "/con/2")
        page = win.pages["wifi-properties"]
        self.assertEqual(page.state.a.text(), "Office")
        press("wifi-properties", "Metered connection", Switch)
        self.assertTrue(wait(lambda: NMX.plain("/con/2")["connection"].get("metered") == 1))
        answer({"how": "manual", "ip4": "10.0.0.7", "mask4": "255.255.0.0", "gate4": "10.0.0.1", "dns4": "9.9.9.9"})
        press("wifi-properties", "IP assignment")
        self.assertTrue(wait(lambda: NMX.plain("/con/2")["ipv4"]["method"] == "manual"))
        self.assertTrue(wait(lambda: page.view.ip.b.text() == "Manual: 10.0.0.7/16"))
        self.assertEqual(NMX.plain("/con/2")["ipv4"]["dns-data"], ["9.9.9.9"])
        answer({"r4": "10.9.0.0/16 via 10.0.0.9 metric 5"})
        page.view.edit_routes()
        self.assertTrue(wait(lambda: NMX.plain("/con/2")["ipv4"].get("route-data")))
        answer({"how": "auto"})
        press("wifi-properties", "IP assignment")
        self.assertTrue(wait(lambda: NMX.plain("/con/2")["ipv4"]["method"] == "auto"))
        answer({"how": "manual", "dns4": "9.9.9.9", "dns6": "2620:fe::fe"})
        press("wifi-properties", "DNS server assignment")
        self.assertTrue(wait(lambda: N.saved["/con/2"]["ipv6"].get("dns-data")))
        page.view.v6.chosen.emit("disabled")
        self.assertTrue(wait(lambda: NMX.plain("/con/2")["ipv6"]["method"] == "disabled"))
        self.assertTrue(wait(lambda: N.saved["/con/2"]["ipv6"]["method"] == "disabled"))
        page.view.shared.click()
        self.assertTrue(wait(lambda: N.saved["/con/2"]["connection"].get("permissions")))
        page.view.shared.click()
        self.assertTrue(wait(lambda: not NMX.plain("/con/2")["connection"].get("permissions")))
        self.assertEqual(NMX.plain("/con/2")["802-11-wireless-security"]["psk"], "correct horse")
        self.assertFalse([x for x in NMX.log if x[0] == "refused" and "/con/2" == x[1] and "gateway" in x[2]])

    def test_known(self):
        win.go("known-networks")
        page = win.pages["known-networks"]
        self.assertEqual(set(page.shown()), {"/con/1", "/con/2", "/con/3"})
        page.find.setText("off")
        self.assertEqual(list(page.rows), ["/con/2"])
        page.find.setText("")
        answer({"name": "Cabin", "kind": "sae", "key": "abc", "hidden": True})
        press("known-networks", "Add a new network")
        self.assertTrue(wait(lambda: any(r.a.text() == "Cabin" for r in page.rows.values())))
        path = next(p for p, r in page.rows.items() if r.a.text() == "Cabin")
        answer("Forget")
        press("known-networks", "Cabin")
        self.assertTrue(wait(lambda: path not in NMX.settings))

    def test_ethernet(self):
        win.go("ethernet")
        answer({"on": True, "eap": "ttls", "inner_ttls": "pap", "identity": "me", "password": "x"})
        press("ethernet", "Authentication settings")
        self.assertTrue(wait(lambda: NMX.plain("/con/4").get("802-1x", {}).get("phase2-auth") == "pap"))
        self.assertTrue(wait(lambda: "802-1x" in N.saved["/con/4"]))
        answer({"on": False})
        press("ethernet", "Authentication settings")
        self.assertTrue(wait(lambda: "802-1x" not in NMX.plain("/con/4")))

    def test_vpn(self):
        from winsettings import vpnkinds
        from winsettings.pages import vpn
        win.go("vpn")
        page = win.pages["vpn"]
        self.assertTrue(page.rows["/con/5"].b if hasattr(page.rows["/con/5"], "b") else True)
        page.toggle("/con/5")
        self.assertTrue(wait(lambda: page.rows["/con/5"].go.text() == "Disconnect"))
        page.toggle("/con/5")
        self.assertTrue(wait(lambda: page.rows["/con/5"].go.text() == "Connect"))
        answer({"remote": "other.example.com"})
        page.edit("/con/5")
        self.assertTrue(wait(lambda: NMX.plain("/con/5")["vpn"]["data"]["remote"] == "other.example.com"))
        self.assertEqual(NMX.plain("/con/5")["vpn"]["secrets"], {"password": "x"})
        self.assertEqual(NMX.plain("/con/5")["vpn"]["data"]["username"], "me")
        key, other = vpnkinds.new_key(), vpnkinds.public_key(vpnkinds.new_key())
        path = os.path.join(HOME, "a very long name for a tunnel.conf")
        with open(path, "w") as f:
            f.write(f"[Interface]\nPrivateKey = {key}\nAddress = 10.7.0.2/32, fd00::2/128\nDNS = 10.7.0.1, corp.example\n[Peer]\nPublicKey={other} # home\n"
                    "AllowedIPs = 0.0.0.0/0, ::/0\nEndpoint = vpn.example.com:51820\nPersistentKeepalive = 25\n")
        before = set(NMX.settings)
        vpn.import_file(win, path)
        self.assertTrue(wait(lambda: set(NMX.settings) - before))
        con, = set(NMX.settings) - before
        got = NMX.plain(con)
        self.assertLessEqual(len(got["connection"]["interface-name"]), 15)
        self.assertEqual((got["wireguard"]["private-key"], got["wireguard"]["peers"][0]["persistent-keepalive"], got["ipv4"]["dns-search"]), (key, 25, ["corp.example"]))
        self.assertTrue(wait(lambda: con in page.rows))
        answer({"address": "10.7.0.3/32"})
        page.edit(con)
        self.assertTrue(wait(lambda: NMX.plain(con)["ipv4"]["address-data"][0]["address"] == "10.7.0.3"))
        self.assertEqual(NMX.plain(con)["wireguard"]["private-key"], key)
        with open(path, "w") as f:
            f.write("nothing")
        answer("OK")
        said.clear()
        vpn.import_file(win, path)
        self.assertTrue(wait(lambda: said and not dialog()))
        answer("Remove")
        page.remove(con)
        self.assertTrue(wait(lambda: con not in NMX.settings))

    def test_dialup(self):
        win.go("dialup")
        page = win.pages["dialup"]
        self.assertTrue(page.none.isVisible())
        before = set(NMX.settings)
        answer({"name": "Broadband", "user": "me@provider.example", "word": "a secret", "over": "eth9"})
        page.create()
        self.assertTrue(wait(lambda: set(NMX.settings) - before))
        con, = set(NMX.settings) - before
        got = NMX.plain(con)
        self.assertEqual(got["pppoe"], {"username": "me@provider.example", "password": "a secret", "parent": "eth9"})
        self.assertFalse(got["connection"]["autoconnect"])
        self.assertTrue(wait(lambda: con in page.cards and page.cards[con].go.text() == "Disconnect"))
        self.assertFalse(page.none.isVisible())
        page.toggle(con)
        self.assertTrue(wait(lambda: page.cards[con].go.text() == "Connect"))
        answer({"user": "you@provider.example", "service": "fast"})
        page.edit(con)
        self.assertTrue(wait(lambda: NMX.plain(con)["pppoe"]["username"] == "you@provider.example"))
        self.assertEqual((NMX.plain(con)["pppoe"]["password"], NMX.plain(con)["pppoe"]["service"]), ("a secret", "fast"))
        page.open(con)
        self.assertTrue(win.pages["dialup-properties"].view.isVisible())
        self.assertEqual(win.current, "dialup-properties")
        result(lambda done: N.forget(con, done))
        self.assertTrue(wait(lambda: con not in page.cards))

    def test_every_kind_of_vpn(self):
        from winsettings import vpnkinds
        for kind, (_, fields) in vpnkinds.KINDS.items():
            values = {k: s[0][0] if isinstance(s, list) else s == "yes" or "v" for k, _, s in fields}
            part = vpnkinds.plugin_part(kind, values)
            path, error = result(lambda done: N.add({**nmedit.new("x", "vpn", False), "vpn": part, "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}}, done))
            self.assertIsNone(error, kind)
            result(lambda done: N.forget(path, done))

    def test_adapters(self):
        win.go("network-status")
        page = win.pages["network-status"]
        answer("Disable")
        page.cards["/dev/w"].flip.click()
        self.assertTrue(wait(lambda: page.cards["/dev/w"].flip.text() == "Enable"))
        self.assertIsNone(N.wifi())
        page.cards["/dev/w"].flip.click()
        self.assertTrue(wait(lambda: N.wifi() and page.cards["/dev/w"].flip.text() == "Disable"))

    def test_hotspot(self):
        from winsettings.pages.hotspot import guests
        self.assertEqual(guests("Station 02:aa:00:00:00:01 (on wlan9)\n\trx bytes: 1\n", "IP address  HW type Flags HW address Mask Device\n10.42.0.7 0x1 0x2 02:aa:00:00:00:01 * wlan9\n"),
                         [("02:AA:00:00:00:01", "10.42.0.7")])
        win.go("hotspot")
        answer({"name": "Mine", "word": "a password", "band": "bg"}, "Turn on")
        win.pages["hotspot"].sw.click()
        self.assertTrue(wait(lambda: win.pages["hotspot"].on))
        self.assertEqual(NMX.plain(N.hotspot()[0])["802-11-wireless"]["band"], "bg")
        result(lambda done: N.forget(N.hotspot()[0], done))

    def test_usage(self):
        from winsettings import usage
        text = '{"jsonversion":"2","interfaces":[{"name":"wlan9","traffic":{"day":[{"date":{"year":2026,"month":12,"day":2},"rx":5,"tx":6},{"date":{"year":2026,"month":12,"day":1},"rx":1,"tx":2}]}}]}'
        self.assertEqual(usage.understand(text), {"wlan9": [("2026-12-01", 1, 2), ("2026-12-02", 5, 6)]})
        self.assertEqual(usage.understand("not json"), {})

    def test_dialogs_fit(self):
        """Every window with fields stays on the screen, whatever is chosen in it."""
        from winsettings.pages import netbase
        full = {"ipv4": {"method": "manual", "address-data": [{"address": "10.0.0.2", "prefix": 24}]}, "ipv6": {"method": "manual", "address-data": [{"address": "fd00::2", "prefix": 64}]}}
        answer({})
        self.assertTrue(netbase.ip_form(win, full))
        self.assertLessEqual(shots[-1].height() / shots[-1].devicePixelRatio(), app.primaryScreen().size().height())


class Zz(unittest.TestCase):
    """Last, as it removes everything."""

    def test_reset(self):
        from winsettings.pages.adapters import reset_all
        failed, = result(reset_all)
        self.assertEqual(failed, [])
        self.assertEqual([(s["connection"]["id"].unpack(), s["connection"]["type"].unpack()) for s in NMX.settings.values()], [("Wired connection", "802-3-ethernet")])


if __name__ == "__main__":
    print("platform:", app.platformName(), flush=True)
    ok = unittest.main(exit=False, verbosity=1).result.wasSuccessful() and not errors
    BUS.stop()     # down() would wait for connections the window still holds
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
