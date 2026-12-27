"""The part of every display that no panel covers. Qt only knows it when there is a single display."""
from PyQt5.QtCore import QObject, QRect, QSocketNotifier, pyqtSignal
from PyQt5.QtWidgets import QApplication

from . import wayland


class WorkAreas(QObject):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.x, self.known = None, {}
        if wayland.native():
            from gi.repository import Gio
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            self.bus.signal_subscribe(None, wayland.NAME, "AreasChanged", wayland.PATH, None, Gio.DBusSignalFlags.NONE, lambda *_: self.changed.emit())
            self.bus.signal_subscribe(None, wayland.DISPLAYS, "MonitorsChanged", None, None, Gio.DBusSignalFlags.NONE, lambda *_: self.changed.emit())
            Gio.bus_watch_name_on_connection(self.bus, wayland.NAME, Gio.BusNameWatcherFlags.NONE, lambda *_: self.changed.emit(), None)
        if QApplication.platformName() != "xcb":
            return
        try:
            from Xlib import X, display
            self.x = display.Display()
            self.root = self.x.screen().root
            self.root.change_attributes(event_mask=X.PropertyChangeMask)
            self.x.flush()
        except Exception:       # without python3-xlib the size of the screen has to do
            self.x = None
            return
        self.listen = QSocketNotifier(self.x.fileno(), QSocketNotifier.Read, self)
        self.listen.activated.connect(self._read)

    def _read(self, *_):
        ours = False
        try:
            while self.x.pending_events():
                e = self.x.next_event()
                ours = ours or self.x.get_atom_name(getattr(e, "atom", 0) or 1).startswith(("_GTK_WORKAREAS", "_NET_WORKAREA"))
        except Exception:       # the X server went away; so will we
            self.listen.setEnabled(False)
            return
        if ours:
            self.changed.emit()

    def _all(self):
        from Xlib import X

        def values(name):
            p = self.root.get_full_property(self.x.intern_atom(name), X.AnyPropertyType)
            return list(p.value) if p else []
        desk = (values("_NET_CURRENT_DESKTOP") or [0])[0]
        v = values(f"_GTK_WORKAREAS_D{desk}") or values("_NET_WORKAREA")[:4]
        return [QRect(*v[i:i + 4]) for i in range(0, len(v) - 3, 4)]

    def of(self, screen):
        """The free part of a screen, relative to its corner, in Qt's own units."""
        full, k = screen.geometry(), screen.devicePixelRatio()
        best = None
        if wayland.native():
            best = next(iter(wayland.areas([screen.name()])), None) or self.known.get(screen.name())     # a locked screen has no extensions
            if best and not best.isEmpty():
                self.known[screen.name()] = best
                return best
            best = None
        if self.x:
            native = QRect(full.x(), full.y(), round(full.width() * k), round(full.height() * k))
            try:
                for r in self._all():
                    r = r.intersected(native)
                    if best is None or r.width() * r.height() > best.width() * best.height():
                        best = r
            except Exception:
                best = None
        if best is None or best.isEmpty():
            return screen.availableGeometry().translated(-full.topLeft())
        x, y = round((best.x() - full.x()) / k), round((best.y() - full.y()) / k)
        return QRect(x, y, int(best.width() / k), int(best.height() / k))
