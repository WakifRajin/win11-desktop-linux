"""The Settings window: title bar, account, search, navigation, page titles and the way between pages."""
import importlib

from PyQt5.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtProperty, pyqtSignal
from PyQt5.QtGui import QFont, QFontMetrics, QKeySequence, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import QAbstractButton, QApplication, QHBoxLayout, QLineEdit, QShortcut, QVBoxLayout, QWidget

from . import catalog, finding, prefs, screens, system, user, wayland
from .controls import Page, animations_on, draw_cover, keyboard_used
from .frames import Move
from .icons import art, glyph
from .theme import T
from .widgets import CaptionButton, FlatButton, FluentWindow, HoldToMove, elide, focus_ring, message, paint_shadow, rounded

NAV_WIDTH, NARROW = 300, 840


class TitleBar(QWidget):
    H = 44

    def __init__(self, win):
        super().__init__(win)
        self.win, self.hold = win, HoldToMove()
        self.setFixedHeight(self.H)
        self.back = FlatButton("back", "", "Back", parent=self, height=36, mono=True, pad=12)
        self.back.clicked.connect(win.back)
        self.menu = FlatButton("menu", "", "Open navigation", parent=self, height=36, mono=True, pad=12)
        self.menu.clicked.connect(win.toggle_nav)
        self.min_b, self.max_b, self.close_b = (CaptionButton(i, t, c, self) for i, t, c in
                                                (("win_min", "Minimize", False), ("win_max", "Maximize", False), ("close", "Close", True)))
        self.min_b.clicked.connect(win.showMinimized)
        self.max_b.clicked.connect(win.toggle_max)
        self.close_b.clicked.connect(win.close)

    def resizeEvent(self, _):
        self.back.move(5, 4)
        self.menu.move(47, 4)
        for i, b in enumerate((self.close_b, self.max_b, self.min_b)):
            b.move(self.width() - 46 * (i + 1), 0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setFont(T.font(12))
        p.setPen(T.text if self.win.isActiveWindow() else T.text3)
        x = 58 if self.menu.isHidden() else 98
        p.drawText(QRect(x, 0, 90, self.H), Qt.AlignVCenter, "Settings")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle():
            self.hold.press(e, lambda: self.win.windowHandle().startSystemMove())

    def mouseMoveEvent(self, e):
        self.hold.move(e)

    def mouseReleaseEvent(self, _):
        self.hold.release()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.win.toggle_max()


class Avatar:
    """The account picture in a circle."""
    cache = {}

    @classmethod
    def paint(cls, p, r, dpr):
        path = user.picture()
        pm = None
        if path:
            pm = cls.cache.get(path)
            if pm is None:
                pm = cls.cache[path] = QPixmap(path)
            pm = None if pm.isNull() else pm
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addEllipse(QRectF(r))
        p.setClipPath(clip)
        if pm is None:
            p.drawPixmap(QPointF(r.x(), r.y()), art("user", int(r.width()), dpr))
        else:
            draw_cover(p, QRectF(r), pm)
        p.restore()


class Account(QAbstractButton):
    def __init__(self, win):
        super().__init__()
        self.setFixedHeight(76)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setAccessibleName("Your account")
        self.clicked.connect(lambda: win.go("accounts"))
        user.watch(self.update)
        T.changed.connect(self.update)

    def paintEvent(self, _):
        p = QPainter(self)
        if self.underMouse():
            rounded(p, self.rect(), 5, T.nav_down if self.isDown() else T.nav_over)
        Avatar.paint(p, QRect(8, 10, 56, 56), self.devicePixelRatioF())
        w = self.width() - 88
        p.setPen(T.text)
        f = T.font(14, QFont.DemiBold)
        p.setFont(f)
        p.drawText(QRect(78, 16, w, 22), Qt.AlignVCenter, elide(f, user.full_name(), w))
        p.setPen(T.text2)
        p.setFont(T.font(12))
        p.drawText(QRect(78, 38, w, 20), Qt.AlignVCenter, elide(T.font(12), user.kind(), w))
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect(), 5)


class Suggestions(QWidget):
    """What the search found, below the box. The box keeps the keyboard."""
    M, ROW, MOST = 14, 44, 8

    def __init__(self, win):
        super().__init__(win)
        self.win, self.found, self.at, self.top, self.rolled = win, [], 0, 0, 0
        self.setMouseTracking(True)
        self.hide()

    def set_found(self, found, box):
        self.found, self.at, self.top, self.rolled = found, 0, 0, 0
        pos = box.mapTo(self.win, QPoint(0, box.height() + 4))
        # No more than fit in the window; the others come up by scrolling.
        self.rows = max(1, min(len(found), self.MOST, (self.win.height() - pos.y() - 2 * self.M - 8) // self.ROW))
        n = self.rows
        self.setGeometry(pos.x() - self.M, pos.y() - self.M, max(box.width(), 340) + 2 * self.M, n * self.ROW + 8 + 2 * self.M)
        self.show()
        self.raise_()
        self.update()

    def _row(self, i):
        """The place of a result, which may be above or below what is seen."""
        return QRect(self.M + 4, self.M + 4 + (i - self.top) * self.ROW, self.width() - 2 * self.M - 8 - (6 if len(self.found) > self.rows else 0), self.ROW - 2)

    def _seen(self):
        return range(self.top, min(len(self.found), self.top + self.rows))

    def roll(self, by):
        top = max(0, min(len(self.found) - self.rows, self.top + by))
        if top != self.top:
            self.top = top
            self.update()

    def wheelEvent(self, e):
        self.rolled += e.angleDelta().y()
        by = int(self.rolled / 60)      # a touchpad sends many small steps
        self.rolled -= by * 60
        self.roll(-by)
        self.point(e.pos())
        e.accept()

    def paintEvent(self, _):
        p, dpr = QPainter(self), self.devicePixelRatioF()
        box = self.rect().adjusted(self.M, self.M, -self.M, -self.M)
        paint_shadow(p, box, self.M, 8, 62 if T.dark else 30)
        rounded(p, box, 8, T.flyout, T.flyout_border)
        if not self.found:
            p.setFont(T.font())
            p.setPen(T.text2)
            p.drawText(self._row(0).adjusted(12, 0, 0, 0), Qt.AlignVCenter, "No results")
        icons = dict(catalog.NAV)
        if len(self.found) > self.rows:
            high = box.height() - 16
            size = max(24, high * self.rows // len(self.found))
            y = box.y() + 8 + (high - size) * self.top // (len(self.found) - self.rows)
            rounded(p, QRect(box.right() - 6, y, 3, size), 1.5, T.text3)
        for i in self._seen():
            page, row, shown = self.found[i]
            r = self._row(i)
            if i == self.at:
                rounded(p, r, 4, T.flyout_hover)
            path = catalog.parents(page)
            p.drawPixmap(r.x() + 10, r.y() + 11, art(icons[path[0]], 20, dpr))
            p.setFont(T.font())
            p.setPen(T.text)
            p.drawText(r.adjusted(42, 3, -8, -19), Qt.AlignVCenter, elide(T.font(), shown, r.width() - 50))
            p.setFont(T.font(12))
            p.setPen(T.text2)
            where = " > ".join(catalog.title(x) for x in (path if row else path[:-1] or path))
            p.drawText(r.adjusted(42, 21, -8, -2), Qt.AlignVCenter, elide(T.font(12), where, r.width() - 50))

    def mouseMoveEvent(self, e):
        self.point(e.pos())

    def point(self, pos):
        i = next((i for i in self._seen() if self._row(i).contains(pos)), None)
        if i is not None and i != self.at:
            self.at = i
            self.update()

    def mousePressEvent(self, e):
        for i in self._seen():
            if self._row(i).contains(e.pos()):
                self.at = i
                self.choose()

    def step(self, by):
        if self.found:
            self.at = (self.at + by) % len(self.found)
            self.roll(min(0, self.at - self.top) or max(0, self.at - self.top - self.rows + 1))
            self.update()

    def choose(self):
        if self.found:
            page, row, _ = self.found[self.at]
            self.hide()
            self.win.search.clear()
            self.win.go(page, focus=row)


class SearchBox(QLineEdit):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setPlaceholderText("Find a setting")
        self.setAccessibleName("Find a setting")
        self.setFont(T.font())
        self.setFixedHeight(34)
        self.setTextMargins(2, 0, 28, 0)
        self.textChanged.connect(self._look)

    def _look(self, text):
        if text.strip():
            self.win.suggest.set_found(finding.search(text), self)
        else:
            self.win.suggest.hide()

    def paintEvent(self, e):
        super().paintEvent(e)
        p, focus = QPainter(self), self.hasFocus()
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(self.width() - 28, 9, glyph("search", 16, T.text2, self.devicePixelRatioF(), True))
        p.setPen(QPen(T.accent if focus else T.text3, 2 if focus else 1))
        y = self.height() - (1 if focus else .7)
        p.drawLine(QPointF(4, y), QPointF(self.width() - 4, y))

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        QTimer.singleShot(120, self._left)

    def _left(self):
        if not self.hasFocus():
            self.win.suggest.hide()

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self._look(self.text())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.clear()
            self.win.focus_page()
        elif e.key() in (Qt.Key_Down, Qt.Key_Up) and self.win.suggest.isVisible():
            self.win.suggest.step(1 if e.key() == Qt.Key_Down else -1)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.win.suggest.choose()
        else:
            super().keyPressEvent(e)


class NavList(QWidget):
    """Categories with coloured icons. The accent mark slides from one to the next."""
    picked = pyqtSignal(str)
    ROW = 40

    def __init__(self):
        super().__init__()
        self.items = [(k, a, catalog.title(k)) for k, a in catalog.NAV]
        self.current, self.hover, self._y = None, None, 0.0
        self.stretch = 0.0
        self.setFixedHeight(len(self.items) * self.ROW)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("Categories")
        self.anim = Move(self, "mark")
        self.anim.setDuration(240)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        T.changed.connect(self.update)

    def _get(self):
        return self._y

    def _set(self, v):
        self._y = v
        self.update()

    mark = pyqtProperty(float, _get, _set)

    def index(self, key):
        return next((i for i, x in enumerate(self.items) if x[0] == key), 0)

    def set_current(self, key):
        if key == self.current:
            return
        first, self.current = self.current is None, key
        self.anim.stop()
        if first or not self.isVisible() or not animations_on():
            self._set(float(self.index(key)))
            return
        self.anim.setStartValue(self._y)
        self.anim.setEndValue(float(self.index(key)))
        self.anim.start()

    def rect_of(self, i):
        return QRect(0, i * self.ROW, self.width(), self.ROW - 4)

    def _at(self, pos):
        return next((i for i in range(len(self.items)) if self.rect_of(i).contains(pos)), None)

    def paintEvent(self, _):
        p, dpr = QPainter(self), self.devicePixelRatioF()
        p.setFont(T.font())
        for i, (key, icon, title) in enumerate(self.items):
            r, on = self.rect_of(i), key == self.current
            if on or i == self.hover:
                rounded(p, r, 5, T.nav_on if on else T.nav_over)
            p.drawPixmap(r.x() + 14, r.y() + (r.height() - 20) // 2, art(icon, 20, dpr))
            p.setPen(T.text)
            p.drawText(r.adjusted(48, 0, -4, 0), Qt.AlignVCenter, title)
            if on and self.hasFocus() and keyboard_used():
                focus_ring(p, r, 5)
        left = abs(self._y - round(self._y)) if self.anim.running() else 0
        h = 16 + 10 * left
        y = self._y * self.ROW + (self.ROW - 4) / 2
        rounded(p, QRectF(0, y - h / 2, 3, h), 1.5, T.accent)

    def mouseMoveEvent(self, e):
        self.hover = self._at(e.pos())
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        i = self._at(e.pos())
        if i is not None and e.button() == Qt.LeftButton:
            self.picked.emit(self.items[i][0])

    def keyPressEvent(self, e):
        i = self.index(self.current)
        to = {Qt.Key_Down: i + 1, Qt.Key_Up: i - 1, Qt.Key_Home: 0, Qt.Key_End: len(self.items) - 1}.get(e.key())
        if to is not None:
            self.picked.emit(self.items[to % len(self.items)][0])
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Right, Qt.Key_Space):
            self.window().focus_page()
        else:
            super().keyPressEvent(e)


class NavPane(QWidget):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.over = win, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 2, 10, 10)
        lay.setSpacing(0)
        self.account = Account(win)
        self.search = SearchBox(win)
        self.list = NavList()
        lay.addWidget(self.account)
        lay.addSpacing(8)
        lay.addWidget(self.search)
        lay.addSpacing(16)
        lay.addWidget(self.list)
        lay.addStretch(1)

    def paintEvent(self, _):
        if self.over:       # lies over the page in a narrow window
            p = QPainter(self)
            rounded(p, self.rect().adjusted(-10, 0, 0, 0), 8, T.flyout, T.flyout_border)


class Crumbs(QWidget):
    """The big page title; the parts before the last one lead back."""

    def __init__(self, win):
        super().__init__()
        self.win, self.path, self.hover, self.at = win, [], None, None
        self.setFixedHeight(58)
        self.setMouseTracking(True)
        self.setAccessibleName("Page title")
        T.changed.connect(self.update)

    def set_path(self, path):
        self.path, self.hover, self.at = path, None, None
        self.setFocusPolicy(Qt.TabFocus if len(path) > 1 else Qt.NoFocus)
        self.setAccessibleName(" > ".join(catalog.title(x) for x in path))
        self.update()

    def _fits(self, f, names):
        m = QFontMetrics(f)
        return sum(m.horizontalAdvance(x) + 34 for x in names) - 34 < self.width() - 2 * self._side()

    def _font(self, weight=QFont.DemiBold):
        # Long paths shrink rather than being cut off.
        for px in (28, 24, 20, 18):
            f = T.font(px, weight)
            if self._fits(f, [catalog.title(x) for x in self.path]):
                break
        return f

    def _side(self):
        return Page.side(self.width())      # the title begins where the cards do

    def _spots(self):
        """(page, place, text). Where even the smallest letters are too wide, three dots stand for the first parts."""
        f = self._font()
        m, parts = QFontMetrics(f), [(x, catalog.title(x)) for x in self.path]
        while len(parts) > 1 and not self._fits(f, [t for _, t in parts]):
            gone = parts[1 if parts[0][1] == "…" else 0][0]
            parts = [(gone, "…")] + parts[2 if parts[0][1] == "…" else 1:]
            if len(parts) == 2 and not self._fits(f, [t for _, t in parts]):
                room = self.width() - 2 * self._side() - m.horizontalAdvance("…") - 36
                parts[1] = (parts[1][0], elide(f, parts[1][1], room))
                break
        x, out = self._side(), []
        for part, text in parts:
            w = m.horizontalAdvance(text)
            out.append((part, QRect(x, 6, w + 2, 46), text))
            x += w + 34
        return out

    def paintEvent(self, _):
        p, spots = QPainter(self), self._spots()
        p.setFont(self._font())
        for i, (part, r, text) in enumerate(spots):
            last = i == len(spots) - 1
            p.setPen(T.text if last or part == self.hover else T.text2)
            p.drawText(r, Qt.AlignVCenter, text)
            if not last:
                p.drawPixmap(r.right() + 10, 24, glyph("chev_right", 14, T.text2, self.devicePixelRatioF(), True))
            if self.hasFocus() and keyboard_used() and part == self.path[self.at if self.at is not None else -2]:
                focus_ring(p, r.adjusted(-4, 4, 4, -4))

    def mouseMoveEvent(self, e):
        self.hover = next((x for x, r, _ in self._spots()[:-1] if r.contains(e.pos())), None)
        self.setCursor(Qt.PointingHandCursor if self.hover else Qt.ArrowCursor)
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if self.hover and e.button() == Qt.LeftButton:
            self.win.go(self.hover)

    def keyPressEvent(self, e):
        n = len(self.path) - 1
        at = self.at if self.at is not None else n - 1
        if e.key() in (Qt.Key_Left, Qt.Key_Right):
            self.at = max(0, min(n - 1, at + (1 if e.key() == Qt.Key_Right else -1)))
            self.update()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.win.go(self.path[at])
        else:
            super().keyPressEvent(e)


class Stage(QWidget):
    """Shows one page; a new one slides up into place."""

    def __init__(self):
        super().__init__()
        self.page, self.shot, self._k = None, None, 1.0
        self.anim = Move(self, "k")
        self.anim.setDuration(230)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.finished.connect(self._done)

    def _get(self):
        return self._k

    def _set(self, v):
        self._k = v
        self.update()

    k = pyqtProperty(float, _get, _set)

    def set_page(self, page):
        self.anim.stop()
        old, self.page = self.page, page
        if page.parentWidget() is not self:
            page.setParent(self)
        page.setGeometry(self.rect())
        if old is not None and old is not page:
            old.hide()
        if old is None or not self.isVisible() or not animations_on():
            self._done()
            return
        page.show()         # lays itself out before its picture is taken
        self.shot = page.grab()
        page.hide()
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.start()

    def _done(self):
        self.shot = None
        self._k = 1.0
        if self.page:
            self.page.show()
            self.page.raise_()
        self.update()

    def finish(self):
        if self.shot is not None:
            self.anim.stop()
            self._done()

    def resizeEvent(self, _):
        self.finish()
        if self.page:
            self.page.setGeometry(self.rect())

    def paintEvent(self, _):
        if self.shot is not None:
            p = QPainter(self)
            p.setOpacity(self._k)
            p.drawPixmap(QPointF(0, 36 * (1 - self._k)), self.shot)


class SettingsWindow(FluentWindow):
    def __init__(self, page="home"):
        super().__init__()
        self.server, self.pages, self.current = None, {}, None
        system.when_refused[0] = self.refused
        self.past = []
        self.setWindowTitle("Settings")
        self.setMinimumSize(480 + 2 * self.SHADOW, 420 + 2 * self.SHADOW)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.narrow = False
        self.title = TitleBar(self)
        outer.addWidget(self.title)
        mid = QHBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        self.slot = QWidget(self)      # made before the navigation, so that it lies below it
        self.slot.setFixedWidth(NAV_WIDTH)
        self.suggest = Suggestions(self)
        self.nav = NavPane(self)
        self.search = self.nav.search
        self.nav.list.picked.connect(self._picked)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 2, 2)
        right.setSpacing(0)
        self.crumbs = Crumbs(self)
        self.stage = Stage()
        right.addWidget(self.crumbs)
        right.addWidget(self.stage, 1)
        mid.addWidget(self.slot)
        mid.addLayout(right, 1)
        outer.addLayout(mid, 1)
        self.title.menu.hide()
        self._shortcuts()
        self._place()
        self.go(page, remember=False)
        QWidget.setTabOrder(self.title.back, self.nav.account)
        QWidget.setTabOrder(self.nav.account, self.search)
        QWidget.setTabOrder(self.search, self.nav.list)
        QWidget.setTabOrder(self.nav.list, self.crumbs)

    def _place(self):
        saved = prefs.load()
        area = screens.room()
        size = saved.get("size")
        w, h = size if isinstance(size, list) and len(size) == 2 and all(isinstance(n, int) and n > 200 for n in size) else (1180, 780)
        m = self.SHADOW
        w, h = min(w, area.width() - 20), min(h, area.height() - 20)
        self.setGeometry(area.x() + (area.width() - w) // 2 - m, area.y() + (area.height() - h) // 2 - m, w + 2 * m, h + 2 * m)
        if saved.get("maximized"):
            self.setWindowState(Qt.WindowMaximized)

    def _shortcuts(self):
        def key(seq, fn):
            QShortcut(QKeySequence(seq), self, fn)
        key("Alt+Left", self.back)
        key("Ctrl+F", self._find)
        key("Ctrl+E", self._find)

    def _find(self):
        if self.narrow and not self.nav.isVisible():
            self.toggle_nav()
        self.search.setFocus()
        self.search.selectAll()

    # -- look -------------------------------------------------------------------
    def paint_body(self, p, inner):
        p.fillPath(self.body_path(QRectF(inner), True, True), self.mica_brush(inner))

    def moveEvent(self, e):
        super().moveEvent(e)
        self.update()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange:
            big = bool(self.windowState() & Qt.WindowMaximized)
            self.title.max_b.set_glyph("win_restore" if big else "win_max")
            self.title.max_b.setAccessibleName("Restore Down" if big else "Maximize")
        if e.type() == QEvent.ActivationChange:
            self.title.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        inner = self.inner()
        narrow = inner.width() < NARROW
        if narrow != self.narrow:
            self.narrow = narrow
            self.slot.setVisible(not narrow)
            self.title.menu.setVisible(narrow)
            self.title.update()
            self.nav.over = narrow
            self.nav.setVisible(not narrow)
        self.nav.setGeometry(inner.x() + (1 if narrow else 0), inner.y() + TitleBar.H, NAV_WIDTH, inner.height() - TitleBar.H - 1)
        self.suggest.hide()

    def toggle_nav(self):
        if self.narrow:
            self.nav.setVisible(not self.nav.isVisible())
            self.nav.raise_()
            if self.nav.isVisible():
                self.nav.list.setFocus()

    def mousePressEvent(self, e):
        self.setFocus()
        super().mousePressEvent(e)

    def toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.narrow and self.nav.isVisible():
            self.toggle_nav()
        elif e.key() == Qt.Key_Backspace:
            self.back()
        else:
            super().keyPressEvent(e)

    # -- pages ------------------------------------------------------------------
    def make(self, name):
        if name not in self.pages:
            _, _, module, cls = catalog.PAGES[name]
            page = getattr(importlib.import_module(f"winsettings.pages.{module}"), cls)(self)
            page.id = name
            self.pages[name] = page
        return self.pages[name]

    def refused(self):
        """A locked setting was to be changed by something that is not grey: the page says why nothing happens."""
        if self.current:
            self.pages[self.current].show_managed()

    def _picked(self, name):
        held = self.nav.list.hasFocus() and keyboard_used()
        self.go(name)
        if held:
            self.nav.list.setFocus()

    def go(self, name, focus=None, remember=True):
        name = catalog.resolve(name) or "home"
        page = self.make(name)
        if self.narrow and self.nav.isVisible():
            self.nav.hide()
        if name != self.current:
            if self.current:
                if remember:
                    self.past.append(self.current)
                self.pages[self.current].closed()
            self.current = name
            path = catalog.parents(name)
            self.crumbs.set_path(path)
            self.nav.list.set_current(path[0])
            self.title.back.setEnabled(bool(self.past))
            page.verticalScrollBar().setValue(0)
            page.opened()
            self.stage.set_page(page)
            if not self.search.hasFocus() and not self.nav.list.hasFocus():
                page.setFocus()
        if focus:
            self.stage.finish()
            page.point_at(focus)

    def back(self):
        if self.past:
            name = self.past.pop()
            self.go(name, remember=False)
            self.title.back.setEnabled(bool(self.past))

    def focus_page(self):
        self.stage.finish()
        self.stage.page.sheet.setFocus()
        self.stage.page.focusNextPrevChild(True)

    # -- talking to the user --------------------------------------------------------
    def tell(self, title, text, detail=""):
        message(self, title, text, "error", detail=detail)

    def complain(self, error, what="That did not work."):
        """Shows an error unless it only means that the user cancelled."""
        if error and str(error):
            self.tell("Settings", what, str(error))

    def ask(self, title, text, detail="", yes="OK", danger=False):
        return bool(message(self, title, text, "warning" if danger else "info", ((yes, True, not danger), ("Cancel", False, danger)), detail))

    def bring_up(self):
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        wayland.bring_up(self)

    def closeEvent(self, e):
        if self.server:
            self.server.close()
        if self.current:
            self.pages[self.current].closed()
        r = self.inner()
        prefs.save(maximized=self.isMaximized(), **({} if self.isMaximized() else {"size": [r.width(), r.height()]}))
        super().closeEvent(e)
        quit_ = QApplication.instance().quit
        if system.UNDER_WAY:        # such as a package being removed: the window goes, the program sees it through
            system.when_done[0] = quit_
        else:
            quit_()
