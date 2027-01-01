"""Privacy & security > Search: whose results are shown, and which folders are indexed."""
from PyQt5.QtWidgets import QFileDialog

from .. import disk, indexing, system
from ..controls import Page, Switch
from ..system import G
from ..widgets import FlatButton, FluentMenu, PushButton
from .apps import app_icon


class Searching(Page):
    def build(self):
        s, i = G(indexing.PROVIDERS), indexing.index()
        self.found, self.seen, self.asking = [], None, False
        self.switch("search", "Results from apps", "Apps can add results of their own to the search in Start and the overview", s, "disable-external", on=False, off=True)
        self.apps = self.expander("apps", "Apps that show results", "Their results are shown in this order", open_=True)
        self.section("Find files by their contents")
        self.none = self.note("The search index is not installed. It comes with the package localsearch or tracker-miners.")
        self.none.setVisible(not i)
        self.state = self.row("info", "Index", "")
        self.again = PushButton("Rebuild")
        self.again.clicked.connect(self.rebuild)
        self.state.put(self.again)
        self.where = self.expander("folder", "Searched folders", "Files in these are found by name and contents", self.held(self._add_button(self.add_folder), i, indexing.DEEP), open_=True)
        self.skip = self.expander("eye", "Excluded folders", "Folders with these names or places are left out", self.held(self._add_button(self.add_skip), i, indexing.SKIP))
        self.state.setVisible(bool(i) and bool(indexing.tool()))
        for w in (self.where, self.skip):
            w.setVisible(bool(i))
        if i:
            more = self.expander("sliders", "When to index", "")
            self.switch("", "On battery power", "Off saves energy; new files are found once the PC is plugged in", i, "index-on-battery", into=more)
            self.switch("", "Removable drives", "Also index USB drives while they are connected", i, "index-removable-devices", into=more)
            self.switch("", "CDs and DVDs", "", i, "index-optical-discs", into=more)
            self.switch("", "Notice changes at once", "Off: new files are only found after the next sign-in", i, "enable-monitors", into=more)
        self.section("Related settings")
        self.link("history", "File history & trash", "Recent files, which apps are used most", "file-history")
        s.changed.connect(lambda _: self.fill())
        i.changed.connect(lambda _: self.sync())
        self.bind(s, "disable-external", lambda v: self.apps.setEnabled(not v))
        self.sync()

    @staticmethod
    def _add_button(fn):
        b = PushButton("Add a folder")
        b.clicked.connect(lambda: fn())
        return b

    def opened(self):
        def have(found, error):
            self.found = found or []
            self.fill()
        system.work(indexing.providers, have)
        self.ask_state()

    # -- apps
    def fill(self):
        apps = indexing.sort(self.found)
        self.apps.setVisible(bool(apps))
        now = [(p.id, indexing.is_on(p)) for p in apps]
        if now == self.seen:
            return
        self.seen = now
        self.apps.clear()
        for n, p in enumerate(apps):
            on = Switch(indexing.is_on(p))
            on.clicked.connect(lambda v, p=p: indexing.turn(p, v))
            self.held(on, G(indexing.PROVIDERS), "enabled" if p.off_at_first else "disabled")
            more = FlatButton("more", "", f"Order of {p.name}", mono=True, pad=8)
            more.attach_menu(lambda p=p, n=n: self.menu(p, n, len(apps)))
            r = self.apps.row(p.name, "", on, picture=app_icon(p.icon))
            r.put(more)

    def menu(self, p, n, count):
        m = FluentMenu(self)
        m.item("Move up", lambda: indexing.move(self.found, p, -1), icon="chev_up", enabled=n > 0)
        m.item("Move down", lambda: indexing.move(self.found, p, 1), icon="chev_down", enabled=n < count - 1)
        return m

    # -- folders
    def sync(self):
        i = indexing.index()
        self.where.clear()
        for entry, deep in indexing.folders():
            path = indexing.real(entry)
            if path:
                self._folder(self.where, indexing.title(entry), path + ("" if deep else "  |  Without its subfolders"), lambda e=entry: indexing.remove(e), indexing.DEEP if deep else indexing.FLAT)
        reset = PushButton("Reset")
        reset.clicked.connect(lambda: [i.reset(k) for k in (indexing.DEEP, indexing.FLAT)])
        self.held(reset, i, indexing.DEEP, indexing.FLAT)
        self.where.row("Default folders", "Go back to the folders the system came with", reset)
        self.skip.clear()
        for name in i.get(indexing.SKIP, []):
            self._folder(self.skip, name, "", lambda n=name: i.set(indexing.SKIP, [x for x in i.get(indexing.SKIP, []) if x != n]), indexing.SKIP)

    def _folder(self, card, title, text, drop, key):
        b = PushButton("Remove")
        b.clicked.connect(lambda: drop())
        card.row(title, text, self.held(b, indexing.index(), key))

    def choose(self, title):
        return QFileDialog.getExistingDirectory(self.win, title, disk.HOME)

    def add_folder(self):
        path = self.choose("Search in a folder")
        if path:
            wrong = indexing.add(path)
            wrong and self.win.tell("Searched folders", wrong)

    def add_skip(self):
        path = self.choose("Leave out a folder")
        i = indexing.index()
        if path and path not in i.get(indexing.SKIP, []):
            i.set(indexing.SKIP, i.get(indexing.SKIP, []) + [path])

    # -- the index itself
    def ask_state(self):
        if not indexing.tool() or self.asking:
            return
        self.asking = True

        def have(out, error):
            self.asking = False
            self.state.set_text(indexing.parse_status(out or "") or "Its state is not known")
        system.run([indexing.tool(), "status"], have)

    def rebuild(self):
        if not self.win.ask("Rebuild the index?", "The index is deleted and made again. Until that is done, searches find fewer files. Your files are not touched.", yes="Rebuild"):
            return
        self.again.setEnabled(False)

        def done(_, error):
            self.again.setEnabled(True)
            self.win.complain(error, "The index was not rebuilt.")
            self.ask_state()
        system.run([indexing.tool(), "reset", "--filesystem"], done, write=True)
