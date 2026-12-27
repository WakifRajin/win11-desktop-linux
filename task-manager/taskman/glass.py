"""Acrylic for menus. The taskbar extension puts it behind them, so a menu only has to leave its inside empty, and is told on
the bus whether there will be something behind. Without the extension menus have a solid background."""
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QApplication

from . import wayland
from .theme import T

NAME, PATH = "io.github.WakifRajin.Win11Glass", "/io/github/WakifRajin/Win11Glass"
SIDE, TOP = 13, 11      # around the box of a menu; the extension counts on it


class _Glass:
    def __init__(self):
        self.size, self.known, self.keep = 0, False, None

    def watch(self):
        """Call once, early: the answer comes later, without holding anything up."""
        if self.keep is not None:
            return
        self.keep = ()
        try:
            from gi.repository import Gio, GLib
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        except Exception:
            return

        def take(size):
            if (size, True) != (self.size, self.known):
                self.size, self.known = size, True
                T.transparent = size != 0
                for w in QApplication.topLevelWidgets():
                    w.update()

        def got(_bus, result):
            try:
                take(bus.call_finish(result).unpack()[0])
            except GLib.Error:
                pass

        def here(*_):
            bus.call(NAME, PATH, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (NAME, "Glass")), None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None, got)

        def away(*_):
            self.size, self.known, T.transparent = 0, False, True

        def changed(_bus, _sender, _path, _iface, _signal, args):
            size = args.unpack()[1].get("Glass")
            if size is not None:
                take(size)
        self.keep = (Gio.bus_watch_name_on_connection(bus, NAME, Gio.BusNameWatcherFlags.NONE, here, away),
                     bus.signal_subscribe(NAME, "org.freedesktop.DBus.Properties", "PropertiesChanged", PATH, None, Gio.DBusSignalFlags.NONE, changed), here, away, changed)

    def behind(self, widget):
        # On X11 the two may count pixels differently.
        return self.size > 0 and (wayland.native() or abs(widget.devicePixelRatioF() - self.size) < .02)


GLASS = _Glass()


def paint_flyout(p, widget):
    """The background and shadow of a menu, which fills its window up to SIDE and TOP. Returns its box."""
    from .widgets import paint_shadow, rounded
    box = widget.rect().adjusted(SIDE, TOP, -SIDE, -TOP)
    paint_shadow(p, box.adjusted(1, 3, -1, -3), 14, 8, 62 if T.dark else 30)
    if not GLASS.behind(widget):
        rounded(p, box, 8, T.flyout, T.flyout_border)
        return box
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(Qt.black)
    p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
    p.drawRoundedRect(QRectF(box), 8, 8)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.setPen(QPen(QColor(255, 255, 255, 33) if T.dark else QColor(0, 0, 0, 36), 1))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(box).adjusted(.5, .5, -.5, -.5), 7.5, 7.5)
    p.restore()
    return box
