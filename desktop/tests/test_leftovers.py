"""What the package leaves in a home folder once it is gone. In a temporary home, with a stand-in for systemctl."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


class Picker(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        h = self.home.name
        self.service = h + "/.local/share/dbus-1/services/org.freedesktop.impl.portal.desktop.win11explorer.service"
        self.folder = h + "/.local/share/win11-file-explorer/portals"
        self.drop_in = h + "/.config/systemd/user/xdg-desktop-portal.service.d/win11-file-explorer.conf"
        for path in (self.service, self.folder + "/x", self.drop_in, h + "/bin/x"):
            os.makedirs(os.path.dirname(path))
        os.symlink("/usr/share/xdg-desktop-portal/portals/gnome.portal", self.folder + "/gnome.portal")
        with open(self.folder + "/portals.conf", "w") as f, open(self.drop_in, "w") as g:
            print("[preferred]", file=f)
            print("[Service]", file=g)
        with open(h + "/bin/systemctl", "w") as f:
            f.write(f'#!/bin/sh\necho "$@" >> {h}/said\n')
        os.chmod(h + "/bin/systemctl", 0o755)

    def run_it(self):
        h = self.home.name
        env = {"HOME": h, "PATH": h + "/bin:" + os.environ["PATH"], "GSETTINGS_BACKEND": "memory"}
        subprocess.run([sys.executable, "-c", "from win11desktop import leftovers; leftovers.drop_picker()"], cwd=HERE, env=env, check=True)

    def test_gone_with_the_package(self):
        os.symlink("/usr/share/nowhere.service", self.service)
        self.run_it()
        self.assertFalse(any(os.path.lexists(p) for p in (self.service, self.folder, self.drop_in)))
        with open(self.home.name + "/said") as f:
            self.assertEqual(f.read(), "--user daemon-reload\n--user try-restart xdg-desktop-portal.service\n")

    def test_another_copy_keeps_its_own(self):
        with open(self.service, "w") as f:
            f.write("[D-BUS Service]\n")
        self.run_it()
        self.assertTrue(all(os.path.exists(p) for p in (self.service, self.folder + "/portals.conf", self.drop_in)))


class Settings(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        h = self.home.name
        self.link = h + "/.local/share/gnome-shell/extensions/win11-gestures@azwad.local"
        self.autostart = h + "/.config/autostart/win11-focus-end.desktop"
        self.note = h + "/.local/state/win11-settings/focus.json"
        for path in (self.link, self.autostart, self.note):
            os.makedirs(os.path.dirname(path))
        for path, text in ((self.autostart, "[Desktop Entry]\n"), (self.note, '{"before": true, "token": "1", "ends": 5}')):
            with open(path, "w") as f:
                f.write(text)

    def run_it(self):
        code = ("from win11desktop import leftovers as l; s, b = l.settings('org.gnome.shell'), l.settings('org.gnome.desktop.notifications')\n"
                "s and s.set_strv('enabled-extensions', ['other', l.GESTURES.name]); b.set_boolean('show-banners', False)\n"
                "l.settings = {'org.gnome.shell': s, 'org.gnome.desktop.notifications': b}.get\n"
                "l.drop_gestures(); l.drop_focus(); print(s.get_strv('enabled-extensions') if s else None, b.get_boolean('show-banners'))")
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
        env.update(HOME=self.home.name, GSETTINGS_BACKEND="memory")
        return subprocess.run([sys.executable, "-c", code], cwd=HERE, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def test_gone_with_the_package(self):
        os.symlink("/usr/share/nowhere", self.link)
        said = self.run_it()
        self.assertTrue(said.endswith("True"), said)
        self.assertNotIn("gestures", said)
        self.assertFalse(any(os.path.lexists(p) for p in (self.link, self.autostart, self.note)))

    def test_gestures_of_another_copy_stay(self):
        os.symlink(HERE, self.link)
        self.assertIn("gestures", self.run_it())
        self.assertTrue(os.path.exists(self.link))


if __name__ == "__main__":
    unittest.main()
