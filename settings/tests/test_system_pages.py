"""Notifications, Focus, Power & battery, Battery details, Storage's drives and Multitasking, with a made-up computer.

Nothing is changed: settings are in memory, commands and calls that change something are only noted down.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HOME = tempfile.mkdtemp(prefix="win11-system-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  XDG_STATE_HOME=HOME + "/.local/state", QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8")
# One app that says it sends notifications, and has not sent one yet.
os.makedirs(HOME + "/.local/share/applications")
with open(HOME + "/.local/share/applications/org.example.Chat.desktop", "w", encoding="utf-8") as f:
    f.write("[Desktop Entry]\nType=Application\nName=Zebra Chat\nExec=true\nX-GNOME-UsesNotifications=true\n")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gi.repository import Gio
from PyQt5.QtCore import QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from settle import settle  # noqa: E402
from winsettings import disk, focustimer, machine, powerdata, system
from winsettings.app import create_app
from winsettings.controls import DropButton, Row, Switch
from winsettings.pages import notifications
from winsettings.system import INTERFACE, NOTIFICATIONS, POWER, G
from winsettings.widgets import PushButton

# ---------------------------------------------------------------- schemas of newer GNOME, where this one has none
SCHEMAS = HOME + "/schemas"
NEW = """<schemalist>
<schema id="org.gnome.desktop.break-reminders" path="/org/gnome/desktop/break-reminders/"><key name="selected-breaks" type="as"><default>[]</default></key></schema>
%s
<schema id="org.gnome.desktop.screen-time-limits" path="/org/gnome/desktop/screen-time-limits/">
<key name="history-enabled" type="b"><default>true</default></key><key name="daily-limit-enabled" type="b"><default>false</default></key>
<key name="daily-limit-seconds" type="u"><default>28800</default></key><key name="grayscale" type="b"><default>true</default></key></schema>
</schemalist>""" % "".join(f"""<schema id="org.gnome.desktop.break-reminders.{n}" path="/org/gnome/desktop/break-reminders/{n}/">
<key name="interval-seconds" type="u"><default>{i}</default></key><key name="duration-seconds" type="u"><default>{d}</default></key>
<key name="notify" type="b"><default>true</default></key><key name="play-sound" type="b"><default>true</default></key></schema>""" for n, i, d in (("eyesight", 1200, 20), ("movement", 1800, 300)))


def newer_gnome():
    if not shutil.which("glib-compile-schemas"):
        return False
    os.makedirs(SCHEMAS)
    with open(SCHEMAS + "/test.gschema.xml", "w", encoding="utf-8") as f:
        f.write(NEW)
    subprocess.run(["glib-compile-schemas", SCHEMAS], check=True)
    source = Gio.SettingsSchemaSource.new_from_directory(SCHEMAS, Gio.SettingsSchemaSource.get_default(), False)
    for name in ("break-reminders", "break-reminders.eyesight", "break-reminders.movement", "screen-time-limits"):
        key = f"org.gnome.desktop.{name}"
        system._schemas[key, None] = system.Schema(key, None, source)
    return True


NEWER = newer_gnome()

# ------------------------------------------------------------------------------- a made-up computer
UP = "/org/freedesktop/UPower/devices/"
BATTERY = {"Type": 2, "PowerSupply": True, "IsPresent": True, "Percentage": 62.0, "State": 2, "TimeToEmpty": 5400, "Vendor": "ACME", "Model": "Cell 3", "Serial": "0042",
           "Technology": 1, "Energy": 26.0, "EnergyFull": 40.0, "EnergyFullDesign": 50.0, "EnergyRate": 11.5, "Voltage": 11.4, "ChargeCycles": 312, "HasHistory": True,
           "ChargeThresholdSupported": True, "ChargeThresholdEnabled": False, "ChargeEndThreshold": 80}
MOUSE = {"Type": 5, "PowerSupply": False, "IsPresent": True, "Percentage": 40.0, "Model": "MX Mouse"}
HEADSET = {"Type": 17, "PowerSupply": False, "IsPresent": True, "Percentage": 0.0, "BatteryLevel": 7, "Model": "Buds"}
UPOWER = {UP + "battery_BAT0": BATTERY, UP + "mouse_1": MOUSE, UP + "headset_1": HEADSET, UP + "line_power_AC": {"Type": 1, "PowerSupply": True}}
PROFILES = {"ActiveProfile": "balanced", "Profiles": [{"Profile": "power-saver"}, {"Profile": "balanced"}, {"Profile": "performance"}],
            "PerformanceDegraded": "lap-detected", "ActiveProfileHolds": [{"ApplicationId": "org.example.Game", "Profile": "performance", "Reason": "A game is running"}]}
PROPS = {("/org/freedesktop/UPower/devices/DisplayDevice", powerdata.DEVICE): {"IsPresent": True, "Type": 2, "Percentage": 62.0, "State": 2, "TimeToEmpty": 5400},
         ("/org/freedesktop/UPower/PowerProfiles", "org.freedesktop.UPower.PowerProfiles"): PROFILES,
         ("/net/hadess/SensorProxy", "net.hadess.SensorProxy"): {"HasAmbientLight": True},
         ("/org/freedesktop/login1", "org.freedesktop.login1.Manager"): {"HandleLidSwitch": "suspend", "HandleLidSwitchExternalPower": "", "HandleLidSwitchDocked": "ignore"}}
PROPS.update({(p, powerdata.DEVICE): v for p, v in UPOWER.items()})
INHIBITORS = {"/inh/1": ("org.example.Player", "Playing a film", 8), "/inh/2": ("org.example.Copy", "Copying files", 4), "/inh/3": ("org.example.Editor", "Unsaved work", 1)}


def b(text):
    return list(text.encode() + b"\0")


U = "/org/freedesktop/UDisks2/"


def block(device, drive="/", **more):
    return {"Device": b(device), "Drive": U + "drives/" + drive if drive != "/" else "/", "CryptoBackingDevice": "/", "Size": 10 ** 9, "IdType": "", "IdUsage": "", "IdLabel": "", **more}


def fs(*mounts):
    return {"MountPoints": [b(m) for m in mounts]}


def part(number, offset, **more):
    return {"Number": number, "Offset": offset, "Size": 10 ** 10, "Name": "", "IsContainer": False, **more}


DISKS = {
    U + "drives/NVME": {disk.DRIVE: {"Model": "Fast 500", "Serial": "S1", "Size": 512 * 10 ** 9, "RotationRate": 0, "Removable": False, "MediaAvailable": True},
                        disk.NVME: {"SmartUpdated": 1, "SmartCriticalWarning": [], "SmartTemperature": 311, "SmartPowerOnHours": 2000}},
    U + "block_devices/nvme0n1": {disk.BLOCK: block("/dev/nvme0n1", "NVME"), disk.TABLE: {}},
    U + "block_devices/nvme0n1p1": {disk.BLOCK: block("/dev/nvme0n1p1", "NVME", IdType="vfat", IdUsage="filesystem", IdLabel="SYSTEM", HintIgnore=True), disk.PARTITION: part(1, 1), disk.FILESYSTEM: fs("/boot/efi")},
    U + "block_devices/nvme0n1p2": {disk.BLOCK: block("/dev/nvme0n1p2", "NVME", IdType="ext4", IdUsage="filesystem"), disk.PARTITION: part(2, 2), disk.FILESYSTEM: fs("/")},
    U + "block_devices/nvme0n1p3": {disk.BLOCK: block("/dev/nvme0n1p3", "NVME", IdType="ntfs", IdUsage="filesystem", IdLabel="Windows"), disk.PARTITION: part(3, 3), disk.FILESYSTEM: fs()},
    U + "drives/OLD": {disk.DRIVE: {"Vendor": "Acme", "Model": "Spinner", "Size": 10 ** 12, "RotationRate": 7200, "MediaAvailable": True},
                       disk.ATA: {"SmartSupported": True, "SmartUpdated": 1, "SmartFailing": False, "SmartNumBadSectors": 8, "SmartTemperature": 308.15, "SmartPowerOnSeconds": 36000}},
    U + "block_devices/sda": {disk.BLOCK: block("/dev/sda", "OLD"), disk.TABLE: {}},
    U + "block_devices/sda1": {disk.BLOCK: block("/dev/sda1", "OLD", IdType="crypto_LUKS", IdUsage="crypto"), disk.PARTITION: part(1, 1), disk.ENCRYPTED: {}},
    U + "drives/USB": {disk.DRIVE: {"Model": "Stick", "Size": 32 * 10 ** 9, "ConnectionBus": "usb", "Removable": True, "Ejectable": True, "CanPowerOff": True, "RotationRate": 0, "MediaAvailable": True}},
    U + "block_devices/sdb": {disk.BLOCK: block("/dev/sdb", "USB"), disk.TABLE: {}},
    U + "block_devices/sdb1": {disk.BLOCK: block("/dev/sdb1", "USB", IdType="exfat", IdUsage="filesystem", IdLabel="PHOTOS"), disk.PARTITION: part(1, 1), disk.FILESYSTEM: fs("/media/me/PHOTOS")},
    U + "block_devices/loop3": {disk.BLOCK: block("/dev/loop3", IdType="squashfs", IdUsage="filesystem"), disk.LOOP: {"BackingFile": b("/var/lib/snapd/snaps/x.snap")}, disk.FILESYSTEM: fs("/snap/x/1")},
    U + "block_devices/dm_2d0": {disk.BLOCK: block("/dev/dm-0", IdType="ext4", IdUsage="filesystem", IdLabel="Data volume"), disk.FILESYSTEM: fs()},
}

real_get_all, real_call = system.get_all, system.call


def get_all(kind, name, path, iface, done):
    QTimer.singleShot(0, lambda: done(dict(PROPS.get((path, iface), {})), None))


def call(kind, name, path, iface, method, args=None, done=None, **kw):
    if iface.endswith(".Inhibitor"):
        app_, reason, flags = INHIBITORS[path]
        value = ({"GetAppId": app_, "GetReason": reason, "GetFlags": flags}[method],)
        QTimer.singleShot(0, lambda: done(value, None))
        return
    real_call(kind, name, path, iface, method, args, done, **kw)


system.get_all, system.call = get_all, call
NOW = int(time.time())
HISTORY = {"charge": [(NOW - 3600, 80.0, 2), (NOW - 1800, 70.0, 2), (NOW - 60, 62.0, 2)], "rate": [(NOW - 3600, 9.0, 2), (NOW - 60, 14.0, 2)]}
system.fakes.update({
    "org.freedesktop.UPower.EnumerateDevices": lambda a: (list(UPOWER),),
    "org.freedesktop.UPower.GetCriticalAction": lambda a: ("HybridSleep",),
    "org.freedesktop.UPower.Device.GetHistory": lambda a: (HISTORY[a[0]],),
    "org.freedesktop.login1.Manager.CanHibernate": lambda a: ("yes",),
    "org.gnome.SessionManager.GetInhibitors": lambda a: (list(INHIBITORS),),
    "org.freedesktop.DBus.ObjectManager.GetManagedObjects": lambda a: ({p: {i: dict(v) for i, v in o.items()} for p, o in DISKS.items()},),
    "org.freedesktop.UDisks2.NVMe.Controller.SmartGetAttributes": lambda a: ({"percent_used": 7},),
    "systemctl": lambda a: "enabled\n", "systemd-run": lambda a: "", "setsid": lambda a: "",
})
machine.is_laptop = lambda: True

app = create_app(["settings"])
errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
G(INTERFACE).set("enable-animations", False)

from winsettings.window import SettingsWindow  # noqa: E402

win = SettingsWindow("home")
win.show()
win.resize(1220, 900)


def pump(ms=60):
    settle(ms)


def wait(what, seconds=4):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        pump(10)
    return what()


def go(page):
    win.go(page)
    pump(150)
    return win.pages[page]


def rows(page, title):
    return [r for r in page.sheet.findChildren(Row) if r.a.text() == title and not r.isHidden()]


def row(page, title):
    found = rows(page, title)
    assert found, f"no row “{title}”"
    return found[0]


def control(page, title, kind):
    return next(c for c in row(page, title).controls if isinstance(c, kind))


def buttons(r):
    return [c.text() for c in r.controls if isinstance(c, PushButton)]


def press(r, text):
    next(c for c in r.controls if isinstance(c, PushButton) and c.text() == text).click()


def sent(start):
    return [x for x in system.log[start:]]


def answer(values, seen):
    """Fills the next window that opens and presses its main button."""
    def look():
        d = next((w for w in QApplication.topLevelWidgets() if hasattr(w, "fields") and w.isVisible()), None)
        if d is None:
            QTimer.singleShot(20, look)
            return
        for key, value in values.items():
            d.fields[key][1].setText(value)
        seen.append((d.windowTitle(), d.go.isEnabled(), d.wrong.text()))
        if d.go.isEnabled():
            d.go.click()
        else:
            d.reject()
    QTimer.singleShot(20, look)


class FocusSession(unittest.TestCase):
    def setUp(self):
        focustimer.memory = None
        system.DRY = False          # the files are in the made-up HOME
        self.s = G(NOTIFICATIONS)
        self.s.set("show-banners", True)
        focustimer.save({})
        focustimer.remember_login(False)

    def tearDown(self):
        system.DRY = True

    def test_start_and_stop(self):
        from winsettings.pages import focus
        focus.start(25)
        now = focustimer.read()
        self.assertFalse(self.s.get("show-banners"))
        self.assertEqual((now["before"], now["minutes"]), (True, 25))
        self.assertAlmostEqual(now["ends"] - time.time(), 1500, delta=5)
        with open(focustimer.autostart(), encoding="utf-8") as f:
            entry = f.read()
        self.assertIn("focustimer.py", entry)
        focus.stop()
        self.assertTrue(self.s.get("show-banners"))
        self.assertEqual(focustimer.read(), {"minutes": 25})
        self.assertFalse(os.path.exists(focustimer.autostart()))

    def test_do_not_disturb_is_never_turned_on_by_ending(self):
        from winsettings.pages import focus
        self.s.set("show-banners", False)       # was on before
        focus.start(5)
        focus.stop()
        self.assertFalse(self.s.get("show-banners"))
        self.s.set("show-banners", True)
        focus.start(5)
        self.s.set("show-banners", True)        # turned off by hand in between
        focus.stop()
        self.assertTrue(self.s.get("show-banners"))

    def test_the_program_that_waits(self):
        self.s.set("show-banners", False)
        focustimer.save({"minutes": 5, "token": 7, "ends": time.time() + .3, "before": True})
        quiet, shutil.which = shutil.which, lambda *_: None        # no message to the real desktop
        try:
            focustimer.main()
        finally:
            shutil.which = quiet
        self.assertTrue(self.s.get("show-banners"))
        self.assertEqual(focustimer.read(), {"minutes": 5})
        focustimer.main()                       # nothing to wait for any more
        self.assertEqual(os.listdir(focustimer.folder()), ["focus.json"])

    def test_exec_line(self):
        self.assertEqual(focustimer._quoted('/a b/$x"%'), '"/a b/\\\\$x\\\\"%%"')

    def test_page(self):
        page = go("focus")
        page.minutes.value = 45
        page.go.click()
        pump()
        self.assertTrue(page.head.a.text().startswith("Focus session: 4"), page.head.a.text())
        self.assertEqual(page.go.text(), "End session")
        self.assertTrue(page.length.isHidden())
        note = go("notifications")
        self.assertIn("On for your focus session until", note.dnd.head.b.text())
        page = go("focus")
        data = focustimer.read()
        focustimer.save(dict(data, ends=time.time() - 1))       # its time is up
        self.assertTrue(wait(lambda: page.go.text() == "Start focus session"))
        self.assertTrue(self.s.get("show-banners"))

    def test_dry_run_writes_nothing(self):
        system.DRY = True
        from winsettings.pages import focus
        focus.data()
        before = len(system.log)
        focus.start(10)
        self.assertFalse(os.path.exists(focustimer.autostart()))
        self.assertIn(sent(before)[-1][0], ("systemd-run", "setsid"))
        focus.stop()
        focustimer.memory = None

    @unittest.skipUnless(NEWER, "glib-compile-schemas is missing")
    def test_screen_breaks(self):
        page = go("focus")
        control(page, "Eye breaks", Switch).click()
        self.assertEqual(G("org.gnome.desktop.break-reminders").get("selected-breaks"), ["eyesight"])
        d = [c for r in rows(page, "Remind me every") for c in r.controls][0]
        d.chosen.emit(2700)
        self.assertEqual(G("org.gnome.desktop.break-reminders.eyesight").get("interval-seconds"), 2700)
        control(page, "Daily screen time limit", Switch).click()
        self.assertTrue(G("org.gnome.desktop.screen-time-limits").get("daily-limit-enabled"))


class Senders(unittest.TestCase):
    def test_list_search_and_register(self):
        s = G(NOTIFICATIONS)
        desktop = HOME + "/.local/share/applications/mail.desktop"
        with open(desktop, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Apple Mail\nExec=true\n")
        # GLib hears of a new file from another thread, which may take a moment on a busy computer.
        for _ in range(500):
            if notifications.look_up("mail.desktop"):
                break
            time.sleep(.01)
        system.G("org.gnome.desktop.notifications.application", "/org/gnome/desktop/notifications/application/mail/").set("application-id", "mail.desktop")
        s.set("application-children", ["mail", "gone-app"])
        page = go("notifications")
        names = [page.lines.itemAt(i).widget().name for i in range(page.lines.count())]
        self.assertEqual(names, sorted(names, key=str.casefold))       # this computer's apps are among them
        self.assertTrue({"Apple Mail", "Zebra Chat"} <= set(names))
        page.sort.chosen.emit("new")
        page.sort.value = "new"
        page.arrange()
        self.assertEqual(page.lines.itemAt(0).widget().name, "Apple Mail")       # the newest sender; apps that sent nothing come after
        page.sort.value = "name"
        page.arrange()
        page.find.setText("zeb")
        self.assertEqual([e.name for e in page.rows.values() if not e.isHidden()], ["Zebra Chat"])
        page.find.setText("nothing like it")
        self.assertEqual(page.none.a.text(), "No apps found")
        page.find.setText("")
        chat = page.rows["org-example-chat"]
        self.assertFalse(chat.filled)
        chat.set_open(True)
        next(r for r in chat.findChildren(Row) if r.a.text() == "Show the whole message in banners").controls[0].click()
        c = system.G("org.gnome.desktop.notifications.application", "/org/gnome/desktop/notifications/application/org-example-chat/")
        self.assertTrue(c.get("force-expanded"))
        self.assertEqual(c.get("application-id"), "org.example.Chat.desktop")
        self.assertIn("org-example-chat", s.get("application-children"))
        chat.head.controls[0].click()
        self.assertFalse(c.get("enable"))
        self.assertEqual(chat.head.b.text(), "Off")
        self.assertFalse(next(r for r in chat.findChildren(Row) if r.a.text() == "Show notification banners").isEnabled())


class PowerPages(unittest.TestCase):
    def test_power(self):
        page = go("power")
        self.assertEqual(control(page, "Power mode", DropButton).value, "balanced")
        self.assertIn("on your lap", row(page, "Power mode").b.text())
        self.assertTrue(rows(page, "org.example.Game"))
        before = len(system.log)
        control(page, "Power mode", DropButton).chosen.emit("performance")
        self.assertEqual(sent(before)[0][1:], ["/org/freedesktop/UPower/PowerProfiles", ("org.freedesktop.UPower.PowerProfiles", "ActiveProfile", "performance")])
        self.assertEqual(row(page, "MX Mouse").controls[0].text(), "40%")
        self.assertEqual(row(page, "Buds").controls[0].text(), "High")
        self.assertEqual(page.awake.head.b.text(), "2 apps")
        self.assertFalse(rows(page, "org.example.Editor"))
        self.assertIn("Hybrid sleep", row(page, "When the battery is critically low").b.text())
        self.assertIn("80%", row(page, "Limit charging to protect the battery").b.text())
        before = len(system.log)
        control(page, "Limit charging to protect the battery", Switch).click()
        self.assertEqual(sent(before)[0], ["org.freedesktop.UPower.Device.EnableChargeThreshold", UP + "battery_BAT0", (True,)])
        self.assertTrue(rows(page, "Change brightness automatically when lighting changes"))

    def test_lid_and_hibernate(self):
        page = go("power")
        lid = control(page, "When plugged in, closing the lid will make my PC", DropButton)
        self.assertEqual(lid.value, "suspend")          # unset means the same as on battery
        self.assertIn(("hibernate", "Hibernate"), lid.choices)
        before = len(system.log)
        lid.chosen.emit("ignore")
        args = sent(before)[0]
        self.assertEqual((args[:3], args[-3:]), (["pkexec", "sh", "-c"], ["suspend", "ignore", "ignore"]))
        self.assertIn("HandleLidSwitchExternalPower", args[3])
        settle(100)
        before = len(system.log)
        control(page, "With an external display or dock, closing the lid will make my PC", DropButton).chosen.emit("lock")
        self.assertEqual(sent(before)[0][-3:], ["suspend", "ignore", "lock"], "the first change is kept, though logind still says otherwise")
        self.assertIn(("hibernate", "Hibernate"), control(page, "Pressing the power button will make my PC", DropButton).choices)
        G(POWER).set("sleep-inactive-battery-type", "suspend")
        control(page, "On battery power, when that time is up", DropButton).chosen.emit("hibernate")
        self.assertEqual(G(POWER).get("sleep-inactive-battery-type"), "hibernate")

    def test_battery_details(self):
        from winsettings.pages.battery import facts, health
        self.assertEqual(health(BATTERY), 80)
        told = dict(facts(BATTERY))
        self.assertEqual((told["Manufacturer"], told["Technology"], told["Time remaining"], told["Power draw"], told["Charge cycles"]), ("ACME", "Lithium ion", "1 hr 30 min", "11.5 W", "312"))
        self.assertNotIn("Temperature", told)
        self.assertNotIn("Charge cycles", dict(facts({"ChargeCycles": -1})))
        page = go("battery")
        self.assertIn("80%", page.health.b.text())
        self.assertFalse(page.charge_panel.isHidden())
        self.assertEqual(page.rate_graph.top, 20)
        self.assertTrue(page.which_row.isHidden())

    def test_no_battery(self):
        kept = dict(UPOWER)
        UPOWER.clear()
        try:
            page = go("home") and go("battery")
            self.assertIn("No battery", page.none.label.text())
            self.assertTrue(page.card.isHidden() and page.charge_panel.isHidden() and page.health.isHidden())
        finally:
            UPOWER.update(kept)


class Drives(unittest.TestCase):
    def test_parsing(self):
        drives, others = disk.udisks_drives(DISKS, "/home/me")
        self.assertEqual([(d.model, d.type_name, d.level, d.system) for d in drives],
                         [("Fast 500", "SSD", "ok", True), ("Acme Spinner", "Hard disk", "caution", False), ("Stick", "USB drive", "", False)])
        self.assertEqual((round(drives[0].temperature), drives[1].health, drives[1].hours), (38, "Caution: 8 bad sectors", 10))
        self.assertEqual([(v.title, v.system, v.hidden) for v in drives[0].volumes], [("SYSTEM", True, True), ("Partition 2", True, False), ("Windows", False, False)])
        self.assertEqual([v.title for v in others], ["Data volume"])
        self.assertEqual([disk.system_mount(m, "/data/me") for m in ("/", "/home", "/var/log", "/data", "/media/me/X", "/mnt/x", "/run/media/me/X")], [True, True, True, True, False, False, False])

    def test_locked_volume_group_is_the_system(self):
        inner = {disk.BLOCK: block("/dev/dm-1", IdType="LVM2_member", IdUsage="raid", CryptoBackingDevice=U + "block_devices/sda1")}
        drives, others = disk.udisks_drives(dict(DISKS, **{U + "block_devices/dm_2d1": inner}), "/home/me")
        v = drives[1].volumes[0]
        self.assertEqual((v.system, v.inside.kind, [x.title for x in others]), (True, "LVM2_member", ["Data volume"]))

    def test_page_and_actions(self):
        go("home")
        page = go("disks")
        self.assertTrue(wait(lambda: page.cards))
        root = row(page, "Partition 2")
        self.assertEqual(buttons(root), ["Open", "Rename"])            # no unmounting the system's own
        self.assertIn("Part of the system", root.b.text())
        self.assertEqual(buttons(row(page, "SYSTEM")), ["Open"])
        self.assertEqual(buttons(row(page, "Windows")), ["Mount", "Rename"])
        self.assertEqual(buttons(row(page, "PHOTOS")), ["Open", "Unmount"])         # exFAT is renamed only while not mounted
        before = len(system.log)
        press(row(page, "Windows"), "Mount")
        self.assertEqual(sent(before)[0][:2], [disk.FILESYSTEM + ".Mount", U + "block_devices/nvme0n1p3"])
        self.assertTrue(wait(lambda: not page.busy))
        pump(200)
        seen, before = [], len(system.log)
        answer({"name": "x" * 200}, seen)
        press(row(page, "Windows"), "Rename")
        answer({"name": "Games"}, seen)
        press(row(page, "Windows"), "Rename")
        self.assertEqual([ok for _, ok, _ in seen], [False, True])
        self.assertEqual(sent(before)[0], [disk.FILESYSTEM + ".SetLabel", U + "block_devices/nvme0n1p3", ("Games", {})])
        pump(200)
        seen, before = [], len(system.log)
        answer({"password": "not-a-real-password"}, seen)
        press(row(page, "Partition 1"), "Unlock")
        self.assertEqual(sent(before)[0][0], disk.ENCRYPTED + ".Unlock")
        pump(200)
        before = len(system.log)
        next(c for c in page.cards[U + "drives/USB"].head.controls if isinstance(c, PushButton)).click()
        self.assertTrue(wait(lambda: len(sent(before)) == 3))
        self.assertEqual([x[0].rsplit(".", 1)[-1] for x in sent(before)], ["Unmount", "Eject", "PowerOff"])
        self.assertFalse([c for c in page.cards[U + "drives/NVME"].head.controls if isinstance(c, PushButton)])
        self.assertTrue(rows(page, "Optimize (TRIM)"))

    def test_no_service(self):
        real = system.fakes["org.freedesktop.DBus.ObjectManager.GetManagedObjects"]
        system.fakes["org.freedesktop.DBus.ObjectManager.GetManagedObjects"] = lambda a: None
        try:
            page = go("disks")
            page.tree.objects = {}
            page.shown = None
            page.tree.changed.emit()
            pump(150)
            self.assertIn("UDisks", page.info.label.text())
        finally:
            system.fakes["org.freedesktop.DBus.ObjectManager.GetManagedObjects"] = real

    def test_storage_leads_to_the_drives(self):
        page = go("storage")
        row(page, "Disks & volumes").clicked.emit()
        self.assertEqual(win.current, "disks")


class Tasks(unittest.TestCase):
    def test_gnome_switching(self):
        keys = G("org.gnome.desktop.wm.keybindings")
        keys.set("switch-windows", [])
        keys.set("switch-applications", ["<Super>Tab", "<Alt>Tab"])
        page = go("multitasking")
        d = control(page, "Pressing Alt + Tab switches between", DropButton)
        self.assertEqual(d.value, "apps")
        shown = lambda: [r for r in page.sheet.findChildren(Row) if r.a.text() == "Alt + Tab" and not r.isHidden() and r.controls and isinstance(r.controls[0], DropButton)]
        self.assertEqual(len(shown()), 1)
        shown()[0].controls[0].chosen.emit(True)
        self.assertTrue(G("org.gnome.shell.app-switcher").get("current-workspace-only"))
        d.chosen.emit("windows")
        self.assertEqual(keys.get("switch-windows"), ["<Alt>Tab"])
        self.assertEqual(len(shown()), 1)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful() and not errors
    if errors:
        print("errors outside the tests:", errors, file=sys.stderr)
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
