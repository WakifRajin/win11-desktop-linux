"""The Open and Save windows of other programs. Everything happens in a temporary home, off screen."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BASE = tempfile.mkdtemp(prefix="win11-pick-")
if os.environ.get("PICK_BUS") != "1":       # a session bus of its own
    os.environ.update(HOME=BASE, XDG_CONFIG_HOME=BASE + "/.config", XDG_DATA_HOME=BASE + "/.local/share", XDG_RUNTIME_DIR=BASE + "/run",
                      QT_QPA_PLATFORM="offscreen", PICK_BUS="1", PICK_BASE=BASE, GSETTINGS_BACKEND="memory", XDG_CURRENT_DESKTOP="ubuntu:GNOME", GIO_USE_VFS="local")
    os.makedirs(BASE + "/run", 0o700)
    code = subprocess.run(["dbus-run-session", "--", sys.executable, *sys.argv]).returncode
    try:
        shutil.rmtree(BASE, ignore_errors=True)
    except OSError:         # the mount of the document portal is just closing
        pass
    sys.exit(code)
shutil.rmtree(BASE)
BASE = os.environ["PICK_BASE"]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), ".."))

from gi.repository import Gio, GLib  # noqa: E402
from PyQt5 import sip  # noqa: E402
from PyQt5.QtCore import QEvent, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from explorer import defaults, picker, portal  # noqa: E402
from explorer.app import create_app  # noqa: E402
from explorer.settings import S  # noqa: E402

app = create_app(["test"])
HERE = BASE + "/files"
PNG, ALL = ["Pictures", [[0, "*.png"], [0, "*.[jJ][pP][gG]"]]], ["All files", [[0, "*"]]]


def fresh():
    shutil.rmtree(HERE, ignore_errors=True)
    os.makedirs(HERE + "/Folder/Inside")
    for n in ("a.png", "b.JPG", "c.txt"):
        open(f"{HERE}/{n}", "w").close()


PORTALS = "/usr/libexec/xdg-desktop-portal", "/usr/lib/xdg-desktop-portal"


class Window(unittest.TestCase):
    def setUp(self):
        fresh()
        self.said, self.real = [], picker.message
        picker.message = lambda _w, title, text, *a, **k: (self.said.append(text), self.reply)[1]
        self.reply, self.open = None, []

    def tearDown(self):
        picker.message = self.real
        for w in self.open:         # each is a program of its own outside of here: none may be left for the next
            if not sip.isdeleted(w):        # one that gave an answer is gone already
                w.close()
        self.w = None
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()

    def window(self, **ask):
        self.w = w = picker.PickerWindow({"folder": HERE, **ask})
        self.open.append(w)
        w.show()
        self.until(lambda: not w.tab.loading and w.view.flat)
        QTest.qWait(30)
        return w

    @staticmethod
    def until(test, ms=5000):
        while not test() and ms > 0:
            QTest.qWait(20)
            ms -= 20
        return test()

    def names(self):
        return sorted(e.name for e in self.w.view.flat)

    def pick(self, *names):
        self.w.view.select_paths([f"{HERE}/{n}" for n in names])

    def paths(self):
        return [p.replace(HERE + "/", "") for p in self.w.answer["paths"]] if self.w.answer else None

    def test_only_fitting_files_and_all_folders(self):
        w = self.window(filters=[PNG, ALL])
        self.assertEqual(self.names(), ["Folder", "a.png", "b.JPG"])
        w._kind_chosen(w.kinds[1])
        self.assertTrue(self.until(lambda: len(w.view.flat) == 4))
        self.pick("c.txt")
        w.accept()
        self.assertEqual((self.paths(), w.answer["filter"]), (["c.txt"], 1))

    def test_types(self):
        self.window(filters=[["Images", [[1, "image/*"]]]])
        self.assertEqual(self.names(), ["Folder", "a.png", "b.JPG"])

    def test_the_kind_asked_for_is_chosen(self):
        self.assertEqual(self.window(filters=[PNG, ALL], filter=ALL).kind.name, "All files")

    def test_one_or_several(self):
        w = self.window()
        w.view.select_all()
        self.assertEqual(len(w.selected()), 1)
        w.close()
        w = self.window(multiple=True)
        self.pick("a.png", "c.txt")
        self.assertEqual(w.name.text(), '"a.png" "c.txt"')
        w.accept()
        self.assertEqual(self.paths(), ["a.png", "c.txt"])

    def test_a_folder_is_entered(self):
        w = self.window()
        self.assertFalse(w.b_ok.isEnabled())
        self.pick("Folder")
        self.assertTrue(w.b_ok.isEnabled())
        w.accept()
        self.assertEqual((w.tab.loc, w.answer), (HERE + "/Folder", None))

    def test_typed_names(self):
        w = self.window()
        w.name.setFocus()
        QTest.keyClicks(w.name, "nothing.txt")
        QTest.keyClick(w.name, Qt.Key_Return)
        self.assertIsNone(w.answer)
        self.assertIn("File not found", self.said[0])
        w.name.setText(HERE + "/Folder")
        w._edited("")
        w.accept()
        self.assertEqual(w.tab.loc, HERE + "/Folder")
        w.name.setText("../c.txt")
        w._edited("")
        w.accept()
        self.assertEqual(self.paths(), ["c.txt"])

    def test_save(self):
        w = self.window(mode="save", name="new", filters=[PNG, ALL])
        self.assertEqual(w.name.selectedText(), "new")
        w.accept()
        self.assertEqual(self.paths(), ["new.png"])

    def test_save_keeps_another_ending(self):
        self.window(mode="save", name="new.jpg", filters=[PNG]).accept()
        self.assertEqual(self.paths(), ["new.jpg"])

    def test_save_over_a_file_asks(self):
        w = self.window(mode="save", name="c.txt")
        w.accept()
        self.assertIsNone(w.answer)
        self.assertIn("already exists", self.said[0])
        self.reply = True
        w.accept()
        self.assertEqual(self.paths(), ["c.txt"])

    def test_save_where_it_is_not_allowed(self):
        os.chmod(HERE + "/Folder", 0o500)
        w = self.window(mode="save", name="x.txt")
        w.go(HERE + "/Folder")
        w.name.setText("x.txt")
        w.accept()
        os.chmod(HERE + "/Folder", 0o700)
        self.assertIsNone(w.answer)
        self.assertIn("permission", self.said[0])

    def test_another_type_changes_the_ending(self):
        w = self.window(mode="save", name="page.html", filters=[["Page", [[0, "*.html"]]], ["Text", [[0, "*.txt"]]]])
        w._kind_chosen(w.kinds[1])
        self.assertEqual(w.name.text(), "page.txt")

    def test_folders(self):
        w = self.window(mode="folder")
        self.assertEqual((self.names(), w.name.text()), (["Folder"], "files"))
        w.accept()
        self.assertEqual(w.answer["paths"], [HERE])
        w = self.window(mode="folder")
        self.pick("Folder")
        w.accept()
        self.assertEqual(self.paths(), ["Folder"])

    def test_several_files_into_a_folder(self):
        self.window(mode="files", files=["c.txt", "d.txt", "d.txt"]).accept()
        self.assertEqual(self.paths(), ["c (2).txt", "d.txt", "d (2).txt"])

    def test_choices_and_memory(self):
        w = self.window(app="some.app", choices=[["e", "Encoding", [["u", "UTF-8"], ["l", "Latin"]], "l"], ["r", "Read only", [], "true"]])
        self.pick("a.png")
        w.accept()
        self.assertEqual(w.answer["choices"], {"e": "l", "r": "true"})
        self.assertEqual(S["picked_in"]["some.app"], HERE)
        self.assertEqual(picker.PickerWindow({"app": "some.app"}).tab.loc, HERE)

    def test_escape_cancels_and_the_explorer_keeps_its_size(self):
        S["geometry"] = [1000, 700]
        w = self.window()
        w.resize(800, 600)
        QTest.keyClick(w, Qt.Key_Escape)
        self.assertFalse(w.isVisible())
        self.assertEqual((w.answer, S["geometry"]), (None, [1000, 700]))
        self.assertIsNotNone(S["picker_geometry"])


FAKE = "org.freedesktop.impl.portal.desktop.fake"


class Results(unittest.TestCase):
    def test_a_chosen_folder_may_be_written_to(self):
        for options in ({}, {"directory": True}):
            ask = portal.to_ask("OpenFile", "app", "", "Title", options)
            self.assertTrue(portal.to_results(ask, {"paths": ["/tmp"], "filter": -1, "choices": {}})["writable"].get_boolean())


class Bus(unittest.TestCase):
    """With the service, a stand-in for the desktop's own window, and the portal itself."""

    def setUp(self):
        fresh()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)

    def wait(self, test, ms=15000):
        loop = GLib.MainContext.default()
        end = GLib.get_monotonic_time() + ms * 1000
        while not test() and GLib.get_monotonic_time() < end:
            loop.iteration(False)
            GLib.usleep(3000)
        return test()

    def owned(self, name):
        return self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (name,)), None, 0, 2000).unpack()[0]

    def service(self, tool):
        """The service with a picker of the test's: a program that gets the request."""
        root = tempfile.mkdtemp(dir=BASE)
        shutil.copytree(os.path.join(os.path.dirname(portal.LAUNCHER), "explorer"), root + "/explorer")
        with open(root + "/file-explorer", "w") as f:
            f.write(tool)
        os.makedirs(os.path.dirname(defaults.service_path()), exist_ok=True)
        with open(defaults.service_path(), "w") as f:
            f.write("win11-file-explorer --service")
        p = subprocess.Popen([sys.executable, "-c", "from explorer import service, portal; portal.set_up = lambda: False; "
                              f"portal.backends = lambda: ['{FAKE}']; service.main()"], cwd=root)
        self.addCleanup(lambda: (p.terminate(), p.wait()))
        self.assertTrue(self.wait(lambda: self.owned(portal.NAME)))

    def ask(self, method="OpenFile", options=None, handle="/org/freedesktop/portal/desktop/request/1/t"):
        out = []
        self.bus.call(portal.NAME, portal.PATH, portal.CHOOSER, method, GLib.Variant("(osssa{sv})", (handle, "app", "", "Title", options or {})), None, 0, 20000, None,
                      lambda b, r: out.append(b.call_finish(r).unpack()))
        return out

    def test_answer(self):
        self.service("import json, sys\na = json.load(sys.stdin)\nassert a['mode'] == 'open' and a['folder'] == '/usr' and a['multiple']\n"
                     "print(json.dumps({'paths': ['/tmp/ä b'], 'choices': {'e': 'u'}, 'filter': 0}))")
        kinds = [("Text", [(0, "*.txt")])]
        out = self.ask(options={"multiple": GLib.Variant("b", True), "current_folder": GLib.Variant("ay", b"/usr\0"), "filters": GLib.Variant("a(sa(us))", kinds),
                                "choices": GLib.Variant("a(ssa(ss)s)", [("e", "E", [("u", "U")], "u")])})
        self.assertTrue(self.wait(lambda: out))
        self.assertEqual(out[0], (0, {"uris": ["file:///tmp/%C3%A4%20b"], "choices": [("e", "u")], "current_filter": kinds[0], "writable": True}))

    def test_cancelled(self):
        self.service("print('{\"cancelled\": true}')")
        out = self.ask()
        self.assertTrue(self.wait(lambda: out))
        self.assertEqual(out[0], (1, {}))

    def test_closed_by_the_program(self):
        self.service("import time\ntime.sleep(30)")
        handle = "/org/freedesktop/portal/desktop/request/1/c"
        out = self.ask(handle=handle)
        self.wait(lambda: False, 700)
        self.bus.call_sync(portal.NAME, handle, portal.REQUEST, "Close", None, None, 0, 5000)
        self.assertTrue(self.wait(lambda: out, 5000))
        self.assertEqual(out[0], (2, {}))

    def test_the_desktops_own_one_when_ours_breaks(self):
        self.service("raise SystemExit('broken')")
        iface = Gio.DBusNodeInfo.new_for_xml(portal.XML).interfaces[0]
        n = self.bus.register_object("/org/freedesktop/portal/desktop", iface, lambda *a: a[-1].return_value(GLib.Variant("(ua{sv})", (0, {"uris": GLib.Variant("as", ["file:///other"])}))), None, None)
        owner = Gio.bus_own_name_on_connection(self.bus, FAKE, 0, None, None)
        self.addCleanup(lambda: (self.bus.unregister_object(n), Gio.bus_unown_name(owner)))
        self.wait(lambda: self.owned(FAKE))
        out = self.ask()
        self.assertTrue(self.wait(lambda: out))
        self.assertEqual(out[0], (0, {"uris": ["file:///other"]}))

    def test_none_at_all(self):
        self.service("raise SystemExit('broken')")
        out = self.ask()
        self.assertTrue(self.wait(lambda: out))
        self.assertEqual(out[0], (2, {}))


@unittest.skipUnless(portal.entries(), "no xdg-desktop-portal here")
class SetUp(unittest.TestCase):
    def tearDown(self):
        portal.take_down()

    def test_on_and_off(self):
        self.assertTrue(portal.set_up())
        self.assertFalse(portal.set_up())       # nothing to do the second time
        have = os.listdir(portal.folder())
        self.assertTrue({portal.SHORT + ".portal", *portal.entries()} <= set(have))
        for name in portal.preferences():
            with open(os.path.join(portal.folder(), name)) as f:
                self.assertIn(portal.CHOOSER + f"={portal.SHORT};", f.read())
        self.assertTrue(portal.take_down())
        self.assertFalse(os.path.exists(portal.folder()) or os.path.exists(os.path.dirname(portal.drop_in())))
        self.assertFalse(portal.take_down())

    def test_the_users_own_choice_stays_the_second(self):
        place = os.path.join(os.environ["XDG_CONFIG_HOME"], "xdg-desktop-portal")
        os.makedirs(place)
        self.addCleanup(shutil.rmtree, place)
        with open(place + "/portals.conf", "w") as f:
            f.write(f"[preferred]\ndefault=gtk\n{portal.CHOOSER}=kde\norg.freedesktop.impl.portal.Secret=x;\n")
        portal.set_up()
        with open(portal.folder() + "/portals.conf") as f:
            self.assertEqual(f.read(), f"[preferred]\ndefault=gtk\n{portal.CHOOSER}={portal.SHORT};kde;\norg.freedesktop.impl.portal.Secret=x;\n")

    def test_the_portal_itself(self):
        """Real xdg-desktop-portal: ours is used, and without ours it takes the next."""
        portal.set_up()
        env = {**os.environ, "XDG_DESKTOP_PORTAL_DIR": portal.folder(), "G_MESSAGES_DEBUG": "all"}
        ours = portal.folder() + f"/{portal.SHORT}.portal"

        def chosen():
            with tempfile.TemporaryFile("w+", dir=BASE) as log:
                p = subprocess.Popen([next(p for p in PORTALS if os.path.exists(p)), "-r", "-v"], env=env, stdout=log, stderr=log)
                text = ""
                for _ in range(100):
                    GLib.usleep(80000)
                    log.seek(0)
                    text = log.read()
                    if ".portal for " + portal.CHOOSER in text:
                        break
                p.terminate()
                p.wait()
            lines = [li for li in text.splitlines() if "FileChooser" in li]
            return next((li for li in lines if li.lower().find("using ") >= 0), ""), "\n".join(lines) or text[-1500:]

        used, said = chosen()
        self.assertIn(portal.SHORT, used, said)
        for _ in range(5):      # the first run may have started File Explorer, which mends the link when it is there
            os.path.lexists(ours) and os.unlink(ours)
            os.symlink("/nowhere", ours)
            used, said = chosen()
            if portal.SHORT not in used:
                break
        self.assertNotIn(portal.SHORT, used, said)


if __name__ == "__main__":
    unittest.main()
