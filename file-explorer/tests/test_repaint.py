"""Looks for stale pixels: after each real action, what is on screen must equal a full repaint.
Needs a private X screen (it moves the pointer): DISPLAY=:N python3 tests/test_repaint.py --private-screen"""
import os
import sys
import tempfile
import time

if "--private-screen" not in sys.argv:
    print("skipped: run on a private X screen with --private-screen")
    sys.exit(0)

HOME = tempfile.mkdtemp(prefix="explorer-paint-", dir=os.environ.get("EXPLORER_TEST_DIR"))
os.environ.update(HOME=HOME, XDG_DATA_HOME=HOME + "/.data", XDG_CONFIG_HOME=HOME + "/.config", XDG_CACHE_HOME=HOME + "/.cache", QT_QPA_PLATFORM="xcb")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIR = HOME + "/files"
os.makedirs(DIR + "/sub")
for i in range(150):
    open(f"{DIR}/item {i:03} with a somewhat longer name.txt", "w").close()

import threading  # noqa: E402

from PyQt5.QtCore import QEvent, QObject, QPoint, Qt, pyqtSignal  # noqa: E402
from PyQt5.QtGui import QImage  # noqa: E402
from PyQt5.QtWidgets import QWidget  # noqa: E402
from Xlib import X, XK, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from explorer.app import create_app  # noqa: E402

app = create_app(["test"])
app.setCursorFlashTime(0)
from explorer.settings import S  # noqa: E402
from explorer.window import open_window  # noqa: E402

errors, bad = [], []
sys.excepthook = lambda k, v, tb: (errors.append(v), sys.__excepthook__(k, v, tb))


class Gui(QObject):
    """Menus run nested event loops, so a thread drives and the GUI thread only answers."""
    post = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.post.connect(lambda f: f(), Qt.QueuedConnection)

    def __call__(self, fn):
        done, out = threading.Event(), []
        self.post.emit(lambda: (out.append(fn()), done.set()))
        if not done.wait(10):
            raise RuntimeError("the window stopped answering")
        return out[0]


class NoTips(QObject):
    """A tooltip comes and goes by the clock and would count as a difference."""

    def eventFilter(self, _, e):
        return e.type() == QEvent.ToolTip


ui = Gui()
app.installEventFilter(NoTips(app))
xd = display.Display()
root = xd.screen().root
SIZE = root.get_geometry()


def pause(ms):
    time.sleep(ms / 1000)


def fake(kind, detail=0, **kw):
    xtest.fake_input(xd, kind, detail, **kw)
    xd.sync()
    pause(15)


def move(x, y):
    fake(X.MotionNotify, x=int(x), y=int(y))


def click(x, y, button=1):
    move(x, y)
    fake(X.ButtonPress, button)
    fake(X.ButtonRelease, button)


def wheel(x, y, ticks):
    for _ in range(abs(ticks)):
        click(x, y, 4 if ticks > 0 else 5)


def key(*names):
    codes = [xd.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
    for c in codes:
        fake(X.KeyPress, c)
    for c in reversed(codes):
        fake(X.KeyRelease, c)


def grab():
    return bytes(root.get_image(0, 0, SIZE.width, SIZE.height, X.ZPixmap, 0xffffffff).data)


def repaint_all():
    for top in app.topLevelWidgets():
        if top.isVisible():
            for c in [top] + top.findChildren(QWidget):
                QWidget.update(c)


def check(step, settle=400):
    pause(settle)
    seen = grab()
    ui(repaint_all)
    pause(120)
    true = grab()
    if seen != true:
        n = SIZE.width * 4
        rows = [y for y in range(SIZE.height) if seen[y * n:(y + 1) * n] != true[y * n:(y + 1) * n]]
        cols = [x for y in rows for x in range(SIZE.width) if seen[y * n + 4 * x:y * n + 4 * x + 4] != true[y * n + 4 * x:y * n + 4 * x + 4]]
        bad.append((step, (min(cols), rows[0], max(cols), rows[-1])))
        if os.environ.get("PAINT_DUMP"):
            for tag, data in (("seen", seen), ("true", true)):
                QImage(data, SIZE.width, SIZE.height, QImage.Format_RGB32).save(f"{os.environ['PAINT_DUMP']}/{len(bad)}-{tag}.png")


def at(widget, x, y):
    """Widget coordinates -> pixels on the screen."""
    def f():
        p, k = widget.mapToGlobal(QPoint(int(x), int(y))), widget.devicePixelRatioF()
        return p.x() * k, p.y() * k
    return ui(f)


def size(widget):
    return ui(lambda: (widget.width(), widget.height()))


w = open_window([DIR])
w.resize(1000 + 2 * w.SHADOW, 600 + 2 * w.SHADOW)
w.move(0, 0)
w.activateWindow()


def drive():
    pause(900)
    check("open")
    for mode in ("details", "list", "content", "tiles", "small", "medium", "large", "xl"):
        ui(lambda: w.tab.configure(mode=mode))
        pause(150)
        v = ui(lambda: w.view.viewport())
        vw, vh = size(v)
        mx, my = at(v, vw // 3, vh // 2)
        check(mode)
        wheel(mx, my, -3)
        check(mode + " scrolled")
        move(mx + 40, my + 40)
        check(mode + " hover", 200)
        wheel(mx, my, 2)
        check(mode + " hover after scroll")
        move(*at(v, vw - 8, 20))
        fake(X.ButtonPress, 1)
        for f in (.3, .6, .95):
            move(*at(v, vw * (1 - f * .6), vh * f))
        check(mode + " band", 300)
        fake(X.ButtonRelease, 1)
        check(mode + " band released")
        key("Home")
        check(mode + " keyboard")
    ui(lambda: w.tab.configure(mode="details"))
    pause(200)
    v = ui(lambda: w.view.viewport())
    click(*at(v, 60, 80))
    check("select")
    click(*at(v, 60, 120), 3)
    check("context menu")
    key("Escape")
    check("menu closed")
    key("F2")
    check("rename")
    key("Escape")
    check("rename cancelled")
    for b in (w.c_sort, w.c_view, w.c_new, w.c_more):
        click(*at(b, *[n // 2 for n in size(b)]))
        check("menu " + (ui(b.text) or "more"))
        key("Escape")
        check("menu closed " + (ui(b.text) or "more"))
    h = ui(lambda: w.view.header)
    edge = ui(lambda: w.view.row_left() + w.view.width_of("name"))
    move(*at(h, edge, 15))
    fake(X.ButtonPress, 1)
    move(*at(h, edge - 120, 15))
    fake(X.ButtonRelease, 1)
    check("column narrower")
    move(*at(w.grip, 2, 200))
    fake(X.ButtonPress, 1)
    move(*at(w.grip, 80, 200))
    fake(X.ButtonRelease, 1)
    check("nav pane wider")
    for pane in ("details", "preview", ""):
        ui(lambda: w.toggle_pane(pane or "preview"))
        check("pane " + (pane or "off"))
    key("Control_L", "t")
    check("new tab")
    move(*at(w.strip, 60, 20))
    check("tab hover", 200)
    key("Control_L", "Tab")
    check("switch tab")
    key("Control_L", "w")
    check("close tab")
    ui(lambda: w.resize(560 + 2 * w.SHADOW, 400 + 2 * w.SHADOW))
    check("small window")
    ui(lambda: w.resize(1100 + 2 * w.SHADOW, 700 + 2 * w.SHADOW))
    check("large window")
    click(*at(w.search, 40, 15))
    key("i")
    check("search", 900)
    key("Escape")
    check("search cleared", 700)
    for mode in ("light", "dark"):
        ui(lambda: S.__setitem__("theme", mode))
        check("theme " + mode)


def run():
    try:
        drive()
    except Exception as e:      # reported below, the app must still quit
        errors.append(repr(e))
    ui(app.quit)


threading.Thread(target=run, daemon=True).start()
app.exec_()
for step, rect in bad:
    print("STALE", step, rect)
print(f"{len(bad)} stale steps, {len(errors)} exceptions {errors[:3] if errors else ''}")
sys.stdout.flush()
os._exit(1 if bad or errors else 0)       # tearing Qt down under the driver thread can crash
