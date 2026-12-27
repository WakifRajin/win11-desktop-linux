"""Keys while a menu of an X11 program is open.

Qt takes the whole keyboard for a menu on X11, so neither the Windows key nor Alt+Tab or Print do anything until it is closed. A
program with the focus gets the keys of its menus anyway: then the keyboard is given back, and when the desktop takes a
key, the menus close, as in Windows. They have to, as they also hold the pointer, which Start and the like need."""
import ctypes
import os

from PyQt5.QtCore import QAbstractNativeEventFilter, QEvent, QObject, Qt, QTimer
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import QApplication, QWidget

FOCUS_IN, FOCUS_OUT = 9, 10
NORMAL, BY_GRAB, BY_UNGRAB = 0, 1, 2


class _FocusEvent(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint8), ("detail", ctypes.c_uint8), ("sequence", ctypes.c_uint16), ("window", ctypes.c_uint32), ("mode", ctypes.c_uint8)]


class _Events(QAbstractNativeEventFilter):
    """Looks for another program that takes the keyboard, or for a window that takes the focus. Only there while a menu is open."""

    def __init__(self, taken):
        super().__init__()
        self.taken, self.ready = taken, False

    def nativeEventFilter(self, _kind, message):
        e = _FocusEvent.from_address(int(message))
        kind = e.type & 0x7f
        if kind == FOCUS_IN and e.mode == BY_UNGRAB:
            self.ready = True           # what Qt and we did ourselves is over
        elif kind == FOCUS_OUT and e.mode in (NORMAL, BY_GRAB) and self.ready:
            self.ready = False
            QTimer.singleShot(0, self.taken)
        return False, 0


class Popups(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.events, self.watching = app, _Events(self.close), False
        self.later = QTimer(self, singleShot=True, interval=0, timeout=self._give_back)
        app.installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() in (QEvent.Show, QEvent.Hide) and isinstance(o, QWidget) and o.windowType() == Qt.Popup:
            self.events.ready = False
            self.later.start()          # Qt takes the keyboard after this, also for the menu that is left when a submenu closes
        return False

    def _give_back(self):
        popup = QApplication.activePopupWidget()
        window = popup.windowHandle() if popup else None
        if bool(window) != self.watching:
            self.watching = bool(window)
            (self.app.installNativeEventFilter if window else self.app.removeNativeEventFilter)(self.events)
        if window and QGuiApplication.focusWindow():
            window.setKeyboardGrabEnabled(True)         # so that an end of it is told in any case
            window.setKeyboardGrabEnabled(False)

    def listen(self):
        """In a Wayland session X11 programs hear nothing of such a key. The taskbar extension tells."""
        from gi.repository import Gio, GLib

        from .glass import NAME, PATH
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        except GLib.Error:
            return
        self.heard = lambda *_: QTimer.singleShot(0, self.close)
        bus.signal_subscribe(NAME, NAME, "Close", PATH, None, Gio.DBusSignalFlags.NONE, self.heard)

    @staticmethod
    def close():
        for _ in range(20):
            popup = QApplication.activePopupWidget()
            if not popup:
                break
            popup.close()
        QApplication.sync()


def start(app):
    if app.platformName() == "xcb":
        app.popups = Popups(app)
        if os.environ.get("WAYLAND_DISPLAY"):
            app.popups.listen()
