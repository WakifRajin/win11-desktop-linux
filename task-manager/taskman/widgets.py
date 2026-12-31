"""Reusable Windows 11 style building blocks."""
from PyQt5.QtCore import (QEvent, QEventLoop, QPoint, QPointF, QRect, QRectF, QSize, Qt,
                          pyqtSignal)
from PyQt5.QtGui import QBrush, QColor, QFont, QFontMetrics, QGuiApplication, QImage, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PyQt5.QtWidgets import (QAbstractButton, QAbstractScrollArea, QAction, QApplication, QCheckBox, QHBoxLayout, QLabel,
                             QLineEdit, QMenu, QScrollBar, QSizePolicy, QStyle, QStyleOptionSlider, QVBoxLayout, QWidget)

from . import screens, wayland, x11
from .frames import Beat
from .glide import Glide
from .icons import app_icon, art, glyph
from .glass import paint_flyout
from .theme import T
from .tip import Tip


def app_stylesheet():
    return f"""
    QAbstractScrollArea::corner {{ background: transparent; border: 0; }}
    QLabel {{ color: {T.css('text')}; background: transparent; }}
    QLineEdit, QPlainTextEdit {{ background: {T.css('field')}; color: {T.css('text')}; border: 1px solid {T.css('field_border')};
        border-radius: 4px; padding: 0 9px; selection-background-color: {T.css('select')}; selection-color: white; }}
    QLineEdit:focus {{ background: {T.css('field_focus')}; }}
    QLineEdit:disabled {{ color: {T.css('disabled')}; }}
    """


def rounded(p, rect, radius, fill=None, border=None):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(rect)
    if border is not None:
        r.adjust(.5, .5, -.5, -.5)
    p.setPen(QPen(border, 1) if border is not None else Qt.NoPen)
    p.setBrush(fill if fill is not None else Qt.NoBrush)
    p.drawRoundedRect(r, radius, radius)
    p.restore()


def elide(font, text, width, mode=Qt.ElideRight):
    return QFontMetrics(font).elidedText(text, mode, max(0, int(width)))


def focus_ring(p, rect, radius=4):
    rounded(p, QRectF(rect).adjusted(.5, .5, -.5, -.5), radius, None, T.text)


def paint_shadow(p, inner, margin, radius, strength):
    """Soft shadow made of one-pixel rings, darkest next to the window."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(Qt.NoBrush)
    for i in range(margin):
        a = strength * (1 - i / margin) ** 2.4
        p.setPen(QPen(QColor(0, 0, 0, int(a)), 1.2))
        r = QRectF(inner).adjusted(-i - .5, -i - .5, i + .5, i + .5)
        p.drawRoundedRect(r, radius + i, radius + i)
    p.restore()


# ------------------------------------------------------------------- window frame
def let_go(e):
    """The window manager keeps the release of the button for itself, so Qt has to be told that it is up."""
    at = QPointF(e.globalPos())
    for w in QGuiApplication.topLevelWindows():
        if w.isVisible() and w.geometry().contains(e.globalPos()):
            QApplication.postEvent(w, QMouseEvent(QEvent.MouseButtonRelease, QPointF(w.mapFromGlobal(e.globalPos())), at, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))


class HoldToMove:
    """Moves or resizes a window once the pointer moves with the button down. When that starts with the press,
    a plain click leaves Qt waiting for a release that only the window manager saw: the resize cursor stays
    and nothing lights up under the pointer any more."""

    def __init__(self):
        self.at = self.start = None

    def press(self, e, start):
        self.at, self.start = e.globalPos(), start

    def move(self, e):
        """True while the button is held down on it."""
        if self.start is None or not e.buttons() & Qt.LeftButton:
            self.start = None
            return False
        if (e.globalPos() - self.at).manhattanLength() > 3:
            start, self.start = self.start, None
            start()
            let_go(e)
        return True

    def release(self):
        self.start = None


class FluentWindow(QWidget):
    """Frameless window with Windows 11 corners, border, shadow and resize edges."""
    SHADOW, RADIUS, GRIP = 22, 8, 7
    resizable = True

    def __init__(self, parent=None, flags=Qt.Window):
        super().__init__(parent, flags | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.hold = HoldToMove()
        self.setWindowIcon(app_icon())
        self._apply_margins()
        T.changed.connect(self._theme_changed)

    def _theme_changed(self):
        self.update()

    @property
    def floating(self):
        return not self.windowState() & (Qt.WindowMaximized | Qt.WindowFullScreen)

    @property
    def shadow(self):
        return self.SHADOW if self.floating else 0

    def inner(self):
        m = self.shadow
        return self.rect().adjusted(m, m, -m, -m)

    def _apply_margins(self):
        m = self.shadow
        self.setContentsMargins(m, m, m, m)

    def _sync_shadow(self):
        x11.set_shadow(self, self.shadow, self.GRIP if self.resizable else 0)

    def showEvent(self, e):
        super().showEvent(e)
        self._sync_shadow()
        wayland.settle(self)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.isVisible():
            self._sync_shadow()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange:
            self._apply_margins()
            self._sync_shadow()
        if e.type() in (QEvent.WindowStateChange, QEvent.ActivationChange):
            self.update()

    # -- painting -----------------------------------------------------------
    def body_path(self, rect, top=False, bottom=False):
        """rect as a path, rounded where it touches the window's corners."""
        r = self.RADIUS if self.floating else 0
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        path = QPainterPath()
        rt, rb = (r if top else 0), (r if bottom else 0)
        path.moveTo(x + rt, y)
        path.lineTo(x + w - rt, y)
        path.arcTo(x + w - 2 * rt, y, 2 * rt, 2 * rt, 90, -90) if rt else None
        path.lineTo(x + w, y + h - rb)
        path.arcTo(x + w - 2 * rb, y + h - 2 * rb, 2 * rb, 2 * rb, 0, -90) if rb else None
        path.lineTo(x + rb, y + h)
        path.arcTo(x, y + h - 2 * rb, 2 * rb, 2 * rb, 270, -90) if rb else None
        path.lineTo(x, y + rt)
        path.arcTo(x, y, 2 * rt, 2 * rt, 180, -90) if rt else None
        path.closeSubpath()
        return path

    def paint_body(self, p, inner):
        p.fillPath(self.body_path(QRectF(inner), True, True), T.dialog)

    def mica_brush(self, rect):
        """Horizontal slice of the blurred wallpaper behind rect."""
        base = T.strip_fallback
        img = T.mica_image() if self.isActiveWindow() else None
        screen = self.screen().geometry() if hasattr(self, "screen") else QGuiApplication.primaryScreen().geometry()
        if img is None:
            return base
        origin, k = self.mapToGlobal(rect.center()), .17 if T.dark else .15
        left = self.mapToGlobal(rect.topLeft()).x()
        stops = []
        for i in range(9):
            gx = left + rect.width() * i / 8 - screen.x()
            c = img.pixelColor(max(0, min(img.width() - 1, int(gx * img.width() / screen.width()))),
                               max(0, min(img.height() - 1, int((origin.y() - screen.y()) * img.height() / screen.height()))))
            stops.append(tuple(b + (w - b) * k for b, w in ((base.redF(), c.redF()), (base.greenF(), c.greenF()), (base.blueF(), c.blueF()))))
        # The colours are so close that a plain gradient shows as stripes. So each of eight rows
        # steps to the next shade at a place of its own, which the eye blends.
        ratio = self.devicePixelRatioF()
        width = max(1, round(rect.width() * ratio))
        key = (width, tuple(stops))
        if getattr(self, "_mica", (None,))[0] != key:
            strip = QImage(width, 8, QImage.Format_RGB32)
            p = QPainter(strip)
            for y, step in enumerate((0, 4, 2, 6, 1, 5, 3, 7)):
                g = QLinearGradient(0, 0, width, 0)
                for i, c in enumerate(stops):
                    g.setColorAt(i / 8, QColor.fromRgbF(*(max(0, min(1, v + ((step + .5) / 8 - .5) / 255)) for v in c)))
                p.fillRect(0, y, width, 1, g)
            p.end()
            self._mica = (key, strip)
        brush = QBrush(self._mica[1])
        brush.setTransform(QTransform().translate(rect.left(), 0).scale(1 / ratio, 1 / ratio))
        return brush

    def paintEvent(self, e):
        p = QPainter(self)
        inner, m = self.inner(), self.shadow
        if m and not inner.adjusted(8, 8, -8, -8).contains(e.rect()):
            paint_shadow(p, inner, m, self.RADIUS, 70 if self.isActiveWindow() else 34)
        p.setRenderHint(QPainter.Antialiasing)
        self.paint_body(p, inner)
        if self.floating:
            p.setPen(QPen(T.window_border, 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(inner).adjusted(.25, .25, -.25, -.25), self.RADIUS, self.RADIUS)

    # -- moving and resizing ---------------------------------------------------
    def _edges(self, pos):
        if not self.resizable or not self.shadow:       # none on Wayland, see wayland.Edges
            return Qt.Edges()
        r, k = self.inner(), 12
        edges = Qt.Edges()
        if pos.x() < r.left() + 1 or (pos.x() < r.left() + k and not r.contains(pos)):
            edges |= Qt.LeftEdge
        if pos.x() > r.right() - 1 or (pos.x() > r.right() - k and not r.contains(pos)):
            edges |= Qt.RightEdge
        if pos.y() < r.top() + 1 or (pos.y() < r.top() + k and not r.contains(pos)):
            edges |= Qt.TopEdge
        if pos.y() > r.bottom() - 1 or (pos.y() > r.bottom() - k and not r.contains(pos)):
            edges |= Qt.BottomEdge
        return edges

    def mouseMoveEvent(self, e):
        if self.hold.move(e):
            return
        edges = self._edges(e.pos())
        shapes = {int(Qt.LeftEdge): Qt.SizeHorCursor, int(Qt.RightEdge): Qt.SizeHorCursor, int(Qt.TopEdge): Qt.SizeVerCursor, int(Qt.BottomEdge): Qt.SizeVerCursor,
                  int(Qt.LeftEdge | Qt.TopEdge): Qt.SizeFDiagCursor, int(Qt.RightEdge | Qt.BottomEdge): Qt.SizeFDiagCursor,
                  int(Qt.RightEdge | Qt.TopEdge): Qt.SizeBDiagCursor, int(Qt.LeftEdge | Qt.BottomEdge): Qt.SizeBDiagCursor}
        self.setCursor(shapes.get(int(edges), Qt.ArrowCursor))

    def childEvent(self, e):
        # What is inside would take over the resize cursor of the edge the pointer came across.
        w = e.child()
        if e.type() == QEvent.ChildPolished and isinstance(w, QWidget) and not w.isWindow() and not w.testAttribute(Qt.WA_SetCursor):
            w.setCursor(Qt.ArrowCursor)
        super().childEvent(e)

    def leaveEvent(self, e):
        self.unsetCursor()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            edges = self._edges(e.pos())
            if int(edges):
                self.hold.press(e, lambda: self.windowHandle().startSystemResize(edges))

    def mouseReleaseEvent(self, e):
        self.hold.release()


# ------------------------------------------------------------------------ buttons
class FlatButton(QAbstractButton):
    """Icon and/or text button with subtle hover, used in the toolbar and address row."""

    def __init__(self, icon="", text="", tip="", chevron=False, parent=None, size=16, height=32, mono=False, pad=8):
        super().__init__(parent)
        self.glyph_name, self.chevron, self.icon_px, self.h, self.mono, self.pad = icon, chevron, size, height, mono, pad
        self.compact = False
        self.danger = False
        self.menu_open = False
        self.setText(text)
        self.setToolTip(tip)
        Tip.watch(self)
        self.setAccessibleName(tip or text)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        T.changed.connect(self.update)

    def keyPressEvent(self, e):
        """Enter presses it too, not only Space, as on Windows."""
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat():
            self.click()
        else:
            super().keyPressEvent(e)

    def set_glyph(self, name):
        if name != self.glyph_name:
            self.glyph_name = name
            self.update()

    def label(self):
        return "" if self.compact and self.glyph_name else self.text()

    def sizeHint(self):
        w = self.pad * 2
        if self.glyph_name:
            w += self.icon_px
        if self.label():
            w += QFontMetrics(T.font()).horizontalAdvance(self.label()) + (8 if self.glyph_name else 0)
        if self.chevron:
            w += 14
        return QSize(max(w, self.h if not self.label() else 0), self.h)

    def paintEvent(self, _):
        p = QPainter(self)
        on = self.isEnabled()
        down, hover = on and (self.isDown() or self.menu_open), on and self.underMouse()
        if down:
            rounded(p, self.rect(), 4, T.subtle_press)
        elif hover:
            rounded(p, self.rect(), 4, T.subtle_hover)
        elif self.isChecked():
            rounded(p, self.rect(), 4, T.subtle_checked)
        colour = T.text if on else T.disabled
        x, h, dpr = self.pad, self.height(), self.devicePixelRatioF()
        if self.glyph_name:
            if not self.label() and not self.chevron:
                x = (self.width() - self.icon_px) // 2
            p.drawPixmap(x, (h - self.icon_px) // 2, glyph(self.glyph_name, self.icon_px, colour, dpr, self.mono))
            x += self.icon_px + 8
        if self.label():
            p.setFont(T.font())
            p.setPen(colour)
            w = QFontMetrics(T.font()).horizontalAdvance(self.label())
            p.drawText(QRect(x, 0, w + 4, h), Qt.AlignVCenter, self.label())
            x += w + 6
        if self.chevron:
            p.drawPixmap(self.width() - self.pad - 9, (h - 9) // 2 + 1, glyph("chev_down", 9, T.text2 if on else T.disabled, dpr))
        if self.hasFocus() and QApplication.instance().property("kbd"):
            focus_ring(p, self.rect())

    def attach_menu(self, factory):
        """Open the menu built by factory() below the button."""
        def show():
            m = factory()
            self.menu_open = True
            m.aboutToHide.connect(self._menu_closed)
            m.open_at(self.mapToGlobal(QPoint(0, self.height() + 3)))
        self.pressed.connect(show)

    def _menu_closed(self):
        self.menu_open = False
        self.setDown(False)
        self.update()


class CaptionButton(FlatButton):
    def __init__(self, icon, tip, close=False, parent=None):
        super().__init__(icon, "", tip, parent=parent, size=12, mono=True)
        self.is_close = close
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(46, 32)
        if icon == "win_max":
            self.setToolTip("")         # the snap layouts open here; its name is for screen readers

    def paintEvent(self, _):
        p = QPainter(self)
        hover, colour = self.underMouse(), T.text if self.window().isActiveWindow() else T.text3
        if hover or self.isDown():
            fill = QColor(T.close) if self.is_close else QColor(T.subtle_press if self.isDown() else T.subtle_hover)
            if self.is_close:
                fill.setAlpha(230 if self.isDown() else 255)
                colour = QColor("#FFFFFF")
                win = self.window()
                corner = getattr(win, "floating", False) and self.mapTo(win, self.rect().topRight()).x() >= win.inner().right() - 1
                if corner:
                    path = QPainterPath()
                    path.addRoundedRect(QRectF(self.rect()).adjusted(-20, 0, -1, 20), 7, 7)
                    p.setRenderHint(QPainter.Antialiasing)
                    p.setClipRect(self.rect())
                    p.fillPath(path, fill)
                    fill = None
            if fill is not None:
                p.fillRect(self.rect(), fill)
        p.drawPixmap((self.width() - 12) // 2, (self.height() - 12) // 2, glyph(self.glyph_name, 12, colour, self.devicePixelRatioF(), True))


class PushButton(QAbstractButton):
    """Standard dialog button; accent=True for the primary action."""

    def __init__(self, text, accent=False, parent=None, chevron=False, glyph_name=""):
        super().__init__(parent)
        self.accent, self.chevron, self.glyph_name = accent, chevron, glyph_name
        self.setText(text)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        T.changed.connect(self.update)

    def sizeHint(self):
        w = QFontMetrics(T.font()).horizontalAdvance(self.text()) + 28 + (16 if self.chevron else 0) + (22 if self.glyph_name else 0)
        return QSize(max(w, 88), 30)

    def paintEvent(self, _):
        p = QPainter(self)
        on, down, hover = self.isEnabled(), self.isDown(), self.underMouse()
        if self.accent and on:
            fill, text, border = (T.accent_press if down else T.accent_hover if hover else T.accent), T.on_accent, None
        else:
            fill, border = (T.control_press if down or not on else T.control_hover if hover else T.control), T.control_border
            text = T.text if on else T.disabled
        rounded(p, self.rect(), 4, fill, border)
        p.setFont(T.font())
        p.setPen(text)
        r = self.rect().adjusted(12, 0, -12, 0)
        if self.glyph_name:
            w = QFontMetrics(T.font()).horizontalAdvance(self.text()) + 22
            x = (self.width() - w) // 2
            p.drawPixmap(x, (self.height() - 16) // 2, glyph(self.glyph_name, 16, text, self.devicePixelRatioF(), self.accent))
            p.drawText(QRect(x + 22, 0, w, self.height()), Qt.AlignVCenter, self.text())
        elif self.chevron:
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, elide(T.font(), self.text(), r.width() - 14))
            p.drawPixmap(self.width() - 21, (self.height() - 9) // 2, glyph("chev_down", 9, T.text2, self.devicePixelRatioF()))
        else:
            p.drawText(self.rect(), Qt.AlignCenter, self.text())
        if self.hasFocus() and QApplication.instance().property("kbd"):
            focus_ring(p, self.rect())

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(e)


class LinkButton(QAbstractButton):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def keyPressEvent(self, e):
        """Enter presses it too, not only Space, as on Windows."""
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat():
            self.click()
        else:
            super().keyPressEvent(e)

    def sizeHint(self):
        return QSize(QFontMetrics(T.font()).horizontalAdvance(self.text()) + 4, 20)

    def paintEvent(self, _):
        p = QPainter(self)
        f = T.font()
        f.setUnderline(self.underMouse() or self.hasFocus())
        p.setFont(f)
        p.setPen(T.accent)
        p.drawText(self.rect(), Qt.AlignVCenter, self.text())


class DropButton(PushButton):
    """A small combo box."""
    chosen = pyqtSignal(object)

    def __init__(self, choices, value, parent=None):
        super().__init__("", chevron=True, parent=parent)
        self.choices, self.value = choices, value
        self._sync()
        self.clicked.connect(self._open)

    def _sync(self):
        self.setText(next((t for v, t in self.choices if v == self.value), ""))
        self.update()

    def sizeHint(self):
        m = QFontMetrics(T.font())
        return QSize(max(m.horizontalAdvance(t) for _, t in self.choices) + 48, 30)

    def _open(self):
        m = FluentMenu(self)
        for v, t in self.choices:
            m.item(t, lambda v=v: self._pick(v), mark="bullet", checked=v == self.value)
        m.open_at(self.mapToGlobal(QPoint(0, self.height() + 2)))

    def _pick(self, v):
        self.value = v
        self._sync()
        self.chosen.emit(v)


class Switch(QAbstractButton):
    """On/off switch with its state written beside it."""

    def __init__(self, on=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(on)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setFixedSize(86, 28)

    def paintEvent(self, _):
        p = QPainter(self)
        on, hover = self.isChecked(), self.underMouse()
        p.setFont(T.font())
        p.setPen(T.text)
        p.drawText(QRect(0, 0, 34, self.height()), Qt.AlignVCenter | Qt.AlignRight, "On" if on else "Off")
        r = QRect(self.width() - 44, 4, 40, 20)
        rounded(p, r, 10, (T.accent_hover if hover else T.accent) if on else T.control, None if on else T.text3)
        d = 14 if hover else 12
        x = r.right() - 9 - d / 2 if on else r.left() + 10 - d / 2
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(T.on_accent if on else T.text2)
        p.drawEllipse(QRectF(x, r.center().y() + .5 - d / 2, d, d))
        if self.hasFocus() and QApplication.instance().property("kbd"):
            focus_ring(p, self.rect())


class Check(QCheckBox):
    def sizeHint(self):
        return QSize(QFontMetrics(T.font()).horizontalAdvance(self.text()) + 32, 26)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        on, y = self.isEnabled(), (self.height() - 18) // 2
        r = QRect(0, y, 18, 18)
        if self.isChecked():
            rounded(p, r, 4, (T.accent_hover if self.underMouse() else T.accent) if on else T.disabled)
            p.drawPixmap(3, y + 3, glyph("check", 12, T.on_accent, self.devicePixelRatioF()))
        else:
            rounded(p, r, 4, T.control_hover if self.underMouse() else T.control, T.text3 if on else T.disabled)
        p.setFont(T.font())
        p.setPen(T.text if on else T.disabled)
        p.drawText(QRect(26, 0, self.width() - 26, self.height()), Qt.AlignVCenter, self.text())
        if self.hasFocus() and QApplication.instance().property("kbd"):
            focus_ring(p, self.rect())


class TextField(QLineEdit):
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setFont(T.font())
        self.setMinimumHeight(32)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        colour = T.accent if self.hasFocus() else T.text3
        w = 2 if self.hasFocus() else 1
        p.setPen(QPen(colour, w, cap=Qt.RoundCap))
        y = self.height() - w / 2 - .2
        p.drawLine(QPointF(4, y), QPointF(self.width() - 4, y))

    def contextMenuEvent(self, e):
        edit_menu(self).open_at(e.globalPos())


def edit_menu(w):
    m = FluentMenu(w)
    sel = w.hasSelectedText()
    m.item("Undo", w.undo, "undo", "Ctrl+Z", enabled=w.isUndoAvailable())
    m.addSeparator()
    m.item("Cut", w.cut, "cut", "Ctrl+X", enabled=sel and not w.isReadOnly())
    m.item("Copy", w.copy, "copy", "Ctrl+C", enabled=sel)
    m.item("Paste", w.paste, "paste", "Ctrl+V", enabled=not w.isReadOnly())
    m.item("Select all", w.selectAll, "select_all", "Ctrl+A")
    return m


# --------------------------------------------------------------------------- menus
class FluentMenu(QMenu):
    MARGIN, ROW = 14, 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setFont(T.font())
        m = self.MARGIN
        self.setContentsMargins(m, m, m, m)
        self.marks = False
        self._parent_menu = None
        self._style()

    def _left(self):
        return 40 + (24 if self.marks else 0)

    def _style(self):
        self.setStyleSheet(f"""
            QMenu {{ background: transparent; border: 0; padding: 0; }}
            QMenu::item {{ min-height: {self.ROW}px; padding: 0 30px 0 {self._left()}px; margin: 0; }}
            QMenu::separator {{ height: 1px; margin: 4px 0; }}""")

    def item(self, text, fn=None, icon="", shortcut="", enabled=True, mark="", checked=False, pixmap=None):
        a = QAction(text.replace("&", "&&") + (f"\t{shortcut}" if shortcut else ""), self)
        a.setProperty("glyph", icon)
        a.pixmap = pixmap
        a.setEnabled(enabled)
        if mark:
            a.setCheckable(True)
            a.setChecked(checked)
            a.setProperty("mark", mark)
            # A row without an icon has its mark in place of it. Only next to one is there a column for marks.
            if not self.marks and (icon or pixmap is not None):
                self.marks = True
                self._style()
        if fn:
            a.triggered.connect(lambda *_: fn())
        self.addAction(a)
        return a

    def sub(self, text, icon="", enabled=True):
        m = FluentMenu(self)
        m._parent_menu = self
        a = self.addMenu(m)
        a.setText(text)
        a.setProperty("glyph", icon)
        a.setEnabled(enabled)
        return m

    def open_at(self, pos, above=False):
        m = self.MARGIN
        self.ensurePolished()
        y = pos.y() - self.sizeHint().height() + m if above else pos.y() - m
        self.popup(QPoint(pos.x() - m, y))

    def showEvent(self, e):
        super().showEvent(e)
        if self._parent_menu and self._parent_menu.isVisible():
            # Side by side, and never over each other: only the invisible margins around the two are.
            above, over = self._parent_menu, 2 * self.MARGIN
            right, room = self.x() > above.x(), wayland.beside(above)
            if room:
                right = room[1] >= self.width() - over or room[1] >= room[0]
            self.move(above.x() + above.width() - over if right else above.x() - self.width() + over, self.y())

    def paintEvent(self, _):
        p = QPainter(self)
        m, dpr = self.MARGIN, self.devicePixelRatioF()
        box = self.rect().adjusted(m, m, -m, -m)
        paint_flyout(p, self)
        p.setFont(T.font())
        for a in self.actions():
            r = self.actionGeometry(a)
            if not a.isVisible():
                continue
            if a.isSeparator():
                y = r.center().y()
                p.fillRect(QRect(box.left(), y, box.width(), 1), T.divider if T.dark else T.stroke)
                continue
            r = QRect(box.left() + 4, r.y(), box.width() - 8, r.height())
            on = a.isEnabled()
            if a == self.activeAction() and on:
                rounded(p, r.adjusted(0, 1, 0, -1), 4, T.flyout_hover)
            colour, x, cy = T.text if on else T.disabled, r.x() + 10, r.center().y() + 1
            column, picture = x + (24 if self.marks else 0), getattr(a, "pixmap", None)
            if picture is None and a.property("glyph"):
                picture = glyph(a.property("glyph"), 16, colour, dpr)
            if picture is not None:
                p.drawPixmap(column - 1, cy - 8, picture)
            if a.isCheckable() and a.isChecked():
                p.drawPixmap((column if picture is None else x) - 1, cy - 8, glyph(a.property("mark"), 16, colour, dpr))
            text, _, keys = a.text().replace("&&", "&").partition("\t")
            p.setPen(colour)
            tx = m + self._left() - 4
            p.drawText(QRect(tx, r.y(), r.right() - tx - 8, r.height()), Qt.AlignVCenter, text)
            if keys:
                p.setPen(T.text3 if on else T.disabled)
                p.drawText(r.adjusted(0, 0, -12, 0), Qt.AlignVCenter | Qt.AlignRight, keys)
            if a.menu():
                p.drawPixmap(r.right() - 18, cy - 5, glyph("chev_right", 10, T.text2 if on else T.disabled, dpr))


# ----------------------------------------------------------------------- scrolling
class FluentScrollBar(QScrollBar):
    """Thin line at rest; widens with arrows under the pointer."""

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setAttribute(Qt.WA_Hover)
        self.setMouseTracking(True)
        self.near = 0.0
        self.anim = Beat(self, self._step)

    def sizeHint(self):
        return QSize(14, 60) if self.orientation() == Qt.Vertical else QSize(60, 14)

    def event(self, e):
        if e.type() in (QEvent.HoverEnter, QEvent.HoverLeave, QEvent.MouseButtonRelease):
            self.anim.start()
        return super().event(e)

    def _step(self, passed):
        goal = 1.0 if self.underMouse() or self.isSliderDown() else 0.0
        self.near += max(-passed / .08, min(passed / .08, goal - self.near))
        if abs(self.near - goal) < .01:
            self.near = goal
            self.anim.stop()
        self.update()

    def paintEvent(self, _):
        if self.maximum() <= self.minimum():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        s = self.style().subControlRect(QStyle.CC_ScrollBar, opt, QStyle.SC_ScrollBarSlider, self)
        vertical = self.orientation() == Qt.Vertical
        if self.near:
            track = QColor(T.scroll_track)
            track.setAlphaF(self.near)
            rounded(p, self.rect().adjusted(1, 1, -1, -1), 6, track)
        thick = 2 + 4 * self.near
        if vertical:
            r = QRectF((self.width() - thick) / 2, s.y() + 1, thick, max(18, s.height() - 2))
        else:
            r = QRectF(s.x() + 1, (self.height() - thick) / 2, max(18, s.width() - 2), thick)
        p.setPen(Qt.NoPen)
        p.setBrush(T.scroll)
        p.drawRoundedRect(r, thick / 2, thick / 2)
        if self.near == 1.0:
            w, h = self.width(), self.height()
            if vertical:
                shapes = ([(w / 2 - 3.5, 10), (w / 2 + 3.5, 10), (w / 2, 5.5)], [(w / 2 - 3.5, h - 10), (w / 2 + 3.5, h - 10), (w / 2, h - 5.5)])
            else:
                shapes = ([(10, h / 2 - 3.5), (10, h / 2 + 3.5), (5.5, h / 2)], [(w - 10, h / 2 - 3.5), (w - 10, h / 2 + 3.5), (w - 5.5, h / 2)])
            for s in shapes:
                p.drawPolygon(QPolygonF([QPointF(*c) for c in s]))


class SmoothScroller:
    """Mixin for QAbstractScrollArea: fluent bars plus eased wheel scrolling."""

    def init_scrolling(self):
        self.setFrameShape(QAbstractScrollArea.NoFrame)
        self.setVerticalScrollBar(FluentScrollBar(Qt.Vertical, self))
        self.setHorizontalScrollBar(FluentScrollBar(Qt.Horizontal, self))
        self.glide = Glide(self)

    def scroll_by_wheel(self, e):
        self.glide.scroll(e)


# --------------------------------------------------------------------------- cards
class Card(QWidget):
    def __init__(self, icon, title, text, control):
        super().__init__()
        self.icon = icon
        lay = QHBoxLayout(self)
        lay.setContentsMargins(52, 12, 16, 12)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.a, self.b = QLabel(title), QLabel(text)
        self.a.setFont(T.font(13))
        self.b.setFont(T.font(12))
        self.b.setWordWrap(True)
        self.b.setVisible(bool(text))
        col.addWidget(self.a)
        col.addWidget(self.b)
        lay.addLayout(col, 1)
        if control is not None:
            control.setAccessibleName(title)
            lay.addWidget(control)
        self.setMinimumHeight(62)
        T.changed.connect(self._theme)
        self._theme()

    def _theme(self):
        self.b.setStyleSheet(f"color: {T.css('text2')}")
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        rounded(p, self.rect(), 6, T.control, T.stroke)
        p.drawPixmap(18, (self.height() - 18) // 2, glyph(self.icon, 18, T.text, self.devicePixelRatioF()))


# ------------------------------------------------------------------------- dialogs
class DialogTitle(QWidget):
    def __init__(self, dialog, title, icon=None):
        super().__init__(dialog)
        self.setFixedHeight(32)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(8)
        self.icon = QLabel()
        self.icon.setVisible(icon is not None)
        if icon is not None:
            self.icon.setPixmap(icon)
        self.label = QLabel(title)
        self.label.setFont(T.font())
        self.close_button = CaptionButton("close", "Close", True, self)
        self.close_button.clicked.connect(dialog.reject)
        self.hold = HoldToMove()
        lay.addWidget(self.icon)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.close_button)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.hold.press(e, lambda: self.window().windowHandle().startSystemMove())

    def mouseMoveEvent(self, e):
        self.hold.move(e)

    def mouseReleaseEvent(self, _):
        self.hold.release()


class FluentDialog(FluentWindow):
    SHADOW = 20
    resizable = False
    finished = pyqtSignal(object)

    def __init__(self, title, parent=None, icon=None, width=420, footer=True, modal=True):
        super().__init__(parent.window() if parent else None, Qt.Dialog)
        self.setAttribute(Qt.WA_DeleteOnClose)
        if modal and parent:
            self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle(title)
        self.result_value = None
        self.done_flag = False
        outer = QVBoxLayout(self)
        m = self.SHADOW
        outer.setContentsMargins(0, 0, 0, 0)
        self.setContentsMargins(m, m, m, m)
        outer.setSpacing(0)
        self.title_bar = DialogTitle(self, title, icon)
        outer.addWidget(self.title_bar)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(24, 12, 24, 20)
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)
        self.footer = None
        if footer:
            self.footer = QWidget(self)
            self.footer.setFixedHeight(66)
            self.buttons = QHBoxLayout(self.footer)
            self.buttons.setContentsMargins(24, 0, 24, 0)
            self.buttons.setSpacing(8)
            self.buttons.addStretch(1)
            outer.addWidget(self.footer)
        self.setFixedWidth(width + 2 * m)

    def paint_body(self, p, inner):
        p.fillPath(self.body_path(QRectF(inner), True, True), T.dialog)
        if self.footer:
            r = QRectF(inner.left(), self.footer.mapTo(self, QPoint(0, 0)).y(), inner.width(), self.footer.height())
            p.fillPath(self.body_path(r, False, True), T.dialog_footer)
            p.fillRect(QRectF(r.x(), r.y(), r.width(), 1), T.divider)

    def text(self, text, px=12, weight=QFont.Normal, colour="text", wrap=True):
        lab = QLabel(text)
        lab.setTextFormat(Qt.PlainText)
        lab.setFont(T.font(px, weight))
        lab.setStyleSheet(f"color: {T.css(colour)}")
        lab.setWordWrap(wrap)
        self.body.addWidget(lab)
        return lab

    def button(self, text, value=None, accent=False, fn=None):
        b = PushButton(text, accent)
        b.clicked.connect(fn or (lambda: self.finish(value)))
        self.buttons.addWidget(b)
        if accent:
            b.setFocus()
        return b

    def _tell_size(self):
        """Wayland knows no dialogs. Only a window that says it has one size is not offered snap layouts."""
        window = self.windowHandle()
        if window is not None and wayland.native():
            window.setMinimumSize(self.size())
            window.setMaximumSize(self.size())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._tell_size()

    def showEvent(self, e):
        super().showEvent(e)
        self._tell_size()

    def finish(self, value):
        if self.done_flag:
            return
        self.done_flag = True
        self.result_value = value
        self.finished.emit(value)
        self.close()

    def reject(self):
        self.finish(None)

    def closeEvent(self, e):
        if not self.done_flag:
            self.done_flag = True
            self.finished.emit(None)
        super().closeEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(e)

    def open(self):
        self.adjustSize()
        parent = self.parentWidget()
        area = (parent.window().frameGeometry() if parent else screens.room())
        self.move(area.center() - self.rect().center())
        self.show()
        return self

    def run(self):
        """Show and wait; returns the chosen value or None."""
        loop, box = QEventLoop(), []
        self.finished.connect(lambda v: (box.append(v), loop.quit()))
        self.open()
        loop.exec_()
        return box[0] if box else None


def message(parent, title, text, icon="info", buttons=(("OK", True, True),), detail=""):
    """buttons: (label, value, is_primary). Returns the value, or None when dismissed."""
    d = FluentDialog(title, parent, art("app_icon", 16, 2.0), width=430)
    row = QHBoxLayout()
    row.setSpacing(16)
    pic = QLabel()
    colour = {"warning": QColor("#F7B500"), "error": T.danger}.get(icon, T.accent)
    pic.setPixmap(glyph("warning" if icon in ("warning", "error") else icon, 32, colour, 2.0, True))
    pic.setAlignment(Qt.AlignTop)
    row.addWidget(pic)
    col = QVBoxLayout()
    col.setSpacing(6)
    lab = QLabel(text)
    lab.setTextFormat(Qt.PlainText)
    lab.setFont(T.font(13))
    lab.setWordWrap(True)
    lab.setMinimumWidth(320)
    col.addWidget(lab)
    if detail:
        sub = QLabel(detail)
        sub.setTextFormat(Qt.PlainText)
        sub.setFont(T.font())
        sub.setStyleSheet(f"color: {T.css('text2')}")
        sub.setWordWrap(True)
        col.addWidget(sub)
    row.addLayout(col, 1)
    d.body.addLayout(row)
    for label, value, primary in buttons:
        d.button(label, value, primary)
    return d.run()
