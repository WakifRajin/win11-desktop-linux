"""Drives the real window with clicks and keys, offscreen, with settings in a temporary folder.
Only processes started here are ended or changed, and no service is touched."""
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HOME = tempfile.mkdtemp(prefix="taskman-ui-")
atexit.register(shutil.rmtree, HOME, True)
os.environ.update(XDG_CONFIG_HOME=HOME + "/config", XDG_STATE_HOME=HOME + "/state", XDG_CONFIG_DIRS=HOME + "/system", XDG_CURRENT_DESKTOP="GNOME", QT_QPA_PLATFORM="offscreen")
os.makedirs(HOME + "/system/autostart")
with open(HOME + "/system/autostart/demo.desktop", "w") as f:
    f.write("[Desktop Entry]\nType=Application\nName=Demo starter\nExec=true\n")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QEventLoop, QPoint, Qt, QTimer  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from taskman import actions, apps, procfs  # noqa: E402
from taskman.app import create_app, hand_over, listen  # noqa: E402
from taskman.settings import CONFIG, S  # noqa: E402
from taskman.theme import T  # noqa: E402
from taskman.widgets import FluentDialog, FluentMenu  # noqa: E402



class NoWindows:
    """The tests may run from a terminal or editor; without its window they are not taken for a part of that app."""
    ok, partial, why, list, classes = True, False, "", {}, {}

    def update(self):
        pass


apps.Windows = NoWindows
app = create_app(["test"])
from taskman.window import TaskManager  # noqa: E402

errors, started = [], []


def hook(kind, value, tb):
    errors.append(value)
    sys.__excepthook__(kind, value, tb)


sys.excepthook = hook


def until(test, ms=6000):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents(QEventLoop.AllEvents, 10)
        if test():
            return True
        time.sleep(.003)
    return False


def spawn(*cmd):
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    started.append(p)
    return p


def dialog():
    found = [w for w in app.topLevelWidgets() if isinstance(w, FluentDialog) and w.isVisible()]
    return found[-1] if found else None


def buttons(d):
    from taskman.widgets import PushButton
    return {b.text(): b for b in d.findChildren(PushButton)}


def answer(label, seen):
    """Presses a button of the next question, noting its texts."""
    def look():
        d = dialog()
        if d is None:
            return QTimer.singleShot(20, look)
        from PyQt5.QtWidgets import QLabel
        seen.append(" ".join(x.text() for x in d.findChildren(QLabel)))
        buttons(d)[label].click()
    QTimer.singleShot(20, look)


class UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        S.put_quiet("speed", "high")
        cls.w = TaskManager(history_path=HOME + "/history.json")
        cls.w.show()
        cls.w.resize(1100, 760)
        app.setActiveWindow(cls.w)
        until(lambda: len(cls.w.sampler.series["cpu"]) > 1)

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        for p in started:
            if p.poll() is None:
                p.kill()
            p.wait()

    def setUp(self):
        errors.clear()
        app.setActiveWindow(self.w)
        self.w.search.clear()

    def tearDown(self):
        self.assertEqual(errors, [])

    def fresh(self):
        """Waits for a reading that began after now."""
        until(lambda: not self.w.sampler.busy)
        last = time.monotonic()
        self.w.ask()        # a simulated Ctrl key can still count as held, which pauses the timer
        self.assertTrue(until(lambda: self.w.sampler.last.when > last))

    def pick(self, page, pid):
        """Selects the row of one process on a list page."""
        self.w.go(page)
        table = self.w.page.table
        self.assertTrue(until(lambda: any(getattr(r.obj, "pid", None) == pid or getattr(getattr(r.obj, "main", None), "pid", None) == pid for r in table.rows)))
        r = next(r for r in table.rows if getattr(r.obj, "pid", None) == pid or getattr(getattr(r.obj, "main", None), "pid", None) == pid)
        table.select(r.id)
        return r

    def test_every_page_opens(self):
        for key, _, title in self.w.PAGES:
            self.w.go(key)
            self.assertEqual(self.w.page.title, title)
            until(lambda: False, 60)
            self.assertFalse(self.w.grab().isNull())

    def test_groups_and_headers(self):
        self.w.go("processes")
        rows = self.w.page.table.rows
        titles = [r.name.split(" (")[0] for r in rows if r.header]
        self.assertEqual(titles[-2:], ["Background processes", "System processes"])
        shown = sum(len(r.obj.procs) for r in rows if isinstance(r.obj, apps.Group))
        self.assertEqual(shown, len(self.w.sampler.last.procs))
        self.w.page._by_type(False)
        self.assertFalse(any(r.header for r in self.w.page.table.rows))
        self.w.page._by_type(True)

    def test_sorting_by_header_click(self):
        self.w.go("details")
        t = self.w.page.table
        x = next(left + w // 2 for c, left, w in t.lefts() if c.key == "mem")
        QTest.mouseClick(t.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, 20))
        values = [r.obj.mem for r in t.rows]
        self.assertEqual((t.sort_key, t.sort_down), ("mem", True))
        self.assertGreaterEqual(values[0], values[len(values) // 2])
        QTest.mouseClick(t.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, 20))
        self.assertFalse(t.sort_down)

    def test_unknown_values_sort_last(self):
        t = self.w.pages["processes"].table if "processes" in self.w.pages else (self.w.go("processes") or self.w.page.table)
        a, b = procfs.Proc(1, 1), procfs.Proc(2, 1)
        a.disk, b.disk = None, 5.0
        t.sort_key = "disk"
        for t.sort_down in (True, False):
            self.assertEqual([p.pid for p in t.sort([a, b])], [2, 1])
        t.sort_key, t.sort_down = "name", False

    def test_keyboard_in_the_tree(self):
        self.w.go("processes")
        self.w.page.open.clear()
        self.w.page.show_data()
        t = self.w.page.table
        r = next((r for r in t.rows if r.id[0] is False and r.kids), None)
        if r is None:
            self.skipTest("nothing here has processes of its own")
        t.select(r.id)
        n = len(t.rows)
        QTest.keyClick(t, Qt.Key_Right)
        self.assertEqual(len(t.rows), n + len(r.obj.procs))
        QTest.keyClick(t, Qt.Key_Right)
        self.assertEqual(t.row().level, 1)
        QTest.keyClick(t, Qt.Key_Left)
        self.assertEqual(t.current, r.id)
        QTest.keyClick(t, Qt.Key_Left)
        self.assertEqual(len(t.rows), n)
        QTest.keyClick(t, Qt.Key_End)
        self.assertEqual(t.current, t.rows[-1].id)
        QTest.keyClick(t, Qt.Key_Home)
        self.assertFalse(t.row().header)
        QTest.keyClick(t, Qt.Key_C, Qt.ControlModifier)
        self.assertIn("MB", QApplication.clipboard().text())

    def test_page_shortcuts(self):
        self.w.go("processes")
        QTest.keyClick(self.w, Qt.Key_Tab, Qt.ControlModifier)
        self.assertEqual(self.w.nav.current, "performance")
        QTest.keyClick(self.w, Qt.Key_6, Qt.ControlModifier)
        self.assertEqual(self.w.nav.current, "details")
        QTest.keyClick(self.w, Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(self.w.search.hasFocus())
        self.w.focus_page()

    def test_search(self):
        p = spawn("sleep", "71")
        self.fresh()
        self.w.go("details")
        QTest.keyClicks(self.w.search, str(p.pid))
        self.assertTrue(until(lambda: [r.obj.pid for r in self.w.page.table.rows].count(p.pid) == 1 and len(self.w.page.table.rows) < 6))
        self.w.search.setText(f"zq{time.time()}")
        self.assertEqual(self.w.page.table.rows, [])
        self.w.go("performance")
        self.w.search.setText("")
        self.w.search.setText("sleep")
        self.assertEqual(self.w.nav.current, "processes")

    def test_end_task_on_processes_does_not_ask(self):
        p = spawn("sleep", "72")
        self.fresh()
        self.pick("processes", p.pid)
        QTest.keyClick(self.w.page.table, Qt.Key_Delete)
        self.assertTrue(until(lambda: p.poll() is not None))
        self.assertIsNone(dialog())

    def test_details_asks_first(self):
        p = spawn("sleep", "73")
        self.fresh()
        self.pick("details", p.pid)
        seen = []
        answer("Cancel", seen)
        self.w.page.end_task()
        self.assertIn("Do you want to end sleep?", seen[0])
        self.assertIsNone(p.poll())
        answer("End process", seen)
        self.w.page.end_task()
        self.assertTrue(until(lambda: p.poll() is not None))

    def test_end_tree(self):
        p = spawn("sh", "-c", "sleep 74 & sleep 75; true")
        time.sleep(.2)
        self.fresh()
        r, seen = self.pick("details", p.pid), []
        kids = [x.key for x in actions.tree(self.w.sampler.last.procs, p.pid)]
        answer("End process tree", seen)
        self.w.end_tree(r.obj)
        self.assertIn("3 processes will end", seen[0])
        self.assertTrue(until(lambda: not any(map(actions.alive, kids))))

    def test_end_tree_of_a_replaced_process(self):
        p = spawn("sleep", "76")
        self.fresh()
        old = procfs.Proc(p.pid, procfs.start_of(p.pid) - 1)        # as if the number had belonged to another before
        old.name, seen = "gone", []
        answer("OK", seen)
        self.w.end_tree(old)
        self.assertTrue(until(lambda: seen))
        self.assertIn("already ended", seen[0])
        self.assertIsNone(p.poll())

    def test_tree_with_a_system_process_says_it_is_a_tree(self):
        """Answered with Cancel, and ending is replaced for the test."""
        p = spawn("sh", "-c", "sleep 77 & sleep 78; true")
        time.sleep(.2)
        self.fresh()
        r, seen, ended = self.pick("details", p.pid), [], []
        real, critical = self.w._end, actions.is_critical
        self.w._end = lambda *a: ended.append(a)
        actions.is_critical = lambda x: x.pid == p.pid
        try:
            answer("Cancel", seen)
            self.w.end_tree(r.obj)
        finally:
            self.w._end, actions.is_critical = real, critical
            for x in actions.tree(self.w.sampler.last.procs, p.pid):
                if x.pid != p.pid:
                    actions.send(x.key, 9)          # our own sleeps
        self.assertIn("process tree", seen[0])
        self.assertIn("system process", seen[0])
        self.assertIn("3 processes will end", seen[0])
        self.assertEqual(ended, [])

    def test_system_process_gets_the_strong_question(self):
        """Answered with Cancel, and ending is replaced for the test, so nothing can reach the real process."""
        init, seen, real, ended = self.w.sampler.last.procs[1], [], self.w._end, []
        self.w._end = lambda *a: ended.append(a)
        try:
            answer("Cancel", seen)
            self.w.end([init], init.name)
        finally:
            self.w._end = real
        self.assertIn("end the system process", seen[0])
        self.assertEqual(ended, [])

    def test_kernel_threads_cannot_be_ended(self):
        if 2 not in self.w.sampler.last.procs:
            self.skipTest("a container shows no kernel threads")
        seen = []
        answer("OK", seen)
        self.w.end([self.w.sampler.last.procs[2]], "kthreadd")
        self.assertIn("cannot be ended", seen[0])

    def test_priority(self):
        p = spawn("sleep", "76")
        self.fresh()
        r, seen = self.pick("details", p.pid), []
        answer("Change priority", seen)
        self.w.set_priority(r.obj, 15, "Low")
        self.assertTrue(until(lambda: os.getpriority(os.PRIO_PROCESS, p.pid) == 15))
        if os.getuid():
            answer("Change priority", seen)
            QTimer.singleShot(300, lambda: answer("Cancel", seen))      # the offer to ask for a password
            self.w.set_priority(r.obj, 0, "Normal")
            self.assertTrue(until(lambda: len(seen) == 3))
            self.assertIn("Administrator rights", seen[2])
            self.assertEqual(os.getpriority(os.PRIO_PROCESS, p.pid), 15)

    def test_menus(self):
        p = spawn("sleep", "77")
        self.fresh()
        for page, want in (("processes", {"End task", "Go to details", "Open file location", "Search online", "Copy"}),
                           ("details", {"End task", "End process tree", "Set priority", "Open file location", "Search online", "Go to service", "Copy"})):
            r = self.pick(page, p.pid)
            QTest.keyClick(self.w.page.table, Qt.Key_F10, Qt.ShiftModifier)
            m = next(m for m in self.w.page.findChildren(FluentMenu) if m.isVisible())
            self.assertEqual({a.text().split("\t")[0] for a in m.actions() if a.text()}, want)
            if page == "processes":
                next(a for a in m.actions() if a.text() == "Go to details").trigger()
                m.close()
                self.assertEqual((self.w.nav.current, self.w.page.table.row().obj.pid), ("details", p.pid))
            m.close()
            self.assertTrue(r)

    def test_performance_parts(self):
        self.w.go("performance")
        page = self.w.page
        self.assertEqual([x.key for x in page.list.parts][:2], ["cpu", "mem"])
        for part in page.list.parts:
            page.list.pick(part.key)
            until(lambda: False, 30)
            self.assertFalse(page.view.grab().isNull())
            self.assertTrue(page.view.as_text())
        page._cores(True)
        page.list.pick("cpu")
        self.assertEqual(sum(len(r) for r in page.reader.full(page.view.part)["rows"]), len(self.w.sampler.last.cores))
        page._cores(False)

    def test_startup_page(self):
        self.w.go("startup")
        page = self.w.page
        self.assertEqual([r.name for r in page.table.rows], ["Demo starter"])
        page.table.select("demo.desktop")
        self.assertEqual((page.c_on.isEnabled(), page.c_off.isEnabled()), (False, True))
        page.c_off.click()
        self.assertEqual(page.table.rows[0].obj.status, "Disabled")
        self.assertTrue(os.path.exists(HOME + "/config/autostart/demo.desktop"))
        page.c_on.click()
        self.assertEqual(page.table.rows[0].obj.status, "Enabled")

    def test_users_page(self):
        self.w.go("users")
        r = next(r for r in self.w.page.table.rows if r.kids and r.obj.uid == os.getuid())
        self.assertEqual(r.obj.count, sum(p.uid == os.getuid() for p in self.w.sampler.last.procs.values()))

    def test_history_page(self):
        self.w.go("history")
        self.assertTrue(until(lambda: self.w.page.table.rows))
        self.assertIn("since", self.w.page.note.text())
        self.assertLess(self.w.page.table.y(), 170)

    @unittest.skipUnless(os.path.isdir("/run/systemd/system"), "needs systemd")
    def test_services_page(self):
        self.w.go("services")
        page = self.w.page
        self.assertTrue(until(lambda: page.items, 20000))        # systemd is slow when others ask too
        page.table.select(None)
        self.assertFalse(page.c_start.isEnabled() or page.c_stop.isEnabled())
        s = next((s for s in page.items if s.critical and s.running), None)
        if s:                       # the question alone; the answer is Cancel
            seen = []
            answer("Cancel", seen)
            page._act("Stop", s)
            self.assertIn("depends on this service", seen[0])
            self.assertEqual(page.busy, set())

    @unittest.skipUnless(os.path.isdir("/run/systemd/system"), "needs systemd")
    def test_service_properties(self):
        from taskman import services
        from taskman.properties import ServiceProperties
        self.w.go("services")
        page = self.w.page
        self.assertTrue(until(lambda: page.items, 20000))
        page.table.select(None)
        self.assertFalse(page.c_more.isEnabled())
        s = next(s for s in page.items if s.running)
        page.table.select(s.key)
        self.assertTrue(page.c_more.isEnabled())
        real, lines = services.log, [(1e9 + i, 3 if i == 5 else 6, f"Line {i} " + "with more than fits in one row " * (i % 7)) for i in range(150)]
        services.log = lambda scope, name: (list(lines), "")
        try:
            QTest.keyClick(page.table, Qt.Key_Return)
            self.assertTrue(until(lambda: isinstance(dialog(), ServiceProperties)))
            d = dialog()
            self.assertTrue(until(lambda: d.log.entries), "no log")
            self.assertEqual(d.values["Service status:"].text().split("  ")[0], s.status)
            bar = d.log.verticalScrollBar()
            self.assertGreater(bar.maximum(), 500)
            self.assertEqual(bar.value(), bar.maximum())        # the newest is in view
            lines.append((2e9, 6, "A new one"))
            d.look()
            self.assertTrue(until(lambda: "A new one" in d.log.toPlainText()))
            self.assertEqual(bar.value(), bar.maximum())
            bar.setValue(200)                                   # reading further up is left alone
            lines.append((2e9, 6, "Another"))
            d.look()
            self.assertTrue(until(lambda: "Another" in d.log.toPlainText()))
            self.assertEqual(bar.value(), 200)
            buttons(d)["Copy log"].click()
            self.assertTrue(app.clipboard().text().endswith("\tAnother"))
            QTest.keyClick(d, Qt.Key_Escape)
            self.assertTrue(until(lambda: dialog() is None))
        finally:
            services.log = real

    @unittest.skipUnless(os.path.isdir("/run/systemd/system"), "needs systemd")
    def test_a_service_that_fails_offers_its_log(self):
        from taskman import services
        self.w.go("services")
        page = self.w.page
        self.assertTrue(until(lambda: page.items, 20000))
        s = next(s for s in page.items if not s.running)

        class Broken:
            def act(self, verb, name):
                e = services.ServiceError("The service ended with an error.")
                e.has_log = True
                raise e

            def details(self, name):
                raise services.ServiceError("no")
        real, services.manager = services.manager, lambda scope: Broken()
        log, services.log = services.log, lambda scope, name: ([], "Nothing here.")
        try:
            page.asking = True                                  # no looking up meanwhile
            seen = []
            answer("Show log", seen)
            page._act("Start", s)
            self.assertTrue(until(lambda: dialog() is not None and hasattr(dialog(), "log") and dialog().log.toPlainText() == "Nothing here."))
            self.assertIn("could not be started", seen[0])
            dialog().reject()
        finally:
            services.manager, services.log, page.asking = real, log, False

    def test_run_dialog(self):
        QTest.keyClick(self.w, Qt.Key_N, Qt.AltModifier)
        self.assertTrue(until(dialog))
        from taskman.widgets import TextField
        out = HOME + "/made"
        field = dialog().findChild(TextField)
        field.setText(f"touch {out}")
        QTest.keyClick(field, Qt.Key_Return)
        self.assertTrue(until(lambda: os.path.exists(out)))
        self.assertTrue(until(lambda: dialog() is None))
        self.assertEqual(S["runs"][0], f"touch {out}")

    def test_settings(self):
        self.w.go("settings")
        page = self.w.page
        page.theme._pick("light")
        self.assertFalse(T.dark)
        page.theme._pick("dark")
        self.assertTrue(T.dark)
        page.speed._pick("paused")
        self.assertFalse(self.w.timer.isActive())
        page.speed._pick("high")
        self.assertEqual(self.w.timer.interval(), 500)
        page.top.click()
        self.assertTrue(S["topmost"])
        page.top.click()
        S.save()
        with open(CONFIG) as f:
            self.assertIn('"theme": "dark"', f.read())

    def test_selection_follows_its_process(self):
        p = spawn("sleep", "78")
        self.fresh()
        r = self.pick("details", p.pid)
        t = self.w.page.table
        t.sort_by(t.column("cpu"))
        self.fresh()
        self.assertEqual(t.row().obj.pid, p.pid)
        t.sort_by(t.column("name"))
        p.kill()
        p.wait()
        self.assertTrue(until(lambda: t.row() is None))
        self.assertFalse(self.w.page.c_end.isEnabled())
        self.assertTrue(r)

    def test_second_start_shows_the_open_window(self):
        from taskman import app as start
        real, start.server_name = start.server_name, lambda: HOME + "/socket"
        try:
            self.assertFalse(hand_over("details"))
            listen(self.w)
            self.w.go("processes")
            self.assertTrue(hand_over("details"))
            self.assertTrue(until(lambda: self.w.nav.current == "details"))
        finally:
            start.server_name = real


if __name__ == "__main__":
    unittest.main()
