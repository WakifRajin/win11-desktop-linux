"""The list used on most pages: sortable columns, groups, expandable rows, heat shading, keyboard."""
import time
from bisect import bisect_right

from PyQt5.QtCore import QEvent, QPoint, QRect, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter
from PyQt5.QtWidgets import QAbstractScrollArea, QApplication

from .icons import art, glyph, theme_icon
from .settings import S
from .theme import T
from .tip import Tip
from .widgets import SmoothScroller, focus_ring, rounded


class Column:
    """text(obj) is what is drawn, value(obj) what is sorted by, heat(obj) 0..1 or None shades the cell."""

    def __init__(self, key, title, width, text, value=None, right=False, heat=None, tip="", down=False, top=None, missing="", least=48):
        self.key, self.title, self.width, self.text, self.value = key, title, width, text, value or text
        self.right, self.heat, self.tip, self.down, self.top, self.missing, self.least = right, heat, tip, down, top, missing, least
        self.total = ""


class Row:
    __slots__ = ("id", "obj", "level", "kids", "open", "header", "name", "icon", "dim")

    def __init__(self, id_, obj, name="", icon=None, level=0, kids=False, open_=False, header=False, dim=False):
        self.id, self.obj, self.name, self.icon, self.level, self.kids, self.open, self.header, self.dim = id_, obj, name, icon, level, kids, open_, header, dim


def app_pixmap(icon, fallback, size, dpr):
    """An app's own icon, or one of our drawings."""
    if icon:
        pm = theme_icon(icon, size, dpr)
        if pm is not None:
            return pm
    return art(fallback, size, dpr)


class Table(SmoothScroller, QAbstractScrollArea):
    selected = pyqtSignal(object)           # row or None
    activated = pyqtSignal(object)          # double click or Enter
    toggled = pyqtSignal(object)            # expand or collapse
    menu_for = pyqtSignal(object, QPoint)
    remove = pyqtSignal(object)             # Delete key
    sorted = pyqtSignal()
    header_menu = pyqtSignal(QPoint)
    ROW, GROUP, PAD = 30, 38, 12

    head_at = None          # the column heading the keyboard is on

    def __init__(self, name, columns, sort, big_header=False, parent=None):
        super().__init__(parent)
        self.name, self.columns, self.rows = name, columns, []
        self.head = 62 if big_header else 34
        self.big = big_header
        saved = S["sort"].get(name)
        keys = {c.key for c in columns}
        self.sort_key, self.sort_down = saved if isinstance(saved, list) and len(saved) == 2 and saved[0] in keys else sort
        widths = S["columns"].get(name) or {}
        self.widths = {c.key: int(widths.get(c.key, c.width)) for c in columns}
        self.tops, self.height_all = [0], 0
        self.current = self.hover = None        # row ids
        self.hover_col = self.drag = self.press_col = None
        self.typed, self.typed_at = "", 0
        self.empty = ""
        self.spinner = False
        self.init_scrolling()
        self.setViewportMargins(0, 0, 0, 0)
        self.viewport().setMouseTracking(True)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QAbstractScrollArea { background: transparent; }")
        self.setFocusPolicy(Qt.StrongFocus)
        self.verticalScrollBar().valueChanged.connect(self._moved_under)
        self.horizontalScrollBar().valueChanged.connect(self._moved_under)
        self._fonts()
        T.changed.connect(self._fonts)

    def _fonts(self):
        self.f, self.fb, self.fbig, self.fsmall = T.font(12), T.font(13, QFont.DemiBold), T.font(18), T.font(12)
        self.fm = QFontMetrics(self.f)
        self.viewport().update()

    # -- data ----------------------------------------------------------------------
    def set_columns(self, columns):
        self.columns = columns
        for c in columns:
            self.widths.setdefault(c.key, c.width)
        if self.sort_key not in {c.key for c in columns}:
            self.sort_key, self.sort_down = columns[0].key, False
        self._measure()
        self.viewport().update()

    def column(self, key):
        return next((c for c in self.columns if c.key == key), None)

    def sort(self, items):
        """Items in the chosen order. Unknown values come last either way."""
        c = self.column(self.sort_key) or self.columns[0]
        value = c.value
        pairs = [(value(o), o) for o in items]
        known = [(v, o) for v, o in pairs if v is not None and v != ""]
        rest = [o for v, o in pairs if v is None or v == ""]
        known.sort(key=lambda vo: vo[0].casefold() if isinstance(vo[0], str) else vo[0], reverse=self.sort_down)
        return [o for _, o in known] + rest

    def set_rows(self, rows):
        """Shows new rows. The selected row stays selected wherever it goes."""
        self.rows = rows
        tops, y = [0], 0
        for r in rows:
            y += self.GROUP if r.header else self.ROW
            tops.append(y)
        self.tops, self.height_all = tops, y
        if self.current is not None and self.at(self.current) is None:
            self.current = None
            self.selected.emit(None)
        self._measure()
        self._moved_under()

    def at(self, id_):
        for i, r in enumerate(self.rows):
            if r.id == id_:
                return i
        return None

    def row(self):
        """The selected row, or None."""
        i = self.at(self.current) if self.current is not None else None
        return self.rows[i] if i is not None else None

    def select(self, id_, show=True):
        if id_ != self.current:
            self.current = id_
            self.selected.emit(self.row())
        if show:
            self.show_row(id_)
        self.viewport().update()

    def show_row(self, id_):
        i = self.at(id_)
        if i is None:
            return
        bar, page = self.verticalScrollBar(), self.viewport().height() - self.head
        top, bottom = self.tops[i], self.tops[i + 1]
        if top < bar.value():
            bar.setValue(0 if i == 1 and self.rows[0].header else top)
        elif bottom > bar.value() + page:
            bar.setValue(bottom - page)

    # -- geometry --------------------------------------------------------------------
    def _wide(self):
        return sum(self.widths[c.key] for c in self.columns)

    def _measure(self):
        v, h = self.verticalScrollBar(), self.horizontalScrollBar()
        page = max(1, self.viewport().height() - self.head)
        v.setPageStep(page)
        v.setSingleStep(self.ROW)
        v.setRange(0, max(0, self.height_all - page))
        h.setPageStep(self.viewport().width())
        h.setSingleStep(40)
        h.setRange(0, max(0, self._wide() - self.viewport().width()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._measure()

    def lefts(self):
        """[(column, x, width)] on screen; the first column takes the space that is left over."""
        extra = max(0, self.viewport().width() - self._wide())
        x, out = -self.horizontalScrollBar().value(), []
        grow = self.columns[-1] if not self.columns[-1].right else self.columns[0]
        for c in self.columns:
            w = self.widths[c.key] + (extra if c is grow else 0)
            out.append((c, x, w))
            x += w
        return out

    def row_at(self, y):
        y = y - self.head + self.verticalScrollBar().value()
        if y < self.verticalScrollBar().value() or y >= self.height_all:
            return None
        return bisect_right(self.tops, y) - 1

    def row_rect(self, i):
        y = self.head + self.tops[i] - self.verticalScrollBar().value()
        return QRect(0, y, self.viewport().width(), self.tops[i + 1] - self.tops[i])

    def column_at(self, x):
        for c, left, w in self.lefts():
            if left <= x < left + w:
                return c
        return None

    def edge_at(self, x):
        for c, left, w in self.lefts():
            if abs(x - left - w) < 5:
                return c
        return None

    # -- painting --------------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self.viewport())
        vw, vh, off = self.viewport().width(), self.viewport().height(), self.verticalScrollBar().value()
        cols, dpr = self.lefts(), self.devicePixelRatioF()
        first = max(0, bisect_right(self.tops, off) - 1)
        p.setClipRect(0, self.head, vw, vh - self.head)
        kbd = self.hasFocus() and QApplication.instance().property("kbd")
        for i in range(first, len(self.rows)):
            y = self.head + self.tops[i] - off
            if y >= vh:
                break
            self._paint_row(p, self.rows[i], y, cols, vw, dpr, kbd)
        if not self.rows and self.empty:
            p.setFont(T.font(13))
            p.setPen(T.text2)
            p.drawText(QRect(20, self.head, vw - 40, min(160, vh - self.head)), Qt.AlignCenter | Qt.TextWordWrap, self.empty)
        p.setClipping(False)
        self._paint_head(p, cols, vw, vh)
        if self.head_at is not None and self.head_at < len(cols):
            _, x, w = cols[self.head_at]
            p.setPen(T.accent)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(x + 1.5, 1.5, w - 3, self.head - 3), 4, 4)

    def _heat(self, v):
        c = QColor(T.heat)
        steps = 6
        level = min(steps, int(max(0.0, min(1.0, v)) ** .5 * steps + .999)) if v > 0 else 0
        c.setAlphaF((.07 + .085 * level) if T.dark else (.06 + .09 * level))
        return c

    def _paint_row(self, p, r, y, cols, vw, dpr, kbd):
        if r.header:
            p.setFont(self.fb)
            p.setPen(T.accent)
            p.drawText(QRect(self.PAD - self.horizontalScrollBar().value() + 4, y, 600, self.GROUP), Qt.AlignVCenter, r.name)
            return
        h, picked, over = self.ROW, r.id == self.current, r.id == self.hover
        for c, x, w in cols:
            v = c.heat(r.obj) if c.heat else None
            if v is not None:
                p.fillRect(QRect(x, y, w, h), self._heat(v))
        box = QRectF(4, y + 1, vw - 8, h - 2)
        if picked or over:
            fill = QColor(T.row_sel if picked else T.row_hover)
            fill.setAlphaF(.72 if picked else .6)
            rounded(p, box, 4, fill)
        if picked:
            rounded(p, QRectF(4, y + 8, 3, h - 16), 1.5, T.accent)
        p.setFont(self.f)
        plain = T.text2 if r.dim else T.text
        for n, (c, x, w) in enumerate(cols):
            if x + w < 0 or x > vw:
                continue
            if n == 0:
                x += self.PAD + r.level * 22
                w -= self.PAD + r.level * 22 + 6
                if self.trees:
                    if r.kids:
                        p.drawPixmap(x, y + (h - 10) // 2, glyph("chev_down" if r.open else "chev_right", 10, T.text2, dpr))
                    x += 18
                    w -= 18
                if r.icon is not None:
                    pm = app_pixmap(r.icon[0], r.icon[1], 16, dpr)
                    p.drawPixmap(x, y + (h - 16) // 2, pm)
                    x += 24
                    w -= 24
                text = r.name or c.text(r.obj)
                p.setPen(plain)
                p.drawText(QRect(x, y, w, h), Qt.AlignVCenter, self._cut(text, w))
                continue
            text = c.text(r.obj)
            if not text:
                continue
            p.setPen(T.disabled if text == "—" else plain if c.heat else T.text2 if c.right is False and not picked else plain)
            p.drawText(QRect(x + 8, y, w - 16, h), Qt.AlignVCenter | (Qt.AlignRight if c.right else Qt.AlignLeft), self._cut(text, w - 16))
        if picked and kbd:
            focus_ring(p, box)

    def _cut(self, text, w):
        if len(text) * 11 < w:
            return text                 # surely fits; measuring is what costs time
        return self.fm.elidedText(text[:400], Qt.ElideRight, w)

    trees = False

    def _paint_head(self, p, cols, vw, vh):
        dpr = self.devicePixelRatioF()
        for n, (c, x, w) in enumerate(cols):
            r = QRect(x, 0, w, self.head)
            if self.hover_col == c.key and not self.drag:
                p.fillRect(r.adjusted(0, 0, 0, -1), T.subtle_hover)
            inner = r.adjusted(self.PAD if n == 0 else 8, 0, -8, 0)
            align = Qt.AlignRight if c.right else Qt.AlignLeft
            if self.sort_key == c.key:
                mark = glyph("chev_down" if self.sort_down else "chev_up", 9, T.text2, dpr)
                p.drawPixmap(x + w // 2 - 4, 2, mark)
            if self.big:
                if c.total:
                    p.setFont(self.fbig)
                    p.setPen(T.text)
                    p.drawText(inner.adjusted(0, 10, 0, -26), Qt.AlignVCenter | align, c.total)
                p.setFont(self.f)
                p.setPen(T.text2)
                p.drawText(inner.adjusted(0, 36, 0, -5), Qt.AlignVCenter | align, self._cut(c.title, inner.width()))
            else:
                p.setFont(self.f)
                p.setPen(T.text2)
                p.drawText(inner.adjusted(0, 6, 0, 0), Qt.AlignVCenter | align, self._cut(c.title, inner.width()))
            p.fillRect(QRect(x + w - 1, 0, 1, self.head if not self.big else vh), T.divider)
        p.fillRect(QRect(0, self.head - 1, vw, 1), T.divider)

    # -- mouse -----------------------------------------------------------------------
    def viewportEvent(self, e):
        if e.type() == QEvent.ToolTip:
            self._tip(e)
            return True
        if e.type() == QEvent.Leave:
            self.hover = self.hover_col = None
            self.viewport().update()
        return super().viewportEvent(e)

    def _tip(self, e):
        c = self.column_at(e.x())
        text = ""
        if c is None:
            pass
        elif e.y() < self.head:
            text = c.tip
        else:
            i = self.row_at(e.y())
            if i is not None and not self.rows[i].header:
                r, w = self.rows[i], next(w for k, _, w in self.lefts() if k is c)
                said = r.name if c is self.columns[0] and r.name else c.text(r.obj)
                if said == "—":
                    text = c.missing
                elif self.fm.horizontalAdvance(said) > w - (16 if c is not self.columns[0] else self.PAD + 48 + r.level * 22):
                    text = "\n".join(said[k:k + 110] for k in range(0, min(len(said), 1650), 110))
        if text:
            Tip.show_text(e.globalPos(), text, self.viewport())
        else:
            Tip.hide_text()

    def mouseMoveEvent(self, e):
        if self.drag:
            key, start, width = self.drag
            c = self.column(key)
            self.widths[key] = max(c.least, width + e.x() - start)
            self._measure()
            self.viewport().update()
            return
        self._cursor(e.pos())
        if self._hover(e.pos()):
            self.viewport().update()

    def _hover(self, pos):
        """Notes what is under pos; True when that is something else than before."""
        on_head = pos.y() < self.head
        i = None if on_head else self.row_at(pos.y())
        hover = self.rows[i].id if i is not None and not self.rows[i].header else None
        c = self.column_at(pos.x()) if on_head else None
        old, self.hover, self.hover_col = (self.hover, self.hover_col), hover, c.key if c else None
        return old != (self.hover, self.hover_col)

    def _moved_under(self):
        """Scrolling and new rows move things under a pointer that rests: the highlight and cursor stay with the pointer."""
        if self.viewport().underMouse() and not self.drag:
            pos = self.viewport().mapFromGlobal(QCursor.pos())
            self._hover(pos)
            self._cursor(pos)
        self.viewport().update()

    def _cursor(self, pos):
        """The resize arrows only while really on a column's edge."""
        self.viewport().setCursor(Qt.SplitHCursor if 0 <= pos.y() < self.head and self.edge_at(pos.x()) else Qt.ArrowCursor)

    def mousePressEvent(self, e):
        self.press_col = None
        if e.y() < self.head:
            if e.button() == Qt.LeftButton:
                c = self.edge_at(e.x())
                if c:
                    self.drag = (c.key, e.x(), next(w for k, _, w in self.lefts() if k is c))
                else:
                    self.press_col = self.column_at(e.x())
            return
        i = self.row_at(e.y())
        if i is None or self.rows[i].header:
            if e.button() == Qt.LeftButton:
                self.select(None, False)
            return
        r = self.rows[i]
        if e.button() == Qt.LeftButton and r.kids and self.trees:
            x = self.PAD + r.level * 22 - self.horizontalScrollBar().value()
            if x - 8 <= e.x() < x + 18:
                self.toggled.emit(r)
                return
        self.select(r.id, False)

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.drag = None
            self._moved_under()         # a column held at its least width has left the pointer
            S["columns"][self.name] = dict(self.widths)
            S.save_later()
        elif self.press_col and e.y() < self.head and self.column_at(e.x()) is self.press_col:
            self.sort_by(self.press_col)
        self.press_col = None

    def sort_by(self, c):
        if self.sort_key == c.key:
            self.sort_down = not self.sort_down
        else:
            self.sort_key, self.sort_down = c.key, c.down
        S["sort"][self.name] = [self.sort_key, self.sort_down]
        S.save_later()
        self.sorted.emit()

    def mouseDoubleClickEvent(self, e):
        if e.y() < self.head:
            c = self.edge_at(e.x())
            if c:
                self.fit(c)
            else:
                self.mousePressEvent(e)
            return
        i = self.row_at(e.y())
        if i is not None and e.button() == Qt.LeftButton and not self.rows[i].header:
            self.activated.emit(self.rows[i])

    def fit(self, c):
        """Makes a column as wide as its longest text."""
        first = c is self.columns[0]
        w = max([self.fm.horizontalAdvance(c.title)] + [self.fm.horizontalAdvance((r.name if first and r.name else c.text(r.obj))[:300]) + (r.level * 22 + 54 if first else 0)
                                                       for r in self.rows if not r.header])
        self.widths[c.key] = max(c.least, min(900, w + 22))
        self._measure()
        self.viewport().update()

    def wheelEvent(self, e):
        self.scroll_by_wheel(e)

    def contextMenuEvent(self, e):
        if e.reason() == e.Keyboard:
            i = self.at(self.current) if self.current is not None else None
            if i is not None:
                self.show_row(self.current)
                r = self.row_rect(i)
                self.menu_for.emit(self.rows[i], self.viewport().mapToGlobal(QPoint(60, r.bottom())))
            return
        if e.pos().y() < self.head:
            self.header_menu.emit(e.globalPos())
            return
        i = self.row_at(e.pos().y())
        if i is not None and not self.rows[i].header:
            self.menu_for.emit(self.rows[i], e.globalPos())

    # -- keyboard --------------------------------------------------------------------
    def _step(self, i, by):
        n = len(self.rows)
        i = max(0, min(n - 1, i))
        while 0 <= i < n and self.rows[i].header:
            i += 1 if by >= 0 else -1
        return i if 0 <= i < n else None

    def keyPressEvent(self, e):
        k, n = e.key(), len(self.rows)
        i = self.at(self.current) if self.current is not None else None
        page = max(1, (self.viewport().height() - self.head) // self.ROW - 1)
        r = self.rows[i] if i is not None else None
        plain = not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier))
        # Above the first row are the column headings: Left and Right choose one, Enter or Space sorts by it.
        if self.head_at is not None:
            if k in (Qt.Key_Left, Qt.Key_Right):
                self.head_at = max(0, min(len(self.columns) - 1, self.head_at + (1 if k == Qt.Key_Right else -1)))
                self._show_column(self.head_at)
            elif k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
                self.sort_by(self.columns[self.head_at])
            elif k in (Qt.Key_Down, Qt.Key_Escape):
                self.head_at = None
            else:
                return super().keyPressEvent(e)
            return self.viewport().update()
        if plain and k == Qt.Key_Up and self.columns and (not n or i is not None and all(x.header for x in self.rows[:i])):
            self.head_at = 0
            self._show_column(0)
            return self.viewport().update()
        moves = {Qt.Key_Down: 1, Qt.Key_Up: -1, Qt.Key_PageDown: page, Qt.Key_PageUp: -page}
        if n and plain and (k in moves or k in (Qt.Key_Home, Qt.Key_End)):
            if k == Qt.Key_Home:
                to = self._step(0, 1)
            elif k == Qt.Key_End:
                to = self._step(n - 1, -1)
            elif i is None:
                to = self._step(0, 1)
            else:
                to = self._step(i + moves[k], moves[k])
            if to is not None:
                self.select(self.rows[to].id)
        elif k == Qt.Key_Right and r and self.trees:
            if r.kids and not r.open:
                self.toggled.emit(r)
            elif r.kids:
                self.keyPressEvent_down(i)
        elif k == Qt.Key_Left and r and self.trees:
            if r.kids and r.open:
                self.toggled.emit(r)
            elif r.level:
                up = next((x for x in reversed(self.rows[:i]) if not x.header and x.level < r.level), None)
                if up:
                    self.select(up.id)
        elif k in (Qt.Key_Return, Qt.Key_Enter) and r and plain:
            self.activated.emit(r)
        elif k == Qt.Key_Delete and r and plain:
            self.remove.emit(r)
        elif k == Qt.Key_F10 and e.modifiers() & Qt.ShiftModifier and r:
            self.menu_for.emit(r, self.viewport().mapToGlobal(QPoint(60, self.row_rect(i).bottom())))
        elif k == Qt.Key_C and e.modifiers() == Qt.ControlModifier and r:
            QApplication.clipboard().setText(self.line(r))
        elif plain and e.text().strip() and e.text().isprintable():
            self._type(e.text(), i)
        else:
            super().keyPressEvent(e)

    def _show_column(self, at):
        c, x, w = self.lefts()[at]
        bar = self.horizontalScrollBar()
        if x < 0:
            bar.setValue(bar.value() + x)
        elif x + w > self.viewport().width():
            bar.setValue(bar.value() + min(x, x + w - self.viewport().width()))

    def keyPressEvent_down(self, i):
        if i + 1 < len(self.rows) and not self.rows[i + 1].header:
            self.select(self.rows[i + 1].id)

    def _type(self, ch, i):
        """Jumps to the next name that starts with what was typed."""
        now = time.monotonic()
        fresh = now - self.typed_at > 1
        self.typed = ch if fresh else self.typed + ch
        self.typed_at = now
        want, n = self.typed.casefold(), len(self.rows)
        start = 0 if i is None else i + 1 if fresh else i
        for j in range(n):
            r = self.rows[(start + j) % n]
            if not r.header and (r.name or self.columns[0].text(r.obj)).casefold().startswith(want):
                self.select(r.id)
                return

    def line(self, r):
        """A row as tab-separated text, for the clipboard."""
        return "\t".join((r.name or c.text(r.obj)) if n == 0 else c.text(r.obj) for n, c in enumerate(self.columns))

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.viewport().update()

    def focusOutEvent(self, e):
        self.head_at = None
        super().focusOutEvent(e)
        self.viewport().update()


class Tree(Table):
    trees = True
