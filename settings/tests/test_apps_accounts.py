"""Apps, Accounts, and Time & language, with made-up apps, readers, accounts and a made-up passwd. Nothing is changed."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HOME = tempfile.mkdtemp(prefix="win11-apps-test-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gi.repository import Gio, GLib
from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtTest import QTest

from settle import settle  # noqa: E402
from winsettings import appinfo, locales, packages, passwords, startup, system, user, xkb
from winsettings.app import create_app
from winsettings.controls import DropButton, PickDialog, Row, Switch
from winsettings.system import INTERFACE, G
from winsettings.widgets import FluentDialog, PushButton

errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
app = create_app(["settings"])
G(INTERFACE).set("enable-animations", False)

from winsettings.window import SettingsWindow  # noqa: E402

win = SettingsWindow("home")
win.show()
win.resize(1220, 900)


def wait(what, seconds=5):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        settle(10)
    return what()


def rows(page, title):
    return [r for r in win.pages[page].sheet.findChildren(Row) if r.a.text() == title and not r.isHidden()]


def control(page, title, kind=PushButton, text=None):
    for r in rows(page, title):
        for c in r.controls:
            if isinstance(c, kind) and (text is None or c.text() == text):
                return c
    raise AssertionError(f"no {kind.__name__} in “{title}” on {page}")


def answer(*steps):
    """Each step is for one window that opens: a button's name, a dict that fills a form, or a function of the window."""
    left, seen = list(steps), []

    def look():
        d = next((w for w in app.topLevelWidgets() if isinstance(w, FluentDialog) and w.isVisible() and w not in seen), None)
        if d is None or not d.windowHandle() or not d.windowHandle().isExposed():      # closing a window that is still opening would crash
            if left:
                QTimer.singleShot(20, look)
            return
        seen.append(d)
        step = left.pop(0)
        try:
            app.processEvents(QEventLoop.ExcludeUserInputEvents)
            if os.environ.get("SHOTS"):
                answer.n = getattr(answer, "n", 0) + 1
                d.grab().save(f"{os.environ['SHOTS']}/{answer.n:02d}.png")
            if callable(step):
                step(d)
            elif isinstance(step, dict):
                for key, value in step.items():
                    w = d.fields[key][1]
                    w._pick(value) if isinstance(w, DropButton) else w.setText(value)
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
    return seen


def calls(since):
    return [c[0].rsplit(".", 1)[1] if "." in c[0] and "/" not in c[0] else c[0] for c in system.log[since:]]


FAKE_PASSWD = r'''
import sys, termios
mode = sys.argv[1]
def ask(prompt):
    sys.stdout.write(prompt); sys.stdout.flush()
    old = termios.tcgetattr(0); new = termios.tcgetattr(0); new[3] &= ~termios.ECHO
    termios.tcsetattr(0, termios.TCSADRAIN, new)
    try:
        return sys.stdin.readline().rstrip("\n")
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, old)
print("Changing password for someone.")
if mode != "none" and ask("Current password: ") != "old secret":
    print("passwd: Authentication token manipulation error\npasswd: password unchanged"); sys.exit(10)
for _ in range(3):
    one = ask("New password: ")
    if one == "short":
        print("BAD PASSWORD: The password is shorter than 8 characters"); continue
    if ask("Retype new password: ") != one:
        print("Sorry, passwords do not match."); continue
    print("passwd: password updated successfully"); sys.exit(0)
print("passwd: Have exhausted maximum number of retries for service"); sys.exit(1)
'''


class Passwords(unittest.TestCase):
    def fake(self, mode="normal"):
        path = os.path.join(HOME, "fake_passwd.py")
        with open(path, "w") as f:
            f.write(FAKE_PASSWD)
        return [sys.executable, path, mode]

    def test_changes(self):
        passwords.change("old secret", "a much better one", self.fake())
        passwords.change("", "a much better one", self.fake("none"))

    def test_what_is_wrong(self):
        with self.assertRaises(passwords.Refused) as e:
            passwords.change("not it", "a much better one", self.fake())
        self.assertEqual(e.exception.reason, "present")
        with self.assertRaises(passwords.Refused) as e:
            passwords.change("old secret", "short", self.fake())
        self.assertEqual(e.exception.reason, "rule")
        self.assertIn("shorter than 8", str(e.exception))
        self.assertNotIn("old secret", str(e.exception))
        with self.assertRaises(passwords.Refused):
            passwords.change("a\nb", "c", self.fake())
        with self.assertRaises(passwords.Refused):
            passwords.change("x", "y", [sys.executable, "-c", "import time; time.sleep(30)"], timeout=.5)

    def test_the_real_program_is_not_run_when_nothing_may_change(self):
        before = len(system.log)
        passwords.change("x", "y")
        self.assertEqual(system.log[before:], [["passwd"]])


FLATPAK = "[Context]\nshared=network;ipc;\nsockets=x11;pulseaudio;\ndevices=dri;all;\nfilesystems=home;xdg-download:ro;xdg-run/pipewire-0;\n\n[Session Bus Policy]\norg.x=talk\n"
OVERRIDE = "[Context]\nshared=!network;\nfilesystems=!home;\n"
CONNECTIONS = """Interface      Plug               Slot               Notes
camera         firefox:camera     :camera            -
home           firefox:home       :home              -
removable-media firefox:removable-media -            -
content[gtk]   firefox:gtk        gtk-common:gtk     -
dbus           -                  firefox:dbus       -
"""
POLICY = """firefox:
  Installed: 1.0
  Candidate: 1.0
  Version table:
 *** 1.0 500
        500 http://archive.example.org/ubuntu noble/main amd64 Packages
        100 /var/lib/dpkg/status
"""


class Parsing(unittest.TestCase):
    def test_flatpak(self):
        found = {(k, v.partition(":")[0]): on for k, v, _, _, on in appinfo.switches(appinfo.context(FLATPAK), [appinfo.context(OVERRIDE)])}
        self.assertEqual((found["shared", "network"], found["filesystems", "home"], found["filesystems", "xdg-download"], found["devices", "all"]), (False, False, True, True))
        self.assertNotIn(("sockets", "cups"), found)
        self.assertEqual(appinfo.override_command("a.b", "shared", "network", False), ["flatpak", "override", "--user", "--unshare=network", "a.b"])
        self.assertEqual(appinfo.override_command("a.b", "filesystems", "xdg-download:ro", True)[3], "--filesystem=xdg-download:ro")
        self.assertEqual(appinfo.override_command("a.b", "filesystems", "xdg-download:ro", False)[3], "--nofilesystem=xdg-download")
        self.assertEqual(appinfo.context("nonsense"), {})

    def test_snap_and_origin(self):
        self.assertEqual(appinfo.parse_connections(CONNECTIONS, "firefox"), [("camera", "camera", True), ("home", "home", True), ("removable-media", "removable-media", False)])
        self.assertEqual(appinfo.parse_origin(POLICY, "apt"), "archive.example.org/ubuntu (noble/main)")
        self.assertEqual(appinfo.parse_origin("Repository      : extra\nName : x", "pacman"), "extra")
        self.assertEqual(appinfo.notification_child("org.Example_App.desktop"), "org-example-app")

    def test_data_folders(self):
        base = os.path.join(HOME, ".var/app/org.example.App")
        os.makedirs(base + "/cache/x")
        os.makedirs(base + "/config")
        outside = os.path.join(HOME, "Documents")
        os.makedirs(outside)
        open(outside + "/keep", "w").close()
        os.symlink(outside, base + "/config/link")
        everything, cache = appinfo.data_folders("flatpak", "org.example.App")
        self.assertEqual((everything, cache), ([base], [base + "/cache"]))
        for bad in ("..", "a/../..", "org", ""):
            self.assertEqual(appinfo.data_folders("flatpak", bad), ([], []), bad)
        self.assertEqual(appinfo.data_folders("system", "firefox"), ([], []))
        system.DRY = False
        try:
            appinfo.empty(cache)
            self.assertEqual(sorted(os.listdir(base)), ["cache", "config"])
            appinfo.empty(everything)
        finally:
            system.DRY = True
        self.assertEqual(os.listdir(base), [])
        self.assertTrue(os.path.exists(outside + "/keep"), "a link must not lead out of the folder")
        os.makedirs(HOME + "/snap/tool")
        os.symlink(outside, HOME + "/snap/tool/current")
        self.assertEqual(appinfo.data_folders("snap", "tool"), ([], []))
        os.symlink(outside, base + "/cache")
        self.assertEqual(appinfo.data_folders("flatpak", "org.example.App")[1], [])

    def test_startup(self):
        startup.add_command("My tool", "/bin/true --rate 50%")
        item = next(i for i in startup.items() if i.file == "win11-my-tool.desktop")
        self.assertIn("50%%", item.command)
        startup.add_command("Dates", "/bin/true +%d%%")
        self.assertEqual(next(i for i in startup.items() if i.name == "Dates").command, "/bin/true +%%d%%%%")
        os.remove(os.path.join(startup.user_dir(), "win11-dates.desktop"))
        startup.set_delay(item, 30)
        self.assertEqual(next(i for i in startup.items() if i.file == item.file).delay, 30)
        startup.set_delay(item, 0)
        startup.remove(item)
        self.assertFalse([i for i in startup.items() if i.file == item.file])
        self.assertTrue(startup.bad_command("no-such-program-here"))
        self.assertEqual(startup.bad_command("/bin/true -x"), "")
        path = os.path.join(HOME, "version.xml")
        for platform, want in (("46", True), ("49", False)):
            with open(path, "w") as f:
                f.write(f"<gnome-version><platform>{platform}</platform></gnome-version>")
            self.assertEqual(startup.honors_delay(path), want)

    def test_defaults(self):
        os.makedirs(packages.config_home(), exist_ok=True)
        with open(packages.config_home() + "/mimeapps.list", "w") as f:
            f.write("[Default Applications]\ntext/plain=a.desktop\n[Added Associations]\nimage/png=b.desktop;\n[Other]\nx=y\n")
        self.assertEqual(packages.chosen_types(), ["text/plain", "image/png"])
        packages.set_terminal("kitty.desktop")
        packages.set_terminal("foot.desktop")
        self.assertEqual(packages.terminals()[1], "foot.desktop")
        self.assertEqual(packages.unclaimed("web+thing:")[0][0], "x-scheme-handler/web+thing")
        self.assertEqual(packages.unclaimed("words"), [])
        os.remove(packages.config_home() + "/mimeapps.list")

    def test_languages(self):
        text = "C.UTF-8\nen_US.utf8\nde_DE@euro\n# de_DE.UTF-8 UTF-8\nde_DE ISO-8859-1\naa_DJ.UTF-8 UTF-8\nsr_RS@latin UTF-8\n"
        self.assertEqual(sorted(locales.parse_list(text)), ["aa_DJ.UTF-8", "de_DE.UTF-8", "en_US.UTF-8", "sr_RS.UTF-8@latin"])
        self.assertEqual(locales.parse_langpacks("langpacks-de.noarch  4.0  fedora\nlangpacks-core-de.noarch 4 fedora\n"), ["de_DE.UTF-8"])
        self.assertEqual(locales.parse_uris("'http://x/a_1_all.deb' hunspell-de_1_all.deb 100 MD5Sum:1\n'http://x/b' hyphen-de_2_all.deb 50 \n"), (["hunspell-de", "hyphen-de"], 150))
        self.assertIsNone(locales.plan("de_DE.UTF-8; rm -rf /", "ubuntu"))
        self.assertEqual(locales.plan("de_DE.UTF-8", "fedora").command, ["dnf", "install", "-y", "langpacks-de"])
        arch = locales.plan("de_DE.UTF-8", "arch")
        self.assertEqual((arch.command[0], arch.command[-1], arch.packages), ("sh", "de_DE.UTF-8", []))
        self.assertNotIn("de_DE", arch.command[2], "the value is an argument, not part of the script")
        path = os.path.join(HOME, "os-release")
        with open(path, "w") as f:
            f.write('ID=nixos\n')
        self.assertEqual(locales.system_kind(path), "")

    def test_locale_spelled_as_listed(self):
        real = locales.SUPPORTED, locales.LOCALE_GEN
        locales.SUPPORTED = locales.LOCALE_GEN = path = os.path.join(HOME, "locale.gen")
        with open(path, "w") as f:
            f.write("# bn_BD UTF-8\n# ca_ES ISO-8859-1\n# ca_ES@valencia UTF-8\nde_DE.UTF-8 UTF-8\n")
        try:
            for code, want in (("bn_BD.UTF-8", "bn_BD"), ("ca_ES.UTF-8@valencia", "ca_ES@valencia"), ("de_DE.UTF-8", "de_DE.UTF-8")):
                for kind in ("debian", "arch", "ubuntu"):
                    self.assertEqual(locales.plan(code, kind).command[4], want)
        finally:
            locales.SUPPORTED, locales.LOCALE_GEN = real

    def test_startup_off_by_the_system(self):
        folder = os.path.join(HOME, "xdg")
        os.makedirs(folder + "/autostart", exist_ok=True)
        with open(folder + "/autostart/off.desktop", "w") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Off\nExec=true\nHidden=true\n")
        real = os.environ.get("XDG_CONFIG_DIRS")
        os.environ["XDG_CONFIG_DIRS"] = folder
        try:
            now = lambda: next(i for i in startup.items() if i.file == "off.desktop")
            for on in (True, False, True):
                startup.set_enabled(now(), on)
                self.assertEqual(now().enabled, on)
            os.remove(os.path.join(startup.user_dir(), "off.desktop"))
        finally:
            os.environ.pop("XDG_CONFIG_DIRS") if real is None else os.environ.__setitem__("XDG_CONFIG_DIRS", real)

    def test_xkb(self):
        have = ["caps:escape", "compose:ralt", "grp:x"]
        self.assertEqual(xkb.choose(have, "caps", "ctrl:nocaps"), ["compose:ralt", "grp:x", "ctrl:nocaps"])
        self.assertEqual(xkb.choose(have, "compose", ""), ["caps:escape", "grp:x"])
        self.assertEqual((xkb.chosen(have, "caps"), xkb.chosen(have, "alternate")), ("caps:escape", ""))


def made_app(source, package, name):
    a = packages.App()
    a.id, a.name, a.source, a.package = package + ".desktop", name, source, package
    a.icon, a.path, a.entry, a.size, a.version, a.publisher, a.date = "", "/x", f"/x/{package}.desktop", 5_000_000, "1.2", "Somebody", 1700000000
    return a


STORE = {("notifications", "notification"): {"org.example.App": ["yes"]}, ("devices", "camera"): {"org.example.App": ["no"]}}


class Pages(unittest.TestCase):
    def setUp(self):
        system.fakes.clear()

    def tearDown(self):
        system.fakes.clear()

    def options(self, a):
        from winsettings.pages import appoptions
        win.go("home")
        appoptions.open_for(win, a)
        self.assertEqual(win.current, "app-options")

    def test_flatpak_options(self):
        system.fakes["flatpak"] = lambda args: "" if "--show" in args else FLATPAK if "info" in args else ""
        system.fakes["org.freedesktop.impl.portal.PermissionStore.Lookup"] = lambda a: (STORE.get(tuple(a), {}), 0)
        os.makedirs(HOME + "/.var/app/org.example.App/cache", exist_ok=True)
        self.options(made_app("flatpak", "org.example.App", "Example"))
        self.assertTrue(wait(lambda: rows("app-options", "Network") and rows("app-options", "Camera") and rows("app-options", "Let this app run in the background")))
        before = len(system.log)
        control("app-options", "Network", Switch).click()
        control("app-options", "Camera", Switch).click()
        self.assertEqual(system.log[before], ["flatpak", "override", "--user", "--unshare=network", "org.example.App"])
        self.assertEqual(list(system.log[before + 1][2]), ["devices", True, "camera", "org.example.App", ["yes"]])
        before = len(system.log)
        answer("Reset")
        control("app-options", "Reset", text="Reset").click()
        self.assertTrue(wait(lambda: ["empty", HOME + "/.var/app/org.example.App"] in system.log[before:]))
        before = len(system.log)
        answer("Cancel")
        control("app-options", "Clear cache").click()
        self.assertEqual(system.log[before:], [])
        control("app-options", "Run at sign-in", Switch).setChecked(False)

    def test_snap_options(self):
        system.fakes["snap"] = lambda args: CONNECTIONS if "connections" in args else "Name Version Rev Tracking Publisher Notes\nfirefox 1 2 latest/stable mozilla** -\n"
        system.fakes["pkexec"] = lambda args: ""
        system.fakes["org.freedesktop.impl.portal.PermissionStore.Lookup"] = lambda a: ({}, 0)
        self.options(made_app("snap", "firefox", "Firefox"))
        self.assertTrue(wait(lambda: rows("app-options", "Removable drives")))
        before = len(system.log)
        control("app-options", "Removable drives", Switch).click()
        control("app-options", "Camera", Switch).click()
        self.assertEqual(system.log[before:], [["pkexec", "snap", "connect", "firefox:removable-media"], ["pkexec", "snap", "disconnect", "firefox:camera"]])
        before = len(system.log)
        answer("Uninstall")
        control("app-options", "Uninstall").click()
        self.assertTrue(wait(lambda: ["snap", "remove", "firefox"] in system.log[before:] and win.current == "installed-apps"))

    def test_startup_page(self):
        win.go("startup")
        answer({"name": "Bell", "command": "/bin/true"})
        control("startup", "Add a command").click()
        self.assertEqual([i.name for i in startup.items() if i.file == "win11-bell.desktop"], ["Bell"])
        page = win.pages["startup"]
        answer("Remove")
        page.rows["win11-bell.desktop"].remove.click()
        self.assertNotIn("win11-bell.desktop", page.rows)

    def test_defaults_page(self):
        win.go("default-apps")
        self.assertTrue(wait(lambda: win.pages["default-apps"].boxes))
        answer("Reset")
        control("default-apps", "Reset all default apps").click()

    def test_password(self):
        system.fakes["org.freedesktop.DBus.Properties.GetAll"] = lambda a: ({},)
        win.go("sign-in")
        before = len(system.log)
        seen = answer({"present": "old secret", "new": "another secret", "again": "another secret"}, "Got it")
        control("sign-in", "Password").click()
        self.assertTrue(wait(lambda: len(seen) == 2))
        settle(50)
        self.assertEqual(system.log[before:], [["passwd"]])
        from winsettings.pages.accounts import password_complaint
        self.assertTrue(password_complaint({"present": "a", "new": "b", "again": "c"}))
        self.assertTrue(password_complaint({"present": "a", "new": "a", "again": "a"}))

    def test_fingerprint(self):
        f = "net.reactivated.Fprint."
        system.fakes[f + "Manager.GetDevices"] = lambda a: (["/r/0"],)
        system.fakes[f + "Device.ListEnrolledFingers"] = lambda a: (["right-index-finger"],)
        system.fakes["org.freedesktop.DBus.Properties.GetAll"] = lambda a: ({"num-enroll-stages": 2, "scan-type": "press"},)
        win.go("home")
        win.go("sign-in")
        self.assertTrue(wait(lambda: rows("sign-in", "Right index finger")))
        from winsettings.pages import fingerprint
        d = fingerprint.Reading(win, "/r/0", "left-thumb")
        d.open()
        self.assertTrue(wait(lambda: "Place your finger" in d.title.text()))
        d.status("enroll-stage-passed", False)
        self.assertEqual(d.progress.value, .5)
        d.status("enroll-retry-scan", False)
        self.assertIn("Try again", d.hint.text())
        before = len(system.log)
        d.status("enroll-completed", True)
        self.assertTrue(wait(lambda: "Release" in calls(before)))
        self.assertEqual(calls(before), ["EnrollStop", "Release"])
        d.close()
        before = len(system.log)
        answer("Remove")
        control("sign-in", "Right index finger").click()
        self.assertTrue(wait(lambda: "Release" in calls(before)))
        self.assertEqual(calls(before), ["Claim", "DeleteEnrolledFinger", "Release"])

    def test_no_reader(self):
        system.fakes["net.reactivated.Fprint.Manager.GetDevices"] = lambda a: ([],)
        win.go("home")
        win.go("sign-in")
        settle(50)
        self.assertTrue(win.pages["sign-in"].fingers.isHidden())

    def test_online_accounts(self):
        base = "org.gnome.OnlineAccounts"
        objects = {"/org/gnome/OnlineAccounts/Manager": {base + ".Manager": {}},
                   "/org/gnome/OnlineAccounts/Accounts/a1": {base + ".Account": {"ProviderName": "Google", "PresentationIdentity": "someone@example.org", "Id": "a1",
                                                                                 "CalendarDisabled": True, "AttentionNeeded": True}, base + ".Mail": {}}}
        system.fakes["org.freedesktop.DBus.ObjectManager.GetManagedObjects"] = lambda a: (objects,)
        win.go("email-accounts")
        self.assertTrue(wait(lambda: rows("email-accounts", "someone@example.org")))
        self.assertTrue(control("email-accounts", "Email", Switch).isChecked())
        self.assertFalse(control("email-accounts", "Calendar", Switch).isChecked())
        self.assertFalse(rows("email-accounts", "Contacts"))
        before = len(system.log)
        control("email-accounts", "Calendar", Switch).click()
        answer("Remove")
        control("email-accounts", "Remove this account from this PC").click()
        sent = system.log[before:]
        self.assertEqual(list(sent[0][2]), ["org.gnome.OnlineAccounts.Account", "CalendarDisabled", False])
        self.assertEqual(sent[1][0], base + ".Account.Remove")

    def test_other_users(self):
        a = {"path": "/u/1", "Uid": 4242, "UserName": "ann", "RealName": "Ann Example", "AccountType": 0, "online": False, "PasswordMode": 0, "LoginTime": 1700000000, "Language": ""}
        win.go("other-users")
        page = win.pages["other-users"]
        settle(150)
        page.languages, page.seen = ["de_DE.UTF-8"], None
        page.have([a], None)
        page.cards[0].set_open(True, animate=False)
        before = len(system.log)
        answer("Continue")
        control("other-users", "Password", text="Set at next sign-in").click()
        page.seen = None
        page.have([a], None)
        control("other-users", "Language", DropButton)._pick("de_DE.UTF-8")
        answer("Turn on")
        control("other-users", "Sign in automatically", Switch).click()
        self.assertEqual(calls(before), ["SetPasswordMode", "SetLanguage", "SetAutomaticLogin"])

    def test_last_administrator(self):
        a = {"path": "/u/1", "Uid": 4242, "UserName": "ann", "RealName": "Ann Example", "AccountType": 1, "online": False, "PasswordMode": 0, "LoginTime": 1700000000, "Language": ""}
        win.go("other-users")
        page = win.pages["other-users"]
        settle(150)
        mine = user.is_admin
        self.addCleanup(setattr, user, "is_admin", mine)
        for me_admin, others, locked in ((False, [a], True), (True, [a], False), (False, [a, {**a, "path": "/u/2", "Uid": 4243}], False)):
            user.is_admin = lambda me_admin=me_admin: me_admin
            page.languages, page.seen = [], None
            page.have(others, None)
            card = page.cards[0]
            self.assertEqual(not card.kind.isEnabled(), locked)
        before = len(system.log)
        answer("Cancel")
        page.set_type(a, user.STANDARD)
        self.assertEqual(calls(before), [])

    def test_clock_removed_by_what_it_is(self):
        from winsettings import worldclocks
        from winsettings.pages.timelang import DateTime
        real = worldclocks.saved, worldclocks.save
        a, b, c = (GLib.Variant("s", x) for x in "abc")
        kept = []
        worldclocks.saved = lambda: [c, a, b]         # the list changed since it was shown
        page = type("P", (), {"keep_clocks": lambda self, places: kept.extend(places)})()
        try:
            DateTime.remove_clock(page, GLib.Variant("s", "a"))
            self.assertEqual([p.unpack() for p in kept], ["c", "b"])
        finally:
            worldclocks.saved, worldclocks.save = real

    def test_date_and_time(self):
        system.fakes["org.freedesktop.DBus.Properties.GetAll"] = lambda a: ({"NTP": False, "CanNTP": True, "Timezone": "Asia/Tokyo", "ServerName": "time.example.org"},)
        win.go("time")
        page = win.pages["time"]
        self.assertTrue(wait(lambda: page.change.isEnabled() and rows("time", "Time server")))
        before = len(system.log)

        def pick(d):
            d.month._pick(2)
            d.year._pick(2031)
            d.day._pick(28)
            d.ok.click()
        answer(pick)
        page.change.click()
        self.assertEqual(calls(before), ["SetTime"])
        self.assertTrue(system.log[before][2][0] > 1_900_000_000_000_000)

    def test_clocks_with_our_taskbar(self):
        """There they have a switch, need no Clocks app, and adding one turns them on."""
        from winsettings import worldclocks
        from winsettings.pages.timelang import DateTime
        if not worldclocks.weather():
            self.skipTest("no GWeather here")
        folder = tempfile.mkdtemp()
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../taskbar/extension/schemas")
        subprocess.run(["glib-compile-schemas", "--targetdir", folder, here], check=True)
        source = Gio.SettingsSchemaSource.new_from_directory(folder, Gio.SettingsSchemaSource.get_default(), False)
        bar = system.Schema("org.gnome.shell.extensions.win11-taskbar", source=source)
        real = system.taskbar, worldclocks.taskbar, worldclocks.taskbar_on, Gio.DesktopAppInfo.new
        system.taskbar = worldclocks.taskbar = lambda: bar
        worldclocks.taskbar_on = lambda: True
        Gio.DesktopAppInfo.new = lambda _: None
        try:
            self.assertTrue(worldclocks.available())
            page = DateTime(win)
            self.assertFalse(bar.get("calendar-clocks"))
            answer(lambda d: (d.find.setText("tokyo"), d.accept()))
            page.add_clock()
            self.assertTrue(bar.get("calendar-clocks"))
            self.assertEqual(len(worldclocks.saved()), 1)
            self.assertTrue(page.clocks.head.controls[0].isChecked())
            worldclocks.save([])
        finally:
            system.taskbar, worldclocks.taskbar, worldclocks.taskbar_on, Gio.DesktopAppInfo.new = real
            bar.reset("calendar-clocks")
            shutil.rmtree(folder)

    def test_zz_additional_clocks(self):
        from winsettings import worldclocks
        if not worldclocks.available():
            self.skipTest("no Clocks app or GWeather here")
        win.go("time")
        page = win.pages["time"]

        def choose(d):
            d.find.setText("tokyo")
            d.accept()
        answer(choose)
        control("time", "Add a clock").click()
        self.assertEqual([worldclocks.name_of(p) for p in worldclocks.saved()], [("Tokyo", "Asia/Tokyo")])
        control("time", "Tokyo").click()
        self.assertEqual(worldclocks.saved(), [])
        self.assertIsNotNone(page.clocks)

    def test_language(self):
        system.fakes["org.freedesktop.DBus.Properties.GetAll"] = lambda a: ({"Locale": ["LANG=en_US.UTF-8"]},) if "locale" in a[0] else ({"Language": "en_US.UTF-8"},)
        system.fakes["pkexec"] = lambda args: ""
        real = locales.installed, locales.available, locales.plan, locales.system_kind
        locales.installed = lambda: ["en_US.UTF-8", "en_GB.UTF-8"] + ["de_DE.UTF-8"] * any(c[0] == "pkexec" for c in system.log)
        locales.available = lambda: ["en_US.UTF-8", "de_DE.UTF-8"]
        locales.plan = lambda code: locales.Plan(["sh", "-c", "x", "sh", code], ["language-pack-de"], 2_000_000, "Formats are generated")
        locales.system_kind = lambda: "ubuntu"
        try:
            user._state["props"] = None
            win.pages.pop("language", None)
            win.go("language")
            page = win.pages["language"]
            self.assertTrue(wait(lambda: len(page.have) == 2))

            def choose(d):
                self.assertIsInstance(d, PickDialog)
                d.find.setText("german")
                d.accept()
            before = len(system.log)
            seen = answer(choose, "Install")
            page.add_row.button.click()
            self.assertTrue(wait(lambda: len(seen) == 2 and any(c[0] == "pkexec" for c in system.log[before:])))
            self.assertEqual(system.log[-1], ["pkexec", "sh", "-c", "x", "sh", "de_DE.UTF-8"])
            settle(50)
            before = len(system.log)
            answer("Got it")
            page.display._pick("en_GB.UTF-8")
            self.assertTrue(wait(lambda: calls(before) == ["SetLanguage"]))
            settle(80)
            before = len(system.log)
            answer("Copy")
            page.whole.controls[0].click()
            self.assertEqual(calls(before), ["SetLocale"])
        finally:
            locales.installed, locales.available, locales.plan, locales.system_kind = real

    def test_typing(self):
        G("org.gnome.desktop.input-sources").set("sources", [("xkb", "us"), ("xkb", "de+nodeadkeys")])
        win.go("typing")
        page = win.pages["typing"]
        page.picks["compose"]._pick("compose:ralt")
        page.options["shift:both_capslock"].click()
        self.assertEqual(G("org.gnome.desktop.input-sources").get("xkb-options"), ["compose:ralt", "shift:both_capslock"])
        before = len(system.log)
        answer("Copy")
        control("typing", "Use these keyboards on the sign-in screen").click()
        self.assertEqual(list(system.log[before][2]), ["us,de", "pc105+inet", ",nodeadkeys", "compose:ralt,shift:both_capslock", True, True])

    def test_narrow(self):
        size = win.size()
        win.resize(520, 800)
        settle(30)
        for name in ("apps", "installed-apps", "app-options", "default-apps", "startup", "accounts", "sign-in", "email-accounts", "other-users", "time", "language", "typing"):
            win.go(name)
            settle(10)
            page = win.pages[name]
            self.assertLessEqual(page.sheet.width(), page.viewport().width(), name)
        win.resize(size)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful() and not errors
    if errors:
        print("errors outside the tests:", errors, file=sys.stderr)
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stderr.flush()
    os._exit(0 if ok else 1)
