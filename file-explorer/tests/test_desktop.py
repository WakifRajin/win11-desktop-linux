"""The desktop icons: where they go, what one can do with them, and switching them on and off. Offscreen, in a temporary home."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HOME = tempfile.mkdtemp(prefix="explorer-desktop-", dir=os.environ.get("EXPLORER_TEST_DIR"))
os.environ.update(HOME=HOME, XDG_DATA_HOME=HOME + "/.data", XDG_CONFIG_HOME=HOME + "/.config", XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME + "/.run",
                  QT_QPA_PLATFORM="offscreen", GSETTINGS_BACKEND="keyfile", DBUS_SESSION_BUS_ADDRESS="unix:path=" + HOME + "/.run/none")
for name in ("DISPLAY", "WAYLAND_DISPLAY"):
    os.environ.pop(name, None)
for d in ("Documents", "Desktop", ".config", ".data", ".run"):
    os.makedirs(os.path.join(HOME, d), 0o700)
with open(HOME + "/.config/user-dirs.dirs", "w") as f:
    f.write('XDG_DOCUMENTS_DIR="$HOME/Documents"\nXDG_DESKTOP_DIR="$HOME/Desktop"\n')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import QEventLoop, QMimeData, QPoint, Qt, QUrl  # noqa: E402
from PyQt5.QtGui import QDragMoveEvent, QDropEvent, QPixmap  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402
from gi.repository import Gio  # noqa: E402

from explorer import desktopgrid as grid  # noqa: E402
from explorer import desktopmode as mode  # noqa: E402
from explorer import ops  # noqa: E402
from explorer.app import create_app  # noqa: E402

app = create_app(["test"])
from explorer import desktop, launch, shortcuts  # noqa: E402
from explorer.jobs import Clip  # noqa: E402
from explorer.settings import CONFIG, S, Settings  # noqa: E402
from explorer.widgets import FluentDialog, PushButton  # noqa: E402

errors, DESK = [], HOME + "/Desktop"
sys.excepthook = lambda *a: (errors.append(a[1]), sys.__excepthook__(*a))


def until(test, ms=4000):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents(QEventLoop.AllEvents, 10)
        if test():
            return True
        time.sleep(.003)
    return False


def write(path, text="x"):
    with open(path, "w") as f:
        f.write(text)
    return path


class Grid(unittest.TestCase):
    G = [("A", 3, 2), ("B", 2, 2)]

    def test_fills_columns_first_then_the_next_display(self):
        got = grid.arrange(list("abcdefgh"), {}, self.G)
        self.assertEqual([got[i] for i in "abcg"], [("A", 0, 0), ("A", 0, 1), ("A", 1, 0), ("B", 0, 0)])

    def test_keeps_chosen_places_and_never_shares_a_cell(self):
        got = grid.arrange(list("abc"), {"b": ("A", 0, 0), "c": ("A", 0, 0)}, self.G)
        self.assertEqual(got, {"b": ("A", 0, 0), "a": ("A", 0, 1), "c": ("A", 1, 0)})

    def test_a_place_that_is_gone(self):
        got = grid.arrange(["a", "b"], {"a": ("C", 0, 0), "b": ("A", 9, 9)}, self.G)
        self.assertEqual(sorted(got.values()), [("A", 0, 0), ("A", 0, 1)])

    def test_more_icons_than_cells(self):
        self.assertEqual(len(grid.arrange(list(range(50)), {}, self.G)), 50)

    def test_auto_arrange_closes_gaps(self):
        got = grid.arrange(list("abc"), {"a": ("A", 2, 1), "b": ("A", 0, 1), "c": ("B", 1, 1)}, self.G, auto=True)
        self.assertEqual(got, {"b": ("A", 0, 0), "a": ("A", 0, 1), "c": ("B", 0, 0)})

    def test_free_placement(self):
        self.assertEqual(grid.arrange(["a"], {"a": ("A", .5, .25)}, self.G, aligned=False)["a"], ("A", .5, .25))
        self.assertEqual(grid.arrange(["a"], {"a": ("A", .6, .25)}, self.G)["a"], ("A", 1, 0))

    def test_nearest_free_and_arrows(self):
        self.assertEqual(grid.nearest_free(("A", .1, .1), {("A", 0, 0)}, self.G), ("A", 0, 1))
        at = {"a": ("A", 0, 0), "b": ("A", 0, 3), "c": ("A", 2, 1)}
        self.assertEqual(grid.neighbour(at, "a", 0, 1), "b")
        self.assertEqual(grid.neighbour(at, "a", 1, 0), "c")
        self.assertEqual(grid.neighbour(at, "a", -1, 0), "a")


class Desktop(unittest.TestCase):
    def setUp(self):
        errors.clear()
        shutil.rmtree(DESK)
        os.mkdir(DESK)
        for n in ("a.txt", "b.txt", "c.txt"):
            write(f"{DESK}/{n}", n)
        os.mkdir(DESK + "/folder")
        if os.path.exists(desktop.CONFIG):
            os.remove(desktop.CONFIG)
        ops.Undo.undo.clear()
        ops.Undo.redo.clear()
        self.d = desktop.Desk()
        self.d.appear()
        self.p = self.d.panes[0]
        app.setActiveWindow(self.p)
        self.p.setFocus()
        self.assertTrue(until(lambda: len(self.d.flat) == 5))

    def tearDown(self):
        d = self.d
        d.end_edit()
        for w in app.topLevelWidgets():
            if isinstance(w, FluentDialog) and w.isVisible():
                w.finish(None)
        d.prefs.save()
        d.leaving = True
        for m in d.watchers + d.bins:
            m.cancel()
        for t in (d.later, d.settle, d.repaint_soon, d.rename_timer, d.prefs.timer):
            t.stop()
        S.changed.disconnect(d._setting)
        Clip.changed.disconnect(d._clip)
        for p in d.panes:
            p.hide()
            p.deleteLater()
        d.panes, d.token = [], -1        # what still changes later is no concern of this one
        d.pool.waitForDone()
        until(lambda: False, 30)
        self.assertEqual(errors, [])

    def id(self, name):
        return f"{DESK}/{name}"

    def centre(self, name):
        return self.p.plate(self.id(name) if name != "trash:" else name).center()

    def click(self, name, mods=Qt.NoModifier):
        QTest.mouseClick(self.p, Qt.LeftButton, mods, self.centre(name) - QPoint(0, 20))

    def names(self):
        return sorted(os.path.basename(i) for i in self.d.sel)

    def drop(self, paths, pos, mods=Qt.NoModifier):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(p) for p in paths])
        acts = Qt.CopyAction | Qt.MoveAction | Qt.LinkAction
        self.p.dragMoveEvent(QDragMoveEvent(pos, acts, data, Qt.LeftButton, mods))
        self.p.dropEvent(QDropEvent(pos, acts, data, Qt.LeftButton, mods))

    def test_first_showing(self):
        at = self.d.at
        self.assertEqual([at[i][1:] for i in ("trash:", self.id("folder"), self.id("a.txt"))], [(0, 0), (0, 1), (0, 2)])
        self.assertFalse(self.p.grab().isNull())

    def test_changes_appear_and_places_stay(self):
        where = self.d.at[self.id("c.txt")]
        os.remove(self.id("a.txt"))
        write(self.id("new.txt"))
        self.assertTrue(until(lambda: self.id("new.txt") in self.d.index and self.id("a.txt") not in self.d.index))
        self.assertEqual(self.d.at[self.id("c.txt")], where)
        self.assertEqual(self.d.at[self.id("new.txt")][1:], (0, 2))
        os.rename(self.id("c.txt"), self.id("moved.txt"))
        self.assertTrue(until(lambda: self.id("moved.txt") in self.d.index))
        self.assertEqual(self.d.at[self.id("moved.txt")], where)

    def test_selecting(self):
        self.click("a.txt")
        self.click("c.txt", Qt.ControlModifier)
        self.assertEqual(self.names(), ["a.txt", "c.txt"])
        self.click("a.txt")
        self.click("c.txt", Qt.ShiftModifier)
        self.assertEqual(self.names(), ["a.txt", "b.txt", "c.txt"])
        far = QPoint(600, 400)
        QTest.mouseClick(self.p, Qt.LeftButton, Qt.NoModifier, far)
        self.assertEqual(self.names(), [])
        QTest.mousePress(self.p, Qt.LeftButton, Qt.NoModifier, far)
        for to in (far - QPoint(50, 50), self.centre("b.txt")):
            ev = desktop.QApplication.instance()
            from PyQt5.QtGui import QMouseEvent
            ev.sendEvent(self.p, QMouseEvent(QMouseEvent.MouseMove, to, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        self.assertIn("b.txt", self.names())
        self.assertNotIn("trash:", self.d.sel)
        QTest.mouseRelease(self.p, Qt.LeftButton, Qt.NoModifier, self.centre("b.txt"))
        self.assertIsNone(self.p.band)

    def test_keyboard(self):
        self.click("a.txt")
        QTest.keyClick(self.p, Qt.Key_Down)
        self.assertEqual(self.names(), ["b.txt"])
        QTest.keyClick(self.p, Qt.Key_Down, Qt.ShiftModifier)
        self.assertEqual(self.names(), ["b.txt", "c.txt"])
        QTest.keyClick(self.p, Qt.Key_Home)
        self.assertEqual(self.d.sel, {"trash:"})
        QTest.keyClicks(self.p, "fo")
        self.assertEqual(self.names(), ["folder"])
        QTest.keyClick(self.p, Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(len(self.d.sel), 5)
        QTest.keyClick(self.p, Qt.Key_Escape)
        self.assertEqual(self.d.sel, set())

    def test_rename_in_place(self):
        where = self.d.at[self.id("b.txt")]
        self.click("b.txt")
        QTest.keyClick(self.p, Qt.Key_F2)
        ed = self.d.editor
        self.assertEqual(ed.textCursor().selectedText(), "b")
        QTest.keyClicks(ed, "zed")
        QTest.keyClick(ed, Qt.Key_Return)
        self.assertTrue(until(lambda: self.id("zed.txt") in self.d.index))
        self.assertEqual(self.d.at[self.id("zed.txt")], where)
        QTest.keyClick(self.p, Qt.Key_Z, Qt.ControlModifier)
        self.assertTrue(until(lambda: self.id("b.txt") in self.d.index))
        self.assertEqual(self.d.at[self.id("b.txt")], where)

    def test_escape_leaves_the_name(self):
        self.click("b.txt")
        QTest.keyClick(self.p, Qt.Key_F2)
        QTest.keyClicks(self.d.editor, "zed")
        QTest.keyClick(self.d.editor, Qt.Key_Escape)
        self.assertIsNone(self.d.editor)
        self.assertTrue(os.path.exists(self.id("b.txt")))

    def test_delete_and_undo(self):
        self.click("b.txt")
        QTest.keyClick(self.p, Qt.Key_Delete)
        self.assertTrue(until(lambda: self.id("b.txt") not in self.d.index))
        self.assertTrue(until(lambda: self.d.flat[0].icon == "bin_full"))
        QTest.keyClick(self.p, Qt.Key_Z, Qt.ControlModifier)
        self.assertTrue(until(lambda: self.id("b.txt") in self.d.index))
        self.assertTrue(until(lambda: self.d.flat[0].icon == "bin_empty"))

    def test_copy_and_paste(self):
        self.click("a.txt")
        QTest.keyClick(self.p, Qt.Key_C, Qt.ControlModifier)
        QTest.keyClick(self.p, Qt.Key_V, Qt.ControlModifier)
        self.assertTrue(until(lambda: len(self.d.flat) == 6))

    def test_moving_icons_is_remembered(self):
        a = self.id("a.txt")
        self.d.move_icons([(a, (self.p.name, 4.3, 2.2))])
        self.assertEqual(self.d.at[a][1:], (4, 2))
        self.d.move_icons([(self.id("b.txt"), (self.p.name, 4, 2))])
        self.assertNotEqual(self.d.at[self.id("b.txt")], self.d.at[a])
        self.d.prefs.save()
        again = desktop.Prefs()
        self.assertEqual(again.places(self.d.layout_key)[a][1:], (4, 2))

    def test_drop_on_folder_desktop_and_bin(self):
        doc = write(HOME + "/Documents/from outside.txt")
        self.drop([doc], self.centre("folder"))
        self.assertTrue(until(lambda: os.path.exists(DESK + "/folder/from outside.txt")))
        self.assertFalse(os.path.exists(doc))
        doc = write(HOME + "/Documents/second.txt")
        s = self.d.cell
        self.drop([doc], self.p.origin + QPoint(s.width() * 5 + s.width() // 2, s.height() * 2 + s.height() // 2), Qt.ControlModifier)
        self.assertTrue(until(lambda: self.id("second.txt") in self.d.index))
        self.assertTrue(os.path.exists(doc))
        self.assertEqual(self.d.at[self.id("second.txt")][1:], (5, 2))
        self.drop([self.id("c.txt")], self.centre("trash:"))
        self.assertTrue(until(lambda: self.id("c.txt") not in self.d.index))
        ops.Undo.undo.clear()

    def test_view_options(self):
        d = self.d
        d.resize_icons(96)
        self.assertEqual(d.cell.width(), 116)
        d.resize_icons(48)
        d.move_icons([(self.id("a.txt"), (self.p.name, 6, 1))])
        d.toggle("auto")
        self.assertEqual({p[1] for p in d.at.values()}, {0})
        d.toggle("auto")
        d.toggle("show")
        self.assertEqual(d.flat, [])
        d.toggle("show")
        self.assertEqual(len(d.flat), 5)

    def test_sorting(self):
        write(self.id("a.txt"), "x" * 5000)
        self.d.refresh()
        until(lambda: next(e for e in self.d.entries if e.name == "a.txt").size == 5000)
        row = lambda n: self.d.at[self.id(n)][2]  # noqa: E731
        self.d.sort("size")
        self.assertLess(row("a.txt"), row("b.txt"))
        self.d.sort("name")
        self.d.sort("name")
        self.assertLess(row("c.txt"), row("a.txt"))

    def texts(self, menu):
        return [a.text().split("\t")[0] for a in menu.actions() if a.text() and a.isVisible()]

    def test_menus(self):
        got = self.texts(self.d.blank_menu())
        self.assertEqual(got, ["View", "Sort by", "Refresh", "Paste", "Paste shortcut", "New", "Display settings", "Personalize", "Open in Terminal"])
        self.click("folder")
        got = self.texts(self.d.item_menu(self.d.selected()))
        self.assertIn("Open in new window", got)
        self.assertNotIn("Open in new tab", got)
        self.click("trash:")
        self.assertEqual(self.texts(self.d.item_menu(self.d.selected())), ["Open", "Empty Recycle Bin", "Desktop icon settings"])
        os.symlink(HOME + "/Documents", self.id("link"))
        self.assertTrue(until(lambda: self.id("link") in self.d.index))
        self.click("link")
        self.assertIn("Open file location", self.texts(self.d.item_menu(self.d.selected())))

    def test_new_folder_where_the_menu_was_opened(self):
        s = self.d.cell
        self.d.open_menu(self.p, self.p.origin + QPoint(s.width() * 3 + s.width() // 2, s.height() + s.height() // 2), None)
        self.d.menu.hide()
        self.d.new_item("New folder", True)
        self.assertTrue(until(lambda: self.d.editor is not None))
        self.assertEqual(self.d.at[self.id("New folder")][1:], (3, 1))

    def test_launchers(self):
        path = write(self.id("prog.desktop"), "[Desktop Entry]\nType=Application\nName=My Program\nExec=true %f\nIcon=folder\n")
        self.assertTrue(until(lambda: path in self.d.index))
        find = lambda: self.d.flat[self.d.index[path]]  # noqa: E731
        self.assertNotIn("launcher", find().extra)
        self.assertEqual(self.d.title(find()), find().label(S["show_ext"]))
        real, desktop.trusted = desktop.trusted, lambda p: p == path        # the metadata daemon does not run here
        try:
            self.d.refresh()
            self.assertTrue(until(lambda: find().extra.get("launcher")))
            self.assertEqual(self.d.title(find()), "My Program")
            ran = []
            old, launch.run_program = launch.run_program, ran.append
            try:
                self.d.activate([find()])
            finally:
                launch.run_program = old
            self.assertEqual(ran, [path])
        finally:
            desktop.trusted = real

    def test_icon_that_is_installed_later(self):
        """Steam makes the shortcut of a game, and its icon, while the desktop is already there."""
        from explorer import icons, thumbs
        path = write(self.id("game.desktop"), "[Desktop Entry]\nType=Application\nName=Game\nExec=true\nIcon=late_game_icon\n")
        self.assertTrue(until(lambda: path in self.d.index))
        e = self.d.flat[self.d.index[path]]
        e.extra["theme_icon"] = "late_game_icon"        # as for one that is trusted
        drawn = lambda: thumbs.entry_pixmap(e, 48, 1.0)[0].toImage().pixelColor(24, 24).name()  # noqa: E731
        self.assertNotEqual(drawn(), "#ff0000")
        folder = os.environ["XDG_DATA_HOME"] + "/icons/hicolor/48x48/apps"
        os.makedirs(folder)
        write(folder + "/late_game_icon.png", "not a picture yet")
        self.assertIsNone(icons.theme_icon("late_game_icon", 48, 1.0))
        icons._missing.clear()
        pm = QPixmap(48, 48)
        pm.fill(Qt.red)
        pm.save(folder + "/late_game_icon.png")
        said = []
        thumbs.Thumbs.ready.connect(lambda: said.append(1))
        self.assertTrue(until(lambda: said, 6000), "nobody looked again")       # by itself, without being asked to paint
        self.assertEqual(drawn(), "#ff0000")
        self.assertNotIn("late_game_icon", thumbs.LateIcons.names)

    def app_entry(self, name="Some App", more=""):
        folder = os.environ["XDG_DATA_HOME"] + "/applications"
        os.makedirs(folder, exist_ok=True)
        return write(folder + "/some.app.desktop", f"[Desktop Entry]\nType=Application\nName={name}\nExec=true\nIcon=folder\n{more}")

    def spot(self, col, row):
        s = self.d.cell
        return self.p.origin + QPoint(s.width() * col + s.width() // 2, s.height() * row + s.height() // 2)

    def from_start(self, path, pos):
        return self.d.drop_from_start(self.p.name, pos.x() / self.p.width(), pos.y() / self.p.height(), [QUrl.fromLocalFile(path).toString()])

    def test_an_app_from_start(self):
        app_ = self.app_entry(more="DBusActivatable=true\n")
        self.assertTrue(self.from_start(app_, self.spot(4, 2)))
        new = self.id("Some App.desktop")
        self.assertTrue(until(lambda: new in self.d.index))
        self.assertEqual(self.d.at[new][1:], (4, 2))
        self.assertTrue(os.access(new, os.X_OK) and os.path.exists(app_))
        with open(new) as f:
            self.assertNotIn("DBusActivatable", f.read())
        self.assertTrue(self.from_start(app_, self.spot(5, 2)))
        self.assertTrue(until(lambda: self.id("Some App (2).desktop") in self.d.index))
        self.assertTrue(self.from_start(app_, self.centre("folder")))
        self.assertTrue(until(lambda: os.path.exists(DESK + "/folder/Some App.desktop")))
        self.assertFalse(self.d.drop_from_start("no such display", .5, .5, ["file://" + app_]))
        self.assertFalse(self.from_start(app_ + ".gone", self.spot(4, 3)))
        ops.Undo.undo.clear()

    def test_a_name_with_a_slash(self):
        self.from_start(self.app_entry("A/B: ..C"), self.spot(4, 2))
        self.assertTrue(until(lambda: self.id("A B ..C.desktop") in self.d.index))
        ops.Undo.undo.clear()

    def test_a_file_from_start(self):
        doc = write(HOME + "/Documents/report.txt")
        self.assertTrue(self.from_start(doc, self.spot(6, 1)))
        new = self.id("report.txt - Shortcut")
        self.assertTrue(until(lambda: new in self.d.index))
        self.assertEqual((os.readlink(new), self.d.at[new][1:]), (doc, (6, 1)))
        ops.Undo.undo.clear()

    def test_an_app_from_a_dock_is_not_moved(self):
        app_ = self.app_entry()
        self.drop([app_], self.spot(4, 3))
        self.assertTrue(until(lambda: self.id("Some App.desktop") in self.d.index))
        self.assertTrue(os.path.exists(app_))
        ops.Undo.undo.clear()

    def test_a_strange_entry_is_not_trusted_by_copying(self):
        path = write(self.id("strange.desktop"), "[Desktop Entry]\nType=Application\nName=Strange\nExec=true\n")
        self.d.make_links([path], self.d.loc)
        self.assertTrue(until(lambda: os.path.islink(self.id("strange.desktop - Shortcut"))))
        ops.Undo.undo.clear()

    def web(self, pos, acts=Qt.CopyAction | Qt.LinkAction, **formats):
        data = QMimeData()
        if "url" in formats:
            data.setUrls([QUrl(formats["url"])])
        for kind, content in formats.get("data", {}).items():
            data.setData(kind, content)
        move = QDragMoveEvent(pos, acts, data, Qt.LeftButton, Qt.NoModifier)
        self.p.dragMoveEvent(move)
        self.p.dropEvent(QDropEvent(pos, acts, data, Qt.LeftButton, Qt.NoModifier))
        return move

    def test_a_link_from_a_browser(self):
        url = "https://www.example.org/a%20page?x=1"
        self.web(self.spot(4, 1), url=url, data={"text/x-moz-url": f"{url}\nA page: the best".encode("utf-16-le")})
        new = self.id("A page the best.url")
        self.assertTrue(until(lambda: new in self.d.index))
        self.assertEqual(self.d.at[new][1:], (4, 1))
        self.assertEqual(shortcuts.target(new), url)
        self.assertEqual(self.d.title(self.d.flat[self.d.index[new]]), "A page the best")
        opened, old = [], Gio.AppInfo.launch_default_for_uri
        Gio.AppInfo.launch_default_for_uri = lambda u, _c: opened.append(u)
        try:
            self.d.open_file(new)
        finally:
            Gio.AppInfo.launch_default_for_uri = old
        self.assertEqual(opened, [url])
        self.web(self.centre("folder"), url="https://www.example.org/")
        self.assertTrue(os.path.exists(DESK + "/folder/example.org.url"))
        ops.Undo.undo.clear()

    def test_an_address_that_is_none(self):
        for text in ("URL=file:///usr/bin/true", "URL=javascript:x", "nothing"):
            self.assertIsNone(shortcuts.target(write(HOME + "/Documents/bad.url", f"[InternetShortcut]\n{text}\n")))

    def test_a_picture_from_a_browser(self):
        self.web(self.spot(4, 1), url="https://example.org/pics/cat.jpg?w=5", data={"image/jpeg": b"jpeg data"})
        self.assertTrue(until(lambda: self.id("cat.jpg") in self.d.index))
        with open(self.id("cat.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"jpeg data")
        ops.Undo.undo.clear()

    def test_text_is_not_taken(self):
        self.assertFalse(self.web(self.spot(4, 1), data={"text/plain": b"some words"}).isAccepted())
        self.assertEqual(len(self.d.flat), 5)

    def test_folders_open_in_explorer(self):
        ran = []
        old, launch.spawn = launch.spawn, lambda cmd, *_: ran.append(cmd)
        try:
            self.click("folder")
            QTest.keyClick(self.p, Qt.Key_Return)
            self.d.settings_page("display", "display")
        finally:
            launch.spawn = old
        self.assertEqual(ran[0][1:], [mode.LAUNCHER, self.id("folder")])
        self.assertIn(ran[1][-1], ("display",))

    def test_other_system_icons(self):
        self.d.prefs["special"] = ["thispc:", "home", "network:", "trash:"]
        self.d.show_items()
        self.assertEqual([e.id for e in self.d.flat[:4]], ["thispc:", HOME, "network:", "trash:"])
        self.assertEqual(self.d.at["trash:"][1:], (0, 0))

    def test_submenus_lie_beside_their_menu(self):
        room = QApplication.primaryScreen().availableGeometry()
        for x, right in ((room.left() + 40, True), (room.right() - 60, False)):
            menu = self.d.blank_menu()
            menu.open_at(QPoint(x, room.top() + 40))
            sub = menu.actions()[0].menu()
            menu.setActiveAction(sub.menuAction())
            QTest.keyClick(menu, Qt.Key_Right)
            QTest.qWait(50)
            self.assertTrue(sub.isVisible())
            seen = [w.geometry().adjusted(w.MARGIN, w.MARGIN, -w.MARGIN, -w.MARGIN) for w in (menu, sub)]
            self.assertEqual(seen[1].left() - seen[0].right() if right else seen[0].left() - seen[1].right(), 1)
            menu.close()

    def test_desktop_icon_settings(self):
        self.d.icon_settings()
        first = self.d.icon_dialog
        self.d.icon_settings()
        self.assertIs(self.d.icon_dialog, first)        # not a second one
        self.assertEqual([b.text() for b in first.boxes.values()], ["This PC", "User's Files", "Network", "Recycle Bin", "Control Panel"])
        apply = next(b for b in first.findChildren(PushButton) if b.text() == "Apply")
        self.assertFalse(apply.isEnabled())
        first.boxes["thispc:"].setChecked(True)
        first.boxes["control:"].setChecked(True)
        first.boxes["trash:"].setChecked(False)
        self.assertTrue(apply.isEnabled())
        apply.click()
        self.assertEqual([e.id for e in self.d.flat if e.kind == "special"], ["thispc:", "control:"])
        self.assertFalse(apply.isEnabled())
        first.boxes["thispc:"].setChecked(False)
        first.reject()                                  # keeps what was applied, not what came after
        self.assertEqual(self.d.prefs["special"], ["thispc:", "control:"])
        self.assertIsNone(self.d.icon_dialog)
        self.d.icon_settings()
        box = self.d.icon_dialog.boxes["trash:"]
        box.setChecked(True)
        QTest.keyClick(box, Qt.Key_Return)
        self.assertEqual(self.d.prefs["special"], ["thispc:", "trash:", "control:"])
        ran = []
        old, launch.spawn = launch.spawn, lambda cmd, *_: ran.append(cmd)
        try:
            self.d.activate([e for e in self.d.flat if e.id == "control:"])
        finally:
            launch.spawn = old
        self.assertEqual(len(ran), 1)
        self.assertRegex(ran[0][0], "win11-settings|settings/settings|gnome-control-center")


class SharedSettings(unittest.TestCase):
    def test_a_process_that_stays_does_not_undo_what_windows_saved(self):
        mine, other = Settings(), Settings()
        mine.load()
        other.load()
        mine.share()
        before = other["show_ext"]
        other["show_ext"] = not before
        other.save()
        mine["nav_width"] = 333
        mine.save()
        with open(CONFIG) as f:
            data = json.load(f)
        self.assertEqual((data["show_ext"], data["nav_width"]), (not before, 333))
        os.remove(CONFIG)


@unittest.skipUnless(mode._shell(), "GNOME Shell is not installed")
class OnOff(unittest.TestCase):
    """Settings are written to a file in the temporary home, see GSETTINGS_BACKEND."""

    def setUp(self):
        self.assertTrue(mode.autostart().startswith(HOME))
        self.shell = mode._shell()
        self.shell.set_strv("disabled-extensions", ["other@x"])
        self.shell.set_strv("enabled-extensions", [])
        self.installed, mode._installed = mode._installed, lambda u: u == mode.OTHERS[0]

    def tearDown(self):
        mode._installed = self.installed

    def off(self):
        return self.shell.get_strv("disabled-extensions")

    def test_on_and_off(self):
        self.assertFalse(mode.is_on())
        mode.turn_on()
        mode.turn_on()
        self.assertTrue(mode.is_on())
        self.assertEqual(self.off(), ["other@x", mode.OTHERS[0]])
        mode.turn_off()
        self.assertFalse(mode.is_on())
        self.assertEqual(self.off(), ["other@x"])
        mode.turn_off()
        self.assertEqual(self.off(), ["other@x"])

    def test_the_other_icons_stay_when_ours_do_not_start(self):
        start, mode.start = mode.start, lambda: False
        os.environ["DISPLAY"] = ":none"
        try:
            self.assertEqual(mode.turn_on(), 1)
        finally:
            mode.start = start
            del os.environ["DISPLAY"]
        self.assertFalse(mode.is_on())
        self.assertEqual(self.off(), ["other@x"])

    def test_leaves_alone_what_was_off_already(self):
        self.shell.set_strv("disabled-extensions", [mode.OTHERS[0]])
        mode.turn_on()
        mode.turn_off()
        self.assertEqual(self.off(), [mode.OTHERS[0]])

    def test_after_a_crash_between_the_steps(self):
        self.shell.set_strv("disabled-extensions", ["other@x", mode.OTHERS[0]])
        mode._write(mode.note(), json.dumps({"paused": [mode.OTHERS[0]]}))
        mode.turn_off()
        self.assertEqual(self.off(), ["other@x"])

    def test_autostart_line_starts_this_program(self):
        mode.turn_on()
        from gi.repository import GLib
        kf = GLib.KeyFile()
        kf.load_from_file(mode.autostart(), 0)
        ok, argv = GLib.shell_parse_argv(kf.get_string("Desktop Entry", "Exec"))
        self.assertEqual((os.path.realpath(argv[0]), argv[1]), (mode.LAUNCHER, "--desktop"))
        mode.turn_off()

    def test_status_command(self):
        out = subprocess.run([sys.executable, mode.LAUNCHER, "--desktop-status"], capture_output=True, text=True)
        self.assertEqual((out.stdout.strip(), out.returncode), ("off", 1))


if __name__ == "__main__":
    good = unittest.main(verbosity=1, exit=False).result.wasSuccessful()
    sys.stdout.flush()
    shutil.rmtree(HOME, True)
    os._exit(0 if good else 1)      # see test_ui.py
