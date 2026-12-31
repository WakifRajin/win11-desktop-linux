"""The Open and Save As windows for other programs, as in Windows: `file-explorer --pick`.

portal.py starts it with a request as JSON on standard input, and gets the answer as JSON on standard output:
nothing at all means that it could not do its work, and then the desktop's own one takes over.
"""
import fnmatch
import json
import mimetypes
import os
import re
import sys

from gi.repository import Gio, GLib
from PyQt5.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt5.QtGui import QWindow
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QShortcut, QSizePolicy, QVBoxLayout, QWidget

from . import fs, screens, wayland
from .icons import art
from .settings import S
from .theme import T
from .widgets import Check, DialogTitle, DropButton, FlatButton, FluentMenu, PushButton, TextField, message
from .window import ExplorerWindow

TITLES = {"open": "Open", "save": "Save As", "folder": "Select Folder", "files": "Select Folder"}
TABS_ONLY = {"Ctrl+T", "Ctrl+W", "Ctrl+Shift+T", "Ctrl+N", "Ctrl+Tab", "Ctrl+Shift+Tab", "F11", "Alt+P", "Alt+Shift+P", *(f"Ctrl+{n}" for n in range(1, 10))}


class Kinds:
    """One entry of the list of file types: a name, and patterns such as *.png or types such as image/*."""

    def __init__(self, name, rules):
        self.rules = [(kind, rule) for kind, rule in rules]
        self.globs = [r for k, r in self.rules if k == 0]
        self.types = [r for k, r in self.rules if k == 1]
        self.name = name or ";".join(self.globs) or "Files"
        shown = ";".join(plain(g) for g in self.globs[:6])
        self.label = f"{self.name} ({shown})" if shown and shown.lower() not in self.name.lower() and "(" not in self.name else self.name

    def fits(self, entry):
        name = entry.name.lower()
        if any(fnmatch.fnmatchcase(name, plain(g).lower()) for g in self.globs):
            return True
        if self.types:
            if any(t in ("*/*", "application/octet-stream", "all/all") for t in self.types):
                return True
            kind = Gio.content_type_get_mime_type(Gio.content_type_guess(entry.name, None)[0]) or ""
            return any(fnmatch.fnmatchcase(kind, t) or Gio.content_type_is_a(kind, t) for t in self.types)
        return not self.globs

    def ending(self):
        """What a name without one gets when it is saved as this type, or None."""
        for g in self.globs:
            tail = re.fullmatch(r"\*(\.[\w.+-]+)", plain(g))
            if tail:
                return tail[1].lower()
        if self.globs or len(self.types) != 1 or "*" in self.types[0]:
            return None
        return mimetypes.guess_extension(self.types[0])


def plain(glob):
    """GTK programs ask for *.[pP][nN][gG]."""
    return re.sub(r"\[(\w)(\w)\]", lambda m: m[1].lower() if m[1].lower() == m[2].lower() else m[0], glob)


def names_in(text):
    """One name, or several in quotes."""
    text = text.strip()
    if text.startswith('"'):
        return [n for n in re.findall(r'"([^"]+)"', text)]
    return [text] if text else []


class Title(DialogTitle):
    def __init__(self, dialog, title):
        super().__init__(dialog, title, art("folder_full", 16, 2.0))

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.window().toggle_max()


class PickerWindow(ExplorerWindow):
    has_tabs = False

    def __init__(self, ask):
        self.ask, self.mode = ask, ask.get("mode", "open")
        self.answer, self.typed = None, False
        self.kinds = [Kinds(n, r) for n, r in ask.get("filters") or []]
        self.kind = None
        if self.kinds:
            now = ask.get("filter")
            self.kind = next((k for k in self.kinds if now and k.rules == [tuple(r) for r in now[1]] and k.name == (now[0] or k.name)), self.kinds[0])
        folder = ask.get("folder")
        here = next((p for p in (folder, S["picked_in"].get(ask.get("app") or ""), fs.HOME) if p and os.path.isdir(p)), "/")
        super().__init__([here], [os.path.join(here, ask["name"])] if ask.get("name") and self.mode == "save" else ())
        self.setWindowTitle(self.title.label.text())
        self.setMinimumSize(560 + 2 * self.SHADOW, 400 + 2 * self.SHADOW)
        if self.mode == "save":
            self.name.setText(ask.get("name") or "")
            stem = os.path.splitext(self.name.text())[0]
            self.name.setFocus()
            self.name.setSelection(0, len(stem))
        self._check()

    # -- looks
    def _build(self):
        super()._build()
        self.setMinimumWidth(0)
        for w in (self.strip, self.cmd_row, self.status):
            w.hide()
        outer = self.layout()
        self.title = Title(self, self.ask.get("title") or TITLES[self.mode])
        self.title.setFixedHeight(32)
        outer.insertWidget(0, self.title)
        self.pick_row = QWidget()
        self.pick_row.setFixedHeight(self.CMD_H - 4)
        row = QHBoxLayout(self.pick_row)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(3)
        self.b_organize = FlatButton("", "Organize", "Organize this folder's contents.", True, height=32)
        self.b_organize.attach_menu(self._organize_menu)
        self.b_folder = FlatButton("", "New folder", "Create a new, empty folder.", height=32)
        self.b_folder.clicked.connect(lambda: self.new_item("New folder", True))
        self.b_view = FlatButton("view", "", "Change your view.", True, height=32)
        self.b_view.attach_menu(self._view_menu)
        self.b_pane = FlatButton("pane_preview", "", "Show the preview pane.", height=32, pad=9)
        self.b_pane.setCheckable(True)
        self.b_pane.clicked.connect(lambda: self.toggle_pane("preview"))
        for w in (self.b_organize, self.b_folder):
            row.addWidget(w)
        row.addStretch(1)
        for w in (self.b_view, self.b_pane):
            row.addWidget(w)
        outer.insertWidget(outer.indexOf(self.cmd_row), self.pick_row)
        outer.addWidget(self._foot())

    def _foot(self):
        self.foot = QWidget()
        col = QVBoxLayout(self.foot)
        col.setContentsMargins(16, 12, 16, 14)
        col.setSpacing(8)

        def label(text):
            w = QLabel(text)
            w.setFont(T.font())
            w.setFixedWidth(92)
            w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            return w
        first = QHBoxLayout()
        first.setSpacing(8)
        self.name = TextField()
        self.name.setAccessibleName("File name")
        self.name.textEdited.connect(self._edited)
        self.name.textChanged.connect(self._check)
        self.name.returnPressed.connect(self.accept)
        first.addWidget(label("Folder:" if self.mode in ("folder", "files") else "File name:"))
        first.addWidget(self.name, 1)
        col.addLayout(first)
        self.type_box = None
        if self.kinds:
            self.type_box = DropButton([(k, k.label) for k in self.kinds], self.kind)
            self.type_box.chosen.connect(self._kind_chosen)
            self.type_box.setSizePolicy(QSizePolicy.Ignored if self.mode == "save" else QSizePolicy.Fixed, QSizePolicy.Fixed)
            if self.mode == "save":
                second = QHBoxLayout()
                second.setSpacing(8)
                second.addWidget(label("Save as type:"))
                second.addWidget(self.type_box, 1)
                col.addLayout(second)
            else:
                self.type_box.setFixedWidth(230)
                first.addWidget(self.type_box)
        last = QHBoxLayout()
        last.setSpacing(8)
        self.choices = {}
        for ident, text, options, chosen in self.ask.get("choices") or []:
            if options:
                last.addWidget(QLabel(text))
                w = DropButton([(v, t) for v, t in options], chosen or options[0][0])
                self.choices[ident] = lambda w=w: w.value
            else:
                w = Check(text)
                w.setChecked(chosen == "true")
                self.choices[ident] = lambda w=w: "true" if w.isChecked() else "false"
            last.addWidget(w)
        last.addStretch(1)
        words = (self.ask.get("accept") or "").replace("_", "").strip()
        self.b_ok = PushButton(words or {"open": "Open", "save": "Save"}.get(self.mode, "Select Folder"), accent=True)
        self.b_no = PushButton("Cancel")
        self.b_ok.clicked.connect(self.accept)
        self.b_no.clicked.connect(self.reject)
        last.addWidget(self.b_ok)
        last.addWidget(self.b_no)
        col.addLayout(last)
        return self.foot

    def paint_body(self, p, inner):
        x, y, w, h = inner.x(), inner.y(), inner.width(), inner.height()
        top = QRectF(x, y, w, self.title.height())
        p.fillPath(self.body_path(top, True, False), self.mica_brush(top.toRect()))
        y += self.title.height()
        p.fillRect(QRectF(x, y, w, self.NAV_H), T.navrow)
        y += self.NAV_H
        p.fillRect(QRectF(x, y, w, self.pick_row.height()), T.command)
        y += self.pick_row.height()
        low = self.foot.mapTo(self, QPoint(0, 0)).y()
        p.fillRect(QRectF(x, y, w, low - y), T.content)
        p.fillRect(QRectF(x, y, w, 1), T.divider)
        p.fillPath(self.body_path(QRectF(x, low, w, inner.y() + h - low), False, True), T.dialog_footer)
        p.fillRect(QRectF(x, low, w, 1), T.divider)

    def _place(self):
        area = screens.room()
        w, h = S["picker_geometry"] or (960, 620)
        w, h = min(w, area.width() - 40), min(h, area.height() - 40)
        m = self.SHADOW
        self.setGeometry(area.x() + (area.width() - w) // 2 - m, area.y() + (area.height() - h) // 2 - m, w + 2 * m, h + 2 * m)

    def _apply_panes(self):
        super()._apply_panes()
        self.status.hide()
        if hasattr(self, "b_pane"):
            self.b_pane.setChecked(S["side_pane"] == "preview")

    def _organize_menu(self):
        m, items = FluentMenu(self), self.selected()
        files = bool(items) and all(e.kind == "file" for e in items)
        m.item("Cut", self.cut, "cut", "Ctrl+X", files)
        m.item("Copy", self.copy, "copy", "Ctrl+C", bool(items))
        m.item("Paste", self.paste, "paste", "Ctrl+V", self.clip_ready and fs.is_path(self.tab.loc))
        self._undo_items(m)
        m.addSeparator()
        m.item("Select all", self.view.select_all, "select_all", "Ctrl+A", self._many())
        m.addSeparator()
        m.item("Rename", self.rename, "rename", "F2", files)
        m.item("Delete", self.delete, "delete", "Del", files)
        m.item("Properties", self.properties, "wrench", "Alt+Enter", bool(items) or fs.is_path(self.tab.loc))
        return m

    def _item_menu(self, items):
        m = super()._item_menu(items)
        first = next((a for a in m.actions() if a.text().split("\t")[0] == "Open"), None)
        if first and not items[0].is_dir:
            first.setText(first.text().replace("Open", "Save" if self.mode == "save" else "Select", 1))
        return m

    # -- no tabs here
    def _shortcuts(self):
        super()._shortcuts()
        for s in self.findChildren(QShortcut):
            if s.key().toString() in TABS_ONLY:
                s.setEnabled(False)
                s.deleteLater()

    def add_tab(self, loc, focus=True, select=()):
        if self.tabs:
            return self.go(loc)
        tab = super().add_tab(loc, focus, select)
        tab.only = self._shown
        tab.view.single = not self._many()
        tab.view.fit = True
        tab.refresh()
        return tab

    def _many(self):
        return self.mode == "open" and bool(self.ask.get("multiple"))

    def _shown(self, e):
        if e.is_dir or e.kind == "drive":
            return True
        if self.mode in ("folder", "files"):
            return False
        return self.kind is None or self.kind.fits(e)

    def _kind_chosen(self, kind):
        self.kind = kind
        if self.mode == "save" and kind.ending() and self.name.text().strip():
            text = self.name.text().strip()
            stem, old = os.path.splitext(text)
            known = {k.ending() for k in self.kinds}
            self.name.setText((stem if old.lower() in known else text) + kind.ending())
        self.tab.refresh()

    # -- the name and what is selected
    def _edited(self, _text):
        self.typed = True

    def _counted(self, tab):
        super()._counted(tab)
        if not hasattr(self, "foot") or not self.tabs or tab is not self.tab:
            return
        self.b_folder.setEnabled(fs.is_path(tab.loc) and os.access(tab.loc, os.W_OK))
        items = self.selected()
        if self.mode in ("folder", "files"):
            one = items[0] if items and items[0].is_dir else None
            self.typed = False
            self.name.setText(one.name if one else fs.loc_title(tab.loc) if fs.is_path(tab.loc) else "")
        else:
            files = [e for e in items if not e.is_dir]
            picked, last = [e.id for e in files], getattr(self, "_picked", [])
            self._picked = picked
            if files and picked != last:            # a folder that only reloads must not undo what was typed
                self.typed = False
                self.name.setText(files[0].name if len(files) == 1 else " ".join(f'"{e.name}"' for e in files))
        self._check()

    def _check(self, *_):
        if not hasattr(self, "b_ok") or not self.tabs:
            return
        here = fs.is_path(self.tab.loc)
        folder = any(e.is_dir for e in self.selected())
        self.b_ok.setEnabled(here or bool(self.selected()) if self.mode in ("folder", "files") else bool(self.name.text().strip()) or folder)

    # -- the answer
    def activate(self, items):
        folders = [e for e in items if e.is_dir]
        if folders:
            if folders[0].kind == "drive" and not fs.is_path(folders[0].path):
                return self.mount(folders[0])
            return self.go(folders[0].path)
        if self.mode == "save":
            self.name.setText(items[0].name)
            return self._save(items[0].path)
        if self.mode == "open":
            self._done([e.path for e in items if fs.is_path(e.path)])

    def open_file(self, path):
        """Typed into the address bar."""
        if self.mode == "open":
            self._done([path])
        elif self.mode == "save":
            self._save(path)

    def accept(self):
        items, names = self.selected(), names_in(self.name.text())
        if self.mode in ("folder", "files"):
            if self.typed and names:
                path = self._path(names[0])
                if os.path.isdir(path):
                    return self._done([path])
                return message(self, self.title.label.text(), f"{names[0]}\nPath does not exist.\nCheck the path and try again.", "warning")
            one = next((e.path for e in items if e.is_dir and fs.is_path(e.path)), None)
            path = one or (self.tab.loc if fs.is_path(self.tab.loc) else None)
            return self._done([path]) if path else None
        folder = next((e for e in items if e.is_dir), None)
        if folder and not self.typed and not any(not e.is_dir for e in items) and (self.mode == "open" or self.view.hasFocus() or not names):
            return self.activate([folder])
        if not names:
            return None
        if not self.typed and self.mode == "open":
            files = [e.path for e in items if not e.is_dir and fs.is_path(e.path)]
            if files:
                return self._done(files)
        picked = {} if self.typed else {e.name: e.path for e in items if not e.is_dir and fs.is_path(e.path)}
        path = picked.get(names[0]) or self._path(names[0])      # a search result can be in another folder
        if len(names) == 1 and os.path.isdir(path):
            self.name.clear()
            return self.go(path)
        if self.mode == "save":
            return self._save(path)
        paths = [self._path(n) for n in names][:None if self._many() else 1]
        gone = next((n for n, p in zip(names, paths) if not os.path.isfile(p)), None)
        if gone is not None:
            return message(self, self.title.label.text(), f"{gone}\nFile not found.\nCheck the file name and try again.", "warning")
        return self._done(paths)

    def _path(self, name):
        name = os.path.expanduser(name)
        return os.path.normpath(os.path.join(self.tab.loc if fs.is_path(self.tab.loc) else fs.HOME, name))

    def _save(self, path):
        folder, name = os.path.split(path)
        end = self.kind.ending() if self.kind else None
        if end and not os.path.lexists(path):
            has = os.path.splitext(name)[1]
            entry = type("Named", (), {"name": name})
            if not has or not self.kind.fits(entry) and has.lower() not in {k.ending() for k in self.kinds} | set(mimetypes.types_map):
                path, name = path + end, name + end
        if not os.path.isdir(folder):
            return message(self, self.title.label.text(), f"{folder}\nPath does not exist.\nCheck the path and try again.", "warning")
        problem = len(os.fsencode(name)) > 255
        if problem:
            return message(self, self.title.label.text(), f"{name}\nThe file name is not valid.", "warning")
        if os.path.isdir(path):
            return self.go(path)
        if os.path.lexists(path):
            if not message(self, "Confirm Save As", f"{name} already exists.\nDo you want to replace it?", "warning", (("Yes", True, False), ("No", False, True))):
                return None
        elif not os.access(folder, os.W_OK):
            return message(self, self.title.label.text(), f"{path}\nYou don't have permission to save in this location.\nContact the administrator to obtain permission.", "warning")
        return self._done([path])

    def _done(self, paths):
        if not paths:
            return
        if self.mode == "files":
            taken, out = set(), []
            for n in self.ask.get("files") or []:
                stem, end = os.path.splitext(os.path.basename(n))
                name, i = stem + end, 2
                while os.path.lexists(os.path.join(paths[0], name)) or name in taken:
                    name, i = f"{stem} ({i}){end}", i + 1
                taken.add(name)
                out.append(os.path.join(paths[0], name))
            where, paths = paths[0], out
        else:
            where = paths[0] if self.mode == "folder" else os.path.dirname(paths[0])
        S.put_quiet("picked_in", {**dict(list(S["picked_in"].items())[-40:]), self.ask.get("app") or "": where})
        self.answer = {"paths": paths, "choices": {k: get() for k, get in self.choices.items()},
                       "filter": self.kinds.index(self.kind) if self.kind else -1}
        self.close()

    def reject(self):
        self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        size = [self.inner().width(), self.inner().height()]
        whole, was = self.isMaximized(), (S["geometry"], S["maximized"])
        super().closeEvent(e)
        if e.isAccepted():
            S.put_quiet("geometry", was[0])
            S.put_quiet("maximized", was[1])
            if not whole:
                S.put_quiet("picker_geometry", size)
            S.save()


def belongs_to(window, parent):
    """Keeps it in front of the window that asks, which other programs name as x11:<number>."""
    if parent.startswith("x11:") and QApplication.platformName() == "xcb":
        try:
            other = QWindow.fromWinId(int(parent[4:], 16))
        except ValueError:
            return
        window.winId()
        if other:
            window.windowHandle().setTransientParent(other)
            window.setWindowModality(Qt.WindowModal)
            window.owner = other


def guard():
    """The taskbar extension brings this window forward whenever the program that asked is clicked."""
    name = "io.github.WakifRajin.Win11Pickers"
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(name, "/" + name.replace(".", "/"), name, "Guard", GLib.Variant("(i)", (os.getpid(),)), None,
                                                        Gio.DBusCallFlags.NO_AUTO_START, 1500)
        return True
    except GLib.Error:
        return False


def main(app):
    ask = json.load(sys.stdin)
    w = PickerWindow(ask)
    belongs_to(w, ask.get("parent") or "")
    w.show()
    w.raise_()
    w.activateWindow()
    QTimer.singleShot(0, lambda: guard() or wayland.bring_up(w))
    app.exec_()
    print(json.dumps(w.answer or {"cancelled": True}), flush=True)
    return 0
