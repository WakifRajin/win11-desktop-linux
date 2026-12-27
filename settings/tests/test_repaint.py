"""Looks for leftovers on screen: after scrolling, hovering and resizing, what is shown must equal a full repaint.
Needs a private X screen, as it moves the pointer:  WIN11_REPAINT_DISPLAY=:64 python3 test_repaint.py  (also QT_SCALE_FACTOR=1.25, 2).
Arguments: page names, or "all"; without any, a short round over the busiest pages."""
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
HOME = tempfile.mkdtemp(prefix="settings-paint-")
atexit.register(shutil.rmtree, HOME, True)
os.environ.update(DISPLAY=os.environ["WIN11_REPAINT_DISPLAY"], XAUTHORITY="", QT_QPA_PLATFORM="xcb", GSETTINGS_BACKEND="memory",
                  HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_DATA_HOME=HOME + "/.local/share",
                  XDG_CACHE_HOME=HOME + "/.cache", XDG_RUNTIME_DIR=HOME, WIN11_SETTINGS_DRY="1")
os.environ.pop("WAYLAND_DISPLAY", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QEventLoop, QPoint, Qt  # noqa: E402
from PyQt5.QtGui import QCursor, QImage  # noqa: E402
from PyQt5.QtWidgets import QApplication, QWidget  # noqa: E402
from Xlib import X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from winsettings import catalog, updates  # noqa: E402
from winsettings.app import create_app  # noqa: E402
from winsettings.controls import Bar, ComboPopup, DropButton, Expander, Spinner  # noqa: E402

subprocess.run(["xrdb", "-merge"], input="Xft.dpi: 96\n", text=True)     # as a desktop sets it; else Qt guesses a scale like 1.0008, which leaves seams
app = create_app(["test"])
app.setCursorFlashTime(0)             # a blinking caret is not a leftover
from winsettings.glass import SIDE, TOP  # noqa: E402
from winsettings.window import SettingsWindow  # noqa: E402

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


def differ(a, b):
    """More than the rounding of a soft shade, which nobody can see."""
    return any(abs((a >> k & 255) - (b >> k & 255)) > 6 for k in (0, 8, 16))


def check(step):
    """Compares every visible window with a full repaint of itself."""
    wait(450)
    for x in app.allWidgets():
        if isinstance(x, (Bar, Spinner)):
            x.timer.stop()          # what moves by itself is not a leftover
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
                        if differ(before.pixel(x, y), after.pixel(x, y)):
                            xs.append(x)
                            ys.append(y)
            if not xs:
                continue
            name = f"{step} [{type(top).__name__}]"
            bad.append(f"{name}: {len(xs)} stale pixels in {min(xs)},{min(ys)}..{max(xs)},{max(ys)}")
            print(f"#{len(bad)} {bad[-1]}", flush=True)
            out = os.environ.get("WIN11_REPAINT_OUT")
            if out:
                before.save(f"{out}/{len(bad)}a.png")
                after.save(f"{out}/{len(bad)}b.png")


def stuck(step):
    """Nothing may stay lit that the pointer has left, as a card does when the page moves under it."""
    wait(100)
    at = QCursor.pos()
    for x in app.allWidgets():
        if x.isVisible() and x.underMouse() and not x.isWindow() and not x.rect().contains(x.mapFromGlobal(at)):
            bad.append(f"{step}: {type(x).__name__} stays highlighted after the pointer has left it")
            return


def run():
    w = SettingsWindow("home")
    w.show()
    w.activateWindow()
    wait(1500)
    pages = sys.argv[1:] or ["home", "display", "sound", "network", "bluetooth", "notifications", "about"]
    for name in (catalog.PAGES if pages == ["all"] else [catalog.resolve(x) for x in pages]):
        print("page", name, flush=True)
        start = time.time()
        w.go(name)
        took = time.time() - start
        if took > .15:
            print(f"slow: {name} took {took * 1000:.0f} ms to open")
        wait(700)
        end = time.time() + 15
        while updates.U.busy and time.time() < end:         # content still arriving is not a leftover
            wait(200)
        page = w.pages[name]
        check(f"{name}: opened")
        if page.sheet.width() > page.viewport().width():
            bad.append(f"{name}: page is {page.sheet.width() - page.viewport().width()} px wider than the window")
        width, height = page.width(), page.height()
        for y in range(20, min(height, 500), 60):
            move(page, width // 2, y)
        check(f"{name}: hovered")
        if page.verticalScrollBar().maximum():
            wheel(page, width // 2, height // 2, -4)
            wait(300)
            stuck(f"{name}: wheel down")
            check(f"{name}: wheel down, pointer inside")
            wheel(page, width // 2, height // 2, -3)
            move(w.title, 200, 20)
            check(f"{name}: wheel down, pointer gone")
            wheel(page, width // 2, height // 2, 12)
            check(f"{name}: wheel up")
            drag(page, width - 7, 40, 0, 200)
            check(f"{name}: scroll bar dragged")
            page.verticalScrollBar().setValue(0)
        for n, x in enumerate([x for x in page.sheet.findChildren(Expander) if x.isVisible()][:4]):
            x.toggle()
            check(f"{name}: expander {n} opened")
            x.toggle()
            check(f"{name}: expander {n} closed")
        drop = next((d for d in page.sheet.findChildren(DropButton) if d.isVisible() and d.isEnabled() and d.choices), None)
        if drop:
            page.ensureWidgetVisible(drop)
            wait(200)
            click(drop, drop.width() // 2, drop.height() // 2)
            check(f"{name}: list open")
            pop = app.activePopupWidget()
            if isinstance(pop, ComboPopup):
                move(pop, 60, 40)
                check(f"{name}: list hovered")
                area = pop.screen().availableGeometry().adjusted(-SIDE, -TOP, SIDE, TOP)
                if not area.contains(pop.geometry()):
                    bad.append(f"{name}: a list opens off the screen")
                pop.close()
            check(f"{name}: list closed")
    w.go("system")
    for wide, high in ((700, 500), (520, 440), (1180, 780)):
        w.resize(wide + 2 * w.shadow, high + 2 * w.shadow)
        wait(500)
        check(f"resized to {wide}x{high}")
        if w.narrow:
            w.toggle_nav()
            check(f"{wide}: navigation over the page")
            w.toggle_nav()
            check(f"{wide}: navigation gone")
    w.toggle_max()
    check("maximized")
    w.toggle_max()
    check("restored")
    move(w.search, 40, 16)
    click(w.search, 40, 16)
    w.search.setText("sound")
    check("search suggestions")
    w.search.clear()
    check("search cleared")
    w.close()


run()
for line in bad + [repr(e) for e in errors]:
    print(line)
print("FAIL" if bad or errors else "ok", f"({len(bad)} problems, {len(errors)} errors)")
sys.exit(1 if bad or errors else 0)
