"""Running as a Wayland program, so that windows are sharp on displays with a scale such as 125%.

With fractional scaling on, GNOME draws X11 programs at 100% and stretches them. The taskbar extension helps with what a Wayland
program cannot do for itself: the shadow, staying on top, and the list of windows. Without it, or in an
X11 session, everything runs on X11 (or XWayland) as before.
"""
import os
import time

from PyQt5 import sip
from PyQt5.QtCore import QEvent, QLibraryInfo, QObject, QPointF, QRect, Qt, QTimer
from PyQt5.QtGui import QCursor, QWheelEvent
from PyQt5.QtWidgets import QApplication

EXTENSION = "win11-taskbar@azwad.local"
NAME, PATH = "io.github.WakifRajin.Win11Shell", "/io/github/WakifRajin/Win11Shell"
DISPLAYS = "org.gnome.Mutter.DisplayConfig"
EDGE = 4        # how far inside the window its edges reach


def _call(name, path, iface, method, args=None, timeout=1500):
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(name, path, iface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, timeout, None).unpack()


def _helper():
    from gi.repository import GLib
    try:
        return _call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (NAME,)))[0]
    except GLib.Error:
        return False


def wanted():
    if not os.environ.get("WAYLAND_DISPLAY") or os.environ.get("QT_QPA_PLATFORM") or os.environ.get("WIN11_X11"):
        return False
    if not os.path.exists(os.path.join(QLibraryInfo.location(QLibraryInfo.PluginsPath), "platforms/libqwayland-generic.so")):
        return False
    return _helper()


def expected():
    """Is the extension on, and fractional scaling? At login, and on a locked screen, it can be away all the same."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    if not source or not source.lookup("org.gnome.shell", True):
        return False
    shell, mutter = Gio.Settings.new("org.gnome.shell"), Gio.Settings.new("org.gnome.mutter")
    old = "experimental-features"       # since GNOME 51 it is no experiment any more, but always on
    scaling = not mutter.props.settings_schema.has_key(old) or "scale-monitor-framebuffer" in mutter.get_strv(old)
    return scaling and EXTENSION in shell.get_strv("enabled-extensions") and EXTENSION not in shell.get_strv("disabled-extensions") \
        and not shell.get_boolean("disable-user-extensions")


def _up():
    """Does the extension run already? Then one that does not answer is an old version, until the next login."""
    from gi.repository import GLib
    try:
        info = _call("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions", "org.gnome.Shell.Extensions", "GetExtensionInfo", GLib.Variant("(s)", (EXTENSION,)))[0]
        return info.get("state") == 1
    except GLib.Error:
        return False


def host_desktop(launcher, patience=8):
    """Has the extension start the desktop icons, as only it can make them the desktop. False when they are to run on X11."""
    if not os.environ.get("WAYLAND_DISPLAY") or os.environ.get("QT_QPA_PLATFORM") or os.environ.get("WIN11_X11"):
        return False
    from gi.repository import GLib
    end = time.monotonic() + patience
    while not wanted():
        if not expected() or _up() or time.monotonic() > end:
            return False
        time.sleep(.1)
    answer = ask("Desktop", GLib.Variant("(s)", (launcher,)))
    return bool(answer and answer[0])


def platform(native=True):
    """The arguments that make Qt use the right kind of window."""
    if native and wanted():
        _pointer()
        return ["-platform", "wayland"]
    if os.environ.get("DISPLAY") and not os.environ.get("QT_QPA_PLATFORM"):
        return ["-platform", "xcb"]         # window shadows and snapping need X11 or XWayland
    return []


def _pointer():
    """Qt does not ask GNOME for the pointer's theme and size."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    if source and source.lookup("org.gnome.desktop.interface", True):
        look = Gio.Settings.new("org.gnome.desktop.interface")
        os.environ["XCURSOR_SIZE"], os.environ["XCURSOR_THEME"] = str(look.get_int("cursor-size")), look.get_string("cursor-theme")


def native():
    return QApplication.platformName().startswith("wayland")


def ask(method, args=None):
    """Something only the extension can do; None when it is not there."""
    from gi.repository import GLib
    try:
        return _call(NAME, PATH, NAME, method, args)
    except GLib.Error:
        return None


def room():
    """The free part of the display in use; None when it is for Qt to say."""
    answer = ask("Room") if native() else None
    return QRect(*answer[0]) if answer else None


def beside(menu):
    """The room to the left and right of an open menu, up to the edges of its display. A Wayland program does not know where
    its menus are, and one that has no room is pushed over the one before. None when it is for Qt to say."""
    from gi.repository import GLib
    answer = ask("Beside", GLib.Variant("(iii)", (os.getpid(), menu.width(), menu.height()))) if native() else None
    return answer if answer and min(answer) >= 0 else None


def main_of(names):
    """The main one of these displays. GNOME 50 calls two of them so after a change, but the extension knows."""
    from gi.repository import GLib
    answer = ask("MainOf", GLib.Variant("(as)", (names,)))
    return answer[0] if answer and answer[0] else names[0]


def main_screen():
    """Wayland tells nobody which display is the main one, and Qt takes the first it hears of. GNOME knows."""
    from gi.repository import GLib
    if native():
        try:
            _serial, _monitors, logical, _props = _call(DISPLAYS, "/org/gnome/Mutter/DisplayConfig", DISPLAYS, "GetCurrentState")
            names = [m[0] for _x, _y, _scale, _turn, primary, monitors, _p in logical if primary for m in monitors]
            if len(names) > 1:
                names = [main_of(names)]
            for s in QApplication.screens():
                if s.name() in names:
                    return s
        except (GLib.Error, ValueError):
            pass
    return QApplication.primaryScreen()


def areas(names):
    """The free part of the displays with these names, each from its own corner."""
    from gi.repository import GLib
    answer = ask("Areas", GLib.Variant("(as)", (names,)))
    return [QRect(*r) for r in answer[0]] if answer else []


def bring_up(window):
    """A Wayland program may not come to the front by itself."""
    if native():
        from gi.repository import GLib
        ask("Raise", GLib.Variant("(i)", (os.getpid(),)))


class Switch:
    """Calls change() when what runs on Wayland had better run on X11 from now on, or the other way round."""

    def __init__(self, change):
        from gi.repository import Gio
        self.change, self.was_away, self.timer = change, False, QTimer(singleShot=True, interval=4000)
        self.timer.timeout.connect(lambda: expected() or self.change())
        self.watch = Gio.bus_watch_name(Gio.BusType.SESSION, NAME, Gio.BusNameWatcherFlags.NONE, self._here, self._away)

    def _here(self, *_):
        self.timer.stop()
        if self.was_away and not native():      # only when it has just come, or this would never end
            self.change()

    def _away(self, *_):
        self.was_away = True
        if native():
            self.timer.start()


def follow_scale():
    """Qt keeps drawing an open window in the scale it opened with, until its native window is made anew. The
    extension puts that where the old one was. Returns whether there was anything to do."""
    from gi.repository import GLib
    shown = [w for w in QApplication.topLevelWidgets() if w.isVisible() and w.windowHandle() and w.windowType() != Qt.Desktop]
    for w in [w for w in shown if w.windowType() in (Qt.Popup, Qt.ToolTip)]:
        w.close()
        shown.remove(w)
    if all(w.windowHandle().devicePixelRatio() == w.windowHandle().screen().devicePixelRatio() for w in shown):
        return False
    levels = {}
    for w in shown:
        levels.setdefault(_level(w), []).append(w)
    ask("Remember", GLib.Variant("(i)", (os.getpid(),)))
    # Qt asks dialogs to close when the window they belong to goes.
    keep = _KeepOpen(QApplication.instance())
    for w in shown:
        w.windowHandle().installEventFilter(keep)
    for n in sorted(levels, reverse=True):
        for w in levels[n]:
            w.windowHandle().destroy()
    QTimer.singleShot(150 * len(levels), keep.deleteLater)
    for step, n in enumerate(sorted(levels)):
        QTimer.singleShot(150 * step, lambda n=n: [_reappear(w) for w in levels[n]])
    return True


class _KeepOpen(QObject):
    def eventFilter(self, _o, e):
        return e.type() == QEvent.Close


def _level(w):
    """0 for a window, 1 for its dialogs, 2 for theirs."""
    up = w.parentWidget().window() if w.parentWidget() else None
    return 1 + _level(up) if up is not None and up.windowHandle() and up.isWindow() else 0


def _reappear(w):
    if not sip.isdeleted(w) and w.windowHandle():
        w.windowHandle().show()
        w.update()


def keep_above(on):
    from gi.repository import GLib
    ask("Above", GLib.Variant("(ib)", (os.getpid(), on)))


def start(app, window_class):
    """Call before the first window."""
    from . import popups
    from .glass import GLASS
    GLASS.watch()
    popups.start(app)
    if native():
        todo = [window_class]
        for c in todo:
            c.SHADOW = 0
            todo += c.__subclasses__()      # dialogs have a shadow of their own
        app.edges, app.wheel, app.whole = Edges(window_class, app), Wheel(app), Whole(app)


def settle(window):
    """A Wayland program is not told where its windows are. Menus and hints are placed as if each window
    were at the top left of its display: then there is never less room for them than Qt believes."""
    handle = window.windowHandle()
    if not native() or not handle:
        return
    if not window.property("settled"):
        window.setProperty("settled", True)
        handle.screenChanged.connect(lambda _: settle(window))
    if handle.screen():
        window.move(handle.screen().geometry().topLeft())


def attach(popup, owner):
    """Says which window a popup belongs to; without that it would become a window of its own."""
    if native() and owner is not None:
        popup.winId()
        popup.windowHandle().setTransientParent(owner.window().windowHandle())


class Whole(QObject):
    """Qt prepares menus, hints and windows for the first display it knows. On one with another scale it changes over
    after drawing, throws that away without a word, and draws only what changes from then on. So the first change
    after that takes all the rest along, in the same frame."""

    def __init__(self, app):
        super().__init__(app)
        app.installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() in (QEvent.UpdateRequest, QEvent.Show) and o.isWidgetType() and o.isWindow() and o.windowHandle():
            now, was = o.windowHandle().devicePixelRatio(), o.property("drawn")
            if now != was:
                o.setProperty("drawn", now)
                if was is not None:
                    o.update()
        return False


class Wheel(QObject):
    """Qt says once that scrolling begins and never that it ends, and until then all of it goes to the widget it began on,
    even one that is hidden by now. Without a phase it goes to what is under the pointer, as on X11."""

    def __init__(self, app):
        super().__init__(app)
        app.installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() != QEvent.Wheel or not o.isWindowType() or e.phase() == Qt.NoScrollPhase:
            return False
        if not e.pixelDelta().isNull() or not e.angleDelta().isNull():
            top, at = next((w for w in QApplication.topLevelWidgets() if w.windowHandle() is o), None), e.globalPosition().toPoint()
            popup = QApplication.activePopupWidget()
            if popup and popup is not top:
                top = popup
            w = top and (top.childAt(top.mapFromGlobal(at)) or top)
            while w:        # Qt hands only events of its own on to the parents
                here = QWheelEvent(QPointF(w.mapFromGlobal(at)), e.globalPosition(), e.pixelDelta(), e.angleDelta(), e.buttons(),
                                   e.modifiers(), Qt.NoScrollPhase, e.inverted(), e.source())
                here.setTimestamp(e.timestamp())
                QApplication.sendEvent(w, here)
                w = None if here.isAccepted() or sip.isdeleted(w) or w.isWindow() else w.parentWidget()
        return True


class Edges(QObject):
    """The edges to resize a window by. On X11 they are outside, in the shadow; here they are the outermost
    pixels, and are looked after before anything inside the window hears of the pointer."""
    SHAPES = {int(Qt.LeftEdge): Qt.SizeHorCursor, int(Qt.RightEdge): Qt.SizeHorCursor, int(Qt.TopEdge): Qt.SizeVerCursor, int(Qt.BottomEdge): Qt.SizeVerCursor,
              int(Qt.LeftEdge | Qt.TopEdge): Qt.SizeFDiagCursor, int(Qt.RightEdge | Qt.BottomEdge): Qt.SizeFDiagCursor,
              int(Qt.RightEdge | Qt.TopEdge): Qt.SizeBDiagCursor, int(Qt.LeftEdge | Qt.BottomEdge): Qt.SizeBDiagCursor}
    KINDS = {QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick, QEvent.Leave, QEvent.Hide, QEvent.Enter}

    def __init__(self, window_class, app):
        super().__init__(app)
        self.window_class, self.shape, self.held = window_class, None, None
        app.installEventFilter(self)

    def at(self, window, pos):
        """The edges at pos, a little wider around the corners."""
        if not window.resizable or not window.floating or window.isFullScreen():
            return Qt.Edges()
        w, h, k = window.width(), window.height(), 12
        x, y = pos.x(), pos.y()
        near = x < EDGE or y < EDGE or x >= w - EDGE or y >= h - EDGE
        edges = Qt.Edges()
        if near:
            edges |= Qt.LeftEdge if x < k and (x < EDGE or y < k or y >= h - k) else Qt.Edges()
            edges |= Qt.RightEdge if x >= w - k and (x >= w - EDGE or y < k or y >= h - k) else Qt.Edges()
            edges |= Qt.TopEdge if y < k and (y < EDGE or x < k or x >= w - k) else Qt.Edges()
            edges |= Qt.BottomEdge if y >= h - k and (y >= h - EDGE or x < k or x >= w - k) else Qt.Edges()
        return edges

    def show(self, shape):
        if shape == self.shape:
            return
        if shape is None:
            QApplication.restoreOverrideCursor()
        elif self.shape is None:
            QApplication.setOverrideCursor(QCursor(shape))
        else:
            QApplication.changeOverrideCursor(QCursor(shape))
        self.shape = shape

    def eventFilter(self, o, e):
        if e.type() not in self.KINDS or not o.isWindowType():
            return False
        window = next((w for w in QApplication.topLevelWidgets() if w.windowHandle() is o), None) if self.shape is not None or e.type() in (
            QEvent.MouseMove, QEvent.MouseButtonPress) else None
        if e.type() in (QEvent.Leave, QEvent.Hide):
            self.held = None
            self.show(None)
            return False
        if not isinstance(window, self.window_class) or QApplication.activePopupWidget():
            if e.type() != QEvent.MouseButtonRelease:
                self.show(None)
            return False
        if e.type() == QEvent.MouseMove:
            if self.held and e.buttons() & Qt.LeftButton:
                edges, pos = self.held
                if (e.pos() - pos).manhattanLength() > 2:
                    self.held = None
                    self.show(None)
                    o.startSystemResize(edges)
                return True
            self.held = None
            edges = self.at(window, e.pos()) if not e.buttons() else Qt.Edges()
            self.show(self.SHAPES.get(int(edges)))
            return bool(int(edges))
        if e.type() == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            edges = self.at(window, e.pos())
            if int(edges):
                self.held = (edges, e.pos())
                return True
        if e.type() == QEvent.MouseButtonRelease and self.held:
            self.held = None
            return True
        return False
