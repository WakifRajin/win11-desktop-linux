"""The little popup with a hint or the details of a file. Qt's own has square corners, opens under the
pointer and takes the mouse away from what it describes."""
from PyQt5.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PyQt5.QtGui import QFontMetrics, QGuiApplication, QPainter
from PyQt5.QtWidgets import QApplication, QWidget

from . import wayland
from .frames import Move
from .theme import T

SHADOW, SIDE, TOP, WIDEST = 8, 9, 6, 380
WRAP = Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap
ENDS = {QEvent.MouseButtonPress, QEvent.Wheel, QEvent.KeyPress, QEvent.WindowDeactivate, QEvent.DragEnter, QEvent.ContextMenu}


class Tip(QWidget):
    _one = None

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.text, self.rows, self.owner, self.area = "", [], None, None
        self.life = QTimer(self, singleShot=True, interval=8000, timeout=self.go)
        self.fade = Move(self, "windowOpacity")
        self.fade.setDuration(90)

    # -- for others -------------------------------------------------------------
    @classmethod
    def show_text(cls, pos, text, owner, area=None):
        """Below the pointer at pos, until it leaves area (in the owner's coordinates) or the owner."""
        if not text:
            cls.hide_text()
            return
        if cls._one is None:
            cls._one = cls()
        cls._one.come(pos, text, owner, area)

    @classmethod
    def hide_text(cls):
        if cls._one is not None:
            cls._one.go()

    @staticmethod
    def watch(widget):
        """Shows the widget's own toolTip() this way."""
        widget.installEventFilter(_watcher())

    # -- inside -----------------------------------------------------------------
    def come(self, pos, text, owner, area):
        if self.isVisible() and (text, owner) == (self.text, self.owner):
            self.area = area
            return
        self.text, self.owner, self.area = text, owner, area
        fm = QFontMetrics(T.font(12))
        y, wide, self.rows = TOP, 0, []
        for line in text.split("\n"):
            line = line if " " in line else fm.elidedText(line, Qt.ElideMiddle, WIDEST)
            r = fm.boundingRect(QRect(0, 0, WIDEST, 4000), int(WRAP), line)
            self.rows.append((line, y, r.height()))
            y, wide = y + r.height() + 2, max(wide, r.width())
        w, h = wide + 2 * SIDE + 1, y - 2 + TOP
        screen = (QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()).availableGeometry()
        x, top, over = pos.x() + 2, pos.y() + 22, pos.y() - 8
        if area is not None and area.height() <= 48:        # a row or a button is left in sight
            top = max(top, owner.mapToGlobal(area.bottomLeft()).y() + 5)
            over = min(over, owner.mapToGlobal(area.topLeft()).y() - 4)
        if top + h > screen.bottom() - 4:
            top = over - h
        x = max(screen.left() + 4, min(x, screen.right() - w - 4))
        if wayland.native() and self.isVisible():
            self.hide()         # it cannot be moved while it is shown
        fresh = not self.isVisible()
        self.setGeometry(x - SHADOW, max(screen.top() + 4, top) - SHADOW, w + 2 * SHADOW, h + 2 * SHADOW)
        self.update()
        self.life.start()
        if fresh:
            self.fade.stop()
            if wayland.native():
                wayland.attach(self, owner)
                self.show()
            else:
                self.setWindowOpacity(0)
                self.show()
                self.fade.setStartValue(0.0)
                self.fade.setEndValue(1.0)
                self.fade.start()
            QApplication.instance().installEventFilter(self)

    def go(self):
        if self.isVisible():
            QApplication.instance().removeEventFilter(self)
            self.life.stop()
            self.fade.stop()
            self.hide()
        self.owner = self.area = None

    def eventFilter(self, o, e):
        kind = e.type()
        if kind in ENDS or (o is self.owner and (
                kind in (QEvent.Leave, QEvent.Hide) or
                (kind == QEvent.MouseMove and self.area is not None and not self.area.contains(e.pos())))):
            self.go()
        return False

    def paintEvent(self, _):
        from .widgets import paint_shadow, rounded
        p = QPainter(self)
        box = self.rect().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        paint_shadow(p, box, SHADOW, 5, 48 if T.dark else 26)
        rounded(p, box, 5, T.tooltip, T.flyout_border)
        p.setFont(T.font(12))
        for i, (line, y, h) in enumerate(self.rows):
            p.setPen(T.text2 if i and ": " in line else T.text)
            p.drawText(QRect(box.x() + SIDE, box.y() + y, box.width() - 2 * SIDE + 1, h), int(WRAP), line)


class _Watcher(QObject):
    one = None

    def eventFilter(self, w, e):
        if e.type() == QEvent.ToolTip:
            Tip.show_text(e.globalPos(), w.toolTip(), w, w.rect())
            return True
        return False


def _watcher():
    if _Watcher.one is None:
        _Watcher.one = _Watcher()
    return _Watcher.one
