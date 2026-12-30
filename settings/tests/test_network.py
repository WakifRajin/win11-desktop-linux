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
                  QT_QPA_PLATFORM="offscreen", GSETTINGS_BACKEND="memory", LC_ALL="C.UTF-8")
os.environ.pop("WIN11_SETTINGS_DRY", None)
sys.path[:0] = [HERE, os.path.join(HERE, "..")]
from fake_nm import FakeNM

BUS = FakeNM.bus()
NMX = FakeNM()
os.environ["PATH"] = HOME + "/bin"         # no command of this computer can be reached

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


if __name__ == "__main__":
    ok = unittest.main(exit=False, verbosity=1).result.wasSuccessful() and not errors
    BUS.down()
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
