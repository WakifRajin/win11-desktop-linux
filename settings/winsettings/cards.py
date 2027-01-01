"""Cards with a drawn preview that are chosen with a click: themes, icons, pointers, Start layouts."""
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPainterPath
from PyQt5.QtWidgets import QAbstractButton, QWidget

from .controls import Flow, draw_cover, keyboard_used
from .icons import glyph
from .theme import T
from .tip import Tip
from .widgets import elide, focus_ring, rounded


class Card(QAbstractButton):
    """draw(painter, rect) paints the preview; the name stands below it. The setting decides what is checked."""

    def __init__(self, name, draw, size=(168, 128), tip=""):
        super().__init__()
        self.draw = draw
        self.setText(name)
        self.setAccessibleName(tip or name)
        self.setToolTip(tip or name)
        Tip.watch(self)
        self.setFixedSize(*size)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        T.changed.connect(self.update)

    def nextCheckState(self):
        pass

    def keyPressEvent(self, e):
        self.click() if e.key() in (Qt.Key_Return, Qt.Key_Enter) else super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        on, over = self.isChecked(), self.underMouse() and self.isEnabled()
        p.setOpacity(1 if self.isEnabled() else .4)
        fill = T.card_press if self.isDown() else T.card_hover if over else T.card
        rounded(p, self.rect(), 7, fill, T.accent if on else T.text3 if over else T.card_border)
        if on:
            rounded(p, self.rect().adjusted(1, 1, -1, -1), 6, None, T.accent)
        area = QRectF(8, 8, self.width() - 16, self.height() - 38)
        path = QPainterPath()
        path.addRoundedRect(area, 4, 4)
        p.save()
        p.setClipPath(path)
        self.draw(p, area)
        p.restore()
        p.setFont(T.font(12))
        p.setPen(T.text)
        room = self.width() - 16 - (18 if on else 0)
        p.drawText(QRectF(8, self.height() - 28, room, 22), Qt.AlignLeft | Qt.AlignVCenter, elide(T.font(12), self.text(), room))
        if on:
            p.drawPixmap(self.width() - 22, self.height() - 23, glyph("check", 13, T.accent, self.devicePixelRatioF(), True))
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect(), 7)


class Cards(QWidget):
    """Cards in as many columns as fit."""

    def __init__(self, gap=8):
        super().__init__()
        self.flow = Flow(self, gap)
        self.flow.setContentsMargins(0, 0, 0, 0)

    def add(self, card):
        self.flow.addWidget(card)
        card.show()
        return card

    def all(self):
        return [self.flow.itemAt(i).widget() for i in range(self.flow.count())]

    def clear(self):
        from .controls import clear_layout
        clear_layout(self.flow)


def theme_picture(theme, pm, colour):
    """A draw function: the background, a window and the taskbar in the theme's mode and accent colour."""
    def draw(p, r):
        if theme.get("colour"):
            p.fillRect(r, QColor(theme["colour"]))
        elif pm[0] is not None:
            draw_cover(p, r, pm[0])
        else:
            p.fillRect(r, T.control)
        is_dark = theme.get("dark")
        win = QRectF(r.x() + r.width() * .42, r.y() + r.height() * .24, r.width() * .5, r.height() * .5)
        rounded(p, win, 4, QColor("#2B2B2B" if is_dark else "#FBFCFD"), QColor("#4A4A4A" if is_dark else "#C4C7CC"))
        for i, k in enumerate((.7, .5)):
            rounded(p, QRectF(win.x() + 7, win.y() + 8 + i * 8, (win.width() - 14) * k, 3), 1.5, QColor("#8A8A8A"))
        rounded(p, QRectF(win.right() - 30, win.bottom() - 13, 24, 8), 2, QColor(colour or "#0067C0"))
        p.fillRect(QRectF(r.x(), r.bottom() - 8, r.width(), 8), QColor(32, 32, 32, 240) if is_dark else QColor(238, 241, 246, 240))
        for i in range(5):
            rounded(p, QRectF(r.center().x() - 20 + i * 9, r.bottom() - 6, 4, 4), 1, QColor(colour if i == 0 and colour else "#8FA3B8"))
    return draw
