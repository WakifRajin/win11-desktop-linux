"""Search, windows and title bars, text rendering, and the small settings around them, with settings in memory. Nothing is changed."""
import os
import sys
import tempfile
import unittest

HOME = os.path.realpath(tempfile.mkdtemp(prefix="win11-search-test-"))
os.environ.update(HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share", XDG_CACHE_HOME=HOME + "/.cache",
                  QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", LC_ALL="C.UTF-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtCore import QTimer

from settle import settle  # noqa: E402
from winsettings import indexing, keys, system
from winsettings.app import create_app
from winsettings.controls import DropButton, Row, Slider, Switch
from winsettings.system import INTERFACE, WM, G
from winsettings.widgets import FluentDialog, PushButton

errors = []
sys.excepthook = lambda t, v, tb: (errors.append(repr(v)), sys.__excepthook__(t, v, tb))
app = create_app(["settings"])
G(INTERFACE).set("enable-animations", False)

from winsettings.window import SettingsWindow  # noqa: E402

STATUS = """Currently indexed: 362 files, 98 folders
Remaining space on database partition: 6.5 GB (6.17%)
All data miners are idle, indexing complete
13 recorded failures

URI: file:///home/tess/Documents/private.docx
Message: Could not open
"""


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


APPS = HOME + "/.local/share/applications/"
for ident, name in (("org.test.One", "One"), ("org.test.Two", "Two"), ("org.test.Shy", "Shy")):
    put(f"{APPS}{ident}.desktop", f"[Desktop Entry]\nType=Application\nName={name}\nExec=true\nIcon=folder\n")
    put(f"{HOME}/.local/share/gnome-shell/search-providers/{ident}.ini", f"[Shell Search Provider]\nDesktopId={ident}.desktop\nBusName=a.b\nObjectPath=/a\nVersion=2\n"
        + ("DefaultDisabled=true\n" if name == "Shy" else ""))
put(HOME + "/.local/share/gnome-shell/search-providers/gone.ini", "[Shell Search Provider]\nDesktopId=org.test.Gone.desktop\n")
put(HOME + "/.local/share/gnome-shell/search-providers/broken.ini", "nonsense")

system.fakes.update({"tracker3": lambda a: STATUS, "localsearch": lambda a: STATUS})
win = SettingsWindow("home")
win.show()
win.resize(1180, 900)


def go(name):
    system.log.clear()
    win.go("home")
    win.go(name)
    settle(80)
    return win.pages[name]


def row(page, title):
    return next(r for r in page.sheet.findChildren(Row) if r.a.text() == title)


def control(page, title, kind):
    return next(c for c in row(page, title).controls if isinstance(c, kind))


class Search(unittest.TestCase):
    def test_providers(self):
        found = {p.id: p for p in indexing.providers()}
        mine = [i for i in found if i.startswith("org.test")]
        self.assertEqual(sorted(mine), ["org.test.One.desktop", "org.test.Shy.desktop", "org.test.Two.desktop"])
        one, shy = found["org.test.One.desktop"], found["org.test.Shy.desktop"]
        self.assertEqual((indexing.is_on(one), indexing.is_on(shy)), (True, False))
        s = G(indexing.PROVIDERS)
        s.set("disabled", ["org.gone.desktop"])
        indexing.turn(one, False)
        self.assertEqual(s.get("disabled"), ["org.gone.desktop", "org.test.One.desktop"], "others keep their state")
        indexing.turn(one, True)
        indexing.turn(shy, True)
        self.assertEqual((s.get("disabled"), s.get("enabled")), (["org.gone.desktop"], ["org.test.Shy.desktop"]))
        indexing.turn(shy, False)
        self.assertEqual(s.get("enabled"), [])

    def test_order(self):
        three = [p for p in indexing.providers() if p.id.startswith("org.test")]
        s = G(indexing.PROVIDERS)
        s.set("sort-order", ["org.away.desktop"])
        self.assertEqual([p.name for p in indexing.sort(three)], ["One", "Shy", "Two"])
        indexing.move(three, next(p for p in three if p.name == "Two"), -1)
        self.assertEqual([p.name for p in indexing.sort(three)], ["One", "Two", "Shy"])
        self.assertEqual(s.get("sort-order")[-1], "org.away.desktop")
        indexing.move(three, next(p for p in three if p.name == "One"), -1)
        self.assertEqual([p.name for p in indexing.sort(three)], ["One", "Two", "Shy"], "the first cannot go higher")
        s.reset("sort-order")

    def test_page(self):
        page = go("search")
        self.assertIsNotNone(row(page, "Two"))
        control(page, "Two", Switch).click()
        settle(30)
        self.assertIn("org.test.Two.desktop", G(indexing.PROVIDERS).get("disabled"))
        self.assertFalse(control(page, "Two", Switch).isChecked())
        control(page, "Results from apps", Switch).click()
        self.assertTrue(G(indexing.PROVIDERS).get("disable-external"))
        self.assertFalse(page.apps.isEnabled())
        control(page, "Results from apps", Switch).click()

    @unittest.skipUnless(indexing.index(), "no index here")
    def test_folders(self):
        s = indexing.index()
        s.set(indexing.DEEP, ["&DOCUMENTS", "&MUSIC"])      # newer versions search the whole home folder from the start
        page = go("search")
        self.assertEqual(indexing.real("&MUSIC"), HOME + "/Music")
        self.assertIn("already", indexing.add(HOME + "/Music/Old"))
        self.assertEqual(indexing.add("/srv/things/"), "")
        self.assertEqual(s.get(indexing.DEEP)[-1], "/srv/things")
        self.assertEqual(indexing.add(HOME + "/Musicals"), "", "a name that only begins alike is another folder")
        settle(30)
        control(page, "things", PushButton).click()
        settle(30)
        self.assertNotIn("/srv/things", s.get(indexing.DEEP))
        control(page, "Default folders", PushButton).click()
        self.assertNotIn(HOME + "/Musicals", s.get(indexing.DEEP))
        # A folder that was searched without what is in it is not listed twice.
        indexing.add(HOME)
        self.assertNotIn("$HOME", s.get(indexing.FLAT))
        s.reset(indexing.DEEP), s.reset(indexing.FLAT)

    @unittest.skipUnless(indexing.index() and indexing.tool(), "no index here")
    def test_rebuild(self):
        page = go("search")
        self.assertEqual(page.state.b.text(), "Currently indexed: 362 files, 98 folders. Indexing complete")

        def yes():
            d = next((w for w in app.topLevelWidgets() if isinstance(w, FluentDialog) and w.isVisible()), None)
            if d is None or not d.windowHandle() or not d.windowHandle().isExposed():
                return QTimer.singleShot(20, yes)
            next(b for b in d.findChildren(PushButton) if b.text() == "Rebuild").click()
        QTimer.singleShot(0, yes)
        page.again.click()
        settle(60)
        self.assertIn([indexing.tool(), "reset", "--filesystem"], system.log)
        self.assertTrue(page.again.isEnabled())


class Small(unittest.TestCase):
    def test_windows(self):
        page, w = go("multitasking"), G(WM)
        control(page, "Double-click", DropButton).chosen.emit("minimize")
        self.assertEqual(w.get("action-double-click-titlebar"), "minimize")
        lift = row(page, "Bring it to the front when I point at it")
        self.assertFalse(lift.isEnabled())
        control(page, "A window becomes active", DropButton).chosen.emit("sloppy")
        self.assertTrue(lift.isEnabled())
        self.assertFalse(row(page, "Wait before that").isEnabled())
        lift.controls[0].click()
        self.assertTrue(row(page, "Wait before that").isEnabled())
        control(page, "Wait before that", Slider).chosen.emit(700)
        self.assertEqual(w.get("auto-raise-delay"), 700)
        control(page, "Say that an app does not respond", DropButton).chosen.emit(10000)
        self.assertEqual(G(system.MUTTER).get("check-alive-timeout"), 10000)

    @unittest.skipIf(system.taskbar_on(), "the taskbar sets the buttons")
    def test_buttons(self):
        w = G(WM)
        w.set("button-layout", ":minimize,maximize,close")
        page = go("multitasking")
        d = control(page, "Buttons", DropButton)
        for text, kind in (("appmenu:minimize,maximize,close", "all"), ("appmenu:close", "close"), ("close,maximize,minimize:appmenu", "left"), ("icon:minimize,close", "other")):
            w.set("button-layout", text)
            settle(10)
            self.assertEqual(d.value, kind, text)
        d.chosen.emit("close")
        self.assertEqual(w.get("button-layout"), ":close")

    def test_every_choice_is_valid(self):
        """A value that the setting does not know would be refused."""
        from gi.repository import Gio, GLib
        source = Gio.SettingsSchemaSource.get_default()
        for schema, key, values in ((WM, "action-double-click-titlebar", ("toggle-maximize", "toggle-maximize-vertically", "toggle-maximize-horizontally", "minimize", "lower", "menu", "none")),
                                    (WM, "focus-mode", ("click", "sloppy", "mouse")), (WM, "focus-new-windows", ("smart", "strict")),
                                    (INTERFACE, "font-antialiasing", ("rgba", "grayscale", "none")), (INTERFACE, "font-hinting", ("none", "slight", "medium", "full")),
                                    (INTERFACE, "font-rgba-order", ("rgba", "rgb", "bgr", "vrgb", "vbgr"))):
            k = source.lookup(schema, True).get_key(key)
            for v in values:
                self.assertTrue(k.range_check(GLib.Variant("s", v)), (key, v))

    def test_fonts(self):
        page, s = go("fonts"), G(INTERFACE)
        other = "none" if s.get("font-antialiasing") == "grayscale" else "grayscale"       # the default differs between systems
        control(page, "Smooth edges", DropButton).chosen.emit(other)
        self.assertEqual(s.get("font-antialiasing"), other)
        self.assertFalse(row(page, "Order of the colors in a pixel").isEnabled())
        control(page, "Default rendering", PushButton).click()
        self.assertNotEqual(s.get("font-antialiasing"), other)

    def test_title_bar_font(self):
        from winsettings.pages import fonts
        page, w, dialog = go("fonts"), G(WM), fonts.PickDialog
        w.set("titlebar-uses-system-font", True)
        page.families = {"Sans": {"styles": {"Regular": "/x"}, "mono": False}}
        fonts.PickDialog = lambda *a: type("D", (), {"run": lambda self: "Sans"})()
        try:
            page.pick("titlebar-font", "Title bar font", w)
        finally:
            fonts.PickDialog = dialog
        self.assertTrue(w.get("titlebar-font").startswith("Sans "))
        self.assertFalse(w.get("titlebar-uses-system-font"))

    def test_cancelled_password_is_not_called_removed(self):
        page = go("temporary-files")
        settle(300)
        real = system.as_admin, win.ask
        system.as_admin = lambda args, done: done("", system.Failed(""))
        win.ask = lambda *a, **k: True
        try:
            page.sizes = {k: 1000 for k in page.lines}
            page.chosen = lambda: ["crash"]
            page.scan = lambda: None
            page.clean()
            said = page.info.label.text()
            self.assertIn("Skipped", said)
            self.assertNotIn("were removed", said)
        finally:
            system.as_admin, win.ask = real
            del page.chosen, page.scan

    def test_microphone_test_that_ends_early(self):
        page = go("sound")
        if not getattr(page, "known", False):
            self.skipTest("no PipeWire on this computer")
        tools = tempfile.mkdtemp()
        for name in ("pw-record", "pw-play", "paplay"):
            with open(os.path.join(tools, name), "w") as f:
                f.write("#!/bin/sh\nexit 0\n")
            os.chmod(os.path.join(tools, name), 0o755)
        real = os.environ["PATH"], system.DRY
        os.environ["PATH"], system.DRY = tools + ":" + real[0], False
        try:
            page.test_mic()
            settle(1500)
            self.assertTrue(page.probe.isEnabledTo(page.probe_row))        # without a microphone the whole row is off
        finally:
            os.environ["PATH"], system.DRY = real

    def test_storage_sound_power(self):
        h = G("org.gnome.settings-daemon.plugins.housekeeping")
        page = go("storage")
        if h:
            control(page, "Warn when less than this is free", Slider).moved.emit(10)
            self.assertAlmostEqual(h.get("free-percent-notify"), .1)
        control(page, "Make previews", Switch).click()
        self.assertTrue(G("org.gnome.desktop.thumbnailers").get("disable-all"))
        page = go("sound")
        control(page, "System beep", Switch).click()
        self.assertFalse(G(WM).get("audible-bell"))
        go("power")
        go("typing")

    def test_shortcuts(self):
        """Every shortcut that GNOME Settings lists is here too, and none twice."""
        import glob
        import xml.etree.ElementTree as ET
        seen = [(s, k) for _, _, lines in keys.GROUPS for s, k, _ in lines]
        self.assertEqual(len(seen), len(set(seen)))
        names = {k for _, k in seen}
        old = {"panel-main-menu", "switch-panels", "switch-panels-backward", "cycle-panels", "cycle-panels-backward"}       # of GNOME 2, without effect now
        for path in glob.glob("/usr/share/gnome-control-center/keybindings/*.xml"):
            for e in ET.parse(path).getroot().iter("KeyListEntry"):
                if e.get("name"):
                    self.assertIn(e.get("name"), names | old, path)
        go("shortcuts")

    def test_no_errors(self):
        self.assertEqual(errors, [])


if __name__ == "__main__":
    print("platform:", app.platformName(), flush=True)
    result = unittest.main(exit=False).result
    sys.stdout.flush()
    os._exit(not result.wasSuccessful() or bool(errors))
