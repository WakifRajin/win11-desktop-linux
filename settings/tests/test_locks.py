"""Settings that an administrator has locked: grey, with the notice of Windows, and back again when the lock goes."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HOME = tempfile.mkdtemp(prefix="win11-settings-locks-")
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME,
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8", XDG_SESSION_TYPE="wayland")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtTest import QTest

from winsettings import catalog, locks, looks, system
from winsettings.app import create_app
from winsettings.system import INTERFACE, NOTIFICATIONS, G

PICTURES = os.environ.get("WIN11_TEST_PICTURES")
HERE = os.path.dirname(os.path.abspath(__file__))
if shutil.which("glib-compile-schemas"):        # the taskbar and the lock screen, whose settings are on several pages
    for part, uuid in (("taskbar", system.TASKBAR), ("lockscreen", system.LOCK)):
        folder = f"{HOME}/.local/share/gnome-shell/extensions/{uuid}/schemas"
        os.makedirs(folder)
        subprocess.run(["glib-compile-schemas", "--targetdir", folder, f"{HERE}/../../{part}/extension/schemas"], check=True)

locked = set()          # (schema, key), or "all"
system.Schema.locked = lambda self, key: key in self.keys and ("all" in locked or (self.id, key) in locked)


def lock(schema, key, on=True):
    """As an administrator does it, while the window is open."""
    (locked.add if on else locked.discard)((schema.id, key))
    schema.s.emit("writable-changed", key)


class Locks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app(["settings"])
        G("org.gnome.shell").set("enabled-extensions", [system.TASKBAR, system.LOCK])
        from winsettings.window import SettingsWindow
        cls.win = SettingsWindow()
        cls.win.resize(1180, 800)
        cls.win.show()

    def setUp(self):
        locked.clear()
        for page in self.win.pages.values():
            page._look_at_locks()

    def page(self, name):
        self.win.go(name)
        self.win.stage.finish()
        QTest.qWait(30)
        return self.win.pages[catalog.resolve(name)]

    def noticed(self, page):
        return page._managed is not None and not page._managed.isHidden()

    def of(self, page, schema, key):
        return [c for c, of in page._held.items() if (schema, key) in of]

    def test_one_of_two_settings_is_enough(self):
        page = self.page("mouse")
        c = self.of(page, *next(iter(page._held.values()))[0])[0]
        s, n = G(INTERFACE), G(NOTIFICATIONS)
        page.held(c, s, "clock-format")
        page.held(c, n, "show-banners")
        lock(s, "clock-format")
        self.assertFalse(c.isEnabled())
        lock(n, "show-banners")
        lock(s, "clock-format", False)
        self.assertFalse(c.isEnabled())
        lock(n, "show-banners", False)
        self.assertTrue(c.isEnabled())

    def test_nothing_locked_nothing_changes(self):
        for name in catalog.PAGES:
            page = self.win.make(name)
            self.assertFalse(self.noticed(page), name)
            self.assertFalse([c for c in page._held if getattr(c, "_locked", False)], name)

    def test_every_named_control_is_grey_and_every_page_opens(self):
        locked.add("all")
        for name in catalog.PAGES:
            page = self.win.make(name)
            page._look_at_locks()
            have = [c for c, of in page._held.items() if any(k in s.keys for s, k in of)]
            self.assertEqual([c for c in have if c.isEnabled()], [], name)
            self.assertEqual(self.noticed(page), bool(have), name)

    def test_locked_before_and_while_the_page_is_open(self):
        s = G(NOTIFICATIONS)
        locked.add((s.id, "show-banners"))
        page = self.page("notifications")
        page._look_at_locks()
        held = self.of(page, s, "show-banners")
        self.assertTrue(held)
        others = [c for c in page._held if c not in held]
        self.assertTrue(others)
        self.assertFalse(any(c.isEnabled() for c in held))
        self.assertTrue(any(c.isEnabled() for c in others))
        self.assertTrue(self.noticed(page))
        self.assertEqual(held[0].toolTip(), locks.ONE)
        lock(s, "show-banners", False)
        self.assertTrue(all(c.isEnabled() for c in held))
        self.assertEqual(held[0].toolTip(), "")
        self.assertFalse(self.noticed(page))
        lock(s, "show-banners")
        self.assertFalse(any(c.isEnabled() for c in held))
        self.assertTrue(self.noticed(page))

    def test_what_the_page_wants_counts_again_afterwards(self):
        s = G(INTERFACE)
        page = self.page("colors")
        c = self.of(page, s, "color-scheme")[0]
        lock(s, "color-scheme")
        c.setEnabled(True)
        self.assertFalse(c.isEnabled())
        c.setEnabled(False)
        lock(s, "color-scheme", False)
        self.assertFalse(c.isEnabled())
        c.setEnabled(True)
        self.assertTrue(c.isEnabled())

    def test_a_refused_change_goes_back_and_says_why(self):
        s = G(INTERFACE)
        page = self.page("colors")
        before, heard = s.get("clock-show-date"), []
        s.changed.connect(heard.append)
        locked.add((s.id, "clock-show-date"))           # no signal: nothing on the page knows of it
        s.set("clock-show-date", not before)
        s.reset("clock-show-date")
        QTest.qWait(20)
        s.changed.disconnect(heard.append)
        self.assertEqual(s.get("clock-show-date"), before)
        self.assertEqual(heard, ["clock-show-date"] * 2)
        self.assertTrue(self.noticed(page))

    def test_light_and_dark(self):
        """Grey is paler than usual in both, for controls, colors and cards."""
        for dark in (False, True):
            looks.set_dark(dark)
            QTest.qWait(50)
            for name in ("colors", "notifications", "start"):
                locked.clear()
                page = self.page(name)
                page._look_at_locks()       # forgets rows that were made anew
                held = [c for c, of in page._held.items() if c.isVisible() and c.isEnabled() and any(k in s.keys for s, k in of)]
                self.assertTrue(held, name)
                plain = [c.grab().toImage() for c in held]
                locked.add("all")
                page._look_at_locks()
                QTest.qWait(250)
                for c, was in zip(held, plain):
                    self.assertNotEqual(c.grab().toImage(), was, (name, dark, c))
                if PICTURES:
                    self.win.grab().save(f"{PICTURES}/{name}-{'dark' if dark else 'light'}.png")
                locked.clear()
                page._look_at_locks()
        looks.set_dark(False)

    @unittest.skipUnless(shutil.which("dconf"), "no dconf command")
    def test_a_real_lock(self):
        """The lock of a real dconf database, in a program of its own: this one keeps its settings in memory."""
        d = HOME + "/locked"
        os.makedirs(d + "/keys/locks")
        with open(d + "/keys/one", "w") as f:
            f.write("[org/gnome/desktop/interface]\nclock-show-date=false\n")
        with open(d + "/keys/locks/one", "w") as f:
            f.write("/org/gnome/desktop/interface/clock-show-date\n")
        subprocess.run(["dconf", "compile", d + "/db", d + "/keys"], check=True)
        with open(d + "/profile", "w") as f:
            f.write(f"user-db:user\nfile-db:{d}/db\n")
        code = ("import json\nfrom PyQt5.QtCore import QCoreApplication\na = QCoreApplication([])\nfrom winsettings.system import INTERFACE, G\ns = G(INTERFACE)\n"
                "s.set('clock-show-date', True)\n"
                "print(json.dumps([s.s.props.backend.__gtype__.name, s.get('clock-show-date'), s.locked('clock-show-date'), s.locked('clock-show-seconds'), s.locked('no-such-key')]))")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, cwd=HERE + "/..",
                           env={**os.environ, "GSETTINGS_BACKEND": "dconf", "DCONF_PROFILE": d + "/profile", "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + HOME + "/none"})
        self.assertTrue(r.stdout, r.stderr)
        backend, *said = json.loads(r.stdout.splitlines()[-1])
        if "DConf" not in backend:
            self.skipTest("GLib has no dconf here")
        self.assertEqual(said, [False, True, False, False])


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(HOME, ignore_errors=True)
