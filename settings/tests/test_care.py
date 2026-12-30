"""Recovery, Troubleshoot and the advanced options of System Update, without changing anything.

Settings live in memory, commands that change something are only noted down, and services are made up.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HOME = tempfile.mkdtemp(prefix="win11-care-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8", USER="tess")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtWidgets import QApplication

from settle import settle  # noqa: E402
from winsettings import autoupdate, restarts, system, troubles
from winsettings.app import create_app
from winsettings.manager import M
from winsettings.system import INTERFACE, G


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


# ------------------------------------------------------------------ a made-up computer
autoupdate.APT_DIR = HOME + "/apt"
autoupdate.UNATTENDED = put(HOME + "/bin/unattended-upgrade", "")
autoupdate.DNF_CONF = (put(HOME + "/dnf.conf", "[commands]\napply_updates = no\n"),)
M.name = "apt"
PROGRAMS = {"apt-config", "snap", "software-properties-gtk", "ubuntu-drivers", "gnome-firmware", "resolvectl", "journalctl", "timeshift-gtk", "deja-dup", "canonical-livepatch"}
system.has = lambda p: p in PROGRAMS

DUMP = '''APT::Periodic "";
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Allowed-Origins:: "${distro_id}:${distro_codename}";
Unattended-Upgrade::Allowed-Origins:: "${distro_id}:${distro_codename}-security";
'''
SNAP = {"time": "timer: 00:00~24:00/4\nlast: today at 16:57 +06\nnext: today at 18:30 +06\n", "version": "snap 2.78\nsnapd 2.78+ubuntu24.04\nseries 16\n"}
WAIT = {"unit": "systemd-networkd-wait-online.service", "load": "loaded", "active": "failed", "sub": "failed", "description": "Wait for Network to be Configured"}
FAILED = {"system": json.dumps([WAIT]),
          "user": "● app-x.service loaded failed failed A program of mine\n"}
LISTED = {"units": "bluetooth.service enabled enabled\ncups.service enabled enabled\n",
          "sound": "pipewire.service loaded active running PipeWire\npipewire-pulse.service loaded failed failed Pulse\nwireplumber.service loaded active running Session\n"
                   "pulseaudio.service not-found inactive dead pulseaudio.service\n"}
JOURNAL = "\n".join(json.dumps(e) for e in (
    {"SYSLOG_IDENTIFIER": "kernel", "MESSAGE": "old trouble", "__REALTIME_TIMESTAMP": "1700000000000000"},
    {"SYSLOG_IDENTIFIER": "kernel", "MESSAGE": list(b"bytes \xff here"), "__REALTIME_TIMESTAMP": "1700000100000000"},
    {"_COMM": "scanimage", "MESSAGE": None, "__REALTIME_TIMESTAMP": "1700000050000000"},
    {"SYSLOG_IDENTIFIER": "gdm", "MESSAGE": "/usr/lib/x86_64-linux-gnu/" + "a" * 120, "__REALTIME_TIMESTAMP": "1700000060000000"})) + "\nnot json\n"


def systemctl(args):
    if "--failed" in args:
        return FAILED["user" if "--user" in args else "system"]
    if "list-units" in args:
        return LISTED["sound"]
    if "is-active" in args:
        return "active\n"
    if "dnf-automatic.timer" in args:
        return LISTED.get("dnf", "dnf-automatic.timer disabled disabled\n")
    return LISTED["units"]


LOGIN = restarts.LOGIN[2]
CAN = {"firmware": "yes", "menu": "challenge"}
FWUPD = "org.freedesktop.fwupd"
system.fakes.update({
    "systemctl": systemctl, "journalctl": lambda a: JOURNAL, "apt-config": lambda a: DUMP, "snap": lambda a: SNAP["version" if a[1] == "version" else "time"],
    "canonical-livepatch": lambda a: "fully-patched: true\n", "pkexec": lambda a: JOURNAL if a[1] == "journalctl" else "",
    LOGIN + ".CanRebootToFirmwareSetup": lambda a: (CAN["firmware"],), LOGIN + ".CanRebootToBootLoaderMenu": lambda a: (CAN["menu"],),
    FWUPD + ".GetDevices": lambda a: ([{"DeviceId": "a", "Name": "System Firmware", "Vendor": "Acme", "Version": "1.0", "Flags": 3},
                                        {"DeviceId": "b", "Name": "Processor", "Flags": 1}],),
    FWUPD + ".GetUpgrades": lambda a: ([{"Version": "1.1"}],),
})

app = create_app(["settings"])
errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
G(INTERFACE).set("enable-animations", False)

from winsettings.controls import DropButton, Row  # noqa: E402
from winsettings.widgets import FluentDialog, PushButton  # noqa: E402
from winsettings.window import SettingsWindow  # noqa: E402

win = SettingsWindow("home")
win.show()
win.resize(1220, 900)


def answer(*steps):
    """Each step is the name of the button to press in one window that opens."""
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
            next(b for b in d.findChildren(PushButton) if b.text() == step).click()
        except Exception as e:      # an open window would block the test for good
            errors.append(f"{d.windowTitle()}: {e!r}")
            d.reject()
        if left:
            QTimer.singleShot(20, look)
    QTimer.singleShot(0, look)


def go(name, fresh=False):
    system.log.clear()
    win.go("home")
    if fresh:
        old = win.pages.pop(name, None)
        old and old.hide()
    win.go(name)
    settle(60)
    return win.pages[name]


def titles(page):
    return [r.a.text().replace("\u200b", "") for r in page.sheet.findChildren(Row) if r.isVisibleTo(page)]


def row(page, title):
    return next(r for r in page.sheet.findChildren(Row) if r.a.text().replace("\u200b", "") == title)


def press(page, title, text):
    next(b for b in row(page, title).findChildren(PushButton) if b.text() == text).click()
    settle(60)


def commands():
    return [x for x in system.log if "." not in x[0]]


def written():
    """What the last writing as administrator would put where."""
    args = next(x for x in reversed(system.log) if x[:2] == ["pkexec", "python3"])
    return os.path.basename(args[5]), dict(zip(args[6::2], args[7::2]))


class Pieces(unittest.TestCase):
    def test_parsing(self):
        self.assertEqual(troubles.failed_units(FAILED["system"]), [("systemd-networkd-wait-online.service", "Wait for Network to be Configured")])
        self.assertEqual(troubles.failed_units(FAILED["user"]), [("app-x.service", "A program of mine")])
        self.assertEqual((troubles.failed_units("[]"), troubles.failed_units("")), ([], []))
        self.assertEqual(troubles.sound_units(LISTED["sound"]), ["pipewire.service", "pipewire-pulse.service", "wireplumber.service"])
        self.assertEqual(troubles.sound_units("pulseaudio.service loaded active running x\npipewire.service loaded inactive dead x\n"), ["pulseaudio.service"])
        self.assertEqual(troubles.sound_units(""), [])
        found = troubles.errors(JOURNAL)
        self.assertEqual([(g[0], g[1]) for g in found], [("kernel", 2), ("gdm", 1), ("scanimage", 1)])
        self.assertEqual(found[0][3], "bytes \ufffd here")
        self.assertEqual(found[2][3], "(a message too long to show)")
        self.assertIn("\u200b", troubles.breakable("a" * 60))
        self.assertEqual(autoupdate.parse_config(DUMP)[autoupdate.LISTS], "1")
        self.assertTrue(autoupdate.only_security(autoupdate.parse_config(DUMP)))
        self.assertEqual([autoupdate.days(x) for x in ("7", "7d", "always", None)], ["7", "7", "1", "0"])
        self.assertEqual(autoupdate.mode_values("download", {autoupdate.LISTS: "0"}), {autoupdate.INSTALL: "0", autoupdate.DOWNLOAD: "1", autoupdate.LISTS: "1"})
        self.assertEqual(autoupdate.snapd_version(SNAP["version"]), (2, 78))
        self.assertEqual(autoupdate.snap_times("hold: forever\n")["hold"], "forever")
        self.assertEqual(autoupdate.dnf_timer("dnf-automatic.timer disabled x\ndnf5-automatic.timer enabled x\n"), ("dnf5-automatic.timer", True))
        self.assertIsNone(autoupdate.dnf_timer(""))

    def test_kernels(self):
        for name in ("vmlinuz-7.0.0-9-generic", "vmlinuz-7.0.0-44-generic", "vmlinuz", "vmlinuz-0-rescue-ab"):
            put(f"{HOME}/boot/{name}", "")
        put(HOME + "/modules/6.1.0-arch/vmlinuz", "")
        put(HOME + "/modules/5.0.0-left-over/modules.dep", "")
        self.assertEqual(restarts.kernels(HOME + "/boot", HOME + "/modules"), ["7.0.0-44-generic", "7.0.0-9-generic", "6.1.0-arch"])
        self.assertEqual(restarts.kernels(HOME + "/none", HOME + "/modules"), ["6.1.0-arch"])

    def test_writing_keeps_other_lines(self):
        path = put(HOME + "/w/20auto-upgrades", '// mine\nAPT::Periodic::Update-Package-Lists "1";\nOther::Thing "x";')
        args = autoupdate.write_command(path, {autoupdate.LISTS: "7", autoupdate.DOWNLOAD: '1"; $(x) \\1'})
        subprocess.run([sys.executable, *args[1:]], check=True)
        with open(path) as f:
            text = f.read()
        self.assertEqual(text, '// mine\nAPT::Periodic::Update-Package-Lists "7";\nOther::Thing "x";\n' + autoupdate.DOWNLOAD + ' "1"; $(x) \\1";\n')
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o644)
        subprocess.run([sys.executable, *autoupdate.write_command(HOME + "/w/new", {autoupdate.REBOOT: "true"})[1:]], check=True)
        with open(HOME + "/w/new") as f:
            self.assertEqual(f.read(), 'Unattended-Upgrade::Automatic-Reboot "true";\n')

    def test_which_file(self):
        shutil.rmtree(autoupdate.APT_DIR, ignore_errors=True)
        put(autoupdate.APT_DIR + "/10periodic", 'APT::Periodic::Update-Package-Lists "1";\n')
        self.assertTrue(autoupdate.periodic_file().endswith("10periodic"))
        put(autoupdate.APT_DIR + "/20auto-upgrades", 'APT::Periodic::Unattended-Upgrade "1";\n')
        self.assertTrue(autoupdate.periodic_file().endswith("20auto-upgrades"))


class Pages(unittest.TestCase):
    def tearDown(self):
        self.assertEqual(errors, [])

    def test_recovery(self):
        page = go("recovery")
        for title in ("Restart into the firmware settings (UEFI)", "Restart into the boot menu", "Timeshift", "Backups (Déjà Dup)", "Earlier versions of the system kernel"):
            self.assertIn(title, titles(page))
        self.assertNotIn("Advanced startup", titles(page))
        press(page, "Timeshift", "Open")
        self.assertIn(["timeshift-gtk"], system.log)
        system.log.clear()
        answer("Cancel")
        press(page, "Restart into the firmware settings (UEFI)", "Restart now")
        self.assertEqual(system.log, [])
        answer("Restart now")
        press(page, "Restart into the boot menu", "Restart now")
        self.assertEqual([(x[0].rsplit(".", 1)[1], x[2]) for x in system.log], [("SetRebootToBootLoaderMenu", (30000000,)), ("Reboot", (True,))])

    def test_restart_fails(self):
        page = go("recovery")
        real, told = system.call, []

        def call(kind, name, path, iface, method, args=None, done=None, **kw):
            if method == "Reboot":
                return done(None, system.Failed("not now"))
            return real(kind, name, path, iface, method, args, done, **kw)
        system.call, win.complain = call, lambda e, what="": e and told.append((what, str(e)))
        try:
            answer("Restart now")
            press(page, "Restart into the firmware settings (UEFI)", "Restart now")
        finally:
            system.call = real
            del win.complain
        self.assertEqual([x[2] for x in system.log], [(True,), (False,)], "the request is taken back")
        self.assertEqual(told, [("The PC was not restarted.", "not now")])

    def test_no_advanced_startup(self):
        CAN.update(firmware="na", menu="na")
        try:
            page = go("recovery")
            self.assertIn("Advanced startup", titles(page))
            self.assertNotIn("Restart into the boot menu", titles(page))
        finally:
            CAN.update(firmware="yes", menu="challenge")

    def test_failed_services(self):
        page = go("troubleshoot")
        self.assertIn("Wait for Network to be Configured", titles(page))
        self.assertNotIn("No problems found", titles(page))
        press(page, "Wait for Network to be Configured", "Restart")
        self.assertIn(["pkexec", "systemctl", "restart", "--", "systemd-networkd-wait-online.service"], system.log)
        press(page, "A program of mine", "Forget")
        self.assertIn(["systemctl", "--user", "reset-failed", "--", "app-x.service"], system.log)
        saved = dict(FAILED)
        FAILED.update(system="[]", user="[]")
        try:
            page = go("troubleshoot")
            self.assertIn("No problems found", titles(page))
            self.assertFalse(page.failed_box.isVisibleTo(page))
        finally:
            FAILED.update(saved)

    def test_troubleshooters(self):
        page = go("troubleshoot")
        self.assertEqual([x for x in commands()], [], "opening changes nothing")
        answer("Cancel")
        press(page, "Sound", "Run")
        self.assertEqual(commands(), [])
        answer("Restart")
        press(page, "Sound", "Run")
        self.assertIn(["systemctl", "--user", "restart", "pipewire.service", "pipewire-pulse.service", "wireplumber.service"], system.log)
        self.assertEqual(row(page, "Sound").b.text(), "Restarted: pipewire, pipewire-pulse, wireplumber.")
        answer("Restart")
        press(page, "Bluetooth", "Run")
        self.assertIn(["pkexec", "systemctl", "restart", "bluetooth.service"], system.log)
        press(page, "Printer", "Run")
        self.assertIn(["pkexec", "systemctl", "restart", "cups.service"], system.log)
        press(page, "Name lookups (DNS)", "Run")
        self.assertIn(["resolvectl", "flush-caches"], system.log)
        LISTED["units"] = ""
        try:
            page = go("troubleshoot")
            self.assertNotIn("Bluetooth", titles(page))
            self.assertNotIn("Printer", titles(page))
        finally:
            LISTED["units"] = "bluetooth.service enabled enabled\ncups.service enabled enabled\n"

    def test_error_messages(self):
        real = troubles.sees_everything
        troubles.sees_everything = lambda: False
        try:
            page = go("troubleshoot", fresh=True)
        finally:
            troubles.sees_everything = real
        self.assertEqual(page.errors.head.b.text(), "4 errors from 3 programs")
        page.copy.click()
        self.assertEqual(len(QApplication.clipboard().text().splitlines()), 4)
        press(page, "Only your own programs' messages are shown", "Show all")
        self.assertIn(["pkexec", *troubles.JOURNAL], system.log)
        self.assertFalse(page.everything.isVisibleTo(page))

    def test_update_options_apt(self):
        for name in ("10periodic", "20auto-upgrades"):
            put(f"{autoupdate.APT_DIR}/{name}", 'APT::Periodic::Update-Package-Lists "1";\n')
        page = go("update-options", fresh=True)
        self.assertEqual((page.often.value, page.what.value, page.what.text()), ("1", "install", "Install security updates"))
        self.assertEqual(commands(), [], "opening changes nothing")
        page.often._pick("7")
        settle(60)
        self.assertEqual(written(), ("20auto-upgrades", {autoupdate.LISTS: "7"}))
        page.what._pick("nothing")
        settle(60)
        self.assertEqual(written()[1], {autoupdate.INSTALL: "0", autoupdate.DOWNLOAD: "0"})
        self.assertFalse(page.when_row.isVisibleTo(page))
        page.reboot.click()
        settle(60)
        self.assertEqual(written(), ("52win11-settings", {autoupdate.REBOOT: "true"}))
        for title in ("Driver updates", "Update sources", "Install firmware updates", "Livepatch", "Pause updates of Snap apps"):
            self.assertIn(title, titles(page))
        self.assertEqual(page.firmware.head.b.text(), "1 device can be updated · 1 update available")
        self.assertEqual(row(page, "Acme System Firmware").b.text(), "Version 1.0 · Version 1.1 is available")
        press(page, "Install firmware updates", "Open")
        self.assertIn(["gnome-firmware"], system.log)

    def test_snap_pause(self):
        page = go("update-options")
        page.pause._pick("672h")
        settle(60)
        self.assertIn(["pkexec", "snap", "refresh", "--hold=672h"], system.log)
        saved = SNAP["time"]
        SNAP["time"] = saved + "hold: forever\n"
        try:
            page = go("update-options")
            self.assertEqual((page.pause_row.b.text(), page.pause.isVisibleTo(page)), ("Paused: forever", False))
            page.resume.click()
            settle(60)
            self.assertIn(["pkexec", "snap", "refresh", "--unhold"], system.log)
        finally:
            SNAP["time"] = saved

    def test_without_unattended_upgrades(self):
        real = autoupdate.UNATTENDED
        autoupdate.UNATTENDED = HOME + "/none"
        try:
            page = go("update-options", fresh=True)
            self.assertIn("unattended-upgrades", page.what_row.b.text())
            self.assertEqual([v for v, _ in page.what.choices], ["download", "nothing"])
            self.assertNotIn("Restart automatically when an update needs it", titles(page))
        finally:
            autoupdate.UNATTENDED = real
            go("update-options", fresh=True)

    def test_dnf_and_arch(self):
        try:
            M.name = "dnf"
            page = go("update-options", fresh=True)
            self.assertEqual((page.auto.isChecked(), page.auto_row.a.text()), (False, "Look for updates automatically"))
            page.auto.click()
            settle(60)
            self.assertIn(["pkexec", "systemctl", "enable", "--now", "dnf-automatic.timer"], system.log)
            LISTED["dnf"] = ""
            page = go("update-options")
            self.assertFalse(page.auto.isEnabled())
            M.name = "pacman"
            page = go("update-options", fresh=True)
            self.assertNotIn("Install updates automatically", titles(page))
        finally:
            M.name = "apt"
            LISTED.pop("dnf", None)


if __name__ == "__main__":
    print("platform:", app.platformName(), flush=True)
    ok = unittest.main(exit=False, verbosity=1).result.wasSuccessful() and not errors
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
