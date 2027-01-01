#!/usr/bin/python3
"""The report for issues on GitHub. In a temporary home, with settings in memory and a made-up GNOME."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1]
TASKBAR, LOCK = "win11-taskbar@azwad.local", "win11-lockscreen@azwad.local"
# What GNOME answers over D-Bus. The names beside the displays must not be told.
CODE = """
import os, sys
from types import SimpleNamespace
os.uname = lambda: SimpleNamespace(nodename="secrethost.lan")
from gi.repository import Gio, GLib
from win11desktop import doctor, leftovers, parts
parts.gnome_release = lambda: "46.2"
STATES = {leftovers.TASKBAR: {"state": 1.0}, "broken@x": {"state": 3.0}, "dock-of-session@x": {"state": 1.0}}
MODE = ("1920x1080@60", 1920, 1080, 59.94, 1.0, [1.0], {"is-current": True})
SCREEN = ("DP-1", "SECRETMAKER", "SECRETMODEL", "SECRETSERIAL")
def ask(service, path, method, interface=None):
    return ([STATES] if method == "ListExtensions" else
            (1, [(SCREEN, [MODE], {})], [(0, 0, 1.25, 0, True, [SCREEN], {})], {}))
doctor.ask = ask
shell = Gio.Settings.new("org.gnome.shell")
on = lambda *uuids: shell.set_strv("enabled-extensions", uuids)
off = lambda *uuids: shell.set_strv("disabled-extensions", uuids)
# A setting in memory is only seen by the object it was set in.
bar = parts.own_settings(leftovers.TASKBAR, "org.gnome.shell.extensions.win11-taskbar")
parts.own_settings = lambda uuid, schema: bar
parts.known_to_gnome = lambda uuid: True
"""


class Report(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "secretname"
        for folder, uuid in (("taskbar", TASKBAR), ("lockscreen", LOCK)):
            to = self.home / ".local/share/gnome-shell/extensions" / uuid
            shutil.copytree(DESKTOP.parent / folder / "extension", to)
            subprocess.run(["glib-compile-schemas", to / "schemas"], check=True)
        self.without = Path(tmp.name) / "without"

    def run_it(self, *args, **more):
        env = {"HOME": str(self.home), "USER": "secretname", "LOGNAME": "secretname", "PATH": os.environ["PATH"], "GSETTINGS_BACKEND": "memory",
               "XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland", "PYTHONDONTWRITEBYTECODE": "1",
               "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nowhere", **more}
        done = subprocess.run([sys.executable, *args], cwd=DESKTOP, env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("secret", done.stdout.lower())
        self.assertNotIn(str(self.home), done.stdout)
        return done.stdout

    def report(self, code="", **more):
        return self.run_it("-c", CODE + code + "\ndoctor.main()", **more)

    def missing(self, *modules):
        """As if these were not installed."""
        for module in modules:
            (self.without / module).mkdir(parents=True)
            (self.without / module / "__init__.py").write_text(f"raise ModuleNotFoundError({module!r})")
        return {"PYTHONPATH": str(self.without)}

    def test_all_is_well(self):
        before = sorted(p for p in self.home.rglob("*"))
        text = self.report("on(leftovers.TASKBAR, 'mine@secretname.local', 'for-secrethost@x')")
        self.assertTrue(text.endswith("\nNothing looks wrong.\n"), text)
        for line in ("GNOME 46.2 (Supported)", "1920 x 1080, 60 Hz, 125%, main", "  mine@....local (not installed)", "  dock-of-session@x\n"):
            self.assertIn(line, text)
        self.assertEqual(text.count("matches this version"), 2)
        self.assertRegex(text, r"\nTaskbar: +on\n")
        self.assertEqual(sorted(p for p in self.home.rglob("*")), before)       # it only reads

    def test_another_copy_of_the_taskbar(self):
        (self.home / f".local/share/gnome-shell/extensions/{TASKBAR}/extension.js").write_text("// older")
        text = self.report("on(leftovers.TASKBAR)")
        self.assertRegex(text, r"Taskbar extension: +differs from this version")
        self.assertIn("- Taskbar: GNOME runs another copy", text)

    def test_paused_extensions(self):
        more = "bar.set_strv('parked', ['dash-to-dock@micxgx.gmail.com', 'dock@secretname']); off(*bar.get_strv('parked'));"
        text = self.report(more + "on(leftovers.TASKBAR)")
        self.assertIn("Paused by us:\n  dash-to-dock@micxgx.gmail.com\n  dock@...\n", text)
        self.assertIn("Nothing looks wrong.", text)
        self.assertIn("Run: win11-desktop off taskbar", self.report(more))

    def test_what_looks_wrong(self):
        text = self.report("on(leftovers.TASKBAR, 'broken@x', 'kiwi@kemma'); shell.set_boolean('disable-user-extensions', True)")
        for part in ("  broken@x (error)", "in its way: kiwi@kemma.", "switched all extensions off"):
            self.assertIn(part, text)
        self.assertIn("on, but not running", self.report("on(leftovers.TASKBAR); STATES[leftovers.TASKBAR]['state'] = 2.0"))
        self.assertIn("could not start", self.report("on(leftovers.TASKBAR); STATES[leftovers.TASKBAR]['state'] = 3.0"))

    def test_gets_to_its_end(self):
        text = self.report("def broken(): raise RuntimeError('/home/secretname')\nparts.computer = broken")
        self.assertRegex(text, r"Computer: +could not be looked at \(RuntimeError\)")
        self.assertIn("Other extensions that are on:", text)

    def test_the_command_without_gnome_and_pyqt5(self):
        text = self.run_it("win11-desktop", "doctor", XDG_CURRENT_DESKTOP="KDE", **self.missing("PyQt5"))
        for part in ("Displays: +unknown", "PyQt5 Svg: +not found", "- PyQt5 is missing", "- Desktop: The taskbar needs GNOME", "PyGObject: +found\n"):
            self.assertRegex(text, part)

    def test_the_command_without_pygobject(self):
        text = self.run_it("win11-desktop", "doctor", **self.missing("gi"))
        self.assertRegex(text, r"Windows 11 Desktop: +\d+\.\d+")
        self.assertRegex(text, r"Session: +wayland")
        self.assertIn("- PyGObject is missing", text)


if __name__ == "__main__":
    unittest.main()
