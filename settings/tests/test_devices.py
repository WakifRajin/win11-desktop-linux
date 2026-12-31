"""Bluetooth & devices: Bluetooth, mouse, touchpad, pen & touch, AutoPlay and printers, all with made-up hardware.

Neither bus of this computer is opened and no command is run: everything outside is faked.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = tempfile.mkdtemp(prefix="win11-devices-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", LC_ALL="C.UTF-8", WIN11_SETTINGS_DRY="1", XDG_SESSION_TYPE="wayland")
sys.path.insert(0, os.path.join(HERE, ".."))

from PyQt5.QtCore import QTimer
from PyQt5.QtTest import QTest

from settle import settle  # noqa: E402
from winsettings import bt, inputs, net, printing, system
from winsettings.app import create_app
from winsettings.system import INTERFACE, MOUSE, TOUCHPAD, G

errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
system._buses.update({system.SYSTEM: None, system.SESSION: None})


def block(name, vendor="0001", product="0002", prop=0, keys=(), handlers="event1"):
    bits = sum(1 << k for k in keys)
    words = []
    while bits:
        words.insert(0, f"{bits & (1 << inputs.WORD) - 1:x}")
        bits >>= inputs.WORD
    return (f'I: Bus=0003 Vendor={vendor} Product={product} Version=0001\nN: Name="{name}"\nH: Handlers={handlers}\nB: PROP={prop:x}\n'
            f'B: KEY={" ".join(words) or "0"}\n')


TOUCH_PAD = block("MSNB0001:00 06CB:7E7E Touchpad", "06cb", "7e7e", prop=5, keys=(inputs.BTN_TOOL_FINGER, inputs.BTN_TOUCH), handlers="mouse1 event5")
PEN = block("Wacom Intuos Pro M Pen", "056a", "0357", keys=(inputs.BTN_TOOL_PEN, inputs.BTN_TOUCH, inputs.BTN_STYLUS))
PAD = block("Wacom Intuos Pro M Pad", "056a", "0357", keys=(0x100, 0x101, 0x102, inputs.BTN_STYLUS))
FINGER = block("Wacom Intuos Pro M Finger", "056a", "0357", keys=(inputs.BTN_TOOL_FINGER, inputs.BTN_TOUCH))
SCREEN = block("ELAN2514:00 04F3:2817", "04f3", "2817", prop=2, keys=(inputs.BTN_TOUCH,))
STICK = block("TPPS/2 Elan TrackPoint", prop=0x21, handlers="mouse2 event7")
BALL = block("Logitech MX Ergo", handlers="mouse3 event8")
KEYBOARD = block("AT Translated Set 2 keyboard", handlers="sysrq kbd leds event2")
ALL = "\n".join((TOUCH_PAD, PEN, PAD, FINGER, SCREEN, STICK, BALL, KEYBOARD))


def hardware(*blocks):
    with open(HOME + "/input", "w") as f:
        f.write("\n".join(blocks))


inputs.SOURCE = HOME + "/input"
hardware(TOUCH_PAD, KEYBOARD)
bt.RFKILL = HOME + "/rfkill"
bt.receives_files = lambda: True


def rfkill(soft="0", hard="0", there=True):
    shutil.rmtree(bt.RFKILL, ignore_errors=True)
    if there:
        os.makedirs(bt.RFKILL + "/rfkill0")
        for name, value in (("type", "bluetooth"), ("soft", soft), ("hard", hard)):
            with open(f"{bt.RFKILL}/rfkill0/{name}", "w") as f:
                f.write(value + "\n")


rfkill()


class Air:
    """The desktop's radio switch."""
    def __init__(self):
        self.values, self.sets = {"BluetoothHasAirplaneMode": True}, []

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, kind, value, done=None):
        self.sets.append((key, value))


net.AIR = Air()
ADAPTER, PHONE, BUDS, NEW = "/org/bluez/hci0", "/org/bluez/hci0/dev_AA", "/org/bluez/hci0/dev_BB", "/org/bluez/hci0/dev_CC"


def bluez():
    return {ADAPTER: {bt.ADAPTER: {"Alias": "my-pc", "Powered": True, "Discoverable": False, "DiscoverableTimeout": 180}},
            PHONE: {bt.DEVICE: {"Alias": "Pixel", "Name": "Pixel", "Address": "AA:00:00:00:00:01", "Paired": True, "Connected": False, "Trusted": False, "Icon": "phone",
                                "UUIDs": ["00001105-0000-1000-8000-00805f9b34fb"]}},
            BUDS: {bt.DEVICE: {"Alias": "My buds", "Name": "Buds 2", "Address": "BB:00:00:00:00:02", "Paired": True, "Connected": True, "Trusted": True,
                               "Icon": "audio-headset", "UUIDs": []}, bt.BATTERY: {"Percentage": 72}},
            NEW: {bt.DEVICE: {"Alias": "MX Keys", "Name": "MX Keys", "Address": "CC:00:00:00:00:03", "Paired": False, "Icon": "input-keyboard"}}}


B = bt.B
B.tree.watching = B.tree.ready = True
B.tree.objects = bluez()

LPSTAT = {"-r": "scheduler is running\n",
          ("-l", "-p"): "printer Office is idle.  enabled since Tue\n\tDescription: Office laser\n\tLocation: Hall\n",
          "-d": "system default destination: Office\n", "-e": "Office\n", "-v": "device for Office: ipp://printer.local/ipp/print\n", "-o": "",
          ("-l", "-o", "Office"): ("Office-4    ann    1024   Tue 01\n\tAlerts: job-hold-until-specified\n\tqueued for Office\n"
                                   "Office-5    ann    2048   Tue 02\n\tAlerts: job-printing\n\tqueued for Office\n")}
DETAILS = ("copies=1 device-uri=ipp://printer.local/ipp/print printer-info='Office laser' printer-location=Hall printer-is-shared=false "
           "printer-make-and-model='Acme LaserThing 5' marker-names='Black\\ toner,Drum' marker-levels=8,-1 marker-colors='#000000,none'")
LPINFO_V = """Device: uri = ipp
        class = network
        info = Internet Printing Protocol (ipp)
        make-and-model = Unknown
Device: uri = dnssd://Acme%20Laser._ipp._tcp.local/?uuid=1
        class = network
        info = Acme Laser
        make-and-model = Acme Laser 100
        device-id = MFG:Acme;MDL:Laser 100;
        location = Desk
Device: uri = usb://Acme/Old?serial=1
        class = direct
        info = Acme Old
        make-and-model = Acme Old
        device-id = MFG:Acme;MDL:Old;
"""
MODELS = "everywhere IPP Everywhere\ndrv:///sample.drv/generic.ppd Generic PCL Laser Printer\nlsb/usr/acme-old.ppd Acme Old Foomatic\n"


def lpstat(args):
    key = tuple(args[1:])
    return LPSTAT.get(key, LPSTAT.get(key[0] if len(key) == 1 else None, ""))


def lpinfo(args):
    if "-v" in args:
        return LPINFO_V
    return "lsb/usr/acme-old.ppd Acme Old Foomatic\n" if "--device-id" in args else MODELS


system.fakes.update({
    "lpstat": lpstat, "lpinfo": lpinfo, "driverless": lambda a: "ipps://Other%20Jet._ipps._tcp.local/\n",
    "lpoptions": lambda a: "PageSize/Media Size: *A4 Letter\nsides/Sides: *one-sided two-sided-long-edge\n" if "-l" in a else DETAILS,
    "cupsctl": lambda a: "_share_printers=0\n" if len(a) == 1 else "", "scanimage": lambda a: "device `x:1' is a Acme flatbed scanner\n", "simple-scan": lambda a: "",
    "bluetooth-sendto": lambda a: "", "dconf": lambda a: "1a2b/\ndefault-056a:0357/\n", "lpq": lambda a: "",
    "org.gnome.Mutter.DisplayConfig.GetCurrentState": lambda a: (1, [
        (("eDP-1", "AUO", "0x1234", "0x0"), [("1920x1080@60", 1920, 1080, 60.0, 1.0, [1.0], {"is-current": True})], {"is-builtin": True, "display-name": "Built-in display"}),
        (("HDMI-1", "DEL", "U2720Q", "ABC"), [("3840x2160@60", 3840, 2160, 60.0, 1.0, [1.0], {"is-current": True})], {"display-name": "Dell 27″"})], [], {}),
})

app = create_app(["settings"])
G(INTERFACE).set("enable-animations", False)

from winsettings.controls import DropButton, Expander, PickDialog, Row, Switch  # noqa: E402
from winsettings.pages import devices as pages  # noqa: E402
from winsettings.pages import printers as printer_pages  # noqa: E402
from winsettings.widgets import FluentDialog, PushButton, TextField  # noqa: E402
from winsettings.window import SettingsWindow  # noqa: E402

pages.apps_for = lambda kind: [("rhythm.desktop", "Rhythmbox")] if kind == "x-content/audio-cdda" else []
pages.default_app = lambda kind: "rhythm.desktop"

win = SettingsWindow("home")
win.show()
win.resize(1220, 900)


def pump(ms=60):
    settle(ms)


def wait(what, seconds=3):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        settle(10)
    return what()


def page(name):
    win.go(name)
    pump()
    return win.pages[name]


def rows(where):
    return [r for r in where.findChildren(Row) if not r.isHidden()]


def row(where, title):
    return next(r for r in rows(where) if r.a.text() == title)


def titles(where):
    return [r.a.text() for r in where.findChildren(Row) if r.isVisibleTo(where)]


def control(where, title, kind=Switch):
    return next(c for c in row(where, title).controls if isinstance(c, kind))


def press(where, text):
    next(b for b in where.findChildren(PushButton) if b.text() == text and not b.isHidden()).click()


def windows():
    return [w for w in app.topLevelWidgets() if isinstance(w, FluentDialog) and w.isVisible()]


def answer(*steps):
    """Each step is a function that is given the newest window, once one that has not been seen is open."""
    left, seen, titles_seen = list(steps), windows(), []

    def look(tries=[0]):
        fresh = [w for w in windows() if w not in seen]
        if not fresh:
            tries[0] += 1
            if left and tries[0] < 500:
                QTimer.singleShot(20, look)
            return
        d = fresh[-1]
        seen.append(d)
        titles_seen.append(d.windowTitle())
        step = left.pop(0)
        if left:
            QTimer.singleShot(20, look)
        try:
            step(d)
        except Exception as e:
            errors.append(f"in the window “{d.windowTitle()}”: {e!r}")
            for w in windows():
                w.finish(None)
    QTimer.singleShot(20, look)
    return titles_seen


def fill(ok=True, **values):
    def step(d):
        for key, value in values.items():
            w = d.fields[key][1]
            if isinstance(w, DropButton):
                w._pick(value)
            elif hasattr(w, "setChecked"):
                w.setChecked(value)
            else:
                w.setText(value)
        if ok:
            assert d.go.isEnabled(), d.wrong.text()
            d.go.click()
    return step


def logged(since):
    return system.log[since:]


def props(since):
    return [(c[1], c[2][1], c[2][2]) for c in logged(since) if c[0] == "org.freedesktop.DBus.Properties.Set"]


class Hardware(unittest.TestCase):
    def test_kinds(self):
        found = inputs.devices(ALL)
        self.assertEqual([d.name for d in inputs.touchpads(found)], ["MSNB0001:00 06CB:7E7E Touchpad", "Wacom Intuos Pro M Finger"])      # libinput treats a tablet's touch as one
        tablet, = inputs.tablets(found)
        self.assertEqual((tablet.name, tablet.vendor, tablet.product, tablet.buttons, tablet.screen), ("Wacom Intuos Pro M", "056a", "0357", 3, False))
        self.assertEqual(inputs.touchscreens(found), [("ELAN2514:00 04F3:2817", "04f3", "2817")])
        self.assertEqual([d.name for d in found if d.pointing_stick], ["TPPS/2 Elan TrackPoint"])
        self.assertEqual([d.name for d in found if d.trackball], ["Logitech MX Ergo"])
        self.assertEqual(pages.parse_tablets('I: Bus=0003 Vendor=056a Product=0357\nN: Name="Wacom Intuos Pro M Pen"\n'), [("Wacom Intuos Pro M", "056a", "0357")])


class Bluetooth(unittest.TestCase):
    def setUp(self):
        B.tree.objects = bluez()
        rfkill()
        self.p = page("devices")
        self.p.sync()

    def test_list_and_name(self):
        self.assertEqual([r.d.name for r in self.p.rows.values()], ["My buds", "Pixel"])
        buds = self.p.rows[BUDS]
        self.assertEqual((buds.b.text(), buds.battery.level, buds.go.text()), ("Connected", 72, "Disconnect"))
        self.assertEqual(self.p.name_row.b.text(), "my-pc")
        self.assertIn("3 minutes", self.p.find_row.b.text())
        self.assertIn("Received files", [r.a.text() for r in self.p.sheet.findChildren(Row)])
        before = len(system.log)
        self.p.find.click()
        answer(lambda d: (d.findChild(TextField).setText("Desk PC"), press(d, "Rename")))
        press(self.p.name_row, "Rename")
        pump()
        self.assertEqual(props(before), [(ADAPTER, "Discoverable", True), (ADAPTER, "Alias", "Desk PC")])

    def test_properties(self):
        before = len(system.log)

        def inside(d):
            self.assertEqual(dict(d.facts.pairs), {"Status": "Not connected", "Kind": "Phone", "Address": "AA:00:00:00:00:01"})
            d.auto.click()
            answer(lambda ask: (ask.findChild(TextField).setText("Work phone"), press(ask, "Rename")))
            press(d, "Rename")
            press(d, "Send files")
            answer(lambda ask: press(ask, "Remove"))
            press(d, "Remove device")
        answer(inside)
        self.p.properties(PHONE)
        pump()
        self.assertEqual(props(before), [(PHONE, "Trusted", True), (PHONE, "Alias", "Work phone")])
        self.assertIn(["bluetooth-sendto", "--device=AA:00:00:00:00:01", "--name=Pixel"], logged(before))
        self.assertIn(["org.bluez.Adapter1.RemoveDevice", ADAPTER, (PHONE,)], logged(before))
        self.assertEqual(windows(), [])

    def test_who_takes_files(self):
        self.assertTrue(B.device(PHONE).takes_files)
        self.assertFalse(B.device(BUDS).takes_files)

    def test_absent_and_blocked(self):
        B.tree.objects = {}
        for state, words in (((), "no Bluetooth adapter"), (("soft",), "turned off"), (("hard",), "switch or key"), (("on",), "service is not running")):
            rfkill(there=False) if not state else rfkill(soft="1" if state == ("soft",) else "0", hard="1" if state == ("hard",) else "0")
            self.p.sync()
            self.assertIn(words, self.p.info.label.text())
            self.assertTrue(self.p.add_row.isHidden() and self.p.more.isHidden())
        rfkill(soft="1")
        self.p.sync()
        self.assertFalse(self.p.power.isHidden())
        net.AIR.sets.clear()
        self.p.sw.click()
        self.assertEqual(net.AIR.sets, [("BluetoothAirplaneMode", False)])

    def test_pairing(self):
        before = len(system.log)
        shown = []

        def inside(d):
            self.assertEqual(list(d.rows), [NEW])
            d.rows[NEW].clicked.emit()
            pump()
            shown.append(d.status.text())
            press(d, "Done")
        answer(inside)
        self.p.add_device()
        self.assertEqual(shown, ["Your device is ready to go: MX Keys"])
        calls = [c[0] for c in logged(before)]
        for name in ("org.bluez.Adapter1.StartDiscovery", "org.bluez.Device1.Pair", "org.bluez.Device1.Connect", "org.bluez.Adapter1.StopDiscovery"):
            self.assertIn(name, calls)
        self.assertEqual([p for p in props(before) if p[1] == "Discoverable"], [(ADAPTER, "Discoverable", True), (ADAPTER, "Discoverable", False)])

    def test_agent_asks_and_lets_nobody_else_in(self):
        class Call:
            said = None

            def return_value(self, v):
                self.said = ("ok", v.unpack() if v else None)

            def return_dbus_error(self, name, text):
                self.said = ("no", None)

        class Args:
            def __init__(self, *a):
                self.a = a

            def unpack(self):
                return self.a

        def asked(method, *args, reply=None):
            call = Call()
            heard = []

            def hear(kind, code, give):
                heard.append((kind, code))
                if give:
                    give(reply)
            B.question.connect(hear)
            B._asked(None, "", "", "", method, Args(*args), call)
            B.question.disconnect(hear)
            return heard, call.said
        B.pairing = NEW
        self.assertEqual(asked("RequestAuthorization", PHONE), ([], ("no", None)))
        self.assertEqual(asked("RequestAuthorization", NEW), ([], ("ok", None)))
        self.assertEqual(asked("RequestConfirmation", NEW, 42, reply=True), ([("same", "000042")], ("ok", None)))
        self.assertEqual(asked("RequestPasskey", NEW, reply="123456"), ([("number", "")], ("ok", (123456,))))
        self.assertEqual(asked("RequestPasskey", NEW, reply="12ab"), ([("number", "")], ("no", None)))
        self.assertEqual(asked("RequestPinCode", NEW, reply="0000"), ([("pin", "")], ("ok", ("0000",))))
        self.assertEqual(asked("DisplayPasskey", NEW, 7, 0), ([("show", "000007")], ("ok", None)))
        B.pairing = None


class Pointing(unittest.TestCase):
    def test_links_follow_the_hardware(self):
        hardware(KEYBOARD)
        p = page("devices")
        p.opened()
        self.assertTrue(p.touchpad_row.isHidden() and p.pen_row.isHidden())
        hardware(ALL)
        p.opened()
        self.assertFalse(p.touchpad_row.isHidden() or p.pen_row.isHidden())

    def test_mouse(self):
        hardware(ALL)
        p = page("mouse")
        for title in ("Primary mouse button", "Enhance pointer precision", "Double-click speed", "Test your double-click speed", "Pointing stick speed",
                      "Hold a button to scroll with the ball"):
            self.assertIn(title, titles(p.sheet))
        control(p.sheet, "Enhance pointer precision").click()
        self.assertEqual(G(MOUSE).get("accel-profile"), "flat")
        G(MOUSE).set("double-click", 300)
        t = p.test
        t.click(10.0)
        t.click(10.5)
        self.assertFalse(t.open)
        t.click(10.7)
        self.assertTrue(t.open)

    def test_gestures(self):
        from winsettings import gestures
        system.fakes["org.gnome.Shell.Extensions.GetExtensionInfo"] = lambda *a: ({},)
        p = page("touchpad")
        shell, link = G(gestures.SHELL), os.path.join(os.environ["XDG_DATA_HOME"], "gnome-shell/extensions", gestures.UUID)
        card, pick, each = p.parts[3]
        self.assertEqual((pick.value, p.parts[4][1].value), ("system", "nothing"))
        self.assertTrue(p.again.isHidden())
        p.preset(3, "apps")
        self.assertEqual((each["left"].value, each["down"].value, pick.value), ("apps", "desktop", "apps"))
        self.assertIn(gestures.UUID, shell.get("enabled-extensions"))
        self.assertTrue(os.path.exists(os.path.join(link, "metadata.json")))
        self.assertTrue(wait(lambda: not p.again.isHidden()))
        p.swipe(4, {**p.ways[4], "up": "mute"})
        self.assertEqual((p.parts[4][1].value, gestures.load()[4]["up"], gestures.load()[3]["left"]), ("custom", "mute", "apps"))
        p.preset(4, "nothing")
        p.preset(3, "system")
        self.assertNotIn(gestures.UUID, shell.get("enabled-extensions"))
        self.assertTrue(p.again.isHidden())
        with open(gestures.path(), "w") as f:
            f.write('{"3": {"up": "explode", "left": "mute"}, "4": 7}')
        self.assertEqual(gestures.load(), {3: {**gestures.GNOME, "left": "mute"}, 4: gestures.NOTHING})
        os.unlink(gestures.path())

    def test_touchpad(self):
        hardware(TOUCH_PAD)
        s = G(TOUCHPAD)
        p = page("touchpad")
        self.assertTrue(p.none.isHidden())
        control(p.sheet, "Leave touchpad on when a mouse is connected").click()
        self.assertEqual(s.get("send-events"), "disabled-on-external-mouse")
        control(p.sheet, "Touchpad").click()
        self.assertEqual(s.get("send-events"), "disabled")
        self.assertFalse(p.keep_row.isEnabled())
        control(p.sheet, "Touchpad").click()
        self.assertEqual(s.get("send-events"), "disabled-on-external-mouse")
        s.set("tap-to-click", False)
        pump()
        self.assertFalse(p.drag.isEnabled() or p.lock.isEnabled())
        s.set("tap-to-click", True)
        self.assertIn("Pressing the touchpad to right-click", titles(p.sheet))
        self.assertIn("Swipe left", titles(p.sheet))

    def test_autoplay(self):
        media = G(pages.MEDIA)
        media.set("autorun-never", False)
        p = page("autoplay")
        cd = p.drops["x-content/audio-cdda"]
        self.assertIn("Open with Rhythmbox", [t for _, t in cd.choices])
        before = len(system.log)
        for value, key in (("app:rhythm.desktop", "start-app"), ("ignore", "ignore"), ("folder", "open-folder"), ("ask", None)):
            cd._pick(value)
            have = [k for k in ("start-app", "ignore", "open-folder") if "x-content/audio-cdda" in media.get("autorun-x-content-" + k)]
            self.assertEqual((have, cd.value), ([key] if key else [], value))
        self.assertIn(["default-app", "x-content/audio-cdda", "rhythm.desktop"], logged(before))
        media.set("autorun-never", True)
        pump()
        self.assertFalse(cd.isEnabled())


class PenAndTouch(unittest.TestCase):
    def test_nothing_connected(self):
        hardware(TOUCH_PAD)
        p = page("home") and page("pen")
        self.assertEqual(titles(p.sheet), [])

    def test_tablet_and_screen(self):
        hardware(ALL)
        page("home")
        p = page("pen")
        pump()
        have = titles(p.sheet)
        for title in ("Pen movement", "Screen that the pen draws on", "Left-handed use", "Active area and calibration", "Buttons on the tablet", "Test your pen",
                      "Pen 1a2b", "Pen of Wacom Intuos Pro M", "Screen that this touchscreen belongs to"):
            self.assertIn(title, have)
        s = system.G("org.gnome.desktop.peripherals.tablet", "/org/gnome/desktop/peripherals/tablets/056a:0357/")
        control(p.sheet, "Screen that the pen draws on", DropButton)._pick("DEL\x1fU2720Q\x1fABC")
        self.assertEqual(s.get("output"), ["DEL", "U2720Q", "ABC"])
        control(p.sheet, "Pen movement", DropButton)._pick("relative")
        control(p.sheet, "Left-handed use").click()
        self.assertEqual((s.get("mapping"), s.get("left-handed")), ("relative", True))
        row(p.sheet, "Left edge").controls[0].moved.emit(5)
        self.assertEqual(s.get("area"), [.05, 0, 0, 0])
        press(p.sheet, "Reset")
        self.assertEqual(s.get("area"), [0, 0, 0, 0])
        stylus = system.G("org.gnome.desktop.peripherals.tablet.stylus", "/org/gnome/desktop/peripherals/stylus/1a2b/")
        row(next(e for e in p.sheet.findChildren(Expander) if e.a.text() == "Pen 1a2b"), "Tip pressure").controls[0].moved.emit(1)
        self.assertEqual(stylus.get("pressure-curve"), [0, 75, 25, 100])
        pad = system.G("org.gnome.desktop.peripherals.tablet.pad-button", "/org/gnome/desktop/peripherals/tablets/056a:0357/buttonA/")
        answer(lambda d: d.finish("<Control>z"))
        control(p.sheet, "Button 1", DropButton)._pick("keybinding")
        self.assertEqual((pad.get("action"), pad.get("keybinding"), row(p.sheet, "Button 1").b.text()), ("keybinding", "<Control>z", "<Control>z"))
        p.found_pen(0x99)
        pump()
        self.assertIn("Pen 99", titles(p.sheet))


class Printing(unittest.TestCase):
    def test_parsing(self):
        found = printing.parse_devices(LPINFO_V)
        self.assertEqual([(f.title, f.way, printing.driverless_capable(f.uri)) for f in found], [("Acme Laser", "Network printer", True), ("Acme Old", "Connected to this PC", False)])
        d = printing.parse_details(DETAILS)
        self.assertEqual(printing.supplies(d), [("Black toner", 8, "#000000"), ("Drum", None, "")])
        self.assertEqual(printing.parse_held(LPSTAT["-l", "-o", "Office"]), {"Office-4"})
        self.assertEqual(printing.queue_name("HP Laser #2/a", ["hp_laser_2_a"]), "HP_Laser_2_a_2")
        self.assertEqual([printing.make_address(*a) for a in (("ipp", "printer.local"), ("socket", "10.0.0.5"), ("socket", "fe80::1"), ("lpd", "host", "q"),
                                                             ("smb", "server", "My Printer"), ("ipp", "ipps://x/y"))],
                         ["ipp://printer.local/ipp/print", "socket://10.0.0.5:9100", "socket://[fe80::1]:9100", "lpd://host/q", "smb://server/My%20Printer", "ipps://x/y"])
        self.assertIn("password", printing.bad_address("smb://me:secret@server/p"))
        self.assertEqual(printing.bad_address("smb://server/p"), "")
        for bad in ("ftp://x", "ipp://", "smb://server", "printer.local"):
            self.assertTrue(printing.bad_address(bad), bad)

    def test_apostrophes_in_details(self):
        d = printing.parse_details("copies=1 printer-info='Bob's \"old\" printer' printer-location=O'Brien printer-is-shared=false marker-names='Black\\ toner,Drum'")
        self.assertEqual((d["printer-info"], d["printer-location"], d["printer-is-shared"]), ('Bob\'s "old" printer', "O'Brien", "false"))
        self.assertEqual(d["marker-names"], "Black\\ toner,Drum")

    def test_cancel_all_asks_once(self):
        real = system.run
        asked, got = [], []

        def run(args, done=None, write=False, stdin=None):
            asked.append(args)
            done("", system.Failed("cancel: Forbidden") if args[0] != "pkexec" and args[-1] != "A-2" else None)
        system.run = run
        try:
            printing.cancel_all(["A-1", "A-2", "A-3"], got.append)
        finally:
            system.run = real
        self.assertEqual([a[-2:] for a in asked if a[0] == "pkexec"], [["A-1", "A-3"]])
        self.assertEqual((len(asked), got), (4, [None]))

    def test_password_only_when_refused(self):
        real = system.run
        said, asked = ["lpadmin: Forbidden"], []

        def run(args, done=None, write=False, stdin=None):
            asked.append(args)
            done("", system.Failed(said[0]) if args[0] != "pkexec" else None)
        system.run = run
        try:
            got = []
            printing.remove("A", got.append)
            said[0] = "lpadmin: Bad device-uri"
            printing.remove("A", got.append)
        finally:
            system.run = real
        self.assertEqual([a[0] for a in asked], ["lpadmin", "pkexec", "lpadmin"])
        self.assertEqual([str(e) if e else None for e in got], [None, "lpadmin: Bad device-uri"])

    def card(self):
        p = page("printers")
        p.refresh()
        self.assertTrue(wait(lambda: "Office" in p.cards))
        c = p.cards["Office"]
        c.set_open(True, animate=False)
        pump()
        return p, c

    def test_card(self):
        p, c = self.card()
        have = titles(p.sheet)
        for title in ("Print queue", "Pause printing", "Paper size", "Two-sided printing", "Printer properties", "Black toner", "Drum", "Acme flatbed scanner"):
            self.assertIn(title, have)
        self.assertIn("running low", row(p.sheet, "Black toner").b.text())
        self.assertIn("Acme LaserThing 5", c.info.b.text())
        before = len(system.log)
        c.pause.click()
        control(p.sheet, "Paper size", DropButton)._pick("Letter")
        pump()
        self.assertEqual(logged(before), [["cupsdisable", "Office"], ["lpoptions", "-p", "Office", "-o", "PageSize=Letter"]])

    def test_properties(self):
        p, c = self.card()
        before = len(system.log)
        answer(fill(location="Room 2", shared=True), lambda d: press(d, "Turn on"))
        c.edit()
        self.assertTrue(wait(lambda: ["cupsctl", "--share-printers"] in logged(before)))
        self.assertEqual(logged(before)[0], ["lpadmin", "-p", "Office", "-L", "Room 2", "-o", "printer-is-shared=true"])

    def test_queue(self):
        p, c = self.card()
        before = len(system.log)

        def inside(d):
            self.assertTrue(wait(lambda: len(d.rows) == 2))
            self.assertEqual([d.rows[j].hold.text() for j in ("Office-4", "Office-5")], ["Resume", "Hold"])
            d.rows["Office-4"].hold.click()
            d.rows["Office-5"].hold.click()
            press(d, "Pause printing")
            press(d, "Cancel all")
            pump()
            press(d, "Close")
        answer(inside)
        c.open_queue()
        self.assertEqual(logged(before), [["lp", "-i", "Office-4", "-H", "resume"], ["lp", "-i", "Office-5", "-H", "hold"], ["cupsdisable", "Office"],
                                          ["cancel", "Office-4"], ["cancel", "Office-5"]])

    def test_add_found_and_by_address(self):
        p, c = self.card()
        before = len(system.log)

        def found(d):
            self.assertTrue(wait(lambda: len(d.rows) == 3))
            answer(fill(name="Acme Laser"))
            d.rows[0].clicked.emit()
        answer(found)
        p.add_device()
        self.assertEqual(logged(before), [["lpadmin", "-p", "Acme_Laser", "-v", "dnssd://Acme%20Laser._ipp._tcp.local/?uuid=1", "-m", "everywhere", "-D", "Acme Laser",
                                           "-L", "Desk", "-o", "printer-is-shared=false", "-E"]])
        before = len(system.log)

        def pick(d):
            self.assertIsInstance(d, PickDialog)
            self.assertEqual(d.items[0][2], "")
            d.find.setText("generic")
            d.accept()

        def manual(d):
            answer(fill(kind="socket", host="10.0.0.9", name="Office", driver="list"), pick)
            press(d, "Add manually")
        answer(manual)
        p.add_device()
        self.assertEqual(logged(before), [["lpadmin", "-p", "Office_2", "-v", "socket://10.0.0.9:9100", "-m", "drv:///sample.drv/generic.ppd", "-D", "Office",
                                           "-L", "", "-o", "printer-is-shared=false", "-E"]])
        self.assertEqual(windows(), [])

    def test_no_printing(self):
        p = page("printers")
        p.have("stopped", [])
        self.assertFalse(p.start_button.isHidden())
        self.assertTrue(p.add_row.isHidden())
        p.have("missing", [])
        self.assertIn("cups", p.trouble.label.text())


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful() and not errors
    if errors:
        print("errors outside the tests:", errors, file=sys.stderr)
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
