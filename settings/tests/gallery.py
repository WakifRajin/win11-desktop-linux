"""Draws every page into a folder, without showing a window: gallery.py OUT [light|dark] [WIDTHxHEIGHT] [page...]

Nothing is changed: settings live in memory, commands that change something are only noted down.
"""
import os
import sys
import tempfile
import time

os.environ.update(QT_QPA_PLATFORM=os.environ.get("WIN11_TEST_PLATFORM", "offscreen"), GSETTINGS_BACKEND="memory", WIN11_SETTINGS_DRY="1", XDG_CONFIG_HOME=tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtCore import QEvent, QObject
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QWidget

from winsettings import catalog
from winsettings.app import create_app
from winsettings.system import INTERFACE, G


def main():
    out, mode = sys.argv[1], (sys.argv[2:] or ["dark"])[0]
    w, h = map(int, (sys.argv[3:] or ["1180x900"])[0].split("x"))
    pages = sys.argv[4:] or list(catalog.PAGES)
    os.makedirs(out, exist_ok=True)
    G(INTERFACE).set("color-scheme", "prefer-dark" if mode == "dark" else "prefer-light")
    G(INTERFACE).set("enable-animations", False)
    app = create_app(["settings"])
    from winsettings.window import SettingsWindow
    win = SettingsWindow("home")
    win.show()
    win.resize(w + 2 * win.SHADOW, h + 2 * win.SHADOW)
    bad = []

    class Stray(QObject):
        def eventFilter(self, w, e):
            if e.type() == QEvent.Show and isinstance(w, QWidget) and w.isWindow() and w is not win:
                bad.append(f"a stray window: {type(w).__name__} {w.findChild(QWidget)}")
            return False
    stray = Stray()
    app.installEventFilter(stray)
    sys.excepthook = lambda t, v, tb: (bad.append(repr(v)), sys.__excepthook__(t, v, tb))
    for name in pages:
        start = time.monotonic()
        win.go(name)
        took = time.monotonic() - start
        QTest.qWait(1500 if len(pages) < 12 else 350)
        app.processEvents()         # a list that has just arrived is laid out first
        win.grab().save(f"{out}/{name}-{mode}.png")
        if took > .25:
            print(f"{name}: {took * 1000:.0f} ms to open")
        page = win.pages[name]
        if page.sheet.width() > page.viewport().width():
            bad.append(f"{name} needs {page.sheet.width()} px, has {page.viewport().width()}")
    del app
    print("errors:", bad) if bad else print("ok", len(pages))
    sys.stdout.flush()
    os._exit(1 if bad else 0)


main()
