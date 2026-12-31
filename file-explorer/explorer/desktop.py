"""The icons on the desktop: `file-explorer --desktop`.

A process of its own with one see-through window per display, below all others; the wallpaper stays the
job of the desktop environment. Folders open in ordinary File Explorer windows, as separate programs.
"""
import json
import os
import shutil
import signal
import sys
import traceback
from functools import lru_cache

from PyQt5.QtCore import QEasingCurve, QEvent, QMimeData, QObject, QPoint, QPointF, QRect, QSize, Qt, QThreadPool, QTimer, QUrl
from PyQt5.QtGui import QColor, QDrag, QFont, QFontMetrics, QGuiApplication, QImage, QPainter, QPixmap, QTextCursor, QTextOption
from PyQt5.QtWidgets import QApplication, QGridLayout, QLabel, QTextEdit, QWidget
from gi.repository import Gio, GLib

from . import desktopgrid as grid
from . import desktopmode, fs, launch, ops, settings, shortcuts, wayland
from .frames import Move
from .icons import art
from .itemview import DropTip, ItemView, drag_pixmap, drop_action, wrap_name
from .jobs import Clip, Jobs
from .settings import S
from .tab import Loader
from .theme import T
from .tip import Tip
from .thumbs import Thumbs, draw_entry
from .widgets import Check, FluentDialog, FluentMenu, Notches, message, rounded
from .window import ExplorerWindow
from .workarea import WorkAreas

CONFIG = os.path.join(settings.CONFIG_DIR, "desktop.json")
SIZES = [32, 48, 64, 96, 128, 192, 256]
LINE, MINE = 16, "application/x-win11-desktop-icons"
SPECIAL = {"thispc:": "This PC", "home": "User's Files", "network:": "Network", "trash:": "Recycle Bin", "control:": "Control Panel"}
TIPS = {"thispc:": "Shows the disk drives and hardware\nconnected to this computer.", "network:": "Provides access to the computers and\ndevices that are on your network.",
        "trash:": "Contains the files and folders that\nyou have deleted.", "control:": "Changes the settings of this\ncomputer."}


def special_icon(key):
    return "f_home" if key == "home" else "control" if key == "control:" else fs.loc_icon(key)


def cell_size(icon):
    return QSize(max(76, icon + 20), icon + 52)


# ------------------------------------------------------------------ settings
class Prefs:
    """How the desktop looks, and where every icon is, for each arrangement of displays."""

    def __init__(self):
        self.d = {"size": 48, "sort": "name", "desc": False, "auto": False, "align": True, "show": True, "special": ["trash:"], "places": {}}
        try:
            with open(CONFIG, encoding="utf-8") as f:
                self.d.update({k: v for k, v in json.load(f).items() if k in self.d})
        except (OSError, ValueError, AttributeError):
            pass
        if self.d["size"] not in SIZES:
            self.d["size"] = 48
        self.timer = QTimer(singleShot=True, interval=300)
        self.timer.timeout.connect(self.save)

    def __getitem__(self, key):
        return self.d[key]

    def __setitem__(self, key, value):
        self.d[key] = value
        self.timer.start()

    def places(self, layout):
        try:
            return {k: tuple(v) for k, v in self.d["places"].get(layout, {}).items() if len(v) == 3}
        except (TypeError, AttributeError):
            return {}

    def remember(self, layout, places):
        old = self.d["places"]
        old.pop(layout, None)
        old[layout] = {k: list(v) for k, v in places.items()}
        while len(old) > 12:
            old.pop(next(iter(old)))
        self.timer.start()

    def save(self):
        self.timer.stop()
        try:
            os.makedirs(settings.CONFIG_DIR, exist_ok=True)
            with open(CONFIG + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.d, f, indent=1)
            os.replace(CONFIG + ".tmp", CONFIG)
        except OSError:
            pass


# ------------------------------------------------------------------ launchers
def trusted(path):
    """The same rule as other desktops: marked as trusted, and allowed to run."""
    try:
        info = Gio.File.new_for_path(path).query_info("metadata::trusted,owner::uid", Gio.FileQueryInfoFlags.NONE, None)
        return info.get_attribute_string("metadata::trusted") == "true" and info.get_attribute_uint32("owner::uid") in (0, os.getuid()) and os.access(path, os.X_OK)
    except GLib.Error:
        return False


def trust(path):
    os.chmod(path, os.stat(path).st_mode | 0o100)
    Gio.File.new_for_path(path).set_attribute_string("metadata::trusted", "true", Gio.FileQueryInfoFlags.NONE, None)


def add_launcher(path, folder):
    """A shortcut to an app: a copy of its entry, so that it keeps its name and icon."""
    info = Gio.DesktopAppInfo.new_from_filename(path)
    with open(path, encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()
    # Started through the bus it would have to have the name of the original.
    text = "".join(line for line in text.splitlines(True) if not line.startswith("DBusActivatable"))
    name = shortcuts.safe_name(info.get_display_name(), "Shortcut")
    new = shortcuts.save(name + ".desktop", text.encode("utf-8", "surrogateescape"), folder)
    try:
        trust(new)
        stem = os.path.basename(new)[:-len(".desktop")]
        if stem != name:            # there is one of this name already
            rename_launcher(new, stem)
    except (OSError, GLib.Error, ops.OpError):
        pass        # it is there, but asks before it runs
    return new


def read_launcher(e):
    """Shows a trusted launcher as the program it starts; any other stays visibly a file."""
    if e.ext == "url" and not e.is_dir:
        e.extra["title"] = e.name[:-4]
    if e.ext != "desktop" or e.is_dir:
        return
    try:
        info = Gio.DesktopAppInfo.new_from_filename(e.path) if trusted(e.path) else None
    except TypeError:       # PyGObject raises this when the constructor returns nothing
        info = None
    if info:
        e.extra.update(launcher=True, title=info.get_display_name(), files=info.supports_files() or info.supports_uris())
        e.type, e.nkey = "Shortcut", fs.natural_key(e.extra["title"])
    else:
        e.extra.pop("theme_icon", None)


def rename_launcher(path, name):
    """A launcher shows the name inside the file."""
    kf = GLib.KeyFile()
    try:
        kf.load_from_file(path, GLib.KeyFileFlags.KEEP_COMMENTS | GLib.KeyFileFlags.KEEP_TRANSLATIONS)
        kf.set_string("Desktop Entry", "Name", name)
        keys = kf.get_keys("Desktop Entry")[0]
        for lang in GLib.get_language_names():
            if f"Name[{lang}]" in keys:
                kf.set_string("Desktop Entry", f"Name[{lang}]", name)
        was = trusted(path)
        kf.save_to_file(path)       # a new file: it has to be trusted again
        if was:
            trust(path)
    except GLib.Error as exc:
        raise ops.OpError(exc.message)
    except OSError as exc:
        raise ops.OpError(ops.explain(exc))


# ------------------------------------------------------------------ drawing
@lru_cache(maxsize=400)
def label_pixmap(lines, width, dpr):
    """White text with the soft shadow that keeps it readable on any wallpaper."""
    pad = 4
    size = QSize(width + 2 * pad, len(lines) * LINE + 2 * pad)

    def text(colour):
        img = QImage(size * dpr, QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setFont(T.font())
        p.setPen(colour)
        for n, line in enumerate(lines):
            p.drawText(QRect(pad, pad + n * LINE, width, LINE), Qt.AlignCenter, line)
        p.end()
        return img
    dark, out = text(QColor("#000000")), QPixmap(size * dpr)
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.transparent)
    p = QPainter(out)
    # Rings of ever fainter copies make a blur, a little below and to the right as on Windows.
    for spread, strength in ((2, .10), (1.4, .16), (.7, .22)):
        p.setOpacity(strength)
        for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1), (.7, .7), (-.7, .7), (.7, -.7), (-.7, -.7)):
            p.drawImage(QPointF(.6 + x * spread, .9 + y * spread), dark)
    p.setOpacity(.75)
    p.drawImage(QPointF(.6, 1), dark)
    p.setOpacity(1)
    p.drawImage(QPointF(0, 0), text(QColor("#FFFFFF")))
    p.end()
    return out


class RenameBox(QTextEdit):
    """The name being typed: centred below the icon and growing with the text."""

    def __init__(self, parent, text, stem, area, done):
        super().__init__(parent)
        self.area, self.done, self.over = area, done, False
        self.setFont(T.font())
        self.setAcceptRichText(False)
        self.setAttribute(Qt.WA_InputMethodEnabled)
        for bar in (self.setVerticalScrollBarPolicy, self.setHorizontalScrollBarPolicy):
            bar(Qt.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(2)
        self.setStyleSheet(f"QTextEdit {{ background: {T.css('content')}; color: {T.css('text')}; border: 1px solid {T.css('accent')}; border-radius: 2px; padding: 0;"
                           f" selection-background-color: {T.css('select')}; selection-color: white; }}")
        self.setPlainText(text)
        self.textChanged.connect(self._fit)
        self._centre()
        self._fit()
        c = self.textCursor()
        c.setPosition(0)
        c.setPosition(stem, QTextCursor.KeepAnchor)
        self.setTextCursor(c)

    def _centre(self):
        option = self.document().defaultTextOption()
        option.setAlignment(Qt.AlignHCenter)
        self.document().setDefaultTextOption(option)

    def _fit(self):
        doc = self.document()
        doc.setTextWidth(self.area.width() - 2)
        self.setGeometry(self.area.x(), self.area.y(), self.area.width(), int(doc.size().height()) + 3)

    def _end(self, step=0, ok=True):
        if not self.over:
            self.over = True
            self.done(self.toPlainText().replace("\n", " ") if ok else None, step)

    def event(self, e):
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self._end(1 if e.key() == Qt.Key_Tab else -1)
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._end()
        elif e.key() == Qt.Key_Escape:
            self._end(ok=False)
        elif e.text() == "/":
            Tip.show_text(self.mapToGlobal(QPoint(0, self.height())), "A file name can't contain a slash ( / ).", self)
        else:
            super().keyPressEvent(e)

    def insertFromMimeData(self, data):
        self.insertPlainText(data.text().replace("\n", " ").replace("/", "-"))

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() != Qt.PopupFocusReason:
            self._end()


# ------------------------------------------------------------------ one display
class Pane(QWidget):
    def __init__(self, desk, screen):
        super().__init__(None, Qt.FramelessWindowHint)
        self.desk, self.on, self.name = desk, screen, screen.name()
        for flag in (Qt.WA_X11NetWmWindowTypeDesktop, Qt.WA_TranslucentBackground, Qt.WA_ShowWithoutActivating, Qt.WA_NoSystemBackground):
            self.setAttribute(flag)
        # The taskbar extension goes by this name, see nativeWindows.js and dragOut.js.
        self.setWindowTitle(f"Desktop on {self.name}")
        self.setAccessibleName("Desktop")
        self.setAttribute(Qt.WA_AlwaysShowToolTips)     # also while a program has the focus
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.area = QRect(QPoint(0, 0), screen.geometry().size())
        self.hover = self.drop_on = self.press = self.press_at = None
        self.band = self.band_base = None
        self.pending_single = self.was_only = False
        self.notches = Notches()
        self.drop_tip = DropLabel(self) if wayland.native() else desk.drop_tip
        self.placed = None
        self.place()

    def place(self):
        g, now = self.on.geometry(), (self.on.geometry(), self.on.devicePixelRatio())
        self.setGeometry(g)
        if self.windowHandle() and now != self.placed:
            # In another scale the same size is another number of real pixels, which Qt does not notice.
            self.windowHandle().resize(g.size() + QSize(1, 1))
            self.windowHandle().setGeometry(g)
        self.placed = now
        self.area = self.desk.areas.of(self.on)

    def closeEvent(self, e):
        e.setAccepted(self.desk.leaving)      # Alt+F4 must not take the icons away

    # -- geometry
    @property
    def origin(self):
        return self.area.topLeft()

    def grid(self):
        s = self.desk.cell
        return self.name, max(1, self.area.width() // s.width()), max(1, self.area.height() // s.height())

    def cell_of(self, ident):
        at, s = self.desk.at.get(ident), self.desk.cell
        if not at or at[0] != self.name:
            return None
        return QRect(self.origin + QPoint(round(at[1] * s.width()), round(at[2] * s.height())), s)

    def plate(self, ident):
        """The highlighted part: the icon and all lines of the name below it."""
        c = self.cell_of(ident)
        return c and QRect(c.x() + 1, c.y() + 1, c.width() - 2, self.desk.prefs["size"] + 6 + LINE * len(self.desk.lines(ident)))

    def name_rect(self, ident):
        r, size = self.plate(ident), self.desk.prefs["size"]
        return QRect(r.x(), r.y() + size + 4, r.width(), r.height() - size - 4)

    def here(self):
        return [e for e in self.desk.flat if self.desk.at.get(e.id, ("",))[0] == self.name]

    def at_pos(self, pos):
        found = [e for e in self.here() if self.plate(e.id).contains(pos)]
        return next((e for e in found if e.id in self.desk.sel), found[0] if found else None)

    def place_at(self, pos):
        """The grid position under a point, in cells."""
        s = self.desk.cell
        return self.name, (pos.x() - self.origin.x()) / s.width(), (pos.y() - self.origin.y()) / s.height()

    def expect(self, pos):
        """What is made next goes here."""
        self.desk.spot = self.place_at(pos - QPoint(self.desk.cell.width() // 2, self.desk.cell.height() // 2))

    # -- painting
    def paintEvent(self, ev):
        p = QPainter(self)
        desk, dpr, area = self.desk, self.devicePixelRatioF(), ev.region()
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(ev.rect(), QColor(0, 0, 0, 1))      # all but invisible, and still ours to click
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        kbd, size = QApplication.instance().property("kbd"), desk.prefs["size"]
        for e in sorted(self.here(), key=lambda e: e.id in desk.sel):       # a full name covers what is below it
            r = self.plate(e.id)
            if not area.intersects(r.adjusted(-6, -6, 6, 6)):
                continue
            chosen, hot = e.id in desk.sel, e.id in (self.hover, self.drop_on)
            if chosen or hot:
                fill, line = (92, 110) if chosen and hot else (66, 84) if chosen else (34, 46)
                rounded(p, r, 4, QColor(200, 226, 255, fill), QColor(222, 238, 255, line))
            if e.id == desk.focus and kbd and self.hasFocus():
                rounded(p, r, 4, None, QColor(255, 255, 255, 210))
            faded = e.path in desk.cut_paths or e.hidden
            p.setOpacity(.5 if faded else 1)
            draw_entry(p, e, QRect(r.x() + (r.width() - size) // 2, r.y() + 2, size, size), dpr)
            if desk.editing != e.id:
                pm = label_pixmap(tuple(desk.lines(e.id)), r.width() - 2, dpr)
                p.drawPixmap(QPointF(r.x() + 1 - 4, r.y() + size + 4 - 4), pm)
            p.setOpacity(1)
        if self.band:
            rounded(p, self.band, 0, T.band_fill, T.band_border)

    # -- mouse
    def mousePressEvent(self, e):
        desk, mods = self.desk, e.modifiers()
        desk.last = self
        desk.rename_timer.stop()
        self.setFocus(Qt.MouseFocusReason)
        hit = self.at_pos(e.pos())
        if e.button() == Qt.RightButton:
            if hit and hit.id not in desk.sel:
                desk.pick(hit.id)
            elif not hit:
                desk.select(set())
            return
        if e.button() != Qt.LeftButton:
            return
        self.press_at, self.press, self.pending_single = e.pos(), hit.id if hit else None, False
        adding = bool(mods & (Qt.ControlModifier | Qt.ShiftModifier))
        if not hit:
            if not adding:
                desk.select(set())
            self.band_base = set(desk.sel)
        elif mods & Qt.ShiftModifier:
            desk.select((desk.sel if mods & Qt.ControlModifier else set()) | desk.between(desk.anchor, hit.id))
            desk.focus = hit.id
        elif mods & Qt.ControlModifier:
            desk.focus = desk.anchor = hit.id
            desk.select(desk.sel ^ {hit.id})
        elif hit.id in desk.sel:
            self.pending_single, self.was_only = True, desk.sel == {hit.id}
            desk.focus = hit.id
        else:
            desk.pick(hit.id)
        self.update()

    def mouseMoveEvent(self, e):
        if not e.buttons() & Qt.LeftButton:
            self._hover(self.at_pos(e.pos()))
            return
        if self.press_at is None or (not self.band and (e.pos() - self.press_at).manhattanLength() < QApplication.startDragDistance()):
            return
        if self.press:
            self.pending_single = False
            at, self.press_at, self.press = self.press_at, None, None
            self.start_drag(at)
            return
        old = self.band
        self.band = QRect(self.press_at, e.pos()).normalized().intersected(self.rect())
        hit = {x.id for x in self.here() if self.plate(x.id).intersects(self.band)}
        self.desk.select(self.band_base ^ hit if e.modifiers() & Qt.ControlModifier else self.band_base | hit)
        self.update((old | self.band if old else self.band).adjusted(-2, -2, 2, 2))

    def _hover(self, hit):
        ident = hit.id if hit else None
        if ident != self.hover:
            for i in (self.hover, ident):
                self.repaint_item(i)
            self.hover = ident
            self.setCursor(Qt.PointingHandCursor if hit and S["single_click"] else Qt.ArrowCursor)

    def repaint_item(self, ident):
        r = self.plate(ident) if ident else None
        if r:
            self.update(r.adjusted(-6, -6, 6, 6))

    def mouseReleaseEvent(self, e):
        desk = self.desk
        if e.button() == Qt.RightButton:
            desk.open_menu(self, e.pos(), self.at_pos(e.pos()))
            return
        if e.button() != Qt.LeftButton:
            return
        if self.band:
            r, self.band = self.band, None
            self.update(r.adjusted(-2, -2, 2, 2))
        elif self.press:
            hit = self.at_pos(e.pos())
            if hit and hit.id == self.press:
                if S["single_click"] and not e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
                    desk.activate([hit])
                elif self.pending_single:
                    desk.pick(hit.id)
                    if self.was_only and self.name_rect(hit.id).contains(e.pos()):
                        desk.rename_timer.start()
        self.press = self.press_at = None

    def mouseDoubleClickEvent(self, e):
        self.desk.rename_timer.stop()
        hit = self.at_pos(e.pos())
        self.press = None
        if e.button() == Qt.LeftButton and hit and not S["single_click"]:
            self.desk.activate([hit])

    def leaveEvent(self, _):
        self._hover(None)

    def wheelEvent(self, e):
        n = self.notches(e) if e.modifiers() & Qt.ControlModifier else 0
        if n:
            i = SIZES.index(self.desk.prefs["size"]) + n
            if 0 <= i < len(SIZES):
                self.desk.resize_icons(SIZES[i])
        e.accept()

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            hit = self.at_pos(e.pos())
            if hit:
                Tip.show_text(e.globalPos(), self.desk.tip(hit), self, self.plate(hit.id))
            else:
                Tip.hide_text()
            return True
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            e.accept()
            return True
        return super().event(e)

    def focusInEvent(self, _):
        self.desk.last = self
        self.update()

    def focusOutEvent(self, _):
        self.update()

    def keyPressEvent(self, e):
        self.desk.key(self, e)

    # -- drag and drop
    def start_drag(self, pos):
        desk = self.desk
        items = desk.selected()
        if not items:
            return
        paths = [e.path for e in items if e.kind == "file"]
        data = QMimeData()
        data.setData(MINE, b"1")
        if paths:
            data.setUrls(fs.to_urls(paths))
        desk.dragging = (self.mapToGlobal(pos), desk.spots(self, items))
        drag = QDrag(self)
        first = next((e for e in items if e.id == desk.focus), items[0])
        drag.setPixmap(drag_pixmap([first] + [e for e in items if e is not first], self.devicePixelRatioF()))
        drag.setHotSpot(QPoint(55, 90))
        drag.setMimeData(data)
        self._hover(None)
        drag.exec_(Qt.CopyAction | Qt.MoveAction | Qt.LinkAction, Qt.MoveAction)
        desk.dragging = None
        self.drag_done()

    def drag_done(self):
        self.repaint_item(self.drop_on)
        self.drop_on = None
        self.drop_tip.hide()

    def _target(self, e):
        """(action, folder or launcher, its name). The action is None for merely moving icons, False when nothing can happen."""
        urls = fs.from_urls(e.mimeData().urls())
        own = e.mimeData().hasFormat(MINE) and self.desk.dragging
        hit = self.at_pos(e.pos())
        moving = {i for i, _ in self.desk.dragging[1]} if own else set()
        on = None
        if hit and hit.id not in moving and urls:
            if hit.extra.get("launcher"):
                return (Qt.CopyAction, hit, hit.extra["title"], urls) if hit.extra["files"] else (False, None, "", urls)
            if hit.path == "trash:" or hit.is_dir and fs.is_path(hit.path) and hit.path not in urls:
                on = hit
        if on:
            action = drop_action(urls, on.path, e.keyboardModifiers())
            return action, on, self.desk.title(on), urls
        if own:
            action = drop_action(urls, self.desk.loc, e.keyboardModifiers()) if urls else Qt.MoveAction
            if action == Qt.MoveAction:
                return None, None, "", urls
            return action, None, "Desktop", urls
        if not urls:
            what = shortcuts.offers(e.mimeData())
            if not what or hit and (hit.path == "trash:" or hit.extra.get("launcher")):
                return False, None, "", urls
            on = hit if hit and hit.is_dir and fs.is_path(hit.path) else None
            wanted = Qt.CopyAction if what == "picture" else Qt.LinkAction
            return wanted, on, self.desk.title(on) if on else "Desktop", urls
        if not e.keyboardModifiers() and all(map(shortcuts.is_app, urls)):
            return Qt.LinkAction, None, "Desktop", urls         # an app from a dock or menu is not to be moved out of it
        return drop_action(urls, self.desk.loc, e.keyboardModifiers()), None, "Desktop", urls

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(MINE) or shortcuts.offers(e.mimeData()):
            e.accept()

    def dragMoveEvent(self, e):
        action, on, name, _ = self._target(e)
        ident = on.id if on else None
        if ident != self.drop_on:
            for i in (ident, self.drop_on):
                self.repaint_item(i)
            self.drop_on = ident
        if action is False:
            e.ignore()
        else:
            e.setDropAction(self._allowed(e, action or Qt.MoveAction))
            e.accept()
        if action:
            verb = "Open with " if on and on.extra.get("launcher") else ""
            self.drop_tip.tell(action, name, self.mapToGlobal(e.pos()), verb)
        else:
            self.drop_tip.hide()

    @staticmethod
    def _allowed(e, action):
        """Browsers do not allow all of them, and take another one for a refusal."""
        return next((a for a in (action, Qt.CopyAction, Qt.LinkAction, Qt.MoveAction) if e.possibleActions() & a), action)

    def dragLeaveEvent(self, _):
        self.drag_done()

    def dropEvent(self, e):
        action, on, _, urls = self._target(e)
        desk, pos = self.desk, e.pos()
        if action is None:
            start, spots = desk.dragging
            delta = self.mapToGlobal(pos) - start
            desk.move_icons([(i, self.place_at(self.mapFromGlobal(p + delta))) for i, p in spots])
            e.setDropAction(Qt.MoveAction)
            e.accept()
        elif action is not False:
            e.setDropAction(self._allowed(e, Qt.CopyAction))        # we do the work; the source must not delete anything itself
            e.accept()
            if on is None:
                self.expect(pos)
            if not urls:
                desk.take(shortcuts.fetch(e.mimeData()), on.path if on else desk.loc)
                return self.drag_done()
            QTimer.singleShot(0, lambda: desk.launch_with(on, urls) if on and on.extra.get("launcher") else desk._dropped(urls, on.path if on else desk.loc, action))
        self.drag_done()


class DropLabel(DropTip):
    def tell(self, action, name, pos, verb=""):
        super().tell(action, name, pos)
        if verb:
            self.parts = ("open", verb + name)
            self.resize(QFontMetrics(T.font()).horizontalAdvance(self.parts[1]) + 38, 26)


# ------------------------------------------------------------------ the desktop itself
class Desk(QWidget):
    """What is on the desktop and what can be done with it. Never shown itself: dialogs belong to it.

    It stands in for an Explorer window with one tab, so that the file commands and menus are the same code.
    """
    has_tabs = False
    for _name in ("cut", "copy", "copy_path", "paste", "paste_links", "transfer", "_created", "_dropped", "new_item", "new_shortcut", "rename",
                  "delete", "recycle", "_delete_forever", "empty_bin", "share", "compress", "extract", "set_background", "properties", "pin", "favorite",
                  "selected_paths", "open_terminal", "_new_menu", "_undo_items", "_open_with_menu", "_open_in"):
        locals()[_name] = getattr(ExplorerWindow, _name)
    del _name

    def __init__(self):
        super().__init__(None, Qt.Tool)
        self.prefs, self.areas = Prefs(), WorkAreas(self)
        self.icon_dialog = None
        self.loc = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or os.path.join(fs.HOME, "Desktop")
        if os.path.realpath(self.loc) == os.path.realpath(fs.HOME):
            self.loc = os.path.join(fs.HOME, "Desktop")
        # The parts of a window and a tab that the shared commands ask for.
        self.tab = self.view = self
        self.tabs, self.at_tab = [self], 0
        self.select_next, self.rename_next = [], False
        self.panes, self.last, self.leaving = [], None, False
        self.entries, self.flat, self.index = [], [], {}
        self.sel, self.focus, self.anchor, self.editing, self.editor = set(), None, None, None, None
        self.at, self.chosen, self.layout_key, self.spot = {}, {}, "", None
        self.cut_paths, self.clip_ready, self.dragging = set(), False, None
        self.token, self.pool = 0, QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.drop_tip = DropLabel()
        self.typed, self.typed_timer = "", QTimer(self, singleShot=True, interval=900)
        self.typed_timer.timeout.connect(lambda: setattr(self, "typed", ""))
        self.rename_timer = QTimer(self, singleShot=True, interval=QApplication.doubleClickInterval() + 80)
        self.rename_timer.timeout.connect(self.begin_rename)
        self.later = QTimer(self, singleShot=True)
        self.later.timeout.connect(self.refresh)
        self.settle = QTimer(self, singleShot=True, interval=60)
        self.settle.timeout.connect(self.sync_screens)
        self.repaint_soon = QTimer(self, singleShot=True, interval=30)
        self.repaint_soon.timeout.connect(self.repaint_all)

        app = QGuiApplication.instance()
        for sig in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged, self.areas.changed):
            sig.connect(lambda *_: self.settle.start())
        app.screenAdded.connect(self._listen)
        for s in app.screens():
            self._listen(s)
        T.changed.connect(self._restyle)
        S.changed.connect(self._setting)
        Clip.changed.connect(self._clip)
        Jobs.finished.connect(lambda _: self.refresh_soon(60))
        Thumbs.ready.connect(self.repaint_soon.start)
        fs.Drives.changed.connect(self._watch_bins)
        self.watchers, self.bins = [], []
        self._watch()
        self._watch_bins()
        self._clip()
        self.sync_screens(first=True)
        self.refresh()

    # -- displays
    def retire(self):
        self.leaving = True
        for p in self.panes:
            p.hide()
            Jobs.rehome(p, None)

    def signing_out(self, manager):
        """The session is about to end. The icons stay until it does; only a copy under way is worth asking about."""
        manager.setRestartHint(manager.RestartNever)        # the login starts us
        if Jobs.active and manager.allowsInteraction():
            stop = message(self.panes[0] if self.panes else None, "File Explorer", "File operations are still in progress.", "warning",
                           (("Keep working", False, True), ("Sign out anyway", True, False)), "If you sign out now, the remaining items won't be processed.")
            manager.release()
            if not stop:
                manager.cancel()

    def _listen(self, screen):
        screen.geometryChanged.connect(lambda _: self.settle.start())
        screen.availableGeometryChanged.connect(lambda _: self.settle.start())
        screen.logicalDotsPerInchChanged.connect(lambda _: self.settle.start())

    def sync_screens(self, first=False):
        if self.leaving:
            return
        main = wayland.main_screen()
        screens = sorted((s for s in QGuiApplication.screens() if not s.geometry().isEmpty()), key=lambda s: s is not main)
        if not screens:
            return
        kept = {p.on: p for p in self.panes}
        for s, p in kept.items():
            if s not in screens:
                self.end_edit()
                p.hide()
                p.deleteLater()
        before = self.panes[0].name if self.panes else None
        self.panes = [kept.get(s) or Pane(self, s) for s in screens]
        if self.last not in self.panes:
            self.last = self.panes[0]
        for p in self.panes:
            p.place()
        g = self.panes[0].on.geometry()
        self.setGeometry(g)
        parts = [f"{p.name} {p.on.geometry().width()}x{p.on.geometry().height()}" for p in self.panes]
        key, now = "; ".join(parts), self.panes[0].name
        if key != self.layout_key:
            known = self.prefs.places(key)
            if not known and before != now:
                # The icons go with the main display: as they were when it was the only one, or else as they are now.
                known = self.prefs.places(parts[0]) or {k: (now if on == before else on, *cell) for k, (on, *cell) in self.chosen.items()}
                if known:
                    self.prefs.remember(key, known)
            # A new arrangement starts from the current one; what no longer fits finds another cell.
            self.chosen = known or dict(self.chosen)
            self.layout_key = key
        self.arrange()
        for p in self.panes:
            if not p.isVisible() and not first:
                p.show()

    def appear(self):
        """Everything is in its place already when the icons fade in."""
        self.fades = []
        for p in self.panes:
            if wayland.native():        # which knows no such thing for a window
                p.show()
                continue
            p.setWindowOpacity(0)
            p.show()
            a = Move(p, "windowOpacity", self)
            a.setDuration(260)
            a.setStartValue(0.0)
            a.setEndValue(1.0)
            a.setEasingCurve(QEasingCurve.OutCubic)
            a.start()
            self.fades.append(a)

    # -- contents
    def _watch(self):
        try:
            os.makedirs(self.loc, exist_ok=True)
        except OSError:
            pass
        for path, folder, then in ((self.loc, True, self._changed), (settings.CONFIG, False, lambda *_: S.refresh())):
            try:
                f = Gio.File.new_for_path(path)
                m = f.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None) if folder else f.monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
                m.connect("changed", then)
                self.watchers.append(m)
            except GLib.Error:
                pass

    def _watch_bins(self):
        for m in self.bins:
            m.cancel()
        self.bins = []
        for n, (folder, _) in enumerate(fs.trash_dirs()):
            path = os.path.join(folder, "files")
            try:
                if n == 0:
                    os.makedirs(path, mode=0o700, exist_ok=True)        # a folder that is not there could only be polled
                m = Gio.File.new_for_path(path).monitor_directory(Gio.FileMonitorFlags.NONE, None)
                m.connect("changed", lambda *_: self.refresh_soon(120))
                self.bins.append(m)
            except (OSError, GLib.Error):
                pass
        self.refresh_soon(60)

    def _changed(self, _m, f, other, event):
        if event == Gio.FileMonitorEvent.RENAMED and other:
            self._keep_place({f.get_path(): other.get_path()})
        self.refresh_soon()

    def refresh_soon(self, ms=150):
        if not self.later.isActive():
            self.later.start(ms)

    def refresh(self):
        self.later.stop()
        self.token += 1
        job = self.job = Loader(self.token, self.loc, S["show_hidden"], self)
        job.s.done.connect(self._loaded)
        self.pool.start(job)

    def reload(self):
        """Refresh from the menu or F5: the icons blink, so that one sees something happened."""
        fs.Drives._entries = None
        shown, self.flat = self.flat, []
        self.repaint_all()
        QTimer.singleShot(60, lambda: (setattr(self, "flat", self.flat or shown), self.refresh()))

    def _loaded(self, token, entries, error):
        if token != self.token:
            return
        for e in entries:
            read_launcher(e)
        self.entries = [] if error else entries
        self.show_items()

    def specials(self):
        out = []
        for key in SPECIAL:
            if key in self.prefs["special"]:
                path = fs.HOME if key == "home" else key
                e = fs.Entry(os.path.basename(fs.HOME) or "Home" if key == "home" else SPECIAL[key], path, "special")
                e.is_dir, e.icon, e.type = True, special_icon(key), "System Folder"
                out.append(e)
        return out

    def ordered(self, key="name", desc=False):
        return self.specials() + fs.sort_entries([e for e in self.entries if S["show_hidden"] or not e.hidden], key, desc)

    def show_items(self):
        self.flat = self.ordered(self.prefs["sort"], self.prefs["desc"]) if self.prefs["show"] else []
        self.index = {e.id: i for i, e in enumerate(self.flat)}
        fresh = [p for p in self.select_next if p in self.index]
        if self.spot and fresh:
            self._put_new(fresh)
        self.sel &= set(self.index)
        self.arrange()
        if fresh:
            self.focus = self.anchor = fresh[0]
            self.sel = set(fresh)
            if self.rename_next:
                QTimer.singleShot(0, self.begin_rename)
            self.select_next, self.rename_next = [], False
        self.repaint_all()

    def _put_new(self, idents):
        """New items go where the menu was opened or where they were dropped."""
        spot, self.spot = self.spot, None
        self.move_icons([(i, (spot[0], spot[1] + n * .001, spot[2])) for n, i in enumerate(idents)], quiet=True)

    # -- places
    @property
    def cell(self):
        return cell_size(self.prefs["size"])

    def grids(self):
        return [p.grid() for p in self.panes]

    def arrange(self):
        """Work out where everything is. Only places the user or a first showing decided are written down."""
        if not self.panes:
            return
        idents = [e.id for e in self.flat]
        self.at = grid.arrange(idents, self.chosen, self.grids(), self.prefs["auto"], self.prefs["align"])
        new = {i: p for i, p in self.at.items() if i not in self.chosen}
        if self.entries or new:
            gone = [i for i in self.chosen if i not in self.at and fs.is_path(i) and not os.path.lexists(i)]
            for i in gone:
                del self.chosen[i]
            self.chosen.update(new)
            if new or gone:
                self.prefs.remember(self.layout_key, self.chosen)
        self.repaint_all()

    def decide(self, places):
        self.chosen.update(places)
        self.prefs.remember(self.layout_key, self.chosen)

    def move_icons(self, wanted, quiet=False):
        """[(id, place in cells)] from dragging; each finds the closest cell that is free."""
        moving = {i for i, _ in wanted}
        grids = {g[0]: g for g in self.grids()}
        self.decide({i: p for i, p in self.at.items() if i not in moving})
        taken = {grid.whole(p) for i, p in self.at.items() if i not in moving}
        for i, (name, c, r) in wanted:
            _, cols, rows = grids[name]
            if self.prefs["auto"]:
                # Half a step up puts it before the icon it was dropped on.
                self.chosen[i] = (name, round(max(0, min(cols - 1, c))), r - .01)
                continue
            place = (name, max(0, min(cols - 1, c)), max(0, min(rows - 1, r)))
            if self.prefs["align"]:
                place = grid.nearest_free(place, taken, self.grids())
                taken.add(place)
            self.chosen[i] = place
        if self.prefs["auto"]:
            self.chosen.update(grid.arrange([e.id for e in self.flat], self.chosen, self.grids(), True))
        self.prefs.remember(self.layout_key, self.chosen)
        if not quiet:
            self.arrange()

    def spots(self, pane, items):
        """[(id, corner on the screen)] of icons about to be dragged."""
        out = []
        for e in items:
            p = next(p for p in self.panes if p.name == self.at[e.id][0])
            out.append((e.id, p.mapToGlobal(p.cell_of(e.id).topLeft())))
        return out

    def sort(self, key):
        """Sorting arranges the icons once; clicking the same again turns it around, as on Windows."""
        self.prefs["desc"] = not self.prefs["desc"] if key == self.prefs["sort"] and self.sorted_now else key in ("mtime", "size")
        self.prefs["sort"] = key
        self.flat = self.ordered(key, self.prefs["desc"])
        self.index = {e.id: i for i, e in enumerate(self.flat)}
        self.decide(grid.arrange([e.id for e in self.flat], {}, self.grids()))
        self.sorted_now = True
        self.arrange()
    sorted_now = False

    def resize_icons(self, size):
        self.end_edit()
        self.prefs["size"] = size
        self.arrange()

    def toggle(self, key):
        self.prefs[key] = not self.prefs[key]
        if key == "show":
            self.select(set())
            self.show_items()
            return
        self.arrange()
        if key == "auto" or self.prefs["align"]:
            self.decide(self.at)

    # -- appearance
    def title(self, e):
        return e.extra.get("title") or e.label(S["show_ext"])

    def lines(self, ident):
        """The name in two lines, and all of it once selected."""
        name, full = self.title(self.flat[self.index[ident]]), ident in self.sel and self.editing != ident
        most = 2
        if full:        # as far as the display reaches
            pane = next((p for p in self.panes if p.name == self.at[ident][0]), None)
            most = max(2, min(9, (pane.area.bottom() - pane.cell_of(ident).y() - self.prefs["size"] - 7) // LINE)) if pane else 9
        return wrap_name(name, self.cell.width() - 6, most, 12)

    def tip(self, e):
        if e.kind == "special":
            return TIPS.get(e.path, e.name)
        return self.title(e) if e.extra.get("launcher") else ItemView._tip(None, e)

    def repaint_all(self):
        for p in self.panes:
            p.update()

    def _restyle(self):
        wrap_name.cache_clear()
        label_pixmap.cache_clear()
        self.repaint_all()

    def _setting(self, key):
        if key == "theme":
            T.set_mode(S["theme"])
        elif key == "show_hidden":
            self.refresh()
        elif key == "show_ext":
            self.repaint_all()

    def _clip(self):
        paths, cut = Clip.get()
        self.clip_ready, self.cut_paths = bool(paths), set(paths) if cut else set()
        self.repaint_all()

    # -- selection and keyboard
    def selected(self):
        return [e for e in self.flat if e.id in self.sel]

    def select(self, idents):
        if idents != self.sel:
            self.sel, old = idents, self.sel
            for p in self.panes:
                for i in old ^ idents:
                    if i in self.index:
                        # The full name may have reached further down.
                        r = p.cell_of(i)
                        if r:
                            p.update(r.adjusted(-6, -6, 6, 9 * LINE))

    def pick(self, ident):
        self.focus = self.anchor = ident
        self.select({ident} if ident else set())
        self.repaint_soon.start()

    def select_only(self, i):
        self.pick(self.flat[i].id)

    def select_all(self):
        self.select(set(self.index))

    def between(self, a, b):
        """Everything in the rectangle spanned by two icons, as Shift does on Windows' desktop."""
        if a not in self.at or self.at[a][0] != self.at[b][0]:
            return {b}
        (name, c1, r1), (_, c2, r2) = self.at[a], self.at[b]
        return {i for i, (n, c, r) in self.at.items() if n == name and min(c1, c2) <= c <= max(c1, c2) and min(r1, r2) <= r <= max(r1, r2)}

    def go(self, ident, mods):
        if ident is None:
            return
        self.focus = ident
        if mods & Qt.ShiftModifier:
            self.anchor = self.anchor if self.anchor in self.index else ident
            self.select(self.between(self.anchor, ident))
        elif not mods & Qt.ControlModifier:
            self.pick(ident)
        self.repaint_all()

    def key(self, pane, e):
        self.spot = None        # only a menu or a drop says where new items belong
        key, mods = e.key(), e.modifiers() & ~Qt.KeypadModifier
        ctrl, shift, alt = bool(mods & Qt.ControlModifier), bool(mods & Qt.ShiftModifier), bool(mods & Qt.AltModifier)
        arrows = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        here = {i: self.at[i] for i in (x.id for x in pane.here())}
        plain = {Qt.Key_F2: self.rename, Qt.Key_F5: self.reload, Qt.Key_Delete: self.delete, Qt.Key_Escape: lambda: self.select(set())}
        with_ctrl = {Qt.Key_A: self.select_all, Qt.Key_C: self.copy, Qt.Key_X: self.cut, Qt.Key_V: self.paste, Qt.Key_Z: lambda: Jobs.undo(self), Qt.Key_Y: lambda: Jobs.undo(self, True),
                     Qt.Key_D: self.delete, Qt.Key_R: self.reload}
        chord = {Qt.Key_N: lambda: self.new_item("New folder", True), Qt.Key_C: self.copy_path}
        # Shift changes what the number keys send, so those are told apart by their place.
        size = {11: 96, 12: 48, 13: 32}.get(e.nativeScanCode()) if ctrl and shift else None
        if size:
            self.resize_icons(size)
        elif key in arrows and not alt and here:
            self.go(grid.neighbour(here, self.focus, *arrows[key]), mods)
        elif key in (Qt.Key_Home, Qt.Key_End) and here:
            line = sorted(here, key=lambda i: here[i][1:])
            self.go(line[0 if key == Qt.Key_Home else -1], mods)
        elif key in (Qt.Key_Return, Qt.Key_Enter) and self.sel:
            self.properties() if alt else self.activate(self.selected())
        elif key == Qt.Key_Delete and shift:
            self.delete(True)
        elif key == Qt.Key_Menu or key == Qt.Key_F10 and shift:
            e2 = self.flat[self.index[self.focus]] if self.sel and self.focus in here else None
            self.open_menu(pane, pane.name_rect(e2.id).bottomLeft() if e2 else pane.origin + QPoint(40, 40), e2)
        elif key == Qt.Key_Space and ctrl and self.focus in here:
            self.select(self.sel ^ {self.focus})
        elif ctrl and shift and key in chord:
            chord[key]()
        elif ctrl and not shift and not alt and key in with_ctrl:
            with_ctrl[key]()
        elif not (ctrl or shift or alt) and key in plain:
            plain[key]()
        elif e.text() and e.text().isprintable() and not mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            self._type_ahead(e.text(), here)
        else:
            e.ignore()

    def _type_ahead(self, ch, here):
        self.typed_timer.start()
        again = self.typed == ch
        self.typed = ch if again else self.typed + ch
        line = sorted(here, key=lambda i: here[i][1:])
        base = line.index(self.focus) if self.focus in line else -1
        base += len(self.typed) == 1
        for k in range(len(line)):
            i = line[(base + k) % len(line)]
            if self.title(self.flat[self.index[i]]).casefold().startswith(self.typed.casefold()):
                return self.go(i, Qt.NoModifier)

    # -- names
    def begin_rename(self):
        items = [e for e in self.selected() if e.kind == "file"]
        if not items or self.editor:
            return
        e = next((x for x in items if x.id == self.focus), items[0])
        pane = next(p for p in self.panes if p.name == self.at[e.id][0])
        self.editing = e.id
        r = pane.cell_of(e.id)
        area = QRect(r.x() + 1, r.y() + self.prefs["size"] + 4, r.width() - 2, LINE)
        text = self.title(e) if e.extra.get("launcher") else e.name
        stem = len(text) if e.is_dir or not e.ext or e.extra.get("launcher") else len(text) - len(e.ext) - 1
        Tip.hide_text()
        self.editor = RenameBox(pane, text, stem, area, lambda t, step: self._end_rename(e, t, step))
        self.editor.show()
        pane.activateWindow()
        self.editor.setFocus()
        pane.update()

    def end_edit(self):
        if self.editor:
            self.editor._end(ok=False)

    def _end_rename(self, e, text, step):
        ed, self.editor, self.editing = self.editor, None, None
        pane = ed.parentWidget()
        ed.hide()
        ed.deleteLater()
        if pane.isActiveWindow():
            pane.setFocus()
        self.repaint_all()
        if text is not None:
            self._renamed(e, text, step)

    def _renamed(self, e, text, step):
        if not e.extra.get("launcher"):
            return ExplorerWindow._renamed(self, e, text, step)
        try:
            if text.strip() and text.strip() != self.title(e):
                rename_launcher(e.path, text.strip())
                self.refresh()
        except ops.OpError as exc:
            message(self, "Rename Shortcut", str(exc), "error")

    def _keep_place(self, names):
        for old, new in names.items():
            if old in self.chosen:
                self.chosen[new] = self.chosen.pop(old)
                self.prefs.remember(self.layout_key, self.chosen)

    def _follow_renames(self, names):
        self._keep_place(names)
        ExplorerWindow._follow_renames(names)

    # -- shortcuts
    def make_links(self, paths, dest):
        # Any other entry of an app stays what it is, a file that asks before it runs.
        apps = [p for p in paths if p.endswith(".desktop") and (shortcuts.is_app(p) or trusted(p))]
        made = []
        try:
            for p in apps:
                made.append(add_launcher(p, dest))
        except (OSError, TypeError, GLib.Error) as exc:
            message(self, "Create Shortcut", ops.explain(exc), "error")
        self._created(made, "Create Shortcut")
        rest = [p for p in paths if p not in apps]
        if rest:
            ExplorerWindow.make_links(self, rest, dest)

    def take(self, found, dest):
        """A link or a picture from a browser."""
        if not found:
            return
        try:
            self._created([shortcuts.save(*found, dest)], "New")
        except OSError as exc:
            message(self, "Desktop", ops.explain(exc), "error")

    def drop_from_start(self, display, x, y, uris):
        """Dragged out of Start, which tells where on a display it was dropped, from 0 to 1."""
        pane = next((p for p in self.panes if p.name == display), None)
        paths = [p for p in fs.from_urls(map(QUrl, uris)) if os.path.lexists(p)]
        if not pane or not paths:
            return False
        pos = QPoint(int(x * pane.width()), int(y * pane.height()))
        hit = pane.at_pos(pos)
        folder = hit.path if hit and hit.is_dir and fs.is_path(hit.path) else None
        if not folder:
            pane.expect(pos)
        QTimer.singleShot(0, lambda: self.make_links(paths, folder or self.loc))
        return True

    # -- opening
    def explorer(self, *args):
        launch.spawn([sys.executable, desktopmode.LAUNCHER, *args], fs.HOME)

    def new_window(self, path):
        self.explorer(path)

    add_tab = new_window

    def activate(self, items):
        if len(items) > 15 and not message(self, "File Explorer", f"Are you sure you want to open {len(items)} items?", "warning", (("Open", True, True), ("Cancel", False, False))):
            return
        for e in items:
            if e.path == "control:":
                self.settings_page("home", "")
            elif e.is_dir:
                self.explorer(e.path)
            else:
                self.open_file(e.path)

    def open_file(self, path):
        entry = self.flat[self.index[path]] if path in self.index else None
        if path.endswith(".desktop") and os.path.isfile(path):
            if not (entry and entry.extra.get("launcher")):
                answer = message(self, "Open File", "Do you want to run this file?", "warning", (("Run", "run", True), ("Always allow", "always", False), ("Cancel", "", False)),
                                 f"Name: {os.path.basename(path)}\nLocation: {self.loc}\n\nOnly run programs you trust.")
                if not answer:
                    return
                if answer == "always":
                    try:
                        trust(path)
                        self.refresh()
                    except (OSError, GLib.Error):
                        pass
            try:
                launch.run_program(path)
            except (OSError, TypeError, GLib.Error) as exc:
                message(self, os.path.basename(path), getattr(exc, "message", None) or str(exc), "error")
            return
        ExplorerWindow.open_file(self, path)

    def launch_with(self, entry, paths):
        try:
            launch.open_with(Gio.DesktopAppInfo.new_from_filename(entry.path), paths)
        except (TypeError, GLib.Error) as exc:
            message(self, self.title(entry), str(exc), "error")

    def settings_page(self, page, panel):
        """Settings from this project when it is there, else the one of GNOME."""
        beside = os.path.join(os.path.dirname(os.path.dirname(desktopmode.LAUNCHER)), "settings", "settings")
        ours = shutil.which("win11-settings") or next((p for p in (os.path.expanduser("~/.local/bin/win11-settings"), beside) if os.access(p, os.X_OK) and os.path.isfile(p)), None)
        cmd = [ours, page] if ours else ["gnome-control-center"] + [panel] * bool(panel)
        try:
            launch.spawn(cmd, fs.HOME)
        except OSError:
            message(self, "Settings", "No settings app was found on this PC.", "error")

    # -- menus
    def open_menu(self, pane, pos, entry):
        self.last = pane
        self.setGeometry(pane.on.geometry())        # dialogs open on the display being used
        self.spot = None if entry else (pane.place_at(pos - QPoint(self.cell.width() // 2, self.cell.height() // 2)))
        items = self.selected()
        m = self.item_menu(items) if entry and items else self.blank_menu()
        m.aboutToHide.connect(lambda: QTimer.singleShot(5000, m.deleteLater))
        m.open_at(pane.mapToGlobal(pos))
        self.menu = m

    def item_menu(self, items):
        one = items[0] if len(items) == 1 else None
        if any(e.kind == "special" for e in items):
            m = FluentMenu(self)
            m.item("Open", lambda: self.activate(items), "open", "Enter")
            if one and one.path == "trash:":
                m.item("Empty Recycle Bin", self.empty_bin, "empty_bin", enabled=fs.trash_has_items())
            m.addSeparator()
            if one and one.path == fs.HOME:
                m.item("Open in Terminal", lambda: self.open_terminal(fs.HOME), "terminal")
                m.item("Properties", lambda: self.properties([fs.make_entry(fs.HOME)]), "wrench", "Alt+Enter")
            elif one and one.path == "thispc:":
                m.item("Properties", lambda: self.settings_page("about", "info-overview"), "wrench")
            m.item("Desktop icon settings", self.icon_settings, "gear")
            return m
        m = ExplorerWindow._item_menu(self, items)
        where = one and self._behind(one)
        if where:
            a = m.item("Open file location", lambda: self.explorer("--select", "--", where), "folder")
            after = next((x for x in m.actions() if x.text() == "Copy as path"), None)
            m.removeAction(a)
            m.insertAction(after, a)
        if one and one.extra.get("launcher"):
            for a in m.actions():
                if a.text() in ("Open with", "Add to Favorites", "Remove from Favorites"):
                    a.setVisible(False)
        return m

    @staticmethod
    def _behind(e):
        """What a shortcut leads to."""
        if e.is_link and not e.extra.get("broken"):
            return os.path.realpath(e.path)
        if e.extra.get("launcher"):
            info = Gio.DesktopAppInfo.new_from_filename(e.path)
            return shutil.which(info.get_executable() or "")
        return None

    def blank_menu(self):
        m, prefs = FluentMenu(self), self.prefs
        v = m.sub("View", "view")
        for size, text, icon, key in ((96, "Large icons", "v_large", 2), (48, "Medium icons", "v_medium", 3), (32, "Small icons", "v_small", 4)):
            v.item(text, lambda s=size: self.resize_icons(s), icon, f"Ctrl+Shift+{key}", mark="bullet", checked=prefs["size"] == size)
        v.addSeparator()
        v.item("Auto arrange icons", lambda: self.toggle("auto"), mark="check", checked=prefs["auto"])
        v.item("Align icons to grid", lambda: self.toggle("align"), mark="check", checked=prefs["align"])
        v.addSeparator()
        v.item("Show desktop icons", lambda: self.toggle("show"), mark="check", checked=prefs["show"])
        s = m.sub("Sort by", "sort", prefs["show"])
        for key, text in (("name", "Name"), ("size", "Size"), ("type", "Item type"), ("mtime", "Date modified")):
            s.item(text, lambda k=key: self.sort(k))
        m.item("Refresh", self.reload, "refresh", "F5")
        m.addSeparator()
        m.item("Paste", self.paste, "paste", "Ctrl+V", self.clip_ready)
        m.item("Paste shortcut", self.paste_links, "shortcut", enabled=self.clip_ready)
        if ops.Undo.undo or ops.Undo.redo:
            self._undo_items(m)
        m.addSeparator()
        self._new_menu(m.sub("New", "new", os.access(self.loc, os.W_OK)))
        m.addSeparator()
        m.item("Display settings", lambda: self.settings_page("display", "display"), "display")
        m.item("Personalize", lambda: self.settings_page("personalization", "background"), "personalize")
        m.addSeparator()
        m.item("Open in Terminal", self.open_terminal, "terminal")
        return m

    def icon_settings(self):
        if self.icon_dialog:
            self.icon_dialog.raise_()
            self.icon_dialog.activateWindow()
            return
        d = self.icon_dialog = FluentDialog("Desktop Icon Settings", self, art("thispc", 16), width=400)
        d.finished.connect(lambda _: setattr(self, "icon_dialog", None))
        d.text("Desktop icons", 14, QFont.DemiBold)
        d.text("Choose the icons to show on the desktop.", colour="text2")
        d.boxes = {}
        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        for row, (key, text) in enumerate(SPECIAL.items()):
            picture = QLabel()
            picture.setPixmap(art(special_icon(key), 24, self.devicePixelRatioF()))
            box = d.boxes[key] = Check(text)
            box.setChecked(key in self.prefs["special"])
            grid.addWidget(picture, row, 0)
            grid.addWidget(box, row, 1)
        d.body.addLayout(grid)
        if not self.prefs["show"]:
            d.text("All desktop icons are hidden now. Right-click the desktop and choose View > Show desktop icons to see them.", colour="text2")

        def save():
            chosen = [k for k, b in d.boxes.items() if b.isChecked()]
            if chosen != self.prefs["special"]:
                self.prefs["special"] = chosen
                self.show_items()
            use.setEnabled(False)

        d.on_return = lambda: (save(), d.finish(True))
        d.button("OK", accent=True, fn=d.on_return)
        d.button("Cancel")
        use = d.button("Apply", fn=save)
        use.setEnabled(False)
        for box in d.boxes.values():
            box.toggled.connect(lambda _: use.setEnabled([k for k, b in d.boxes.items() if b.isChecked()] != self.prefs["special"]))
        d.open()


# ------------------------------------------------------------------ start-up
XML = f"<node><interface name='{desktopmode.NAME}'><method name='Quit'/><method name='IconSettings'/>" \
      "<method name='Drop'><arg type='s' direction='in'/><arg type='d' direction='in'/><arg type='d' direction='in'/>" \
      "<arg type='as' direction='in'/><arg type='b' direction='out'/></method></interface></node>"


def claim(quit_, icon_settings=None, drop=None):
    """Become the one that shows the icons; False when another process already does."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    except GLib.Error:
        return True

    def called(_c, _s, _p, _i, method, args, call):
        if method == "Drop":
            return call.return_value(GLib.Variant("(b)", (bool(drop and drop(*args.unpack())),)))
        call.return_value(None)
        if method == "Quit":
            quit_()
        elif icon_settings:
            QTimer.singleShot(0, icon_settings)
    bus.register_object(desktopmode.PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], called, None, None)
    got = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                        GLib.Variant("(su)", (desktopmode.NAME, 4)), None, 0, 5000, None).unpack()[0]
    return got in (1, 4)


def leave(app):
    """Another one takes over, or none. What is still being copied is finished first, without the icons."""
    if not Jobs.active:
        app.quit()
        return
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION).call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReleaseName",
                                                        GLib.Variant("(s)", (desktopmode.NAME,)), None, 0, 5000, None)
    except GLib.Error:
        pass
    app.desk.retire()
    Jobs.finished.connect(lambda _: QTimer.singleShot(0, lambda: Jobs.active or app.quit()))


def stop(app):
    """The session ends: what is being copied is broken off cleanly."""
    for job in list(Jobs.active):
        job.cancel()
        job.wait(3000)
    app.quit()


class Goodbye(QObject):
    """Lets the windows close once the session really ends."""
    def eventFilter(self, _obj, e):
        if e.type() == 20:      # QEvent::Quit, which PyQt5 has no name for
            self.parent().leaving = True
        return False


def main(native=False):
    """native: started by the taskbar extension, which makes our windows the desktop of a Wayland session."""
    from .app import create_app
    if not native and not desktopmode.is_running() and wayland.host_desktop(desktopmode.LAUNCHER):
        return 0        # the extension has started another one, which takes over
    app = create_app(["win11-file-explorer"], native=native)
    if not claim(lambda: leave(app), lambda: getattr(app, "desk", None) and app.desk.icon_settings(),
                 lambda *a: getattr(app, "desk", None) and app.desk.drop_from_start(*a)):
        return 0
    # An error in one action must not take the whole desktop away.
    sys.excepthook = lambda *exc: traceback.print_exception(*exc)
    app.setQuitOnLastWindowClosed(False)
    os.chdir(fs.HOME)
    S.share()
    desk = app.desk = Desk()
    # Signing out closes every window, unless told otherwise, and one that stays open calls it off.
    app.setFallbackSessionManagementEnabled(False)
    app.commitDataRequest.connect(desk.signing_out, Qt.DirectConnection)
    desk.goodbye = Goodbye(desk)
    if os.environ.get("WAYLAND_DISPLAY"):
        # Once the extension is switched off nobody looks after our windows any more.
        desk.switch = wayland.Switch(lambda: launch.spawn([sys.executable, desktopmode.LAUNCHER, "--desktop-restart"], fs.HOME))
    app.installEventFilter(desk.goodbye)
    QTimer.singleShot(0, lambda: until_loaded(desk))
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: stop(app) or True)
    code = app.exec_()
    desk.leaving = True
    for p in desk.panes:
        p.hide()
    S.save()
    desk.prefs.save()
    return code


def until_loaded(desk):
    """Fade in once the first listing is there, so that icons do not pop up one after another."""
    desk.pool.waitForDone(1500)
    QApplication.processEvents()
    desk.appear()
