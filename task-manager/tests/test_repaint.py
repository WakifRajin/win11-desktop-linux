"""Looks for leftovers on screen: after scrolling, hovering and resizing, what is shown must equal a full repaint.
Needs a private X screen, as it moves the pointer:  WIN11_REPAINT_DISPLAY=:64 python3 test_repaint.py  (also QT_SCALE_FACTOR=1.25, 2).
Names of pages, and "window" for the rest, run only those, so that parts can run side by side on screens of their own."""
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import time

if not os.environ.get("WIN11_REPAINT_DISPLAY"):
    print("skipped: set WIN11_REPAINT_DISPLAY to a private X screen")
    sys.exit(0)
HOME = tempfile.mkdtemp(prefix="taskman-paint-")
atexit.register(shutil.rmtree, HOME, True)
os.environ.update(DISPLAY=os.environ["WIN11_REPAINT_DISPLAY"], XAUTHORITY="", QT_QPA_PLATFORM="xcb", GSETTINGS_BACKEND="memory",
                  XDG_CONFIG_HOME=HOME + "/config", XDG_STATE_HOME=HOME + "/state")
os.environ.pop("WAYLAND_DISPLAY", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QEventLoop, QPoint, Qt  # noqa: E402
from PyQt5.QtGui import QImage  # noqa: E402
from PyQt5.QtWidgets import QApplication, QWidget  # noqa: E402
from Xlib import X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from taskman import apps  # noqa: E402
from taskman.app import create_app  # noqa: E402


class NoWindows:
    ok, partial, why, list, classes = True, False, "", {}, {}

    def update(self):
        pass


apps.Windows = NoWindows
subprocess.run(["xrdb", "-merge"], input="Xft.dpi: 96\n", text=True)     # as a desktop sets it; else Qt guesses a scale like 1.0008, which leaves seams
app = create_app(["test"])
app.setCursorFlashTime(0)             # a blinking caret is not a leftover
from taskman.window import TaskManager  # noqa: E402

dpy = display.Display()
bad, errors = [], []
sys.excepthook = lambda *a: (errors.append(a[1]), sys.__excepthook__(*a))


def wait(ms=80):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents(QEventLoop.AllEvents, 10)
        time.sleep(.004)


def fake(kind, detail=0, **kw):
    xtest.fake_input(dpy, kind, detail, **kw)
    dpy.sync()
    wait(15)


def move(widget, x, y):
    r = widget.devicePixelRatioF()
    g = widget.mapToGlobal(QPoint(int(x), int(y)))
    fake(X.MotionNotify, x=int(g.x() * r), y=int(g.y() * r))


def click(widget, x, y, button=1):
    move(widget, x, y)
    fake(X.ButtonPress, button)
    fake(X.ButtonRelease, button)


def wheel(widget, x, y, ticks):
    move(widget, x, y)
    for _ in range(abs(ticks)):
        fake(X.ButtonPress, 4 if ticks > 0 else 5)
        fake(X.ButtonRelease, 4 if ticks > 0 else 5)


def drag(widget, x, y, dx, dy):
    move(widget, x, y)
    fake(X.ButtonPress, 1)
    for i in range(1, 9):
        move(widget, x + dx * i / 8, y + dy * i / 8)
    fake(X.ButtonRelease, 1)


def grab(w):
    return w.screen().grabWindow(int(w.winId())).toImage().convertToFormat(QImage.Format_RGB32)


def check(step):
    """Compares every visible window with a full repaint of itself."""
    wait(450)
    for top in [t for t in app.topLevelWidgets() if t.isVisible() and t.width() > 1]:
        before = grab(top)
        for w in [top] + top.findChildren(QWidget):
            if w.isVisible() and w.window() is top:
                w.update()
        wait(120)
        after = grab(top)
        if before != after and before.size() == after.size():
            xs, ys, n = [], [], 0
            for y in range(before.height()):
                if before.constScanLine(y).asstring(before.bytesPerLine()) != after.constScanLine(y).asstring(after.bytesPerLine()):
                    for x in range(before.width()):
                        if before.pixel(x, y) != after.pixel(x, y):
                            xs.append(x)
                            ys.append(y)
            name = f"{step} [{type(top).__name__}]"
            bad.append(f"{name}: {len(xs)} stale pixels in {min(xs)},{min(ys)}..{max(xs)},{max(ys)}")
            out = os.environ.get("WIN11_REPAINT_OUT")
            if out:
                before.save(f"{out}/{len(bad)}a.png")
                after.save(f"{out}/{len(bad)}b.png")


def run():
    w = TaskManager("processes")
    w.show()
    w.activateWindow()
    wait(1500)

    def still():
        w.timer.stop()

    def live():
        w.timer.start(150)
    wanted = sys.argv[1:]
    for name, *_ in w.PAGES:
        if wanted and name not in wanted:
            continue
        live()
        w.go(name)
        wait(500)
        still()
        check(f"{name}: opened")
        page = w.page
        area = page.main() if name not in ("performance", "settings") else page
        width, height = area.width(), area.height()
        if name == "performance":
            for i, part in enumerate(list(page.list.parts)):
                live()
                page.list.pick(part.key)
                wait(400)
                wheel(page.view, 200, 200, -3)
                still()
                check(f"performance {part.key}: scrolled")
            view = page.view
            for x in range(40, view.width(), 97):
                move(view, x, view.height() // 2)
            check("performance: pointer over graphs")
            continue
        for y in range(70, min(height, 400), 45):
            move(area, width // 3, y)
        check(f"{name}: rows hovered")
        live()
        wheel(area, width // 2, height // 2, -5)
        still()
        check(f"{name}: wheel down, pointer inside")
        live()
        wheel(area, width // 2, height // 2, -2)
        move(w.title, 100, 20)
        still()
        check(f"{name}: wheel down, pointer gone")
        wheel(area, width // 2, height // 2, 9)
        check(f"{name}: wheel up")
        if name != "settings":
            drag(area, width - 6, 100, 0, 150)
            check(f"{name}: scroll bar dragged")
            click(area, 150, 14)
            check(f"{name}: sorted")
            table = area
            c, x, cw = table.lefts()[1]
            drag(table.viewport(), x + cw - 1, 12, 60, 0)
            check(f"{name}: column widened")
            drag(table.viewport(), x + cw + 59, 12, -60, 0)
            check(f"{name}: column narrowed")
            click(area, 150, 100)
            check(f"{name}: row selected")
            if name in ("processes", "users"):
                r = next((r for r in table.rows if r.kids), None)
                if r:
                    for _ in range(2):
                        table.toggled.emit(r)
                        check(f"{name}: row opened or closed")
                        r = next(x for x in table.rows if x.id == r.id)
            click(area, width // 2, 120, 3)
            check(f"{name}: menu open")
            for y in (20, 60, 100):
                menu = app.activePopupWidget()
                if menu:
                    move(menu, 60, y)
            check(f"{name}: menu hovered")
            while app.activePopupWidget():
                app.activePopupWidget().close()
                wait()
            check(f"{name}: menu closed")
        if name == "services":
            page.properties(next(s for s in page.items if s.running))
            check("properties")
            log = w.dialog.log if getattr(w, "dialog", None) else next(t for t in app.topLevelWidgets() if t.isVisible() and hasattr(t, "log")).log
            log.show_log([(1e9 + i, i % 7, f"Line {i} " + "and some more words " * (i % 9)) for i in range(150)], "")
            log.window().busy = True                # no news meanwhile
            check("properties: log")
            wheel(log, 200, 100, 3)
            check("properties: log scrolled")
            drag(log, 130, 40, 200, 60)
            check("properties: log selected")
            log.window().reject()
            check("properties closed")
    if wanted and "window" not in wanted:
        return w.close()
    w.go("processes")
    still()
    wait(700)                   # figures that were asked for before
    w.toggle_nav()
    check("navigation collapsed")
    w.toggle_nav()
    check("navigation opened")
    for wide, high in ((600, 420), (1200, 700), (900, 560)):
        live()
        w.resize(wide + 2 * w.shadow, high + 2 * w.shadow)
        wait(400)
        still()
        wait(300)
        check(f"resized to {wide}x{high}")
    w.toggle_max()
    check("maximized")
    w.toggle_max()
    check("restored")
    w.run_dialog()
    check("run dialog")
    w.dialog.reject()
    check("run dialog closed")
    w.close()


run()
for line in bad + [repr(e) for e in errors]:
    print(line)
print("FAIL" if bad or errors else "ok", f"({len(bad)} stale, {len(errors)} errors)")
sys.exit(1 if bad or errors else 0)
