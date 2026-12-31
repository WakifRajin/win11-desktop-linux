"""The Task Manager window: title bar with search, navigation pane, pages, and the questions it asks."""
import os
from urllib.parse import quote_plus

from PyQt5.QtCore import QEvent, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QKeySequence, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLineEdit, QShortcut, QStackedWidget, QVBoxLayout, QWidget

from . import actions, pages, screens, wayland
from .icons import art, glyph
from .sampler import Sampler, in_background
from .settings import S, SPEEDS
from .theme import T
from .tip import Tip
from .widgets import CaptionButton, Check, FlatButton, FluentDialog, FluentWindow, HoldToMove, TextField, focus_ring, message, rounded


class SearchBox(QLineEdit):
    def __init__(self):
        super().__init__()
        self.setPlaceholderText("Type a name, publisher, or PID to search")
        self.setAccessibleName("Search")
        self.setFixedHeight(32)
        self.setTextMargins(24, 0, 20, 0)
        self.clear_b = FlatButton("close", "", "Clear", parent=self, size=10, height=24, mono=True, pad=7)
        self.clear_b.setCursor(Qt.ArrowCursor)
        self.clear_b.setFocusPolicy(Qt.NoFocus)
        self.clear_b.clicked.connect(self.clear)
        self.clear_b.hide()
        self.textChanged.connect(lambda t: self.clear_b.setVisible(bool(t)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.clear_b.move(self.width() - 28, 4)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.drawPixmap(10, 9, glyph("search", 14, T.text2, self.devicePixelRatioF(), True))
        focus = self.hasFocus()
        p.setPen(QPen(T.accent if focus else T.text3, 2 if focus else 1))
        y = self.height() - (1 if focus else .7)
        p.drawLine(QRectF(4, y, self.width() - 8, 0).topLeft(), QRectF(4, y, self.width() - 8, 0).topRight())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.clear()
            self.window().focus_page()
        elif e.key() in (Qt.Key_Down, Qt.Key_Return, Qt.Key_Enter):
            self.window().focus_page(first=True)
        else:
            super().keyPressEvent(e)


class TitleBar(QWidget):
    H = 48

    def __init__(self, win):
        super().__init__(win)
        self.win, self.hold = win, HoldToMove()
        self.setFixedHeight(self.H)
        self.menu_b = FlatButton("menu", "", "Open or close navigation", parent=self, height=36, mono=True, pad=10)
        self.menu_b.clicked.connect(win.toggle_nav)
        self.search = SearchBox()
        self.search.setParent(self)
        self.min_b, self.max_b, self.close_b = (CaptionButton(i, t, c, self) for i, t, c in (("win_min", "Minimize", False), ("win_max", "Maximize", False), ("close", "Close", True)))
        self.min_b.clicked.connect(win.showMinimized)
        self.max_b.clicked.connect(win.toggle_max)
        self.close_b.clicked.connect(win.close)

    def resizeEvent(self, _):
        w = self.width()
        self.menu_b.move(6, 6)
        for i, b in enumerate((self.close_b, self.max_b, self.min_b)):
            b.move(w - 46 * (i + 1), 0)
        size = max(150, min(440, w - 2 * 190))
        x = max(170, (w - size) // 2)
        self.search.setGeometry(x, 8, min(size, w - 150 - x), 32)

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(52, 16, art("app_icon", 16, self.devicePixelRatioF()))
        p.setFont(T.font(12))
        p.setPen(T.text if self.win.isActiveWindow() else T.text3)
        p.drawText(QRect(78, 0, 90, self.H), Qt.AlignVCenter, "Task Manager")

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


class NavPane(QWidget):
    """Icons, with names beside them when open. Settings stays at the bottom."""
    picked = pyqtSignal(str)
    ROW, NARROW, WIDE = 38, 48, 216

    def __init__(self, items):
        super().__init__()
        self.items, self.current, self.hover = items, items[0][0], None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("Navigation")
        self.set_open(S["nav_open"])
        T.changed.connect(self.update)

    def set_open(self, on):
        self.open = on
        self.setFixedWidth(self.WIDE if on else self.NARROW)
        self.update()

    def rect_of(self, i):
        y = self.height() - self.ROW - 6 if i == len(self.items) - 1 else 4 + i * self.ROW
        return QRect(4, y, self.width() - 8, self.ROW - 2)

    def _at(self, pos):
        return next((i for i in range(len(self.items)) if self.rect_of(i).contains(pos)), None)

    def paintEvent(self, _):
        p, dpr = QPainter(self), self.devicePixelRatioF()
        for i, (key, icon, title) in enumerate(self.items):
            r, on = self.rect_of(i), key == self.current
            if on or i == self.hover:
                rounded(p, r, 5, T.subtle_checked if on else T.subtle_hover)
            if on:
                rounded(p, QRectF(r.x(), r.y() + 10, 3, r.height() - 20), 1.5, T.accent)
            p.drawPixmap(r.x() + 12, r.y() + (r.height() - 16) // 2, glyph(icon, 16, T.text, dpr))
            if self.open:
                p.setFont(T.font(13, QFont.DemiBold if on else QFont.Normal))
                p.setPen(T.text)
                p.drawText(r.adjusted(42, 0, -4, 0), Qt.AlignVCenter, title)
            if on and self.hasFocus() and QApplication.instance().property("kbd"):
                focus_ring(p, r)

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            i = self._at(e.pos())
            if i is not None and not self.open:
                Tip.show_text(e.globalPos(), self.items[i][2], self)
            else:
                Tip.hide_text()
            return True
        return super().event(e)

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
        i = next(i for i, x in enumerate(self.items) if x[0] == self.current)
        to = {Qt.Key_Down: i + 1, Qt.Key_Up: i - 1, Qt.Key_Home: 0, Qt.Key_End: len(self.items) - 1}.get(e.key())
        if to is not None:
            self.picked.emit(self.items[to % len(self.items)][0])
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Right, Qt.Key_Space):
            self.window().focus_page()
        else:
            super().keyPressEvent(e)


class TaskManager(FluentWindow):
    PAGES = (("processes", "processes", "Processes"), ("performance", "performance", "Performance"), ("history", "history", "App history"), ("startup", "startup", "Startup apps"),
             ("users", "users", "Users"), ("details", "details", "Details"), ("services", "services", "Services"), ("settings", "gear", "Settings"))
    MAKERS = {"processes": pages.Processes, "performance": pages.Performance, "history": pages.AppHistory, "startup": pages.Startup, "users": pages.Users,
              "details": pages.Details, "services": pages.Services, "settings": pages.SettingsPage}

    def __init__(self, page=None, history_path=None):
        super().__init__()
        self.server = None
        self.setWindowTitle("Task Manager")
        self.setMinimumSize(560 + 2 * self.SHADOW, 400 + 2 * self.SHADOW)
        self.sampler = Sampler(history_path)
        self.sampler.ready.connect(self._sampled)
        self.pages, self.page = {}, None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.title = TitleBar(self)
        self.search = self.title.search
        self.search.textChanged.connect(self._search)
        outer.addWidget(self.title)
        mid = QHBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        self.nav = NavPane(self.PAGES)
        self.nav.picked.connect(self.go)
        self.stack = QStackedWidget()
        self.stack.setContentsMargins(1, 1, 1, 1)
        mid.addWidget(self.nav)
        mid.addWidget(self.stack, 1)
        outer.addLayout(mid, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self._speed()
        S.changed.connect(self._setting)
        self._shortcuts()
        self._place()
        if S["topmost"]:
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            if wayland.native():
                wayland.keep_above(True)
        start = page or S["start"]
        self.go(start if start in self.MAKERS else "processes")
        self.ask()
        QTimer.singleShot(250, self.ask)        # rates need two readings; the second comes soon

    def _place(self):
        area = screens.room()
        size = S["geometry"]
        w, h = size if isinstance(size, list) and len(size) == 2 and all(isinstance(n, int) for n in size) else (980, 660)
        w, h, m = min(w, area.width() - 20), min(h, area.height() - 20), self.SHADOW
        self.setGeometry(area.x() + (area.width() - w) // 2 - m, area.y() + (area.height() - h) // 2 - m, w + 2 * m, h + 2 * m)
        if S["maximized"]:
            self.setWindowState(Qt.WindowMaximized)

    def _shortcuts(self):
        def key(seq, fn):
            QShortcut(QKeySequence(seq), self, fn)
        key("Alt+N", self.run_dialog)
        key("Ctrl+N", self.run_dialog)
        key("Alt+E", lambda: self.page.end_task())
        key("F5", lambda: self.page.reload())
        for k in ("Ctrl+F", "Alt+F"):
            key(k, lambda: (self.search.setFocus(), self.search.selectAll()))
        key("Ctrl+Tab", lambda: self._cycle(1))
        key("Ctrl+Shift+Tab", lambda: self._cycle(-1))
        key("Ctrl+Shift+Backtab", lambda: self._cycle(-1))
        for i, (k, _, _) in enumerate(self.PAGES):
            key(f"Ctrl+{i + 1}", lambda k=k: self.go(k))

    def _cycle(self, by):
        names = [k for k, _, _ in self.PAGES]
        self.go(names[(names.index(self.nav.current) + by) % len(names)])

    # -- look ------------------------------------------------------------------------
    def paint_body(self, p, inner):
        p.fillPath(self.body_path(QRectF(inner), True, True), self.mica_brush(inner))
        x, y = inner.x() + self.nav.width(), inner.y() + TitleBar.H
        r = QRectF(x, y, inner.right() + 1 - x, inner.bottom() + 1 - y)
        path = self.body_path(r, False, True)
        # Its left corners: rounded at the top, straight at the bottom.
        cut = self.body_path(r.adjusted(0, 0, 20, 20), True, False)
        path = path.intersected(cut) if self.floating else path
        p.fillPath(path, T.layer)
        p.setPen(QPen(T.layer_border, 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def moveEvent(self, e):
        super().moveEvent(e)
        self.update()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange:
            self._speed()
            big = bool(self.windowState() & Qt.WindowMaximized)
            self.title.max_b.set_glyph("win_restore" if big else "win_max")
            self.title.max_b.setAccessibleName("Restore Down" if big else "Maximize")
            if not self.isMinimized() and self.page and self.sampler.last:
                self.page.tick(self.sampler.last)
        if e.type() == QEvent.ActivationChange:
            self.title.update()

    def toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def toggle_nav(self):
        S["nav_open"] = not S["nav_open"]
        self.nav.set_open(S["nav_open"])
        self.update()

    # -- pages -----------------------------------------------------------------------
    def go(self, name):
        if name not in self.pages:
            self.pages[name] = self.MAKERS[name](self)
            self.stack.addWidget(self.pages[name])
        page = self.pages[name]
        moved = page is not self.page
        self.page = page
        self.nav.current = name
        self.nav.update()
        self.stack.setCurrentWidget(page)
        if moved:
            if page.find != self.search.text().strip().casefold():
                page.filter(self.search.text())
            page.opened()
            if self.sampler.last:
                page.tick(self.sampler.last)
            if not self.nav.hasFocus() and not self.search.hasFocus():
                self.focus_page()

    def focus_page(self, first=False):
        w = self.page.main()
        w.setFocus()
        if first and isinstance(w, pages.Table) and w.row() is None and w.rows:
            i = w._step(0, 1)
            if i is not None:
                w.select(w.rows[i].id)

    def _search(self, text):
        if text and self.nav.current in ("performance", "settings"):
            self.go("processes")
        self.page.filter(text)

    def go_details(self, pid):
        self.search.clear()
        self.go("details")
        self.page.go(pid)

    def go_service(self, name, user):
        self.search.clear()
        self.go("services")
        self.page.go(name, user)

    # -- measuring -------------------------------------------------------------------
    def ask(self):
        self.sampler.ask(self.page.watched() if isinstance(self.page, pages.Performance) else None)

    def _tick(self):
        # Holding Ctrl keeps the list still, as on Windows.
        if self.isActiveWindow() and QApplication.queryKeyboardModifiers() == Qt.ControlModifier:
            return
        self.ask()

    def _sampled(self, s):
        if self.isVisible() and not self.isMinimized():
            self.page.tick(s)

    def _speed(self):
        ms = SPEEDS.get(S["speed"], 1000)
        if ms and self.isMinimized():
            ms = max(ms, 4000)      # only the app history needs it then
        self.timer.start(ms) if ms else self.timer.stop()

    def _setting(self, key):
        if key == "speed":
            self._speed()
        elif key == "theme":
            T.set_mode(S["theme"])
        elif key == "topmost":
            self._topmost(S["topmost"])

    def _topmost(self, on):
        shown = self.isVisible()
        self.windowHandle().setFlag(Qt.WindowStaysOnTopHint, on) if self.windowHandle() else self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        if shown and QApplication.platformName() == "xcb":
            from .x11 import set_above
            set_above(self, on)
        elif wayland.native():
            wayland.keep_above(on)

    def closeEvent(self, e):
        if self.server:
            self.server.close()     # someone starting it now gets a new window, not this one
        self.timer.stop()
        S.put_quiet("maximized", self.isMaximized())
        if not self.isMaximized():
            r = self.inner()
            S.put_quiet("geometry", [r.width(), r.height()])
        self.hide()
        self.sampler.stop()
        S.save()
        super().closeEvent(e)
        QApplication.instance().quit()

    def bring_up(self):
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        wayland.bring_up(self)

    # -- questions -------------------------------------------------------------------
    def tell(self, title, text, detail=""):
        message(self, title, text, "error", detail=detail)

    def ask_user(self, title, text, detail, yes, danger=False):
        """True when the user agrees. A dangerous question has Cancel as its default."""
        return bool(message(self, title, text, "warning" if danger else "info", ((yes, True, not danger), ("Cancel", False, danger)), detail))

    # -- processes -------------------------------------------------------------------
    def end(self, procs, name, ask=False, tree=False):
        """Ends the given processes, after asking where Windows would."""
        if not procs:
            return
        if any(p.kernel for p in procs):
            return self.tell("Task Manager", f"'{name}' cannot be ended.", "It is a part of the Linux kernel, not a program.")
        if any(p.pid == os.getpid() for p in procs) and len(procs) == 1:
            return self.close()
        keys, critical = [p.key for p in procs], [p.name for p in procs if actions.is_critical(p)]
        if critical:
            question, detail, yes = f"Do you want to end the system process '{critical[0]}'?", "", "End process"
            if tree:
                question, yes = f"Do you want to end the process tree of {name}, with the system process '{critical[0]}'?", "End process tree"
                detail = f"{len(procs)} {'process' if len(procs) == 1 else 'processes'} will end. "
            ok = self.ask_user("Task Manager", question, detail +
                               "Ending this process can sign you out, make the system unusable or shut it down. You will lose all work that is not saved.", yes, True)
        else:
            ok = not ask or self.ask_user("Task Manager", f"Do you want to end {name}?",
                                          "If an open program is associated with this process, it will close and you will lose any unsaved data. "
                                          "If you end a system process, it might result in system instability.", "End process", True)
        if ok:
            self._end(keys, name, False)

    def _end(self, keys, name, as_root):
        def done(result, error):
            self.ask()
            if isinstance(error, actions.Denied):
                return self.tell("Unable to end process", f"'{name}' was not ended.", "Access is denied.")
            if error:
                return self.tell("Unable to end process", f"'{name}' was not ended.", str(error))
            denied, left = result
            if denied and not as_root:
                if self.ask_user("Unable to end process", f"Administrator rights are needed to end '{name}'.", "It belongs to another user or to the system. Your computer will ask for a password.", "Continue", True):
                    self._end(denied, name, True)
            elif left:
                self.tell("Unable to end process", f"'{name}' has not ended yet.", "It is waiting for a device or the disk and will end when that is done.")
        in_background(lambda: actions.end(keys, as_root=as_root), done)

    def end_tree(self, p):
        procs = actions.tree(self.sampler.last.procs, p.pid) if self.sampler.last else []
        # A number may have passed to another process since the list was read; only the same ones count.
        procs = [x for x in procs if actions.start_of(x.pid) == x.start]
        if not any(x.key == p.key for x in procs):
            self.ask()
            return self.tell("Unable to end process", f"'{p.name}' has already ended.")
        if any(x.pid == os.getpid() for x in procs):
            return self.tell("Task Manager", f"The process tree of '{p.name}' cannot be ended.", "Task Manager itself is part of it.")
        if any(x.kernel or actions.is_critical(x) for x in procs):
            return self.end(procs, p.name, tree=True)
        if self.ask_user("Task Manager", f"Do you want to end the process tree of {p.name}?", f"{len(procs)} {'process' if len(procs) == 1 else 'processes'} will end. "
                         "If open programs are associated with this process tree, they will close and you will lose any unsaved data.", "End process tree", True):
            self._end([x.key for x in procs], p.name, False)

    def set_priority(self, p, nice, title, as_root=False):
        if not as_root:
            if p.rt:
                return self.tell("Unable to change priority", f"The priority of '{p.name}' was not changed.", "The system runs it in real time, which Task Manager does not change.")
            detail = "Changing the priority of certain processes could cause system instability."
            if not self.ask_user("Task Manager", f"Do you want to change the priority of '{p.name}' to {title}?", detail, "Change priority", True):
                return

        def done(_, error):
            self.ask()
            if isinstance(error, actions.Denied) and not as_root:
                if self.ask_user("Unable to change priority", "Administrator rights are needed for this.",
                                 "On Linux you can lower the priority of your own programs, but only an administrator can raise it, even back to normal. Your computer will ask for a password.", "Continue", True):
                    self.set_priority(p, nice, title, True)
            elif isinstance(error, actions.Gone):
                self.tell("Unable to change priority", f"'{p.name}' has already ended.")
            elif error:
                self.tell("Unable to change priority", f"The priority of '{p.name}' was not changed.", "Access is denied." if isinstance(error, actions.Denied) else str(error))
        in_background(lambda: actions.set_priority(p.key, nice, as_root), done)

    def search_online(self, name):
        actions.run("https://www.bing.com/search?q=" + quote_plus(name))

    # -- run new task ----------------------------------------------------------------
    def run_dialog(self):
        d = FluentDialog("Create new task", self, art("app_icon", 16, 2.0), width=430)
        d.text("Type the name of a program, folder, document or web address, and Task Manager will open it for you.")
        row = QHBoxLayout()
        row.setSpacing(10)
        from PyQt5.QtWidgets import QCompleter, QLabel
        lab = QLabel("Open:")
        lab.setFont(T.font())
        field = TextField(S["runs"][0] if S["runs"] else "")
        field.setAccessibleName("Open")
        field.selectAll()
        done = QCompleter(S["runs"], field)
        done.setCaseSensitivity(Qt.CaseInsensitive)
        field.setCompleter(done)
        row.addWidget(lab)
        row.addWidget(field, 1)
        d.body.addLayout(row)
        admin = Check("Create this task with administrative privileges.")
        d.body.addWidget(admin)

        def go():
            text = field.text().strip()
            try:
                actions.run(text, admin.isChecked())
            except OSError as e:
                message(d, text or "Create new task", str(e), "error")
                field.setFocus()
                return
            S["runs"] = ([text] + [r for r in S["runs"] if r != text])[:20]
            d.finish(True)

        def browse():
            path, _ = QFileDialog.getOpenFileName(d, "Browse", os.path.expanduser("~"))
            if path:
                field.setText("'" + path + "'" if " " in path else path)
        d.button("OK", accent=True, fn=go)
        d.button("Cancel")
        d.button("Browse…", fn=browse)
        field.returnPressed.connect(go)
        self.dialog = d
        d.open()
        field.setFocus()
