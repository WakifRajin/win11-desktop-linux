"""The part of every display that no panel covers. Qt only knows it when there is a single display."""
from PyQt5.QtCore import QObject, QRect, QSocketNotifier, pyqtSignal
from PyQt5.QtWidgets import QApplication


class WorkAreas(QObject):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.x = None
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
