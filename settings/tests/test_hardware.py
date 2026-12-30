"""Graphics, Cameras, USB and Nearby sharing, without changing anything and without a camera being opened.

Settings live in memory, commands that change something are only noted down, and the hardware is made up.
"""
import errno
import os
import shutil
import struct
import sys
import tempfile
import unittest

HOME = tempfile.mkdtemp(prefix="win11-hardware-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8", USER="tess")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtWidgets import QFileDialog

from settle import settle  # noqa: E402
from winsettings import bt, gpus, machine, shares, system, usbdevices, v4l
from winsettings.app import create_app
from winsettings.system import INTERFACE, G


def put(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def link(path, target):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.makedirs(target, exist_ok=True)
    os.symlink(target, path)


# ------------------------------------------------------------------ graphics
gpus.DRM = HOME + "/drm"
for card, slot, vendor, driver, boot in (("card1", "0000:00:02.0", "0x8086", "i915", "1"), ("card2", "0000:01:00.0", "0x10de", "nvidia", "0")):
    dev = f"{HOME}/pci/{slot}"
    put(dev + "/vendor", vendor + "\n")
    put(dev + "/boot_vga", boot)
    link(dev + "/driver", f"{HOME}/drivers/{driver}")
    link(f"{gpus.DRM}/{card}/device", dev)
os.makedirs(gpus.DRM + "/card1-eDP-1")
SWITCH = {"HasDualGpu": True, "NumGPUs": 2, "GPUs": [
    {"Name": "NVIDIA Corporation GA106M [GeForce RTX 3060 Mobile / Max-Q]", "Environment": ["__NV_PRIME_RENDER_OFFLOAD", "1"], "Default": False},
    {"Name": "Intel Corporation Alder Lake-P GT1 [UHD Graphics]", "Environment": ["DRI_PRIME", "pci-0000_00_02_0"], "Default": True}]}
APPS = HOME + "/sys/applications"
gpus.system_dirs = lambda: [APPS]
ENTRY = "[Desktop Entry]\nType=Application\nName={}\nExec=true %U\n{}\n[Desktop Action new]\nName=New\nExec=true\n"
put(APPS + "/blender.desktop", ENTRY.format("Blender", "X-KDE-RunOnDiscreteGpu=true\n"))
put(APPS + "/game.desktop", ENTRY.format("Game", ""))
put(APPS + "/hidden.desktop", ENTRY.format("Hidden", "NoDisplay=true\n"))

# ------------------------------------------------------------------ cameras: a made-up driver that speaks the real structures
v4l.SYS = HOME + "/v4l"
USB = HOME + "/devices/usb1/1-6"
put(USB + "/idVendor", "30c9")
put(USB + "/removable", "fixed")
for n in (0, 1):
    link(f"{v4l.SYS}/video{n}/device", USB + "/1-6:1.0")
CONTROLS = {  # id: [kind, name, low, high, step, default, flags, value]
    0x00980900: [1, b"Brightness", -64, 64, 1, 0, 0, 10], 0x0098090c: [2, b"White Balance, Automatic", 0, 1, 1, 1, 0, 1],
    0x0098091a: [1, b"White Balance Temperature", 2800, 6500, 1, 4600, 0x10, 4600], 0x00980918: [3, b"Power Line Frequency", 0, 2, 1, 1, 0, 1],
    0x009a0901: [3, b"Auto Exposure", 0, 3, 1, 3, 0, 3], 0x009a0910: [2, b"Privacy", 0, 1, 1, 0, 4, 0], 0x00980999: [1, b"Unknown", 0, 1, 1, 0, 0, 0]}
MENUS = {0x00980918: {0: b"Disabled", 1: b"50 Hz", 2: b"60 Hz"}, 0x009a0901: {1: b"Manual Mode", 3: b"Aperture Priority Mode"}}
OPENED, ASKED = [], []


def open_node(path, flags):
    OPENED.append(path)
    return 100 + int(path[-1])


def ioctl(fd, code, buf, mutate):
    ASKED.append(code)
    if code == v4l.QUERYCAP:
        caps = 0x04200001 if fd == 100 else 0x04a00000          # video1 only gives metadata
        struct.pack_into("16s32s32sIII", buf, 0, b"uvcvideo", b"Integrated Camera: Integrated C", b"usb", 1, 0x84a00001, caps)
    elif code == v4l.ENUM_FMT:
        if struct.unpack_from("I", buf)[0]:
            raise OSError(errno.EINVAL, "no")
        struct.pack_into("I", buf, 44, 0x47504a4d)
    elif code == v4l.ENUM_FRAMESIZES:
        sizes = [(640, 480), (1280, 720), (320, 240)]
        i = struct.unpack_from("I", buf)[0]
        if i >= len(sizes):
            raise OSError(errno.EINVAL, "no")
        struct.pack_into("III", buf, 8, 1, *sizes[i])
    elif code == v4l.QUERYCTRL:
        after = struct.unpack_from("I", buf)[0] & ~v4l.NEXT
        ident = next((i for i in sorted(CONTROLS) if i > after), None)
        if ident is None:
            raise OSError(errno.EINVAL, "no")
        kind, name, low, high, step, default, flags, _ = CONTROLS[ident]
        struct.pack_into("II32siiiiI", buf, 0, ident, kind, name, low, high, step, default, flags)
    elif code == v4l.QUERYMENU:
        ident, i = struct.unpack_from("II", buf)
        if i not in MENUS[ident]:
            raise OSError(errno.EINVAL, "hole")
        struct.pack_into("32s", buf, 8, MENUS[ident][i])
    elif code == v4l.G_CTRL:
        struct.pack_into("i", buf, 4, CONTROLS[struct.unpack_from("I", buf)[0]][7])
    elif code == v4l.S_CTRL:
        ident, value = struct.unpack("Ii", buf)
        CONTROLS[ident][7] = value
    else:
        raise AssertionError(f"an unexpected request {code:x}: nothing may start a picture")


v4l.OPEN, v4l.CLOSE, v4l.IOCTL = open_node, lambda fd: None, ioctl

# ------------------------------------------------------------------ USB
usbdevices.SYS = HOME + "/usb"


def device(port, attrs, *interfaces, driver="usbhid"):
    base = f"{usbdevices.SYS}/{port}"
    for k, v in attrs.items():
        put(f"{base}/{k}", v + "\n")
    for n, (c, s, p) in enumerate(interfaces):
        i = f"{base}/{port}:1.{n}"
        put(i + "/bInterfaceClass", c)
        put(i + "/bInterfaceSubClass", s)
        put(i + "/bInterfaceProtocol", p)
        link(i + "/driver", f"{HOME}/drivers/{driver}")


device("1-1", {"idVendor": "046d", "idProduct": "c52b", "bDeviceClass": "00", "speed": "12", "version": " 2.00", "bMaxPower": "98mA", "removable": "removable", "power/control": "on"},
       ("03", "01", "01"), ("03", "01", "02"), ("03", "00", "00"))
device("2-1", {"idVendor": "0781", "idProduct": "5567", "product": "Cruzer", "manufacturer": "SanDisk", "serial": "4C53", "bDeviceClass": "00", "speed": "5000",
               "bMaxPower": "896mA", "power/control": "auto"}, ("08", "06", "50"), driver="usb-storage")
device("1-2", {"idVendor": "1d6b", "idProduct": "0002", "bDeviceClass": "09", "speed": "480"}, ("09", "00", "00"), driver="hub")
os.makedirs(usbdevices.SYS + "/usb1")
usbdevices.IDS = (put(HOME + "/usb.ids", "# list\n046d  Logitech, Inc.\n\tc52b  Unifying Receiver\n\t\t0001  sub\nffff  Other\n\tc52b  Wrong\nC 03  HID\n"),)

# ------------------------------------------------------------------ sharing
NET = {"CurrentNetwork": "uuid-home", "CurrentNetworkName": "Home", "CarrierType": "802-11-wireless", "SharingStatus": 3}
ENABLED = {"rygel": [("uuid-work", "Office", "802-3-ethernet")], "gnome-user-share-webdav": []}
USERSHARE = "[Music]\npath=/home/tess/Music\ncomment=\nusershare_acl=Everyone:F,\nguest_ok=y\n\n[docs]\npath=/home/tess/Documents\nusershare_acl=Everyone:R,\nguest_ok=n\n"
shares.SYSTEM_RYGEL = put(HOME + "/etc/rygel.conf", "[general]\nipv6=true\n[MediaExport]\nenabled=true\nuris=@MUSIC@;@PICTURES@\n")
shares.user_share_there = lambda: True
shares.outside_group = lambda: True
bt.receives_files = lambda: True
machine.host = lambda: "tess-pc"
FAIL = []


def props(a):
    return ({"net.hadess.SwitcherooControl": SWITCH, "org.gnome.SettingsDaemon.Sharing": NET, "org.freedesktop.hostname1": {"PrettyHostname": "Tess’s PC"}}.get(a[0], {}),)


def net(args):
    return USERSHARE if args[2] == "info" else ""


system.fakes.update({
    "org.freedesktop.DBus.Properties.GetAll": props, "prime-select": lambda a: "on-demand\n", "net": net, "smbd": lambda a: "", "rygel": lambda a: "",
    "kdeconnect-settings": lambda a: "", "org.gnome.SettingsDaemon.Sharing.ListNetworks": lambda a: (ENABLED[a[0]],)})

app = create_app(["settings"])
errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
G(INTERFACE).set("enable-animations", False)

from winsettings.controls import DropButton, InfoBar, PickDialog, Row, Slider, Switch  # noqa: E402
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
                    w._pick(value) if isinstance(w, DropButton) else w.setChecked(value) if isinstance(value, bool) else w.setText(value)
                assert d.go.isEnabled(), d.wrong.text()
                d.go.click()
            elif isinstance(d, PickDialog) and step.startswith("pick "):
                d.find.setText(step[5:])
                d.accept()
            else:
                next(b for b in d.findChildren(PushButton) if b.text() == step).click()
        except Exception as e:      # an open window would block the test for good
            errors.append(f"{d.windowTitle()}: {e!r}")
            d.reject()
        if left:
            QTimer.singleShot(20, look)
    QTimer.singleShot(0, look)


def fresh(name):
    """The page built anew, for another made-up computer."""
    win.go("home")
    win.pages.pop(name, None)
    return go(name)


def go(name):
    system.log.clear()
    win.go("home")
    win.go(name)
    settle(80)
    return win.pages[name]


def rows(page, title):
    return [r for r in page.sheet.findChildren(Row) if r.a.text() == title]


def row(page, title):
    return rows(page, title)[0]


def titles(page):
    return [r.a.text() for r in page.sheet.findChildren(Row) if not r.isHidden()]


def control(r, kind):
    return next(c for c in r.controls if isinstance(c, kind))


def shot(name, width=1220):
    if os.environ.get("SHOTS"):
        win.resize(width, 1100)
        settle(100)
        for card in win.pages[name].sheet.findChildren(Row):
            if card.head is not None:
                card.head.set_open(True, animate=False)
        settle(100)
        page = win.pages[name]
        assert page.sheet.width() <= page.viewport().width(), f"{name} is wider than the window"
        win.grab().save(os.path.join(os.environ["SHOTS"], f"{name}-{width}-{'dark' if G(INTERFACE).get('color-scheme') == 'prefer-dark' else 'light'}.png"))
        win.resize(1220, 900)


def writes():
    return [x for x in system.log if x[0] != "net" or x[2] != "info"]


class Hardware(unittest.TestCase):
    def test_graphics(self):
        page = go("graphics")
        self.assertEqual(row(page, "NVIDIA GeForce RTX 3060 Mobile / Max-Q").b.text(), "Driver: nvidia")
        self.assertEqual(row(page, "Intel UHD Graphics").b.text(), "Driver: i915  |  Default card")
        self.assertEqual(page.mode.value, "on-demand")
        # the app that its maker set appears with that value, the others only when added
        d = control(row(page, "Blender"), DropButton)
        self.assertEqual((d.value, [t for _, t in d.choices]), (True, ["Power saving (Intel UHD Graphics)", "High performance (NVIDIA GeForce RTX 3060 Mobile / Max-Q)"]))
        self.assertEqual(rows(page, "Game"), [])
        answer("pick Game")
        page.add_button.click()
        settle(60)
        d = control(row(page, "Game"), DropButton)
        self.assertEqual((d.value, d.choices[0][1]), (False, "Let the system decide"))
        shot("graphics")
        shot("graphics", 500)
        d._pick(True)
        settle(60)
        self.assertIn(["gpu-choice", "game.desktop", True], system.log)
        # PRIME: asks first; refused leaves it as it was
        system.log.clear()
        answer("Cancel")
        page.mode._pick("intel")
        settle(60)
        self.assertEqual((page.mode.value, system.log), ("on-demand", []))
        answer("Change")
        page.mode._pick("nvidia")
        settle(80)
        self.assertEqual(system.log, [["pkexec", "prime-select", "nvidia"]])
        self.assertFalse(page.restart.isHidden())

    def test_gpu_entries(self):
        own = HOME + "/.local/share/applications/"
        by = {a.id: a for a in gpus.apps()}
        self.assertNotIn("hidden.desktop", by)
        system.DRY = False          # only files below the made-up HOME are written
        try:
            gpus.choose(by["game.desktop"], True)
            text = gpus._text(own + "game.desktop")
            self.assertIn("PrefersNonDefaultGPU=true\n[Desktop Action new]", text.replace("\n\n", "\n"))
            gpus.choose(by["game.desktop"], False)
            self.assertFalse(os.path.exists(own + "game.desktop"))
            gpus.choose(by["blender.desktop"], False)
            text = gpus._text(own + "blender.desktop")
            self.assertIn("PrefersNonDefaultGPU=false", text)
            self.assertNotIn("X-KDE", text)
            gpus.choose(by["blender.desktop"], True)
            self.assertFalse(os.path.exists(own + "blender.desktop"))
            # a copy that the person changed otherwise is kept
            put(own + "game.desktop", ENTRY.format("My game", "PrefersNonDefaultGPU=true\n"))
            gpus.choose(by["game.desktop"], False)
            text = gpus._text(own + "game.desktop")
            self.assertTrue("Name=My game" in text and "GPU" not in text)
            os.remove(own + "game.desktop")
        finally:
            system.DRY = True
        self.assertFalse(gpus.other_is_faster([{"vendor": "nvidia", "default": True}, {"vendor": "intel", "default": False}]))

    def test_one_card_and_no_switcheroo(self):
        old = dict(SWITCH)
        try:
            SWITCH["GPUs"] = old["GPUs"][1:]
            page = go("graphics")
            self.assertTrue(page.add_row.isHidden() and page.lack.isHidden())
            SWITCH.clear()
            machine.graphics = lambda: ["Intel UHD Graphics", "NVIDIA GeForce RTX 3060"]
            page.switcheroo.values.clear()
            page = go("graphics")
            self.assertEqual(row(page, "NVIDIA GeForce RTX 3060").b.text(), "Driver: nvidia")
            self.assertTrue(page.add_row.isHidden())
            self.assertFalse(page.lack.isHidden())
        finally:
            SWITCH.update(old)

    def test_cameras(self):
        found = v4l.cameras()
        self.assertEqual([(c["name"], c["node"], c["size"], c["connection"], c["driver"]) for c in found], [("Integrated Camera", "video0", (1280, 720), "Built in (USB)", "uvcvideo")])
        self.assertEqual([x["id"] for x in found[0]["controls"]], [0x00980900, 0x009a0901, 0x0098090c, 0x0098091a, 0x00980918, 0x009a0910])
        self.assertEqual(found[0]["controls"][1]["menu"], [(1, "Manual Mode"), (3, "Aperture Priority Mode")])
        page = go("cameras")
        self.assertEqual(row(page, "Largest resolution").b.text(), "1280 × 720 (0.9 megapixels)")
        self.assertFalse(control(row(page, "White balance"), Slider).isEnabled())
        self.assertEqual(control(row(page, "Exposure"), DropButton).choices, [(1, "Manual"), (3, "Automatic")])
        shot("cameras")
        control(row(page, "Brightness"), Slider).chosen.emit(20)
        control(row(page, "Power line frequency"), DropButton)._pick(2)
        settle(60)
        self.assertEqual(system.log, [["v4l-set", "video0", 0x00980900, 20], ["v4l-set", "video0", 0x00980918, 2]])
        self.assertNotIn(v4l.S_CTRL, ASKED)         # nothing was set for real
        system.log.clear()
        next(b for b in page.sheet.findChildren(PushButton) if b.text() == "Reset").click()
        settle(80)
        self.assertEqual([x[2] for x in system.log], [0x009a0901, 0x0098090c, 0x00980918, 0x00980900])      # automatic ones first, inactive left
        system.DRY = False
        try:
            v4l.put("video0", [(0x00980900, 33)])       # on the made-up driver
        finally:
            system.DRY = True
        page.load()
        settle(60)
        self.assertEqual(control(row(page, "Brightness"), Slider).value, 33)

    def test_no_camera_and_one_that_cannot_be_opened(self):
        sys_, v4l.SYS = v4l.SYS, HOME + "/nothing"
        try:
            page = go("cameras")
            self.assertIn("No camera found", titles(page))
            self.assertTrue(page.kept.isHidden())
            v4l.SYS = sys_

            def refuse(path, flags):
                raise PermissionError(errno.EACCES, "Permission denied")
            v4l.OPEN = refuse
            page = go("cameras")
            self.assertEqual(row(page, "This camera cannot be opened").b.text(), "Permission denied")
        finally:
            v4l.SYS, v4l.OPEN = sys_, open_node

    def test_usb(self):
        found = {d["port"]: d for d in usbdevices.devices()}
        self.assertEqual(sorted(found), ["1-1", "2-1"])          # no hubs
        mouse = found["1-1"]
        self.assertEqual((mouse["name"], mouse["maker"], mouse["kinds"], mouse["speed"], mouse["power"]),
                         ("Unifying Receiver", "Logitech, Inc.", ["Keyboard", "Mouse"], "USB 1.1, 12 Mbit/s", "Up to 98 mA"))
        self.assertEqual((found["2-1"]["kinds"], found["2-1"]["speed"], found["2-1"]["drivers"]), (["Storage"], "USB 3.2 Gen 1, 5 Gbit/s", ["usb-storage"]))
        self.assertEqual(usbdevices.speed("480"), "USB 2.0, 480 Mbit/s")
        page = go("usb")
        self.assertEqual(row(page, "Cruzer").b.text(), "Storage")
        shot("usb")
        shot("usb", 500)
        shutil.move(usbdevices.SYS + "/2-1", HOME + "/unplugged")
        try:
            page.check()
            settle(60)
            self.assertEqual(rows(page, "Cruzer"), [])
        finally:
            shutil.move(HOME + "/unplugged", usbdevices.SYS + "/2-1")

    def test_sharing_files(self):
        self.assertEqual(shares.digest_line("secret"), "guest:Please log in as the user guest:" + __import__("hashlib").md5(b"guest:Please log in as the user guest:secret").hexdigest())
        text = shares._text(shares.SYSTEM_RYGEL)
        self.assertEqual(shares.with_uris(text, ["/a", "@MUSIC@"]), text.replace("@MUSIC@;@PICTURES@", "/a;@MUSIC@"))
        self.assertEqual(shares.with_uris("", ["/a"]), "[MediaExport]\nuris=/a\n")
        self.assertEqual(shares.with_uris("[MediaExport]\nenabled=true", ["/a"]), "[MediaExport]\nuris=/a\nenabled=true")
        self.assertEqual([(s["name"], s["writable"], s["guests"]) for s in shares.parse_usershares(USERSHARE)], [("Music", True, True), ("docs", False, False)])
        self.assertEqual([bool(shares.bad_name(n, ["Music"])) for n in ("", "a/b", "music", "global", "-x", "Films 2")], [True] * 5 + [False])
        system.DRY = False
        try:
            shares.set_password("secret")
            self.assertEqual(os.stat(shares.passwd_path()).st_mode & 0o777, 0o600)
            self.assertNotIn("secret", shares._text(shares.passwd_path()))
        finally:
            system.DRY = True
            os.remove(shares.passwd_path())

    def test_sharing_page(self):
        page = go("sharing")
        self.assertEqual(row(page, "Discoverable as").b.text(), "Tess’s PC")
        office, home = control(row(page, "Office"), Switch), [control(r, Switch) for r in rows(page, "Home")]
        self.assertEqual((office.isChecked(), [h.isChecked() for h in home]), (True, [False, False]))
        self.assertEqual(row(page, "Media sharing").b.text(), "On for Office")
        shot("sharing")
        shot("sharing", 500)
        home[-1].click()
        office.click()
        settle(60)
        iface = "org.gnome.SettingsDaemon.Sharing."
        sent = [(x[0], x[2]) for x in system.log if x[0].startswith(iface)]
        self.assertEqual(sorted(sent), [(iface + "DisableService", ("rygel", "uuid-work")), (iface + "EnableService", ("rygel",))])
        # the shared folders
        system.log.clear()
        QFileDialog.getExistingDirectory = staticmethod(lambda *a: HOME)
        page.add_media()
        self.assertEqual(system.log, [["rygel-folders", "@MUSIC@", "@PICTURES@", HOME]])
        system.log.clear()
        answer({"password": "secret"})
        page.password()
        self.assertEqual(system.log, [["write", shares.passwd_path()]])
        self.assertNotIn("secret", repr(system.log))
        # Samba
        system.log.clear()
        answer({"name": "Films", "writable": True, "guests": True})
        page.add_share()
        settle(60)
        self.assertEqual(writes(), [["net", "usershare", "add", "Films", HOME, "", "Everyone:F", "guest_ok=y"]])
        system.log.clear()
        rows(page, "Music")[-1].controls[0].click()
        settle(60)
        self.assertEqual(writes(), [["net", "usershare", "delete", "Music"]])
        self.assertIn("Phone link", titles(page))
        self.assertIn("Receive files by Bluetooth", titles(page))

    def test_sharing_without_the_programs(self):
        old = dict(system.fakes)
        keep, shares.user_share_there = shares.user_share_there, lambda: False
        tool, system.tool = system.tool, lambda p: None
        try:
            for name in ("rygel", "net", "smbd", "kdeconnect-settings"):
                del system.fakes[name]
            page = fresh("sharing")
            for title in ("File sharing", "Media sharing", "Shared folders"):
                self.assertIn("package", row(page, title).b.text())
            self.assertEqual(writes(), [])
        finally:
            system.fakes.update(old)
            shares.user_share_there, system.tool = keep, tool
            win.go("home")
            win.pages.pop("sharing", None)

    def test_offline(self):
        NET["SharingStatus"], NET["CurrentNetwork"] = 2, "uuid-cafe"
        try:
            page = fresh("sharing")
            self.assertEqual(page.status.text(), "Sharing is not possible on a network without protection.")
            self.assertFalse(control(rows(page, "Home")[0], Switch).isEnabled())
        finally:
            NET["SharingStatus"], NET["CurrentNetwork"] = 3, "uuid-home"


if __name__ == "__main__":
    print("platform:", app.platformName(), flush=True)
    G(INTERFACE).set("color-scheme", os.environ.get("SCHEME", "prefer-dark"))
    ok = unittest.main(exit=False, verbosity=1).result.wasSuccessful() and not errors
    print("errors:", errors) if errors else None
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    sys.stdout.flush()
    os._exit(0 if ok else 1)
