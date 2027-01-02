"""Checks without a screen and without changing anything: settings are in memory, commands are only noted down."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HOME = tempfile.mkdtemp(prefix="win11-settings-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8", XDG_SESSION_TYPE="wayland")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gi.repository import GLib
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QObject, QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QWidget

import make_index
from winsettings import audio, cards, catalog, controls, displays, finding, looks, machine, manager, net, packages, soundtools, startup, system, updates, widgets
from winsettings.app import create_app
from winsettings.controls import DropButton, Row, Slider, Switch
from winsettings.system import BACKGROUND, INTERFACE, NOTIFICATIONS, POWER, SCREENSAVER, G


if os.environ.get("WIN11_TEST_NO_BATTERY"):
    machine.is_laptop = lambda: False


def pump(ms=30):
    QTest.qWait(ms)


def wait(what, seconds=5):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        pump(10)
    return what()


# ------------------------------------------------------------------ a made-up computer
def mode(w, h, rate, now=False, best=False, scales=(1.0, 1.25, 1.5, 2.0)):
    return (f"{w}x{h}@{rate}", w, h, rate, 1.0, list(scales), {"is-current": now, "is-preferred": best})


def monitor(name, builtin=False, modes=None):
    return ((name, "ACM", "Model " + name, "0"), modes or [mode(1920, 1080, 144.0, True, True), mode(1920, 1080, 60.0), mode(1280, 720, 60.0)],
            {"is-builtin": builtin, "display-name": f"Display {name}"})


def state(n=2, layout=displays.PHYSICAL):
    mons = [monitor("eDP-1", True), monitor("HDMI-1")][:n]
    return (7, mons, [(i * 1920, 0, 1.0, 0, i == 0, [m[0]], {}) for i, m in enumerate(mons)], {"layout-mode": layout})


DUMP = [
    {"id": 40, "type": "PipeWire:Interface:Device", "info": {"params": {"EnumRoute": [
        {"direction": "Output", "available": "yes", "devices": [1], "description": "Speaker"}, {"direction": "Output", "available": "no", "devices": [2], "description": "HDMI"}],
        "Route": [{"direction": "Output", "device": 1, "description": "Speaker"}]}}},
    {"id": 50, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Audio/Sink", "node.name": "a", "node.description": "Card Speaker", "device.id": 40, "card.profile.device": 1},
                                                          "params": {"Props": [{"channelVolumes": [0.125, 0.125], "mute": False}]}}},
    {"id": 51, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Audio/Sink", "node.name": "b", "node.description": "HDMI", "device.id": 40, "card.profile.device": 2}, "params": {}}},
    {"id": 52, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Audio/Source", "node.name": "m", "node.description": "Mic"}, "params": {}}},
    {"id": 60, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Stream/Output/Audio", "node.name": "Player", "application.name": "Player"}, "params": {}}},
    {"id": 30, "type": "PipeWire:Interface:Metadata", "props": {"metadata.name": "default"}, "metadata": [{"key": "default.audio.sink", "value": {"name": "a"}}, {"key": "default.audio.source", "value": {"name": "m"}}]},
]
NM = net.NM
AP = {"Ssid": list(b"Cafe"), "Strength": 80, "Flags": 1, "WpaFlags": 0, "RsnFlags": 0x100, "Frequency": 5200}
TREE = {
    net.ROOT: {NM: {"WirelessEnabled": True, "WirelessHardwareEnabled": True, "Connectivity": 4}},
    "/dev/w": {net.DEV: {"DeviceType": 2, "State": 100, "Interface": "wlan0", "ActiveConnection": "/ac/1"}, net.WIFI: {"AccessPoints": ["/ap/1", "/ap/2", "/ap/3"], "ActiveAccessPoint": "/ap/1"}},
    "/dev/e": {net.DEV: {"DeviceType": 1, "State": 20, "Interface": "eth9"}, net.WIRED: {}},
    "/ap/1": {net.AP: {**AP, "Ssid": list(b"Home")}}, "/ap/2": {net.AP: AP}, "/ap/3": {net.AP: {**AP, "Strength": 20}},
    "/ac/1": {net.ACTIVE: {"Id": "Home", "Connection": "/con/1", "State": 2}}, "/con/1": {net.CON: {}},
}
HOME_NET = {"connection": {"id": "Home", "uuid": "u-1", "type": "802-11-wireless"}, "802-11-wireless": {"ssid": list(b"Home")}, "802-11-wireless-security": {}, "ipv4": {"method": "auto"}}
APT = """Inst libfoo [1.0-1] (1.0-2 Ubuntu:24.04/noble-updates [amd64])
Inst openssl [3.0-1] (3.0-2 Ubuntu:24.04/noble-security [amd64]) []
Conf libfoo (1.0-2 Ubuntu:24.04/noble-updates [amd64])"""


def fake_tree(args):
    return ({p: {i: dict(v) for i, v in o.items()} for p, o in TREE.items()},)


system.fakes.update({
    "pw-dump": lambda a: json.dumps(DUMP), "wpctl": lambda a: "", "xrandr": lambda a: "", "apt-get": lambda a: APT, "snap": lambda a: "Name Version\nfirefox 1.2 99 -\n",
    "org.gnome.Mutter.DisplayConfig.GetCurrentState": lambda a: state(),
    "org.gnome.Mutter.DisplayConfig.ApplyMonitorsConfig": lambda a: (),
    "org.freedesktop.DBus.ObjectManager.GetManagedObjects": fake_tree,
    net.CON + ".GetSettings": lambda a: (HOME_NET,),
})
app = create_app(["settings"])
strays, errors = [], []


class Watch(QObject):
    """Notices windows that flash up because a widget was shown before it had a parent."""

    def eventFilter(self, w, e):
        if e.type() == QEvent.Show and isinstance(w, QWidget) and w.isWindow() and type(w).__name__ == w.__class__.__name__ and type(w).__module__.startswith("winsettings"):
            strays.append(type(w).__name__)
        return False


watch = Watch()
app.installEventFilter(watch)
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
G(INTERFACE).set("enable-animations", False)

from winsettings.window import NavList, SettingsWindow  # noqa: E402

win = SettingsWindow("home")
win.show()
win.resize(1220, 840)
pump()


def row(page, title):
    return next(r for r in win.pages[page].sheet.findChildren(Row) if r.a.text() == title)


def control(page, title, kind):
    r = row(page, title)
    return next(c for c in r.controls if isinstance(c, kind))


class Logic(unittest.TestCase):
    def test_page_names(self):
        for name in ("home display sound notifications power storage multitasking about bluetooth network wifi personalization background colors lockscreen taskbar apps installed-apps "
                     "default-apps startup accounts time language accessibility privacy update").split():
            self.assertIsNotNone(catalog.resolve(name), name)
            self.assertEqual(catalog.resolve("ms-settings:" + name), catalog.resolve(name))
        self.assertIsNone(catalog.resolve("nonsense"))
        self.assertEqual(set(catalog.OTHER.values()) - set(catalog.PAGES), set())

    def test_search(self):
        self.assertEqual(finding.search("bluet")[0][0], "devices")
        self.assertEqual(finding.search("dark")[0][0], "colors")
        self.assertEqual(finding.search("wallpaper")[0][0], "background")
        self.assertIn(("installed-apps", None, "Installed apps"), finding.search("uninstall") + finding.search("installed"))
        self.assertEqual(finding.search("zzzz"), [])
        self.assertEqual(finding.search("  "), [])
        # As people type: with words around it, other spellings, with and without hyphens, and mistyped.
        for text, page in (("dial up settings", "dialup"), ("dialup", "dialup"), ("gesture settings", "touchpad"), ("wifi", "wifi"), ("wi-fi", "wifi"), ("Wi Fi", "wifi"),
                           ("how to change my wallpaper", "background"), ("colour", "colors"), ("personalisation", "personalization"), ("blutooth", "devices"),
                           ("turn on night light", "night-light"), ("vpn", "vpn"), ("dim the screen", "power"), ("swipe left", "touchpad"), ("http proxy", "proxy")):
            self.assertIn(page, [p for p, _, _ in finding.search(text)[:3]], text)

    def test_open_at_a_row(self):
        self.assertEqual(finding.split("ms-settings:display#scale"), ("display", "scale"))
        self.assertEqual((finding.split("nonsense#scale"), finding.split(None), finding.split("sound")), ((None, ""), (None, ""), ("sound", "")))
        for what, _, _, _ in json.loads(finding.entries_json()):
            self.assertRegex(what, r"^[a-z0-9-]+(#[a-z0-9-]+)?$")        # it goes into a command line

    def test_displays(self):
        s = displays.State(state())
        s.set_scale(s.monitors[0], 2.0)
        self.assertEqual([r[1] for r in s.rects()], [0, 1920])
        s = displays.State(state(layout=displays.LOGICAL))
        s.set_scale(s.monitors[0], 2.0)
        self.assertEqual([r[1:] for r in s.rects()], [(0, 0, 960, 540), (960, 0, 1920, 1080)])
        s = displays.State(state(layout=displays.UI_LOGICAL))
        s.set_scale(s.monitors[0], 1.25)
        self.assertEqual(s.rects()[0][3:], (3072, 1728))
        s = displays.State(state())
        s.set_turn(s.monitors[0], 1)
        self.assertEqual(s.rects()[0][3:], (1080, 1920))
        self.assertEqual(s.rects()[1][1], 1080)
        s.set_kind("duplicate")
        self.assertEqual(len(s.request(2).unpack()[2]), 1)
        self.assertEqual(s.kind(), "duplicate")
        s.set_kind("extend")
        self.assertEqual(s.kind(), "extend")
        self.assertEqual(sum(m.primary for m in s.monitors), 1)
        s.set_kind("only:HDMI-1")
        self.assertEqual(s.request(2).unpack()[2], [(0, 0, 1.0, 0, True, [("HDMI-1", "1920x1080@144.0", {})])])

    def test_displays_never_overlap(self):
        for x, y in ((-3000, 200), (100, 100), (400, 900), (1900, -1000), (5000, 5000), (0, 0)):
            s = displays.State(state())
            m = s.monitors[1]
            m.x, m.y = x, y
            s.tidy([m])
            (_, ax, ay, aw, ah), (_, bx, by, bw, bh) = s.rects()
            self.assertFalse(ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah, (x, y))
            self.assertEqual((min(ax, bx), min(ay, by)), (0, 0))
            touch = (ax + aw == bx or bx + bw == ax) and ay < by + bh and by < ay + ah or (ay + ah == by or by + bh == ay) and ax < bx + bw and bx < ax + aw
            self.assertTrue(touch, (x, y, s.rects()))

    def test_displays_keep_their_side(self):
        """The main display on the right, the laptop's own on the left, as Ubuntu reports them on X11: the main one first."""
        def raw(places):
            mons = [monitor("HDMI-1"), monitor("eDP-1", True)]
            return (7, mons, [(*places[i], 1.0, 0, i == 0, [m[0]], {}) for i, m in enumerate(mons)], {"layout-mode": displays.UI_LOGICAL})
        beside, above = ((1920, 0), (0, 0)), ((0, 1080), (0, 0))
        self.assertEqual([m.connector for m in displays.State(raw(beside)).monitors], ["eDP-1", "HDMI-1"])
        for change in (lambda s, m: s.set_scale(m, 1.25), lambda s, m: s.set_scale(m, 2.0), lambda s, m: s.set_size(m, 1280, 720), lambda s, m: s.set_turn(m, 1)):
            for name in ("HDMI-1", "eDP-1"):
                s = displays.State(raw(beside))
                change(s, s.by_connector(name))
                (_, ax, ay, aw, _), (_, bx, by, _, _) = sorted(s.rects(), key=lambda r: r[0][0].primary)
                self.assertEqual((ax, ay, bx, by), (0, 0, aw, 0))
                s = displays.State(raw(above))
                change(s, s.by_connector(name))
                (_, ax, ay, _, ah), (_, bx, by, _, _) = sorted(s.rects(), key=lambda r: r[0][0].primary)
                self.assertEqual((ax, ay, bx, by), (0, 0, 0, ah))

    def test_two_main_displays(self):
        """GNOME 50 calls the one before main as well; asking the taskbar tells which it is."""
        serial, mons, logical, p = state()
        raw = (serial, mons, [(*spot[:4], True, *spot[5:]) for spot in logical], p)
        real = displays.wayland.main_of
        displays.wayland.main_of = lambda names: names[1]
        try:
            self.assertEqual([m.primary for m in displays.State(raw).monitors], [False, True])
        finally:
            displays.wayland.main_of = real

    def test_displays_on_a_second_chip(self):
        """X11 cannot scale their picture, so whatever needs that is refused."""
        text = "eDP-1 connected 1920x1080+0+0\n\tCRTC: 0\nHDMI-1-0 connected primary 1920x1080\n\tPRIME Synchronization: \n\t\tsupported: ?\n"
        self.assertEqual(displays.borrowed(text), {"HDMI-1-0"})
        self.assertEqual(displays.borrowed(None), set())
        for x11, own, other, bad in ((True, 1.0, 1.0, None), (True, 1.25, 1.0, "HDMI-1"), (True, 1.0, 1.25, "HDMI-1"), (True, 2.0, 2.0, None), (False, 1.25, 1.0, None)):
            raw = state(layout=displays.UI_LOGICAL)
            raw[3]["x11-fractional-scaling"] = x11
            s = displays.State(raw)
            s.monitors[0].scale, s.monitors[1].scale = own, other
            found = s.zoomed({"HDMI-1"})
            self.assertEqual(found and found.connector, bad, (x11, own, other))
            self.assertIsNone(s.zoomed(set()))

    def test_audio(self):
        out, inp, play, a, m = audio.understand(json.dumps(DUMP))
        self.assertEqual([(n.title, n.volume) for n in out], [("Speaker", 50)])       # the empty HDMI socket is left out
        self.assertEqual((len(inp), play[0].app, a, m), (1, "Player", "a", "m"))

    def test_wallpapers_of_other_systems(self):
        """Debian's is a list of sizes, Fedora's a format that Qt does not read."""
        from winsettings.theme import T, foreign_image
        picture = os.path.join(HOME, "blue.ppm")
        with open(picture, "wb") as f:
            f.write(b"P6 40 20 255\n" + b"\x10\x20\xf0" * 800)
        listed = os.path.join(HOME, "list.xml")
        with open(listed, "w") as f:
            f.write(f'<background><static><file>\n<size width="9" height="16">/tall</size>\n<size width="1920" height="1080">{picture}</size></file></static></background>')
        s, was = G(BACKGROUND), [G(BACKGROUND).get(k) for k in ("picture-uri", "picture-uri-dark")]
        for k in ("picture-uri", "picture-uri-dark"):
            s.set(k, "file://" + listed)
        self.assertEqual(T._wallpaper_path(), picture)
        for k, v in zip(("picture-uri", "picture-uri-dark"), was):
            s.set(k, v)
        image = foreign_image(picture, 20)
        self.assertEqual((image.width(), image.height(), image.pixelColor(5, 5).blue()), (20, 10, 240))
        self.assertTrue(foreign_image(listed, 20).isNull())

    def test_updates(self):
        self.assertEqual(manager.Apt().updates(APT), [("libfoo", "1.0-1", "1.0-2", False), ("openssl", "3.0-1", "3.0-2", True)])

    def test_removal_is_safe(self):
        gone = manager.Apt.removal("Remv gnome-shell [46] \nRemv foo [1]\nInst x")
        self.assertEqual(gone, ["gnome-shell", "foo"])
        self.assertEqual(packages.vital(gone), ["gnome-shell"])
        self.assertEqual(packages.vital(["linux-image-6.8", "libmutter-14-0", "python3"]), ["linux-image-6.8", "libmutter-14-0", "python3"])
        self.assertEqual(packages.vital(["gnome-mines", "firefox", "linux-firmware-marvell", "python3-foo", "base-devel"]), [])
        others = ["linux", "kernel-core", "NetworkManager", "python-gobject", "python3-qt5-base", "glibc", "gdm", "pacman", "dnf5"]
        self.assertEqual(packages.vital(others), others)

    def test_other_package_managers(self):
        p, d, z = manager.Pacman(), manager.Dnf(), manager.Zypper()
        self.assertEqual(p.updates("bash 5.2-1 -> 5.3-1\nvim 1:9-1 -> 1:10-1 [ignored]\n"), [("bash", "5.2-1", "5.3-1", False)])
        self.assertEqual(d.updates("\nbash.x86_64   5.3-1.fc45   updates\nperl-libs.noarch 4:5-1 updates\nObsoleting Packages\nold.noarch 1 updates\n"),
                         [("bash", "", "5.3-1.fc45", False), ("perl-libs", "", "4:5-1", False)])
        self.assertEqual(z.updates("Loading\nS | Repository | Name | Current Version | Available Version | Arch\n--+--\nv | Main | bash | 5.2-1 | 5.3-1 | x86_64\n"),
                         [("bash", "5.2-1", "5.3-1", False)])
        self.assertEqual(manager.Rpm.needed_by("error: Failed dependencies:\n\tlibfoo.so()(64bit) is needed by (installed) gnome-foo-1.2-3.fc45.x86_64\n"), ["gnome-foo"])
        log = ("[2026-12-27T22:56:12+0000] [ALPM] transaction started\n[2026-12-27T22:56:13+0000] [ALPM] upgraded bash (5.2-1 -> 5.3-1)\n"
               "[2026-12-27T22:56:13+0000] [ALPM] installed vim (9-1)\n[2026-12-27T22:56:14+0000] [ALPM] transaction completed\n[2026-12-27T22:56:57+0000] [ALPM] running 'x'\n")
        self.assertEqual([(said, names) for _, said, names in p.log(log)], [("Installed", [("vim", "9-1")]), ("Updated", [("bash", "5.3-1")])])
        self.assertEqual(manager.Rpm.days("100\ta\t1\n160\tb\t2\n9000\tc\t3\n"), [(9000, "Updated", [("c", "3")]), (100, "Updated", [("a", "1"), ("b", "2")])])
        self.assertEqual((manager.Manager().check(True), manager.Manager().updates(""), manager.Manager().goes_with("x")), (None, [], []))

    def test_wifi_keys(self):
        self.assertTrue(net.bad_password("short"))
        self.assertFalse(net.bad_password("long enough"))
        self.assertFalse(net.bad_password("a" * 64))
        self.assertTrue(net.bad_password("g" * 64))
        self.assertEqual(net.nmedit.security("open"), {})

    def test_startup(self):
        os.makedirs(startup.user_dir(), exist_ok=True)
        path = startup.user_dir() + "/x.desktop"
        with open(path, "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=X\nExec=sh\n")
        item = next(i for i in startup.items() if i.file == "x.desktop")
        startup.set_enabled(item, False)
        self.assertFalse(next(i for i in startup.items() if i.file == "x.desktop").enabled)
        startup.set_enabled(item, True)
        with open(path) as f:
            self.assertNotIn("Hidden", f.read())


class Pages(unittest.TestCase):
    def setUp(self):
        system.log.clear()

    def test_every_page_opens(self):
        for name in catalog.PAGES:
            win.go(name)
            pump(25)
            page = win.pages[name]
            self.assertLessEqual(page.sheet.width(), page.viewport().width(), name)
        self.assertEqual(errors, [])
        self.assertEqual([s for s in strays if s != "SettingsWindow"], [])
        self.assertEqual([x for x in system.log if x[0] not in ("org.freedesktop.NetworkManager.Device.Wireless.RequestScan",)], [], "opening a page changes nothing")

    def test_every_search_result_exists(self):
        """Only what needs the taskbar, which these tests do not have, or an optional service may be missing."""
        optional = {"Personalize your lock screen", "Clipboard history", "Emoji and symbols", "Clear clipboard data", "Windows 11 Desktop version", "Title bar window shake", "Windows keyboard shortcuts", "Transparency effects", "Taskbar alignment", "Search", "Task view",
                        "Open Start with the Windows key", "Pinned apps", "Reset pinned apps", "Remote login",
                    "Restart into the firmware settings (UEFI)", "Restart into the boot menu", "Bluetooth", "Printer", "Name lookups (DNS)", "Sound", "Check for updates", "Install updates automatically",
                    "Restart automatically when an update needs it", "Pause updates of Snap apps", "Driver updates", "Graphics mode", "Choose the graphics card for an app", "Open camera app", "Clocks for other places"}
        if len(soundtools.schemes()) < 2:
            optional.add("Sound scheme")
        if not system.tool("ufw") and not system.tool("firewall-cmd"):
            optional |= {"Incoming connections", "Add a rule"}
        missing = []
        for page, title, _ in catalog.items():
            p = win.make(page)
            title = catalog.ROWS.get(title, title)
            if not any(r.a.text().casefold() == title.casefold() for r in p.sheet.findChildren(Row)):
                missing.append((page, title))
        self.assertEqual([m for m in missing if m[1] not in optional], [])

    def test_no_battery(self):
        """A PC without a battery has other names in Power, and no settings of a battery."""
        if machine.is_laptop():
            self.skipTest("this has a battery")
        self.assertEqual(finding.search("screen and sleep")[0][:2], ("power", "Screen and sleep"))
        self.assertIn("Power button", [r for _, r, _ in finding.search("lid")])
        found = {r for p, r, _ in finding.search("battery", 200) if p == "power" and r}
        self.assertFalse(found & {"Battery percentage", "Energy saver", "Always use energy saver", "Limit charging to protect the battery"}, found)

    def test_only_shortcuts_of_this_gnome(self):
        """A shortcut that this version of GNOME lacks is on no page, and search does not offer it."""
        from winsettings import keys
        shown = {a.name for a in keys.every()}
        for title in keys.lacking():
            self.assertNotIn(title, shown)
            self.assertFalse([r for p, r, _ in finding.search(title, 200) if p == "shortcuts" and r == title], title)

    def test_every_setting_is_found(self):
        """Whatever a page shows is found by its name, in Settings and in Start. If this fails, run make_index.py."""
        known = make_index.constants()
        start = {(what.split("#")[0], shown.casefold()) for what, shown, _, _ in json.loads(finding.entries_json())}
        pages = {catalog.PAGES[p][0].casefold() for p in catalog.PAGES}
        for page, title, _, _ in make_index.on_pages(win, catalog, known, lambda: pump(30)):
            if not make_index.wanted(page, title) or title.casefold() in pages:
                continue
            shown = {k for k, v in catalog.ROWS.items() if v == title} | {title}
            hits = [(p, r) for p, r, _ in finding.search(title, 200)]
            self.assertTrue(any(p == page and r and r.casefold() == title.casefold() for p, r in hits), (page, title))
            self.assertTrue(any((page, s.casefold()) in start for s in shown), (page, title))

    def test_goes_to_the_row(self):
        win.go("home")
        win.search.setFocus()
        win.search.setText("volume up without")
        self.assertEqual(win.suggest.found[0][:2], ("shortcuts", "Volume up without a sound"))
        win.suggest.choose()
        self.assertEqual(win.current, "shortcuts")
        self.assertTrue(wait(lambda: any(r.glow > 0 for r in win.pages["shortcuts"].sheet.findChildren(Row) if r.a.text() == "Volume up without a sound")))
        win.go("power", focus="dim-the-screen-when-inactive")
        self.assertTrue(wait(lambda: row("power", "Dim the screen when inactive").glow > 0))

    def test_cards_open_without_jumps(self):
        """In every picture of a card that opens, the page is laid out for the height the card has in it."""
        page = win.go("sound") or win.pages["sound"]
        card, seen = next(c for c in page.findChildren(controls.Expander) if c.isVisible() and c.lines.count()), []
        card.set_open(False, animate=False)
        pump()
        top = card.mapTo(page.sheet, QPoint(0, 0)).y()

        class Watch(QObject):
            def eventFilter(self, _, e):
                if e.type() == QEvent.Paint:
                    seen.append((card.mapTo(page.sheet, QPoint(0, 0)).y(), card.height() - card.head.height() - card.hold.height()))
                return False
        watch, before = Watch(), controls.animations_on
        card.installEventFilter(watch)
        controls.animations_on = lambda: True
        try:
            for on in (True, False):
                card.set_open(on)
                QTest.qWait(450)
        finally:
            controls.animations_on = before
            card.removeEventFilter(watch)
        self.assertGreater(len(seen), 8)
        self.assertEqual(set(seen), {(top, 0)})

    def test_theme_panel(self):
        """The cards end where the picture ends, with nothing wasted between the title and them."""
        page = win.go("personalization") or win.pages["personalization"]
        win.resize(1500, 900)
        pump(200)
        themes = page.themes
        panel = themes.parentWidget()
        while len(themes.all()) < 6:
            themes.add(cards.Card("Theme", lambda p, r: None))
        for width in (1500, 1180, 760, 560):
            win.resize(width, 900)
            panel.arrange()
            pump(150)
            last = themes.all()[-1]
            bottom, right = last.mapTo(panel, QPoint(0, last.height())).y(), max(c.mapTo(panel, QPoint(c.width(), 0)).x() for c in themes.all())
            self.assertLessEqual(right, panel.width() - panel.SIDE, width)
            self.assertEqual(themes.y(), panel.SIDE + panel.TITLE, width)
            if panel.picture.isVisible():
                self.assertEqual(bottom, panel.picture.geometry().bottom() + 1, width)
            self.assertEqual(panel.height(), bottom + panel.SIDE, width)
        win.resize(1220, 840)

    def test_dialog_answered_while_it_opens(self):
        """On some desktops events arrive while a window is being shown. It must not wait for a second answer then."""
        d = widgets.FluentDialog("Quick", win)
        d.show = lambda: (widgets.FluentDialog.show(d), d.finish("yes"), pump(50))
        self.assertEqual(d.run(), "yes")
        pump(50)
        self.assertTrue(sip.isdeleted(d))
        strays.remove("FluentDialog")

    def test_long_list_of_results(self):
        win.search.setFocus()
        win.search.setText("s")
        s = win.suggest
        self.assertGreater(len(s.found), s.rows)
        self.assertLessEqual(s.geometry().bottom(), win.height())
        for _ in range(s.rows):
            s.step(1)
        self.assertEqual((s.at, s.top), (s.rows, 1))
        s.step(-s.at - 1)       # from the first to the last
        self.assertEqual((s.at, s.top), (len(s.found) - 1, len(s.found) - s.rows))
        s.step(1)
        self.assertEqual((s.at, s.top), (0, 0))
        win.search.clear()
        self.assertFalse(s.isVisible())

    def test_two_way(self):
        win.go("notifications")
        s = control("notifications", "Notifications", Switch)
        self.assertTrue(s.isChecked())
        s.click()
        self.assertFalse(G(NOTIFICATIONS).get("show-banners"))
        self.assertTrue(control("notifications", "Do not disturb", Switch).isChecked())
        G(NOTIFICATIONS).set("show-banners", True)
        pump()
        self.assertTrue(s.isChecked())

    def test_dark_mode_and_accent(self):
        s = G(INTERFACE)
        s.set("gtk-theme", "Yaru-blue")
        looks.set_dark(True)
        self.assertEqual(s.get("color-scheme"), "prefer-dark")
        if looks._have("themes", "Yaru-blue-dark"):
            self.assertEqual(s.get("gtk-theme"), "Yaru-blue-dark")
            looks.set_accent("red")
            self.assertEqual(s.get("gtk-theme"), "Yaru-red-dark")
        looks.set_dark(False)
        self.assertEqual(s.get("color-scheme"), "default")

    def test_background(self):
        looks.set_solid("#10893E")
        self.assertEqual(G(BACKGROUND).get("picture-options"), "none")
        looks.set_picture("/tmp/a b.png")
        self.assertEqual(G(BACKGROUND).get("picture-uri"), "file:///tmp/a%20b.png")
        self.assertEqual(G(BACKGROUND).get("picture-uri-dark"), "file:///tmp/a%20b.png")
        self.assertEqual(G(BACKGROUND).get("picture-options"), "zoom")

    def test_sleep_never(self):
        win.go("power")
        d = next(c for r in win.pages["power"].sheet.findChildren(Row) if r.a.text().endswith("ake my device sleep after") for c in r.controls)
        key = "battery" if "battery" in d.parentWidget().a.text().casefold() else "ac"
        d.chosen.emit(0)
        self.assertEqual(G(POWER).get(f"sleep-inactive-{key}-type"), "nothing")
        d.chosen.emit(1800)
        self.assertEqual((G(POWER).get(f"sleep-inactive-{key}-type"), G(POWER).get(f"sleep-inactive-{key}-timeout")), ("suspend", 1800))

    def test_lock_delay(self):
        win.go("screen-lock")
        next(c for r in win.pages["screen-lock"].sheet.findChildren(Row) for c in r.controls if isinstance(c, DropButton)).chosen.emit(60)
        self.assertEqual(G(SCREENSAVER).get("lock-delay"), 60)

    def test_display_request(self):
        win.go("display")
        p = win.pages["display"]
        self.assertTrue(wait(lambda: p.state))
        p.scale.chosen.emit(1.5)
        name, _, args = next(x for x in system.log if x[0].endswith("ApplyMonitorsConfig"))
        self.assertEqual(args[1], displays.PERSISTENT)
        self.assertEqual([(l[0], l[2]) for l in args[2]], [(0, 1.5), (1920, 1.0)])

    def test_display_refused(self):
        win.go("display")
        p = win.pages["display"]
        self.assertTrue(wait(lambda: p.state))
        p.borrowed, p.state.x11, p.state.layout, said, tell = {"HDMI-1"}, True, displays.UI_LOGICAL, [], win.tell
        sent = len([x for x in system.log if x[0].endswith("ApplyMonitorsConfig")])
        win.tell = lambda *a: said.append(a)
        try:
            p.scale.chosen.emit(1.25)
        finally:
            win.tell = tell
            old, p.borrowed = p.state, set()
        self.assertTrue(wait(lambda: p.state is not old), "read again")
        self.assertEqual(len(said), 1)
        self.assertEqual(len([x for x in system.log if x[0].endswith("ApplyMonitorsConfig")]), sent, "nothing was asked for")

    def test_sound(self):
        win.go("sound")
        self.assertTrue(wait(lambda: audio.A.output))
        audio.A.set_volume(audio.A.output, 35)
        audio.A.set_volume(audio.A.output, 40)
        pump(80)
        audio.A.set_mute(audio.A.output, True)
        self.assertEqual([x for x in system.log if x[0] == "wpctl"], [["wpctl", "set-volume", "50", "0.40"], ["wpctl", "set-mute", "50", "1"]])
        win.go("home")

    def test_wifi(self):
        win.go("wifi")
        self.assertTrue(wait(lambda: net.N.saved and net.N.spots()))
        spots = net.N.spots()
        self.assertEqual([(s.ssid, s.active, bool(s.saved), s.strength) for s in spots], [("Home", True, True, 80), ("Cafe", False, False, 80)])
        self.assertEqual(net.N.summary(), ("Home", "Connected, secured"))
        net.N.join(spots[1], "a secret key", True, lambda e: None)
        call = next(x for x in system.log if x[0].endswith("AddAndActivateConnection"))
        self.assertEqual(call[2][0]["802-11-wireless-security"], {"key-mgmt": "wpa-psk", "psk": "a secret key"})
        self.assertEqual(call[2][1:], ("/dev/w", "/ap/2"))
        self.assertFalse([x for x in system.log if x[0] == "nmcli"], "keys are never part of a command")

    def test_updates_page(self):
        updates.M = manager.Apt()
        win.go("update")
        updates.U.look()
        self.assertTrue(wait(lambda: updates.U.known and not updates.U.busy))
        pump()
        self.assertEqual(win.pages["update"].title.text(), f"{3 if shutil.which('snap') else 2} updates available")
        self.assertEqual(updates.U.list[0].name, "openssl", "security updates come first")

    def test_mouse_reaches_everything(self):
        """Nothing lies over the navigation, the search box or the title."""
        win.go("about")
        pump()
        for w in (win.search, win.nav.list, win.nav.account, win.title.back, win.crumbs, win.pages["about"].viewport()):
            spot = w.mapTo(win, w.rect().center())
            hit = win.childAt(spot)
            self.assertTrue(hit is w or w.isAncestorOf(hit), (type(w).__name__, type(hit).__name__))
        spot = win.nav.list.mapTo(win, win.nav.list.rect().topLeft()) + QPoint(60, NavList.ROW // 2)
        hit = win.childAt(spot)
        QTest.mouseClick(hit, Qt.LeftButton, Qt.NoModifier, hit.mapFrom(win, spot))
        self.assertEqual(win.current, "home")

    def test_history_back(self):
        win.past.clear()
        win.go("home")
        win.past.clear()
        win.go("display")
        win.go("sound")
        QTest.keyClick(win, Qt.Key_Left, Qt.AltModifier)
        pump()
        win.back() if win.current == "sound" else None
        self.assertEqual(win.current, "display")
        win.back()
        self.assertEqual(win.current, "home")
        self.assertFalse(win.title.back.isEnabled())

    def test_search_box(self):
        win.search.setFocus()
        QTest.keyClicks(win.search, "sticky")
        pump()
        self.assertTrue(win.suggest.isVisible())
        QTest.keyClick(win.search, Qt.Key_Return)
        self.assertEqual(win.current, "a11y-keyboard")
        self.assertTrue(wait(lambda: row("a11y-keyboard", "Sticky keys").glow > 0), "the row that was looked for lights up")
        self.assertFalse(win.suggest.isVisible())

    def test_keyboard_on_controls(self):
        s = Slider(0, 100, 50)
        got = []
        s.chosen.connect(got.append)
        QTest.keyClick(s, Qt.Key_Right)
        QTest.keyClick(s, Qt.Key_End)
        self.assertEqual(got, [51, 100])
        d = DropButton([(1, "One"), (2, "Two")], 1)
        d.chosen.connect(got.append)
        QTest.keyClick(d, Qt.Key_Down)
        self.assertEqual((d.value, got[-1]), (2, 2))

    def test_wide_pages_are_centred(self):
        win.go("about")         # one that is not shown is not laid out
        page = win.pages["about"]
        size, bar = page.size(), page.verticalScrollBar().sizeHint().width()
        for width in (500, 800, 1072, 1300, 1900):
            page.resize(width, 600)
            m = page.col.contentsMargins()
            self.assertEqual(m.left(), m.right() + bar)
            self.assertLessEqual(width - 2 * m.left(), page.MOST + 1)
        page.resize(size)
        self.assertEqual((page.side(1900), page.side(1000), page.side(500)), (450, 36, 16))
        self.assertEqual(win.crumbs._side(), page.side(win.crumbs.width()))      # the title stands above the cards

    def test_narrow(self):
        size = win.size()
        win.showNormal()            # GNOME maximizes a new window that nearly fills a small screen
        pump(80)
        win.resize(560, 700)
        self.assertTrue(wait(win.title.menu.isVisible), win.width())
        self.assertFalse(win.nav.isVisible())
        win.toggle_nav()
        self.assertTrue(win.nav.isVisible())
        win.go("apps")
        self.assertFalse(win.nav.isVisible())
        for name in catalog.PAGES:
            win.go(name)
            page = win.pages[name]
            self.assertEqual(win.width(), 560)
            self.assertTrue(wait(lambda: page.sheet.width() <= page.viewport().width(), 1), name)
        win.resize(size)
        self.assertTrue(wait(win.nav.isVisible))

    def test_missing_settings_do_no_harm(self):
        none = system.Schema("org.example.none")
        self.assertFalse(none)
        self.assertEqual(none.get("x", 5), 5)
        none.set("x", 1)
        none.reset("x")

    def test_zone(self):
        from winsettings.pages.timelang import zone_name
        self.assertEqual(zone_name("Asia/Tokyo"), "(UTC+09:00) Tokyo")
        self.assertIsInstance(GLib.get_user_data_dir(), str)


class Personalize(unittest.TestCase):
    """Themes, Start, Fonts, Home and the battery graph."""

    def test_themes_save_apply_delete(self):
        self.assertEqual(looks.nice_name("/x/Monument_valley_by_orbitelambda.jpg"), "Monument valley")
        picture = os.path.join(HOME, "pic.png")
        QWidget().grab().save(picture)
        looks.set_picture(picture)
        looks.set_dark(True)
        looks.save_theme("Mine")
        theme = looks.saved_themes()[0]
        looks.set_dark(False)
        self.assertFalse(looks.is_current(theme))
        looks.apply_theme(theme)
        self.assertTrue(looks.dark() and looks.is_current(theme))
        looks.delete_theme("Mine")
        self.assertEqual(looks.saved_themes(), [])

    def test_fonts_install_and_remove_own_only(self):
        from winsettings import fonts
        source = next((p for p in (v["styles"].get("Book") or next(iter(v["styles"].values())) for v in fonts.listing().values()) if p.endswith(".ttf")), None)
        if not source:
            self.skipTest("no .ttf on this computer")
        broken = os.path.join(HOME, "broken.ttf")
        with open(broken, "w") as f:
            f.write("not a font")
        self.assertFalse(fonts.own(source))
        system.DRY = False      # HOME is a temporary folder
        try:
            done, bad = fonts.install([source, broken])
            self.assertEqual((len(done), [n for n, _ in bad]), (1, ["broken.ttf"]))
            self.assertTrue(done[0].startswith(HOME) and os.path.isfile(done[0]))
            self.assertEqual(fonts.install([source])[1][0][1], "already installed")
            self.assertEqual(fonts.remove([source, done[0]]), done)
            self.assertFalse(os.path.exists(done[0]))
            self.assertTrue(os.path.exists(source))
        finally:
            system.DRY = True

    def test_font_list(self):
        from winsettings.fonts import understand
        from winsettings.pages.fonts import split_font
        got = understand("B\tRegular\t/b\t\nA\tBold\t/a\t100\nA\tRegular\t/a2\t\n.hidden\tRegular\t/h\t\n")
        self.assertEqual(list(got), ["A", "B"])
        self.assertTrue(got["A"]["mono"] and len(got["A"]["styles"]) == 2)
        both = understand("A\tRegular\t/a.ttf\t\nA\tRegular\t/a.otf\t\n")
        self.assertEqual(both["A"]["files"], {"/a.ttf", "/a.otf"})
        self.assertEqual(split_font("Ubuntu Sans 11"), ("Ubuntu Sans", "11"))

    def test_start_pins(self):
        import subprocess

        from gi.repository import Gio
        here = os.path.dirname(os.path.abspath(__file__))
        out = tempfile.mkdtemp(dir=HOME)
        subprocess.run(["glib-compile-schemas", "--targetdir", out, os.path.join(here, "../../taskbar/extension/schemas")], check=True)
        key = "org.gnome.shell.extensions.win11-taskbar", None
        real = system.taskbar()
        system._schemas[key] = t = system.Schema(key[0], None, Gio.SettingsSchemaSource.new_from_directory(out, Gio.SettingsSchemaSource.get_default(), False))
        try:
            from winsettings.pages.startmenu import StartPage
            page = StartPage(win)
            page.apps = {k: Gio.AppInfo.create_from_commandline("true", k, Gio.AppInfoCreateFlags.NONE) for k in "abc"}
            t.set("start-pinned", ["a", "gone", "b", "c"])
            page.move("b", -1)
            self.assertEqual(t.get("start-pinned"), ["b", "gone", "a", "c"])
            page.unpin("gone")
            self.assertEqual(t.get("start-pinned"), ["b", "a", "c"])
            t.reset("start-pinned")
        finally:
            system._schemas[key] = real

    def own_schemas(self, part):
        """Stands in for an extension of ours that is installed."""
        import subprocess

        from gi.repository import Gio
        out = tempfile.mkdtemp(dir=HOME)
        subprocess.run(["glib-compile-schemas", "--targetdir", out, os.path.join(os.path.dirname(os.path.abspath(__file__)), f"../../{part}/extension/schemas")], check=True)
        key = f"org.gnome.shell.extensions.win11-{part}", None
        real = system.own(key[0], f"win11-{part}@azwad.local")
        self.addCleanup(lambda: system._schemas.__setitem__(key, real))
        system._schemas[key] = made = system.Schema(key[0], None, Gio.SettingsSchemaSource.new_from_directory(out, Gio.SettingsSchemaSource.get_default(), False))
        return made

    def test_lock_screen(self):
        from winsettings.pages.personalization import LockScreen
        s, shell = self.own_schemas("lockscreen"), system.G("org.gnome.shell")
        page = LockScreen(win)
        self.assertEqual([page.plain.isHidden(), page.own.isHidden()], [False, True])
        page.turn(True)
        self.assertEqual(system.log[-1][1:], ["on", "lock-screen"])
        self.addCleanup(shell.reset, "enabled-extensions")
        shell.set("enabled-extensions", [system.LOCK])
        picture = os.path.join(HOME, "lock.png")
        QImage(8, 8, QImage.Format_RGB32).save(picture)
        s.set("picture", picture)
        page.sync()
        self.assertEqual([page.plain.isHidden(), page.own.isHidden(), page.picture.own, page.choose.isHidden()], [True, False, picture, False])
        s.set("picture", "/gone.png")
        page.sync()
        self.assertEqual([page.picture.own, page.choose.isHidden()], ["", True])

    def test_clipboard(self):
        from winsettings.pages.clipboard import Clipboard
        t = self.own_schemas("taskbar")
        page = Clipboard(win)
        pump()
        self.assertTrue(page.history.isHidden())
        t.set("clipboard-panel", True)
        pump()
        self.assertFalse(page.history.isHidden())
        from PyQt5.QtWidgets import QPushButton
        page.clear(QPushButton(), t)
        self.assertGreater(t.get("clipboard-cleared"), 0)

    def test_home_recommends_what_was_used(self):
        from winsettings.pages import home
        for page in ("mouse", "home", "vpn", "mouse"):
            home.remember(page)
        self.assertEqual(home.recent()[:2], ["mouse", "vpn"])
        win.go("home")
        pump()
        self.assertTrue(row("home", "Mouse"))

    def test_battery_totals(self):
        from winsettings.batterygraph import runs, summary, totals
        records = [(300, 80, 1), (0, 90, 2), (100, 85, 2), (200, 0, 0), (250, 70, 1)]
        self.assertEqual([len(r) for r in runs(records)], [2, 2])
        self.assertEqual(totals(records), (100, 5, 50))
        self.assertIn("5%", summary(records, [(0, 10.0, 2)]))


class Native(unittest.TestCase):
    """Printers, keyboard shortcuts, other users and default apps, with made-up data."""

    def test_printers(self):
        from winsettings import printing
        found = printing.parse_printers("printer A is idle.  enabled since x\n\tDescription: Laser\nprinter B disabled since x -\n\tOut of paper\n",
                                        "system default destination: A", "A\nB\nC\n", "A-3  me  10  Sun\n")
        self.assertEqual([(p.name, p.state, p.default, p.jobs) for p in found], [("B", "stopped", False, 0), ("A", "idle", True, 1), ("C", "found", False, 0)])
        self.assertIn("Out of paper", found[0].status)
        options = printing.parse_options("PageSize/Media Size: *A4 Letter Custom.WIDTHxHEIGHT\nDuplex/2-Sided: *None\n")
        self.assertEqual(options, [("PageSize", "Paper size", [("A4", "A4"), ("Letter", "Letter")], "A4")])
        self.assertEqual(printing.parse_names("active me 3 My file.pdf 10 bytes"), {"3": "My file.pdf"})
        self.assertEqual(printing.parse_scanners("device `x:1' is a Acme flatbed scanner"), [("x:1", "Acme flatbed scanner")])
        before = len(system.log)
        printing.set_default("A", lambda e: None)
        printing.cancel("A-3", lambda e: None)
        pump()
        self.assertEqual(system.log[before:], [["lpoptions", "-d", "A"], ["cancel", "A-3"]])

    def test_shortcuts(self):
        from winsettings import keys
        self.assertEqual(keys.text("<Shift><Super>s"), "Win + Shift + S")
        self.assertEqual(keys.parse("<Primary><Alt>t"), keys.parse("<Alt><Control>T"))
        close = next(a for a in keys.every() if a.key == "close")
        self.assertIn(close.name, [a.name for a in keys.users_of("<Alt>F4")])
        self.assertEqual(keys.users_of("<Alt>F4", close), [])
        close.set(["<Super><Alt>q"])
        self.assertTrue(close.changed())
        close.reset()
        self.assertEqual(close.keys(), ["<Alt>F4"])
        keys.add_custom("Calc", "gnome-calculator", "<Super><Alt>c")
        mine = keys.customs()[-1]
        self.assertEqual((mine.name, mine.command, mine.keys()), ("Calc", "gnome-calculator", ["<Super><Alt>c"]))
        keys.delete_custom(mine.path)
        self.assertEqual(keys.customs(), [])
        from winsettings.pages.shortcuts import key_name, usable
        self.assertEqual(key_name(ord("!"), True), "1")
        self.assertFalse(usable({"shift"}, "a"))
        self.assertTrue(usable(set(), "Print"))
        win.go("shortcuts")
        win.pages["shortcuts"].find.setText("alt + f4")
        self.assertTrue(wait(lambda: [x.action.key for x in win.pages["shortcuts"].results] == ["close"]))
        win.pages["shortcuts"].find.setText("")

    def test_accounts(self):
        from winsettings import user
        self.assertEqual(user.suggest_login("Zoë van Dyke", {"zoe"}), "zoe2")
        self.assertTrue(user.bad_login("9a"))
        self.assertFalse(user.bad_login("ann"))
        hashed = user.crypt_password("not-a-real-password")
        self.assertTrue(hashed.startswith("$"))
        self.assertNotIn("not-a-real-password", hashed)
        before, got = len(system.log), []
        user.create("ann", "Ann", user.STANDARD, "", lambda e, made: got.append((e, made)))
        user.set_password("/u/9", "not-a-real-password", got.append)
        user.delete(1234, False, got.append)
        pump()
        calls = system.log[before:]
        self.assertEqual([c[0].rsplit(".", 1)[1] for c in calls], ["CreateUser", "SetPassword", "DeleteUser"])
        self.assertNotIn("not-a-real-password", repr(calls))
        self.assertEqual(calls[2][2], (1234, False))

    def test_types_and_tablets(self):
        from winsettings.pages.apps import matching_types, type_name
        from winsettings.pages.devices import parse_tablets
        types = [("application/pdf", "PDF document", [".pdf"]), ("x-scheme-handler/mailto", "mailto link", []), ("image/png", "PNG image", [".png"])]
        self.assertEqual([t for t, _, _ in matching_types(types, ".pdf")], ["application/pdf"])
        self.assertEqual(type_name(*[matching_types(types, "mailto:")[0][i] for i in (0, 2)]), "mailto:")
        self.assertEqual(matching_types(types, ""), [])
        text = 'I: Bus=0003 Vendor=056a Product=0357\nN: Name="Wacom Intuos Pro M Pen"\n\nI: Bus=0011 Vendor=0001 Product=0001\nN: Name="AT keyboard"'
        self.assertEqual(parse_tablets(text), [("Wacom Intuos Pro M", "056a", "0357")])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful() and not errors
    if errors:
        print("errors outside the tests:", errors, file=sys.stderr)
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
