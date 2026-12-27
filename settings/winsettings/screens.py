"""Several displays, and displays that come and go."""
import ctypes

from PyQt5.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PyQt5.QtGui import QCursor, QGuiApplication, QWindow
from PyQt5.QtWidgets import QApplication

from . import wayland


def current():
    """The display in use: the one with the pointer, where other programs open their windows too."""
    return QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()


def room():
    """Where a new window can go: the display in use without the taskbar."""
    return wayland.room() or current().availableGeometry()


# What a shape can be called in a pointer theme: Qt asks for these, the last ones being the names of old X programs.
POINTERS = """left_ptr default top_left_arrow left_arrow up_arrow cross crosshair wait watch ibeam text xterm size_ver ns-resize v_double_arrow
    sb_v_double_arrow top_side bottom_side n-resize s-resize row-resize split_v size_hor ew-resize h_double_arrow sb_h_double_arrow left_side
    right_side e-resize w-resize col-resize split_h size_bdiag nesw-resize fd_double_arrow top_right_corner bottom_left_corner ne-resize sw-resize
    size_fdiag nwse-resize bd_double_arrow top_left_corner bottom_right_corner nw-resize se-resize size_all all-scroll fleur pointing_hand pointer
    hand1 hand2 forbidden not-allowed crossed_circle circle whats_this help left_ptr_help question_arrow left_ptr_watch half-busy progress
    openhand grab closedhand grabbing dnd-copy copy dnd-move move dnd-link link alias
    00000000000000020006000e7e9ffc3f 00008160000006810000408080010102 028006030e0e7ebffc7f7070c0600140 03b6e0fcb3499374a867c041f52298f0
    0426c94ea35c87780ff01dc239897213 043a9f68147c53184671403ffa811cc5 08e8e1c95fe2fc01f976f1e063a24ccd 14fef782d02440884392942c11205230
    208530c400c041818281048008011002 2870a09082c103050810ffdffffe0204 38c5dff7c7b8962045400281044508d2 50585d75b494802d0151028115016902
    5aca4d189052212118709018842178c0 5c6cd98b3f3ebcb1f9c7f1c204630408 9d800788f1b08800ae810202380a0822 c07385c7190e701020ff7ffffd08103c
    c7088f0f3e6c8088236ef8e1e3e70000 d9ce0ab605698f320427677b458ad60b e29285e634086352946a0e7090d73106 fcf1c3c7cd4491d801f1e1c78f100000""".split()


def refresh_pointers():
    """Gives the pointers that are loaded already the size of now; Qt keeps them as they were at the start (X11 only)."""
    if QApplication.platformName() != "xcb":
        return
    # Qt would load the shapes it has not used yet in the old size later on, so it loads all of them first.
    probe = QWindow()
    probe.create()
    for shape in range(Qt.LastCursor + 1):
        if shape != Qt.BlankCursor:
            probe.setCursor(QCursor(Qt.CursorShape(shape)))
    QApplication.sync()
    try:
        x11, cur, fix = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXcursor.so.1"), ctypes.CDLL("libXfixes.so.3")
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        cur.XcursorLibraryLoadCursor.restype = ctypes.c_ulong
        cur.XcursorLibraryLoadCursor.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        fix.XFixesChangeCursorByName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p]
        x11.XFreeCursor.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        display = x11.XOpenDisplay(None)        # a new connection knows the size of now
    except (OSError, AttributeError):
        return
    if not display:
        return
    for name in POINTERS:
        pointer = cur.XcursorLibraryLoadCursor(display, name.encode())
        if pointer:
            fix.XFixesChangeCursorByName(display, pointer, name.encode())
            x11.XFreeCursor(display, pointer)
    x11.XCloseDisplay(display)
    probe.destroy()


class FollowScale(QObject):
    """Keeps open windows right when the scale changes, as it does when a display is plugged in.

    Qt then draws in the new scale but leaves the real window as large as it was, and goes on
    believing its old size. So the contents fill a corner of the window, or do not fit in it.
    """

    def __init__(self, app):
        super().__init__(app)
        self.sizes = {}
        self.pointers = QTimer(self, singleShot=True, interval=500)
        self.pointers.timeout.connect(refresh_pointers)
        self._watch_pointer_size()
        self.wait = QTimer(self, singleShot=True, interval=120)      # the changes come one by one
        self.wait.timeout.connect(self.reframe)
        self.then = QTimer(self, singleShot=True, interval=120)
        self.then.timeout.connect(self.refit)
        app.screenAdded.connect(self._listen)
        for s in app.screens():
            self._listen(s)

    def _listen(self, screen):
        screen.logicalDotsPerInchChanged.connect(lambda _: self.wait.start())
        if wayland.native():
            screen.geometryChanged.connect(lambda _: self.wait.start())

    def _watch_pointer_size(self):
        from gi.repository import Gio
        source = Gio.SettingsSchemaSource.get_default()
        if source and source.lookup("org.gnome.desktop.interface", True):
            self.look = Gio.Settings.new("org.gnome.desktop.interface")
            for key in ("cursor-size", "cursor-theme"):
                self.look.connect("changed::" + key, lambda *_: self.pointers.start())

    @staticmethod
    def _windows():
        return [w for w in QApplication.topLevelWidgets() if w.windowHandle() and w.isVisible() and w.windowType() != Qt.Desktop
                and not w.testAttribute(Qt.WA_X11NetWmWindowTypeDesktop)]        # those cover a display, and see to it themselves

    def reframe(self):
        """The shadows first: the window manager changes the size of a window when its shadow changes."""
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        if wayland.native():
            wayland.follow_scale()
            return
        self.sizes = {}
        for w in self._windows():
            if w.windowType() in (Qt.Popup, Qt.ToolTip):
                w.close()
                continue
            self.sizes[w] = w.size()
            if hasattr(w, "_sync_shadow"):
                w._sync_shadow()
        self.then.start()
        self.pointers.start()

    def refit(self):
        for w in self._windows():
            handle = w.windowHandle()
            # Asking for the size it has already does nothing, so it takes two steps. The window
            # manager answers with the real size, also when it is the one to decide, as for a maximized window.
            size, least = self.sizes.get(w, w.size()), handle.minimumSize()
            if abs(size.width() - w.width()) > 64 or abs(size.height() - w.height()) > 64:
                size = w.size()     # more than a shadow: somebody else has given it a new size meanwhile
            handle.setMinimumSize(QSize(0, 0))
            handle.resize(size + QSize(1, 1))
            handle.resize(size)
            handle.setMinimumSize(least)
            if hasattr(w, "_sync_shadow"):
                w._sync_shadow()
            w.update()
            for child in w.findChildren(QObject):
                if child.isWidgetType():
                    child.update()
        self.sizes = {}
