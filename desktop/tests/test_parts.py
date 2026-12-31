"""The extras: off until asked for, never on by themselves, and gone without a trace. In a temporary home, with settings in memory."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CODE = """
import json, sys
from gi.repository import Gio
from win11desktop import leftovers, parts
parts.gnome_version = lambda: 46
parts.known_to_gnome = lambda uuid: True
shell = Gio.Settings.new("org.gnome.shell")
OTHER, DOCK, KEYS = "clock-on-lockscreen@x", "lockkeys@vaina.lt", ("enabled-extensions", "disabled-extensions")
shell.set_strv(KEYS[0], [OTHER, DOCK])
clip, lock, accent, bar = map(parts.by_id, ("clipboard", "lock-screen", "accent-color", "taskbar"))
lists = lambda: [shell.get_strv(k) for k in KEYS]
"""


class Extras(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        for part in ("taskbar", "lockscreen"):
            to = f"{self.home.name}/.local/share/gnome-shell/extensions/win11-{part}@azwad.local"
            shutil.copytree(f"{HERE}/../{part}/extension", to)
            subprocess.run(["glib-compile-schemas", to + "/schemas"], check=True)

    def run_it(self, code):
        env = {"HOME": self.home.name, "PATH": os.environ["PATH"], "GSETTINGS_BACKEND": "memory", "XDG_CURRENT_DESKTOP": "GNOME"}
        done = subprocess.run([sys.executable, "-c", CODE + code], cwd=HERE, env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.splitlines()[-1])

    def test_need_the_taskbar(self):
        got = self.run_it("""
before = clip.missing(), clip.is_on(), parts.switch(clip, True)[0]
shell.set_strv(KEYS[0], [leftovers.TASKBAR])
print(json.dumps([before, clip.missing(), [p.is_on() for p in (clip, lock, accent)], parts.switch(clip, True)[0], clip.is_on(), accent.is_on(), clip.off()[0], clip.is_on()]))""")
        self.assertEqual(got, [["Needs the taskbar. Turn that on first", False, False], "", [False] * 3, True, True, False, True, False])

    def test_lock_screen_makes_way_and_gives_back(self):
        got = self.run_it("""
lock.on(); lock.on(); on = lists(), lock.is_on(), bar.is_on(); lock.off()
print(json.dumps([on, lists(), lock.is_on(), "lock_parked" in leftovers.load()]))""")
        other, dock, ours = "clock-on-lockscreen@x", "lockkeys@vaina.lt", "win11-lockscreen@azwad.local"
        self.assertEqual(got, [[[[other, dock, ours], [other]], True, False], [[other, dock], []], False, False])

    def test_after_the_package(self):
        kept = [self.home.name + p for p in ("/.local/share/win11-taskbar/clipboard.json", "/.cache/win11-taskbar/accent-1.css")]
        for path in kept:
            os.makedirs(os.path.dirname(path))
            open(path, "w").close()
        got = self.run_it("""
lock.on(); leftovers.installed = lambda: False; leftovers.main(); print(json.dumps(lists()))""")
        self.assertEqual(got, [["clock-on-lockscreen@x", "lockkeys@vaina.lt"], []])
        self.assertFalse(any(map(os.path.exists, kept)))

    def test_extras_are_not_part_of_everything(self):
        self.assertEqual(self.run_it("print(json.dumps([p.id for p in parts.PARTS if p.extra]))"), ["clipboard", "lock-screen", "accent-color"])


if __name__ == "__main__":
    unittest.main()
