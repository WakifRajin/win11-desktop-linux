"""The cards, switches, sliders and lists that Settings pages are made of."""
from PyQt5 import sip
from PyQt5.QtCore import QEasingCurve, QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, pyqtProperty, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QAbstractButton, QApplication, QHBoxLayout, QLabel, QLayout, QScrollArea, QSizePolicy,
                             QVBoxLayout, QWidget)

from . import locks
from .frames import Beat, Move
from .finding import slug
from .icons import glyph
from .glass import SIDE, TOP, paint_flyout
from .theme import T
from .tip import Tip
from .glide import by_finger, finger_moves
from .widgets import (FlatButton, FluentDialog, PushButton, SmoothScroller, TextField, elide, focus_ring, rounded)

GAP = 4


def animations_on():
    from .system import G, INTERFACE
    return G(INTERFACE).get("enable-animations", True)


def keyboard_used():
    return bool(QApplication.instance().property("kbd"))


class Label(QLabel):
    """Text that follows the theme."""

    def __init__(self, text="", px=14, colour="text", weight=QFont.Normal, wrap=False, parent=None):
        super().__init__(text, parent)
        self.colour = colour
        self.setTextFormat(Qt.PlainText)
        self.setFont(T.font(px, weight))
        self.setWordWrap(wrap)
        T.changed.connect(self._theme)
        self._theme()

    def _theme(self):
        self.setStyleSheet(f"color: {T.css(self.colour)}")

    def set_colour(self, name):
        if name != self.colour:
            self.colour = name
            self._theme()


# --------------------------------------------------------------------------- controls
class Switch(QAbstractButton):
    """On/off switch with its state written beside it."""

    def __init__(self, on=False, parent=None):
        super().__init__(parent)
        self._at = 1.0 if on else 0.0
        self.setCheckable(True)
        self.setChecked(on)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setFixedSize(86, 32)
        self._move = Move(self, "at")
        self._move.setDuration(150)
        self._move.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._go)
        T.changed.connect(self.update)

    def _get(self):
        return self._at

    def _set(self, v):
        self._at = v
        self.update()

    at = pyqtProperty(float, _get, _set)

    def _go(self, on):
        self._move.stop()
        if not self.isVisible() or not animations_on():
            self._set(1.0 if on else 0.0)
            return
        self._move.setStartValue(self._at)
        self._move.setEndValue(1.0 if on else 0.0)
        self._move.start()

    def keyPressEvent(self, e):
        self.click() if e.key() in (Qt.Key_Return, Qt.Key_Enter) else super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        ok, on, hover = self.isEnabled(), self.isChecked(), self.underMouse()
        p.setFont(T.font())
        p.setPen(T.text if ok else T.disabled)
        p.drawText(QRect(0, 0, 34, self.height()), Qt.AlignVCenter | Qt.AlignRight, "On" if on else "Off")
        r = QRect(self.width() - 42, 6, 40, 20)
        if on:
            rounded(p, r, 10, (T.accent_hover if hover else T.accent) if ok else T.disabled)
        else:
            rounded(p, r, 10, T.control_hover if hover and ok else T.inset, T.text3 if ok else T.disabled)
        d, long = (14, 3 if self.isDown() else 0) if hover and ok else (12, 0)
        x = r.left() + 10 - d / 2 + self._at * 20 - (long if on else 0)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(T.on_accent if on else T.text2 if ok else T.disabled)
        p.drawRoundedRect(QRectF(x, r.top() + 10 - d / 2, d + long, d), d / 2, d / 2)
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect())


class Slider(QWidget):
    """moved: while dragging. chosen: once, when a value has been settled on."""
    moved = pyqtSignal(float)
    chosen = pyqtSignal(float)

    def __init__(self, low=0, high=100, value=0, step=1, text=None, width=240):
        super().__init__()
        self.low, self.high, self.step, self.value = low, high, step, value
        self.text = text if text is not None else (lambda v: f"{v:.0f}")
        self.dragging = False
        self.setFixedHeight(32)
        self.setMinimumWidth(140)
        m = QFontMetrics(T.font())
        self.room = max(32, *(m.horizontalAdvance(self.text(v)) + 4 for v in (low, high)))      # for the number
        width += self.room - 26
        self.setMaximumWidth(width + 44)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._w = width + 44
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        T.changed.connect(self.update)

    def sizeHint(self):
        return QSize(self._w, 32)

    def set_value(self, v):
        """From outside; a drag that is going on wins."""
        if not self.dragging and v is not None and v != self.value:
            self.value = max(self.low, min(self.high, v))
            self.update()

    def _track(self):
        return QRectF(self.room + 18, 14, self.width() - self.room - 30, 4)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, t = self.isEnabled(), self._track()
        p.setFont(T.font())
        p.setPen(T.text if on else T.disabled)
        p.drawText(QRect(0, 0, self.room, 32), Qt.AlignVCenter | Qt.AlignRight, self.text(self.value))
        k = (self.value - self.low) / ((self.high - self.low) or 1)
        rounded(p, t, 2, T.text3 if on else T.disabled)
        rounded(p, QRectF(t.x(), t.y(), t.width() * k, 4), 2, T.accent if on else T.disabled)
        c = t.x() + t.width() * k
        p.setPen(QPen(T.control_border if T.dark else T.text3, 1 if T.dark else .5))
        p.setBrush(T.bar_track if T.dark else T.field)
        p.drawEllipse(QRectF(c - 10, 6, 20, 20))
        d = 10 if self.dragging else 14 if self.underMouse() else 12
        p.setPen(Qt.NoPen)
        p.setBrush(T.accent if on else T.disabled)
        p.drawEllipse(QRectF(c - d / 2, 16 - d / 2, d, d))
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect())

    def _to(self, v, final):
        v = self.low + round((v - self.low) / self.step) * self.step
        v = max(self.low, min(self.high, v))
        new = v != self.value
        self.value = v
        self.update()
        if new:
            self.moved.emit(v)
        if final:
            self.chosen.emit(v)

    def _from(self, e):
        t = self._track()
        return self.low + (e.x() - t.x()) / t.width() * (self.high - self.low)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.x() > self.room:
            self.dragging = True
            self._to(self._from(e), False)

    def mouseMoveEvent(self, e):
        if self.dragging:
            self._to(self._from(e), False)

    def mouseReleaseEvent(self, e):
        if self.dragging:
            self.dragging = False
            self._to(self._from(e), True)

    def keyPressEvent(self, e):
        big = max(self.step, (self.high - self.low) / 10)
        by = {Qt.Key_Right: self.step, Qt.Key_Up: self.step, Qt.Key_Left: -self.step, Qt.Key_Down: -self.step, Qt.Key_PageUp: big, Qt.Key_PageDown: -big}
        if e.key() in by:
            self._to(self.value + by[e.key()], True)
        elif e.key() in (Qt.Key_Home, Qt.Key_End):
            self._to(self.low if e.key() == Qt.Key_Home else self.high, True)
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        e.ignore()          # scrolling the page must not change a value


class ComboPopup(QWidget):
    """The list of a combo box: the chosen entry has an accent mark, and lies over the box."""
    picked = pyqtSignal(int)
    ROW, MOST = 36, 11

    def __init__(self, owner, texts, current, width):
        super().__init__(owner, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.texts, self.current, self.at, self.top, self.typed = texts, current, current, 0, ""
        self.rows = min(len(texts), self.MOST)
        m = QFontMetrics(T.font())
        w = min(420, max([width] + [m.horizontalAdvance(t) + 46 for t in texts]))
        self.resize(w + 2 * SIDE, self.rows * self.ROW + 8 + 2 * TOP)
        self._forget = QTimer(self, singleShot=True, interval=900, timeout=lambda: setattr(self, "typed", ""))
        self.opened, self.moved = False, 0

    def show_over(self, button):
        self.top = max(0, min(len(self.texts) - self.rows, self.current - self.rows // 2))
        pos = button.mapToGlobal(QPoint(0, 0))
        y = pos.y() - TOP - 4 - (max(self.current, 0) - self.top) * self.ROW + (button.height() - self.ROW) // 2
        x = pos.x() - SIDE + button.width() - (self.width() - 2 * SIDE)
        area = (QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()).availableGeometry()
        y = max(area.top() - TOP + 4, min(y, area.bottom() - self.height() + TOP - 4))
        x = max(area.left() - SIDE + 4, min(x, area.right() - self.width() + SIDE - 4))
        self.move(x, y)
        self.show()
        self.setFocus()

    def _row(self, i):
        return QRect(SIDE + 4, TOP + 4 + (i - self.top) * self.ROW, self.width() - 2 * SIDE - 8, self.ROW - 3)

    def _at_pos(self, pos):
        return next((i for i in range(self.top, self.top + self.rows) if self._row(i).contains(pos)), None)

    def paintEvent(self, _):
        p = QPainter(self)
        box = paint_flyout(p, self)
        p.setFont(T.font())
        for i in range(self.top, self.top + self.rows):
            r = self._row(i)
            if i == self.at or i == self.current:
                rounded(p, r, 4, T.flyout_hover)
            if i == self.current:
                rounded(p, QRectF(r.x(), r.y() + (r.height() - 16) / 2, 3, 16), 1.5, T.accent)
            p.setPen(T.text)
            p.drawText(r.adjusted(12, 0, -8, 0), Qt.AlignVCenter, elide(T.font(), self.texts[i], r.width() - 20))
        if len(self.texts) > self.rows:
            h = box.height() - 12
            k = self.rows / len(self.texts)
            rounded(p, QRectF(box.right() - 5, box.top() + 6 + h * self.top / len(self.texts), 2.5, max(16, h * k)), 1.2, T.scroll)

    def _show(self, i):
        self.at = max(0, min(len(self.texts) - 1, i))
        self.top = min(max(self.top, self.at - self.rows + 1), self.at)
        self.update()

    def mouseMoveEvent(self, e):
        i = self._at_pos(e.pos())
        if i is not None and i != self.at:
            self.at = i
            self.update()
        self.opened = True

    def mousePressEvent(self, e):
        if not self.rect().adjusted(SIDE, TOP, -SIDE, -TOP).contains(e.pos()):
            self.close()
        self.opened = True

    def mouseReleaseEvent(self, e):
        i = self._at_pos(e.pos())
        if i is not None and self.opened:
            self._pick(i)

    def _pick(self, i):
        self.picked.emit(i)
        self.close()

    def wheelEvent(self, e):
        if by_finger(e):
            self.moved += finger_moves(e)[1] * 2
            by = int(self.moved / self.ROW)
            self.moved -= by * self.ROW
        else:
            d = e.angleDelta().y() or e.pixelDelta().y() * 4
            by = (1 if abs(d) < 120 else 3) * ((d > 0) - (d < 0))
        self.top = max(0, min(len(self.texts) - self.rows, self.top - by))
        self.update()

    def keyPressEvent(self, e):
        k = e.key()
        moves = {Qt.Key_Down: self.at + 1, Qt.Key_Up: self.at - 1, Qt.Key_Home: 0, Qt.Key_End: len(self.texts) - 1,
                 Qt.Key_PageDown: self.at + self.rows, Qt.Key_PageUp: self.at - self.rows}
        if k in moves:
            self._show(moves[k])
        elif k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and not self.typed:
            self._pick(self.at) if self.at >= 0 else self.close()
        elif k == Qt.Key_Escape:
            self.close()
        elif e.text().isprintable() and e.text():
            self.typed += e.text().casefold()
            self._forget.start()
            i = next((i for i, t in enumerate(self.texts) if t.casefold().startswith(self.typed)), None)
            if i is not None:
                self._show(i)


class DropButton(PushButton):
    """A combo box. choices: (value, text)."""
    chosen = pyqtSignal(object)

    def __init__(self, choices=(), value=None, parent=None, most=300):
        super().__init__("", chevron=True, parent=parent)
        self.choices, self.value, self.most, self.popup = list(choices), value, most, None
        self._sync()
        self.clicked.connect(self._open)

    def set_choices(self, choices, value):
        self.choices = list(choices)
        self.set_value(value)
        self.updateGeometry()

    def set_value(self, value):
        self.value = value
        self._sync()

    def _index(self):
        return next((i for i, (v, _) in enumerate(self.choices) if v == self.value), -1)

    def _sync(self):
        i = self._index()
        self.setText(self.choices[i][1] if i >= 0 else "Choose" if self.choices else "")
        self.update()

    def sizeHint(self):
        m = QFontMetrics(T.font())
        return QSize(max(110, min(self.most, max([m.horizontalAdvance(t) for _, t in self.choices] or [0]) + 50)), 32)

    def _open(self):
        if not self.choices:
            return
        self.popup = p = ComboPopup(self, [t for _, t in self.choices], self._index(), self.width())
        p.picked.connect(lambda i: self._pick(self.choices[i][0]))
        p.show_over(self)

    def leaveEvent(self, e):
        self.update()       # under an open list no hover event follows, and the highlight would stay painted

    def _pick(self, v):
        if v != self.value:
            self.set_value(v)
            self.chosen.emit(v)

    def keyPressEvent(self, e):
        i = self._index()
        if e.key() in (Qt.Key_Down, Qt.Key_Up) and not e.modifiers() and self.choices:
            self._pick(self.choices[max(0, min(len(self.choices) - 1, i + (1 if e.key() == Qt.Key_Down else -1)))][0])
        elif e.key() == Qt.Key_F4:
            self._open()
        else:
            super().keyPressEvent(e)


class Spinner(QWidget):
    """The turning ring shown while something is being fetched."""

    def __init__(self, size=20):
        super().__init__()
        self.angle = 0
        self.setFixedSize(size, size)
        self.timer = Beat(self, self._turn)

    def _turn(self, passed):
        self.angle = (self.angle + 375 * passed) % 720
        self.update()

    def showEvent(self, _):
        self.timer.start()

    def hideEvent(self, _):
        self.timer.stop()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = max(2, self.width() / 9)
        p.setPen(QPen(T.accent, w, cap=Qt.RoundCap))
        span = 40 + abs(self.angle - 360) * .55
        p.drawArc(QRectF(self.rect()).adjusted(w, w, -w, -w), int(-self.angle * 16), int(-span * 16))


class Bar(QWidget):
    """Progress or usage. value is 0..1, or None for 'busy'."""

    def __init__(self, value=0.0, thick=4, colour="accent", width=None):
        super().__init__()
        self.value, self.thick, self.colour, self.phase = value, thick, colour, 0
        self.setFixedHeight(max(6, thick))
        if width:
            self.setFixedWidth(width)
        self.timer = Beat(self, self._step)

    def set_value(self, v, colour=None):
        self.value, self.colour = v, colour or self.colour
        self.timer.start() if v is None and self.isVisible() else self.timer.stop()
        self.update()

    def showEvent(self, _):
        if self.value is None:
            self.timer.start()

    def hideEvent(self, _):
        self.timer.stop()

    def _step(self, passed):
        self.phase = (self.phase + .75 * passed) % 1.4
        self.update()

    def paintEvent(self, _):
        p, w, h = QPainter(self), self.width(), self.thick
        y = (self.height() - h) / 2
        rounded(p, QRectF(0, y, w, h), h / 2, T.bar_track)
        fill = getattr(T, self.colour)
        if self.value is None:
            p.setClipRect(self.rect())
            rounded(p, QRectF((self.phase - .4) * w, y, .4 * w, h), h / 2, fill)
        elif self.value > 0:
            rounded(p, QRectF(0, y, max(h, w * min(1, self.value)), h), h / 2, fill)


# ------------------------------------------------------------------------------ cards
class Row(QWidget):
    """One card, or one line of an expander: icon, title, description, and controls on the right."""
    clicked = pyqtSignal()

    def __init__(self, icon="", title="", text="", control=None, link="", inside=False, picture=None, height=None):
        """link: "page" shows an arrow, "out" an arrow that leaves Settings; both make the row a button."""
        super().__init__()
        self.icon, self.link, self.inside, self.picture = icon, link, inside, picture
        self.down, self.first, self.glow, self.head = False, False, 0.0, None
        self.setMinimumHeight(height or (56 if inside else 68))
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.lay = QHBoxLayout(self)
        left = 52 if icon or picture is not None or inside else 16
        self.lay.setContentsMargins(left, 11 if not inside else 8, 42 if link else 16, 11 if not inside else 8)
        self.lay.setSpacing(12)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.a, self.b = Label(title, wrap=True, parent=self), Label(text, 12, "text2", wrap=True, parent=self)
        for w in (self.a, self.b):
            w.setMinimumWidth(60)
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        words.addStretch(1)
        words.addWidget(self.a)
        words.addWidget(self.b)
        words.addStretch(1)
        self.words = words
        self.b.setVisible(bool(text))
        self.lay.addLayout(words, 1)
        self.side = QHBoxLayout()
        self.side.setSpacing(12)
        self.lay.addLayout(self.side)
        self.controls = []
        for c in control if isinstance(control, (list, tuple)) else [control]:
            if c is not None:
                self.put(c)
        if link:
            self.setFocusPolicy(Qt.TabFocus)
            self.setCursor(Qt.ArrowCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        T.changed.connect(self.update)

    def put(self, control):
        self.controls.append(control)
        if not control.accessibleName():
            control.setAccessibleName(self.a.text())
        self.side.addWidget(control, 0, Qt.AlignVCenter)

    def resizeEvent(self, e):
        """In a narrow window a wide control goes below the words instead of squeezing them, as on Windows."""
        super().resizeEvent(e)
        if self.head is not None:
            return
        m = self.lay.contentsMargins()
        room = self.width() - m.left() - m.right()
        below = room < 460 and not self.side.isEmpty() and room - self.side.sizeHint().width() < 190
        if below != (self.lay.direction() == QHBoxLayout.TopToBottom):
            self.lay.setDirection(QHBoxLayout.TopToBottom if below else QHBoxLayout.LeftToRight)
            self.lay.setAlignment(self.side, Qt.AlignLeft if below else Qt.Alignment())
            self.lay.setSpacing(8 if below else 12)

    def set_text(self, text):
        if text != self.b.text():
            self.b.setText(text)
            self.setAccessibleDescription(text)
            self.b.setVisible(bool(text))

    def set_title(self, text):
        if text != self.a.text():
            self.a.setText(text)
            self.setAccessibleName(text)

    def set_icon(self, name):
        if name != self.icon:
            self.icon = name
            self.update()

    # -- painting
    def _fill(self):
        if not self.link or not self.isEnabled():
            return T.card
        return T.card_press if self.down else T.card_hover if self.underMouse() else T.card

    def paintEvent(self, _):
        p, r = QPainter(self), self.rect()
        if self.inside:
            if not self.first:
                p.fillRect(QRect(0, 0, self.width(), 1), T.card_line)
            if self.link and (self.underMouse() or self.down):
                p.fillRect(r.adjusted(1, 1, -1, 0), T.nav_down if self.down else T.nav_over)
        elif self.head is None:
            rounded(p, r, 5, self._fill(), T.card_border)
        colour, dpr = T.text if self.isEnabled() else T.disabled, self.devicePixelRatioF()
        if self.picture is not None:
            size = 32 if not self.inside else 24
            pm = self.picture(size, dpr) if callable(self.picture) else self.picture
            if pm is not None and not pm.isNull():
                w, h = pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio()
                p.setRenderHint(QPainter.SmoothPixmapTransform)
                p.drawPixmap(QRectF(26 - w / 2, (self.height() - h) / 2, w, h), pm, QRectF(pm.rect()))
        elif self.icon:
            p.drawPixmap(17, (self.height() - 20) // 2, glyph(self.icon, 20, colour, dpr, True))
        if self.link in ("page", "out"):
            p.drawPixmap(self.width() - 32, (self.height() - 12) // 2 if self.link == "page" else (self.height() - 14) // 2,
                         glyph("chev_right" if self.link == "page" else "link", 12 if self.link == "page" else 14, colour, dpr, True))
        if self.hasFocus() and keyboard_used():
            focus_ring(p, r, 5)
        if self.glow:
            c = QColor(T.accent)
            c.setAlphaF(self.glow)
            rounded(p, r, 5, None, c)
            rounded(p, r.adjusted(1, 1, -1, -1), 4, None, c)

    def flash(self):
        """Points at the row after a search."""
        if getattr(self, "_fade", None):
            self._fade.stop()       # or the earlier one is never stopped and ticks for ever
        self.glow = 1.0
        left = [2.1]

        def step(passed):
            left[0] -= passed
            self.glow = min(1.0, left[0] / .75)
            if left[0] <= 0:
                self.glow = 0.0
                self._fade.stop()
            self.update()
        self._fade = Beat(self, step)
        self._fade.start()

    # -- as a button
    def mousePressEvent(self, e):
        if self.link and e.button() == Qt.LeftButton:
            self.down = True
            self.update()
        else:
            super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self.down:
            self.down = False
            self.update()
            if self.rect().contains(e.pos()):
                self.clicked.emit()

    def keyPressEvent(self, e):
        if self.link and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


class Chevron(FlatButton):
    def __init__(self):
        super().__init__("chev_down", "", "Show more settings", size=12, height=32, mono=True, pad=10)
        self.turn = 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        if self.underMouse():
            rounded(p, self.rect(), 4, T.subtle_press if self.isDown() else T.subtle_hover)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(180 * self.turn)
        p.drawPixmap(QPoint(-6, -6), glyph("chev_down", 12, T.text, self.devicePixelRatioF(), True))
        p.resetTransform()
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect())


class Expander(QWidget):
    """A card with more lines that slide out below it."""

    def __init__(self, icon, title, text="", control=None, open_=False, picture=None):
        super().__init__()
        self.is_open = open_
        self.head = Row(icon, title, text, control, picture=picture)
        self.head.head = self
        self.chevron = Chevron()
        self.head.lay.setContentsMargins(52, 11, 8, 11)
        self.head.lay.setSpacing(8)
        self.head.lay.addWidget(self.chevron)
        self.chevron.setAccessibleName(title)
        self.chevron.clicked.connect(self.toggle)
        self.head.mousePressEvent = lambda e: None
        self.head.mouseReleaseEvent = lambda e: self.toggle() if e.button() == Qt.LeftButton and self.head.rect().contains(e.pos()) else None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.head)
        self.hold = QWidget()
        self.hold.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.body = QWidget(self.hold)
        self.lines = QVBoxLayout(self.body)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setSpacing(0)
        outer.addWidget(self.hold)
        self._k = 1.0 if open_ else 0.0
        self.anim = Move(self, "k")
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.body.installEventFilter(self)
        self.chevron.turn = self._k
        self._fit()
        T.changed.connect(self.update)

    a = property(lambda self: self.head.a)

    def set_text(self, text):
        self.head.set_text(text)

    def set_title(self, text):
        self.head.set_title(text)

    def flash(self):
        self.head.flash()

    # -- lines
    def add(self, row):
        row.inside = True
        self.lines.addWidget(row)
        row.show()
        self._fit()
        return row

    def row(self, title, text="", control=None, **kw):
        return self.add(Row("", title, text, control, inside=True, **kw))

    def clear(self):
        clear_layout(self.lines)
        self._fit()

    def eventFilter(self, _, e):
        if e.type() == QEvent.LayoutRequest:
            QTimer.singleShot(0, self._fit)
        return False

    def _want(self):
        w = max(1, self.width())
        return self.lines.heightForWidth(w) if self.lines.hasHeightForWidth() else self.lines.sizeHint().height()

    def _fit(self):
        try:
            h = self._want()
            self.body.setGeometry(0, round(h * (self._k - 1)), max(1, self.width()), h)
            self.hold.setFixedHeight(round(h * self._k))
            self.body.setVisible(self._k > 0)       # out of the Tab order while closed
        except RuntimeError:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _get(self):
        return self._k

    def _set(self, v):
        self._k = v
        self.chevron.turn = v
        self.chevron.update()
        self._fit()
        self.update()
        if self.anim.running():
            # The page takes on the new height now. Later would be after the next picture, which then shows cards in wrong places.
            box = self
            while box is not None and not isinstance(box, QScrollArea):
                QApplication.sendEvent(box, QEvent(QEvent.LayoutRequest))
                box = box.parentWidget()

    k = pyqtProperty(float, _get, _set)

    def toggle(self):
        self.set_open(not self.is_open)

    def set_open(self, on, animate=True):
        self.is_open = on
        self.chevron.setToolTip("Show fewer settings" if on else "Show more settings")
        self.anim.stop()
        if not animate or not self.isVisible() or not animations_on():
            self._set(1.0 if on else 0.0)
            return
        self.anim.setDuration(300 if on else 200)
        self.anim.setStartValue(self._k)
        self.anim.setEndValue(1.0 if on else 0.0)
        self.anim.start()

    def paintEvent(self, _):
        p = QPainter(self)
        r, h = self.rect(), self.head.height()
        rounded(p, r, 5, T.card, None)
        if self.head.underMouse():
            path = QPainterPath()
            path.addRoundedRect(QRectF(r), 5, 5)
            p.setClipPath(path)
            p.fillRect(QRect(0, 0, r.width(), h), T.card_hover)
            p.setClipping(False)
        if self.hold.height() > 0:
            path = QPainterPath()
            path.addRoundedRect(QRectF(r), 5, 5)
            p.setClipPath(path)
            p.fillRect(QRect(0, h, r.width(), r.height() - h), T.inset)
            p.setClipping(False)
        rounded(p, r, 5, None, T.card_border)

    def enterEvent(self, e):
        self.update()

    leaveEvent = enterEvent


def clear_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout():
            clear_layout(item.layout())


class InfoBar(QWidget):
    """A coloured notice. kind: info, ok, caution or danger."""
    ICONS = {"info": ("info", "accent"), "ok": ("ok", "success"), "caution": ("warning", "caution"), "danger": ("end", "danger")}

    def __init__(self, text="", kind="info", button=None):
        super().__init__()
        self.kind = kind
        lay = QHBoxLayout(self)
        lay.setContentsMargins(48, 12, 12, 12)
        self.label = Label(text, wrap=True)
        lay.addWidget(self.label, 1)
        if button is not None:
            lay.addWidget(button)
        self.setMinimumHeight(48)
        if not text:
            self.hide()
        T.changed.connect(self.update)

    def say(self, text, kind="info"):
        self.kind = kind
        self.label.setText(text)
        self.setVisible(bool(text))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        icon, name = self.ICONS[self.kind]
        c = QColor(getattr(T, name))
        back = QColor(c)
        back.setAlpha(30 if T.dark else 22)
        rounded(p, self.rect(), 5, T.card)
        rounded(p, self.rect(), 5, back, T.card_border)
        p.drawPixmap(16, 14 if self.height() > 60 else (self.height() - 20) // 2, glyph(icon, 20, c, self.devicePixelRatioF(), True))


class Segments(QWidget):
    """Coloured pieces of one bar, as in Storage."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.setFixedHeight(12)

    def set_parts(self, parts):
        self.parts = parts          # (share, QColor)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 6, 6)
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipPath(path)
        p.fillRect(self.rect(), T.bar_track)
        x = 0.0
        for share, colour in self.parts:
            w = share * self.width()
            p.fillRect(QRectF(x, 0, max(0, w - (1.5 if w > 4 else 0)), self.height()), colour)
            x += w


class Tile(QAbstractButton):
    """A picture that can be chosen, such as a background."""

    def __init__(self, size, tip="", radius=5):
        super().__init__()
        self.setFixedSize(*size)
        self.radius, self.picture = radius, None
        self.setToolTip(tip)
        Tip.watch(self)
        self.setAccessibleName(tip)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setCheckable(True)

    def nextCheckState(self):
        pass                # the setting decides, not the click

    def set_picture(self, pm):
        self.picture = pm
        self.update()

    def paint_picture(self, p, r):
        if self.picture is not None:
            draw_cover(p, r, self.picture)
        else:
            p.fillRect(r, T.control)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r, over = QRectF(self.rect()), self.underMouse() and self.isEnabled()
        p.setOpacity(1 if self.isEnabled() else .4)
        inner = r.adjusted(3, 3, -3, -3) if self.isChecked() or over else r
        path = QPainterPath()
        path.addRoundedRect(inner, self.radius, self.radius)
        p.save()
        p.setClipPath(path)
        self.paint_picture(p, inner)
        p.restore()
        if self.isChecked():
            rounded(p, r.adjusted(1, 1, -1, -1), self.radius + 2, None, T.accent)
            rounded(p, r, self.radius + 3, None, T.accent)
        elif over:
            rounded(p, r.adjusted(.5, .5, -.5, -.5), self.radius + 2, None, T.text3)
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect(), self.radius + 3)

    def keyPressEvent(self, e):
        self.click() if e.key() in (Qt.Key_Return, Qt.Key_Enter) else super().keyPressEvent(e)


class Swatch(Tile):
    def __init__(self, colour, tip="", size=40):
        super().__init__((size, size), tip, 4)
        self.fill = QColor(colour)

    def paint_picture(self, p, r):
        p.fillRect(r, self.fill)
        if self.isChecked():
            light = self.fill.lightnessF() > .55
            p.drawPixmap(QPoint(int(r.right()) - 16, int(r.top()) + 3), glyph("check", 13, QColor("#000" if light else "#FFF"), self.devicePixelRatioF(), True))


def draw_cover(p, r, pm):
    """Fills r with the picture without stretching it."""
    w, h = pm.width(), pm.height()
    if not w or not h:
        return
    k = max(r.width() / w, r.height() / h)
    sw, sh = r.width() / k, r.height() / k
    p.drawPixmap(QRectF(r), pm, QRectF((w - sw) / 2, (h - sh) / 2, sw, sh))


class Flow(QLayout):
    """Lays its widgets out in lines, like words."""

    def __init__(self, parent=None, gap=8):
        super().__init__(parent)
        self.items, self.gap = [], gap

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._place(QRect(0, 0, w, 0), False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize(0, 0)
        for i in self.items:
            s = s.expandedTo(i.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def setGeometry(self, r):
        super().setGeometry(r)
        self._place(r, True)

    def _place(self, r, move):
        m = self.contentsMargins()
        x0, x, y, line = r.x() + m.left(), r.x() + m.left(), r.y() + m.top(), 0
        right = r.right() + 1 - m.right()
        for i in self.items:
            if i.isEmpty():
                continue
            s = i.sizeHint()
            if x > x0 and x + s.width() > right:
                x, y, line = x0, y + line + self.gap, 0
            if move:
                i.setGeometry(QRect(QPoint(x, y), s))
            x, line = x + s.width() + self.gap, max(line, s.height())
        return y + line + m.bottom() - r.y()


# ------------------------------------------------------------------------------- pages
class Scroll(QScrollArea, SmoothScroller):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_scrolling()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget#sheet { background: transparent; }")
        self.setFocusPolicy(Qt.NoFocus)

    def wheelEvent(self, e):
        self.scroll_by_wheel(e)


class Page(Scroll):
    """A scrolling column of cards. Pages are made when first opened and then kept."""
    id = ""
    MOST, SIDE = 1000, 36

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)      # it draws nothing without need, and the cards keep their width
        self.sheet = QWidget(objectName="sheet")
        self.col = QVBoxLayout(self.sheet)
        self.col.setContentsMargins(self.SIDE, 8, self.SIDE, 36)
        self.col.setSpacing(GAP)
        self.setWidget(self.sheet)
        self.into, self.wide = self.col, []
        self._held, self._room, self._followed, self._managed, self._built = {}, 64, set(), None, False
        self.build()
        self.col.addStretch(1)
        self._built = True
        self._look_at_locks()

    def build(self):
        pass

    def opened(self):
        """Shown, or shown again."""

    def closed(self):
        """Another page was opened, or the window was closed."""

    @classmethod
    def side(cls, width):
        """The room on each side of the content: what a wide window has to spare is shared out evenly."""
        return max(cls.SIDE if width > 620 else 16, (width - cls.MOST) // 2)

    def only_wide(self, widget, width):
        """Left out while the page is narrower than this."""
        self.wide.append((widget, width))
        return widget

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for widget, width in self.wide:
            widget.setVisible(self.width() >= width)
        side, bar = self.side(self.width()), self.verticalScrollBar().sizeHint().width()
        self.col.setContentsMargins(side, 8, side - bar, 36)

    # -- building blocks ------------------------------------------------------------
    def add(self, widget):
        self.into.addWidget(widget)
        return widget

    def section(self, text):
        lab = Label(text, 14, weight=QFont.DemiBold)
        lab.setContentsMargins(2, 22 if self.into.count() else 4, 0, 6)
        return self.add(lab)

    def note(self, text):
        lab = Label(text, 12, "text2", wrap=True)
        lab.setContentsMargins(2, 4, 0, 4)
        return self.add(lab)

    def row(self, icon, title, text="", control=None, **kw):
        return self.add(Row(icon, title, text, control, **kw))

    def link(self, icon, title, text, target, where=None, **kw):
        """target: a page id, or a function when it leaves Settings."""
        out = callable(target)
        r = Row(icon, title, text, link="out" if out else "page", **kw)
        r.clicked.connect(target if out else lambda: self.win.go(target, focus=where))
        return self.add(r)

    def inner_link(self, expander, title, text, target):
        r = Row("", title, text, link="out" if callable(target) else "page", inside=True)
        r.clicked.connect(target if callable(target) else lambda: self.win.go(target))
        return expander.add(r)

    def expander(self, icon, title, text="", control=None, open_=False, **kw):
        return self.add(Expander(icon, title, text, control, open_, **kw))

    def held(self, control, schema, *keys):
        """Makes the control grey while one of the settings it changes is locked by an administrator. Returns it."""
        if len(self._held) >= self._room:       # some pages make their rows again and again
            self._forget()
            self._room = max(64, 2 * len(self._held))
        self._held.setdefault(control, []).extend((schema, k) for k in keys)
        if schema not in self._followed:
            self._followed.add(schema)
            schema.lock_changed.connect(self._look_at_locks)
        if self._built and any(schema.locked(k) for k in keys):
            locks.grey(control, True)
            self.show_managed()
        return control

    def _forget(self):
        """The controls that are gone."""
        self._held = {c: of for c, of in self._held.items() if not sip.isdeleted(c)}

    def _look_at_locks(self, _=None):
        """All of them: when the page is ready, and when something was locked or unlocked."""
        self._forget()
        some = False
        for control, of in self._held.items():
            locked = any(schema.locked(k) for schema, k in of)
            locks.grey(control, locked)
            some = some or locked
        self.show_managed(some)

    def show_managed(self, on=True):
        """The notice on top of the page."""
        if on and not self._managed:
            self._managed = InfoBar(locks.SOME)
            self.col.insertWidget(0, self._managed)
        if self._managed:
            self._managed.setVisible(on)

    def bind(self, schema, key, show, *controls):
        """show(value) now and whenever the setting changes anywhere. The controls are what changes it."""
        for c in controls:
            self.held(c, schema, key)
        schema.changed.connect(lambda k: show(schema.get(key)) if k == key else None)
        if schema.has(key):
            show(schema.get(key))

    def switch_for(self, schema, key, on=True, off=False):
        s = Switch()
        self.bind(schema, key, lambda v: s.setChecked(v == on if on is not True else bool(v) != (off is True)), s)
        s.clicked.connect(lambda v: schema.set(key, on if v else off))
        return s

    def switch(self, icon, title, text, schema, key, on=True, off=False, into=None):
        """A switch tied to a setting. Nothing is added when this computer has no such setting."""
        if not schema.has(key):
            return None
        s = self.switch_for(schema, key, on, off)
        return into.row(title, text, s) if into else self.row(icon, title, text, s)

    def choice(self, icon, title, text, schema, key, choices, into=None):
        if not schema.has(key):
            return None
        d = DropButton(choices)

        def show(v):
            if not any(c == v for c, _ in choices):
                d.set_choices(list(choices) + [(v, f"Custom ({v})")], v)
            else:
                d.set_choices(choices, v)
        self.bind(schema, key, show, d)
        d.chosen.connect(lambda v: schema.set(key, v))
        return into.row(title, text, d) if into else self.row(icon, title, text, d)

    def slider(self, icon, title, text, schema, key, low, high, step=1, scale=1.0, label=None, into=None, live=True):
        """The slider's value is the setting's value times scale."""
        if not schema.has(key):
            return None
        s = Slider(low, high, low, step, label)
        whole = isinstance(schema.get(key), int)

        def put(v):
            schema.set(key, int(round(v / scale)) if whole else v / scale)
        self.bind(schema, key, lambda v: s.set_value(v * scale), s)
        (s.moved if live else s.chosen).connect(put)
        return into.row(title, text, s) if into else self.row(icon, title, text, s)

    def button_row(self, icon, title, text, label, fn, accent=False, into=None):
        b = PushButton(label, accent)
        b.clicked.connect(lambda: fn())
        r = into.row(title, text, b) if into else self.row(icon, title, text, b)
        r.button = b
        return r

    # -- finding --------------------------------------------------------------------
    def point_at(self, title):
        """Scrolls to the row with this title, opening the expander it is in."""
        for w in self.sheet.findChildren(Row):
            if slug(w.a.text()) != slug(title):
                continue
            p = w.parentWidget()
            while p is not None and p is not self.sheet:
                if isinstance(p, Expander) and w is not p.head and not p.is_open:
                    p.set_open(True, animate=False)
                p = p.parentWidget()

            def show():
                y = w.mapTo(self.sheet, QPoint(0, 0)).y()
                self.verticalScrollBar().setValue(max(0, y - 80))
                w.flash()
                target = next((c for c in w.controls if c.focusPolicy() != Qt.NoFocus), w)
                target.setFocus()
            QTimer.singleShot(60, show)
            return True
        return False


# ----------------------------------------------------------------------------- dialogs
class PickDialog(FluentDialog):
    """A searchable list for long choices such as time zones. items: (value, text, second line)."""

    def __init__(self, parent, title, items, current=None, ok="Select"):
        super().__init__(title, parent, width=460)
        self.items, self.current = items, current
        self.find = TextField()
        self.find.setPlaceholderText("Search")
        self.body.addWidget(self.find)
        self.scroll = Scroll()
        self.scroll.setFixedHeight(340)
        self.list = PickList(self)
        self.scroll.setWidget(self.list)
        self.body.addWidget(self.scroll)
        self.ok = self.button(ok, accent=True, fn=self.accept)
        self.button("Cancel")
        self.find.textChanged.connect(self.list.search)
        self.list.search("")
        self.find.installEventFilter(self)
        self.find.setFocus()

    def accept(self):
        if self.list.at is not None:
            self.finish(self.list.shown[self.list.at][0])

    def eventFilter(self, w, e):
        if e.type() == QEvent.KeyPress and w is self.find:
            if e.key() in (Qt.Key_Down, Qt.Key_Up):
                self.list.step(1 if e.key() == Qt.Key_Down else -1)
                return True
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.accept()
                return True
        return False


class PickList(QWidget):
    H = 44

    def __init__(self, dialog):
        super().__init__()
        self.setObjectName("sheet")
        self.dialog, self.shown, self.at, self.hover = dialog, [], None, None
        self.setMouseTracking(True)

    def search(self, text):
        words = text.casefold().split()
        self.shown = [i for i in self.dialog.items if all(w in f"{i[1]} {i[2]}".casefold() for w in words)]
        now = next((n for n, i in enumerate(self.shown) if i[0] == self.dialog.current), None)
        self.at = now if now is not None else (0 if self.shown and words else None)
        self.dialog.ok.setEnabled(self.at is not None)
        self.setMinimumHeight(len(self.shown) * self.H)
        self.resize(self.width(), max(1, len(self.shown) * self.H))
        QTimer.singleShot(0, self._see)
        self.update()

    def _see(self):
        try:
            if self.at is not None:
                self.dialog.scroll.ensureVisible(0, self.at * self.H + self.H // 2, 0, self.H * 2)
        except RuntimeError:
            pass

    def step(self, by):
        if self.shown:
            self.at = max(0, min(len(self.shown) - 1, (self.at if self.at is not None else -1) + by))
            self.dialog.ok.setEnabled(True)
            self._see()
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        if not self.shown:
            p.setFont(T.font())
            p.setPen(T.text2)
            p.drawText(self.rect(), Qt.AlignHCenter | Qt.AlignTop, "No results")
        for n in range(max(0, e.rect().top() // self.H), min(len(self.shown), e.rect().bottom() // self.H + 1)):
            _, a, b = self.shown[n]
            r = QRect(0, n * self.H, self.width() - 14, self.H - 2)
            if n == self.at or n == self.hover:
                rounded(p, r, 4, T.subtle_checked if n == self.at else T.subtle_hover)
            if n == self.at:
                rounded(p, QRectF(r.x(), r.center().y() - 8, 3, 16), 1.5, T.accent)
            p.setFont(T.font())
            p.setPen(T.text)
            p.drawText(r.adjusted(14, 3 if b else 0, -8, -19 if b else 0), Qt.AlignVCenter, elide(T.font(), a, r.width() - 22))
            if b:
                p.setFont(T.font(12))
                p.setPen(T.text2)
                p.drawText(r.adjusted(14, 21, -8, -2), Qt.AlignVCenter, elide(T.font(12), b, r.width() - 22))

    def mouseMoveEvent(self, e):
        self.hover = e.y() // self.H
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        n = e.y() // self.H
        if 0 <= n < len(self.shown):
            self.at = n
            self.dialog.ok.setEnabled(True)
            self.update()

    def mouseDoubleClickEvent(self, _):
        self.dialog.accept()


def ask_text(parent, title, text, value="", ok="OK", check=None, password=False, hint=""):
    """Returns what was typed, or None. check(text) gives a complaint or ''."""
    d = FluentDialog(title, parent, width=420)
    if text:
        d.text(text)
    field = TextField(value)
    field.setPlaceholderText(hint)
    field.setAccessibleName(title)
    d.body.addWidget(field)
    if password:
        from PyQt5.QtWidgets import QLineEdit

        from .widgets import Check
        field.setEchoMode(QLineEdit.Password)
        see = Check("Show characters")
        see.toggled.connect(lambda on: field.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        d.body.addWidget(see)
    wrong = d.text("", 12, colour="danger")
    go = d.button(ok, accent=True, fn=lambda: d.finish(field.text()))
    d.button("Cancel")

    def look():
        bad = check(field.text()) if check else ""
        go.setEnabled(bool(field.text()) and not bad)
        wrong.setText(bad if field.text() else "")
    field.textChanged.connect(look)
    look()
    field.returnPressed.connect(lambda: go.isEnabled() and go.click())
    QTimer.singleShot(0, field.setFocus)
    field.selectAll()
    return d.run()
