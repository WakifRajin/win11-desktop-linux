"""The pages of the window."""
import os
import shlex
import shutil
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from . import actions, apps, fmt, procfs, startup, __version__
from .performance import PartList, PartView, Reader, ViewScroll, parts_of
from .procfs import ME
from .sampler import in_background
from .settings import S, SPEEDS
from .table import Column, Row, Table, Tree
from .theme import T
from .widgets import Card, DropButton, FlatButton, FluentMenu, FluentScrollBar, LinkButton, Switch, message

NO_DISK = "Linux shows disk use only for your own running programs."
NO_NET = "Linux shows only for your own running programs which connections are theirs."
NO_GPU = "Linux shows graphics use only for your own running programs."
TCP = "Network use on this page is TCP traffic to and from other computers.\nLinux keeps no per-program figures for UDP, for example HTTP/3 video and most calls."


def matches(text, *fields):
    return any(text in str(f).casefold() for f in fields if f)


def publisher(entry):
    return entry.id if entry else ""


class Page(QWidget):
    title = ""
    live = True             # has something new on every tick

    def __init__(self, window):
        super().__init__()
        self.win, self.snap, self.find = window, None, ""
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)
        self.bar = QWidget()
        self.bar.setFixedHeight(52)
        self.row = QHBoxLayout(self.bar)
        self.row.setContentsMargins(20, 0, 12, 0)
        self.row.setSpacing(3)
        self.head = QLabel(self.title)
        self.head.setFont(T.font(14, QFont.DemiBold))
        self.row.addWidget(self.head)
        self.row.addStretch(1)
        self.box.addWidget(self.bar)
        self.commands = []

    def command(self, icon, text, tip, fn=None, menu=None):
        b = FlatButton(icon, text, tip, bool(menu), height=34)
        if fn:
            b.clicked.connect(lambda _=False: fn())
        if menu:
            b.attach_menu(menu)
        self.row.addWidget(b)
        self.commands.append(b)
        return b

    def resizeEvent(self, e):
        super().resizeEvent(e)
        tight = self.width() < 620
        for b in self.commands:
            if b.compact != tight:
                b.compact = tight
                b.updateGeometry()

    def run_button(self):
        return self.command("window_new", "Run new task", "Start a program, or open a file, folder or web page (Alt+N)", self.win.run_dialog)

    def tick(self, s):
        self.snap = s
        self.show_data()

    def show_data(self):
        pass

    def opened(self):
        """The page comes into view."""

    def filter(self, text):
        self.find = text.strip().casefold()
        self.show_data()

    def main(self):
        """The widget that takes the keyboard."""
        return self

    # keyboard shortcuts of the window
    def end_task(self):
        pass

    def reload(self):
        self.win.ask()


# ------------------------------------------------------------------------ processes
def usage_columns(page, name_title="Name", width=300):
    whole = lambda: page.snap.mem["MemTotal"] if page.snap else 1 << 34     # noqa: E731
    share = lambda get, full: lambda o: None if get(o) is None else get(o) / full()     # noqa: E731
    return [
        Column("name", name_title, width, lambda o: o.name, least=140),
        Column("cpu", "CPU", 82, lambda o: fmt.pct(o.cpu), lambda o: o.cpu, True, share(lambda o: o.cpu, lambda: 60), "Total processor use across all cores", True),
        Column("mem", "Memory", 104, lambda o: fmt.mb(o.mem), lambda o: o.mem, True, share(lambda o: o.mem, lambda: whole() / 4),
               "Memory used by the program itself.\nMemory it shares with other programs is left out.", True),
        Column("disk", "Disk", 92, lambda o: fmt.mbs(o.disk), lambda o: o.disk, True, share(lambda o: o.disk, lambda: 80e6), "Reading and writing on all disks.\n" + NO_DISK, True, missing=NO_DISK),
        Column("net", "Network (TCP)", 104, lambda o: fmt.mbps(o.net), lambda o: o.net, True, share(lambda o: o.net, lambda: 12e6), TCP, True, missing=NO_NET),
        Column("gpu", "GPU", 78, lambda o: fmt.pct(o.gpu), lambda o: o.gpu, True, share(lambda o: o.gpu, lambda: 70), "Highest use of any part of any graphics card.\n" + NO_GPU, True, missing=NO_GPU),
        Column("gpu_engine", "GPU engine", 128, lambda o: o.gpu_engine if o.gpu else "", least=60),
    ]


def set_totals(table, s):
    """The large percentages in the header."""
    net = 0.0
    for a in s.nets:
        if a.physical and a.up and a.speed:      # of a link of unknown speed there is no saying how full it is
            net = max(net, 100 * (a.sent + a.received) * 8 / a.speed)
    gpus = [c.use for c in s.cards if c.use is not None]
    totals = {"cpu": f"{s.cpu:.0f}%", "mem": f"{100 * s.mem['Used'] / s.mem['MemTotal']:.0f}%", "disk": f"{max((d.active for d in s.disks), default=0):.0f}%",
              "net": f"{min(100, net):.0f}%", "gpu": f"{max(gpus):.0f}%" if gpus else ""}
    for c in table.columns:
        c.total = totals.get(c.key, "")


ICON = {"app": "app", "background": "exe", "system": "gear"}


def group_icon(g):
    return (g.icon, "kernel" if g.main.pid == 2 else ICON[g.kind])


class Processes(Page):
    title = "Processes"
    KINDS = (("app", "Apps"), ("background", "Background processes"), ("system", "System processes"))

    def __init__(self, window):
        super().__init__(window)
        self.run_button()
        self.c_end = self.command("end", "End task", "Close the selected app or process (Alt+E or Delete)", self.end_task)
        self.command("view", "View", "Grouping and expanding", menu=self._view_menu)
        self.table = Tree("processes", usage_columns(self), ("name", False), big_header=True)
        self.open = set()
        self.table.sorted.connect(self.show_data)
        self.table.toggled.connect(self._toggle)
        self.table.activated.connect(lambda r: self._toggle(r) if r.kids else None)
        self.table.selected.connect(self._picked)
        self.table.remove.connect(lambda r: self.end_task())
        self.table.menu_for.connect(self._menu)
        self.box.addWidget(self.table, 1)
        self._picked(None)

    def main(self):
        return self.table

    def _picked(self, row):
        self.c_end.setEnabled(row is not None)

    def _toggle(self, r):
        self.open ^= {r.id}
        self.show_data()

    def _view_menu(self):
        m = FluentMenu(self)
        m.item("Group by type", lambda: self._by_type(not S["by_type"]), mark="check", checked=S["by_type"])
        m.addSeparator()
        m.item("Expand all", lambda: self._all(True))
        m.item("Collapse all", lambda: self._all(False))
        return m

    def _by_type(self, on):
        S["by_type"] = on
        self.show_data()

    def _all(self, on):
        self.open = {g.key for g in self.snap.groups if len(g.procs) > 1} if on and self.snap else set()
        self.show_data()

    def show_data(self):
        s, t = self.snap, self.table
        if s is None:
            return
        set_totals(t, s)
        find, groups = self.find, s.groups
        if find:
            groups = [g for g in groups if matches(find, g.name, publisher(g.entry), *g.titles) or any(matches(find, p.name, p.pid) for p in g.procs)]
        rows = []
        for kind, title in self.KINDS if S["by_type"] else (("", ""),):
            part = [g for g in groups if not kind or g.kind == kind]
            if kind and part:
                rows.append(Row(kind, None, f"{title} ({len(part)})", header=True))
            for g in t.sort(part):
                many = len(g.procs) > 1
                opened = many and g.key in self.open
                rows.append(Row(g.key, g, f"{g.name} ({len(g.procs)})" if many else g.name, group_icon(g), kids=many, open_=opened))
                if opened:
                    rows += [Row(p.key, p, apps.child_name(g, p), group_icon(g) if g.kind == "app" else ("", ICON[g.kind]), 1) for p in t.sort(g.procs)]
        t.empty = "No processes match your search." if find else ""
        t.set_rows(rows)

    def _targets(self, r):
        return list(r.obj.procs) if isinstance(r.obj, apps.Group) else [r.obj]

    def end_task(self):
        r = self.table.row()
        if r:
            self.win.end(self._targets(r), r.obj.name)

    def _menu(self, r, pos):
        g = r.obj if isinstance(r.obj, apps.Group) else None
        p = g.main if g else r.obj
        m = FluentMenu(self)
        if r.kids:
            m.item("Collapse" if r.open else "Expand", lambda: self._toggle(r))
            m.addSeparator()
        targets, name = self._targets(r), r.obj.name
        m.item("End task", lambda: self.win.end(targets, name), "end", "Delete")
        m.addSeparator()
        m.item("Go to details", lambda: self.win.go_details(p.pid), "details")
        m.item("Open file location", lambda: actions.show_file(p.exe), "open", enabled=bool(p.exe))
        m.item("Search online", lambda: self.win.search_online(name), "search")
        m.addSeparator()
        m.item("Copy", lambda: QApplication.clipboard().setText(self.table.line(r)), "copy", "Ctrl+C")
        m.open_at(pos)


# ---------------------------------------------------------------------- performance
class Performance(Page):
    title = "Performance"

    def __init__(self, window):
        super().__init__(window)
        self.run_button()
        self.command("more", "", "More options", menu=self.menu_factory)
        self.series, self.cpu_info, self.reader = window.sampler.series, procfs.cpu_info(), Reader(self)
        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.list, self.view = PartList(self), PartView(self)
        self.list.setFixedWidth(262)
        self.list.picked.connect(self._pick)
        lay.addWidget(self.list)
        lay.addWidget(ViewScroll(self.view), 1)
        self.box.addLayout(lay, 1)
        self.wanted = S["perf_item"]

    def main(self):
        return self.list

    def span(self):
        ms = SPEEDS[S["speed"]] or 1000
        sec = 60 * ms // 1000
        return f"{sec} seconds" if sec <= 90 else f"{sec // 60} minutes"

    def watched(self):
        return self.view.part.name if self.view.part.kind == "gpu" else None

    def _pick(self, part):
        S.put_quiet("perf_item", part.key)
        self.view.show_part(part)

    def show_data(self):
        if self.snap is None:
            return
        parts = parts_of(self.snap)
        self.list.set_parts(parts)
        if self.wanted:
            here = {x.key for x in parts}
            self.list.pick(self.wanted if self.wanted in here else "cpu")
            self.wanted = None
        self.view.refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.list.setFixedWidth(262 if self.width() > 760 else 200)

    def _cores(self, on):
        S["cores"] = on
        self.view.refresh()

    def menu_factory(self):
        m = FluentMenu(self)
        if self.view.part.kind == "cpu":
            sub = m.sub("Change graph to", "performance")
            sub.item("Overall utilization", lambda: self._cores(False), mark="bullet", checked=not S["cores"])
            sub.item("Logical processors", lambda: self._cores(True), mark="bullet", checked=S["cores"])
            m.addSeparator()
        m.item("Copy", lambda: QApplication.clipboard().setText(self.view.as_text()), "copy", "Ctrl+C")
        return m

    def menu(self, pos):
        self.menu_factory().open_at(pos)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_C and e.modifiers() == Qt.ControlModifier:
            QApplication.clipboard().setText(self.view.as_text())
        else:
            super().keyPressEvent(e)


# ---------------------------------------------------------------------- app history
class App:
    __slots__ = ("name", "icon", "cpu", "read", "write", "down", "up")

    def __init__(self, name, d):
        self.name, self.icon = name, d["icon"]
        self.cpu, self.read, self.write, self.down, self.up = (d[k] for k in ("cpu", "read", "write", "down", "up"))


class AppHistory(Page):
    title = "App history"

    def __init__(self, window):
        super().__init__(window)
        self.run_button()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setFont(T.font(12))
        self.clear = LinkButton("Delete usage history")
        self.clear.setFocusPolicy(Qt.TabFocus)
        self.clear.clicked.connect(self._clear)
        top = QVBoxLayout()
        top.setContentsMargins(20, 0, 20, 10)
        top.setSpacing(4)
        top.addWidget(self.note)
        top.addWidget(self.clear)
        self.box.addLayout(top)
        share = lambda k, full: lambda o: getattr(o, k) / full if getattr(o, k) else None    # noqa: E731
        amount = lambda k: lambda o: fmt.usage(getattr(o, k))       # noqa: E731
        self.table = Table("history", [
            Column("name", "Name", 280, lambda o: o.name, least=140),
            Column("cpu", "CPU time", 96, lambda o: fmt.clock(o.cpu), lambda o: o.cpu, True, share("cpu", 3600), "Processor time used", True),
            Column("read", "Disk read", 104, amount("read"), lambda o: o.read, True, share("read", 5e9), "Read from disk", True),
            Column("write", "Disk written", 104, amount("write"), lambda o: o.write, True, share("write", 5e9), "Written to disk", True),
            Column("down", "Download (TCP)", 118, amount("down"), lambda o: o.down, True, share("down", 1e9), TCP + "\nCounted only while Task Manager is open.", True),
            Column("up", "Upload (TCP)", 104, amount("up"), lambda o: o.up, True, share("up", 1e9), TCP + "\nCounted only while Task Manager is open.", True),
        ], ("cpu", True))
        self.table.sorted.connect(self.show_data)
        self.table.menu_for.connect(self._menu)
        self.box.addWidget(self.table, 1)

    def main(self):
        return self.table

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        """Just as high as the text needs; the layout alone would give it half the page."""
        self.note.setFixedHeight(max(16, self.note.heightForWidth(max(100, self.width() - 40))))

    def show_data(self):
        h = self.win.sampler.history
        if h is None:
            return
        self.note.setStyleSheet(f"color: {T.css('text2')}")
        self.note.setText(f"Resource use by your programs since {time.strftime('%d %B %Y, %H:%M', time.localtime(h.since))}. Linux keeps no such record itself, so programs are counted while Task Manager "
                          "is open. For programs that were already running, processor time and disk use since they started are included. Programs that ran only while it was closed are missing.")
        self._fit()
        rows = [App(k, dict(v)) for k, v in list(h.apps.items()) if not self.find or matches(self.find, k)]
        self.table.empty = "No apps match your search." if self.find else ""
        self.table.set_rows([Row(a.name, a, a.name, (a.icon, "exe")) for a in self.table.sort(rows)])

    def _clear(self):
        if self.win.ask_user("Delete usage history", "Delete the recorded usage of all apps?", "Programs that are running now are counted from this moment on.", "Delete"):
            self.win.sampler.forget_history()
            QTimer.singleShot(150, self.show_data)

    def _menu(self, r, pos):
        m = FluentMenu(self)
        m.item("Search online", lambda: self.win.search_online(r.obj.name), "search")
        m.item("Copy", lambda: QApplication.clipboard().setText(self.table.line(r)), "copy", "Ctrl+C")
        m.open_at(pos)


# --------------------------------------------------------------------- startup apps
class Startup(Page):
    title = "Startup apps"
    live = False

    def __init__(self, window):
        super().__init__(window)
        self.bios = QLabel()
        self.bios.setFont(T.font(12))
        self.row.addWidget(self.bios)
        self.row.addSpacing(10)
        self.run_button()
        self.c_on = self.command("ok", "Enable", "Start the selected app when you sign in", lambda: self._set(True))
        self.c_off = self.command("ban", "Disable", "Do not start the selected app when you sign in", lambda: self._set(False))
        self.command("view", "View", "Choose what is listed", menu=self._view_menu)
        self.table = Table("startup", [
            Column("name", "Name", 270, lambda i: i.name, least=140),
            Column("status", "Status", 110, lambda i: i.status, tip="'Not used here' means that this desktop skips the entry even though it is switched on."),
            Column("source", "Installed by", 100, lambda i: i.source, tip="'System' entries come with a package and apply to all users.\nDisabling one changes it only for you."),
            Column("command", "Command", 420, lambda i: i.command),
        ], ("name", False))
        self.table.sorted.connect(self.show_data)
        self.table.selected.connect(self._picked)
        self.table.activated.connect(lambda r: self._set(not r.obj.enabled))
        self.table.menu_for.connect(self._menu)
        self.box.addWidget(self.table, 1)
        self.items, self.seconds = [], None
        self._picked(None)

    def main(self):
        return self.table

    def opened(self):
        if self.seconds is None:
            self.seconds = 0
            in_background(startup.firmware_seconds, self._bios)
        self.reload()

    def _bios(self, sec, error):
        self.seconds = sec or 0
        self.bios.setStyleSheet(f"color: {T.css('text2')}")
        self.bios.setText(f"Last BIOS time: {sec:.1f} seconds" if sec else "")

    def reload(self):
        self.items = startup.items()
        self.show_data()

    def show_data(self):
        items = [i for i in self.items if S["startup_all"] or not i.hidden]
        if self.find:
            items = [i for i in items if matches(self.find, i.name, i.command, i.file)]
        self.table.empty = "No startup apps match your search." if self.find else "There are no startup apps."
        self.table.set_rows([Row(i.file, i, i.name, (i.icon, "app"), dim=i.status != "Enabled") for i in self.table.sort(items)])
        self._picked(self.table.row())

    def _view_menu(self):
        m = FluentMenu(self)
        m.item("Show parts of the desktop", self._all, mark="check", checked=S["startup_all"])
        return m

    def _all(self):
        S["startup_all"] = not S["startup_all"]
        self.show_data()

    def _picked(self, r):
        self.c_on.setEnabled(bool(r) and not r.obj.enabled)
        self.c_off.setEnabled(bool(r) and r.obj.enabled)

    def _set(self, on):
        r = self.table.row()
        if r is None or r.obj.enabled == on:
            return
        i = r.obj
        if not on and i.hidden and not self.win.ask_user("Startup apps", f"Do you want to disable '{i.name}'?", "This is a part of your desktop. Without it, some features may stop working after you sign in again.", "Disable"):
            return
        try:
            startup.set_enabled(i, on)
        except (OSError, ValueError) as e:
            self.win.tell("Startup apps", f"'{i.name}' could not be changed.", str(e))
        self.reload()

    def _menu(self, r, pos):
        i = r.obj
        m = FluentMenu(self)
        m.item("Disable" if i.enabled else "Enable", lambda: self._set(not i.enabled), "ban" if i.enabled else "ok")
        m.addSeparator()
        m.item("Open file location", lambda: actions.show_file(i.path), "open")
        m.item("Search online", lambda: self.win.search_online(i.name), "search")
        m.addSeparator()
        m.item("Copy", lambda: QApplication.clipboard().setText(self.table.line(r)), "copy", "Ctrl+C")
        if i.reason:
            m.addSeparator()
            m.item(i.reason, enabled=False)
        m.open_at(pos)


# ---------------------------------------------------------------------------- users
def logged_in():
    """uids with a session, from the login manager; from the login record without it."""
    out = set()
    try:
        for n in os.listdir("/run/systemd/sessions"):
            if n.endswith(".ref"):
                continue
            d = dict(x.split("=", 1) for x in procfs.read("/run/systemd/sessions/" + n).splitlines() if "=" in x)
            if d.get("CLASS", "user").startswith("user") and d.get("STATE") != "closing":
                out.add(int(d["UID"]))
    except (OSError, ValueError, KeyError):
        pass
    return out or {ME}


class Person:
    def __init__(self, uid, groups):
        self.uid, self.name, self.groups = uid, procfs.user_name(uid), groups
        self.key = ("user", uid)
        procs = [p for g in groups for p in g.procs]
        self.count = len(procs)
        self.cpu, self.mem = sum(p.cpu for p in procs), sum(p.mem for p in procs)
        self.disk, self.net, self.gpu = (apps.total(getattr(p, k) for p in procs) for k in ("disk", "net", "gpu"))
        self.gpu_engine = max(procs, key=lambda p: p.gpu or 0).gpu_engine if procs else ""


class Users(Page):
    title = "Users"

    def __init__(self, window):
        super().__init__(window)
        self.run_button()
        self.c_end = self.command("end", "End task", "Close the selected app or process (Alt+E or Delete)", self.end_task)
        self.command("person", "Manage user accounts", "Open the user settings of your desktop", self._accounts)
        self.table = Tree("users", usage_columns(self, "User"), ("cpu", True), big_header=True)
        self.open = {("user", ME)}
        self.table.sorted.connect(self.show_data)
        self.table.toggled.connect(self._toggle)
        self.table.activated.connect(lambda r: self._toggle(r) if r.kids else None)
        self.table.selected.connect(self._picked)
        self.table.remove.connect(lambda r: self.end_task())
        self.table.menu_for.connect(self._menu)
        self.box.addWidget(self.table, 1)
        self.people, self.looked = {ME}, 0
        self._picked(None)

    def main(self):
        return self.table

    def _picked(self, r):
        self.c_end.setEnabled(bool(r) and isinstance(r.obj, apps.Group))

    def _toggle(self, r):
        self.open ^= {r.id}
        self.show_data()

    def _accounts(self):
        ours = shutil.which("win11-settings") or shutil.which("win11-settings", path=os.path.expanduser("~/.local/bin"))
        if ours:
            return actions.run(shlex.join([ours, "accounts"]))
        for page in ("users", "user-accounts", "system"):
            try:
                return actions.run(f"gnome-control-center {page if page != 'users' else 'system users'}")
            except OSError as e:
                return self.win.tell("Users", "The settings could not be opened.", str(e))

    def show_data(self):
        s, t = self.snap, self.table
        if s is None:
            return
        if s.when - self.looked > 5:
            self.people, self.looked = logged_in(), s.when
        set_totals(t, s)
        by = {}
        for g in s.groups:
            by.setdefault(g.main.uid, []).append(g)
        rows = []
        for u in t.sort([Person(uid, by.get(uid, [])) for uid in self.people]):
            groups = [g for g in u.groups if not self.find or matches(self.find, g.name, u.name) or any(matches(self.find, p.pid) for p in g.procs)]
            if self.find and not groups:
                continue
            opened = u.key in self.open
            rows.append(Row(u.key, u, f"{u.name} ({u.count})", ("", "user"), kids=True, open_=opened))
            if opened:
                rows += [Row(g.key, g, f"{g.name} ({len(g.procs)})" if len(g.procs) > 1 else g.name, group_icon(g), 1) for g in t.sort(groups)]
        t.empty = "Nothing matches your search." if self.find else ""
        t.set_rows(rows)

    def end_task(self):
        r = self.table.row()
        if r and isinstance(r.obj, apps.Group):
            self.win.end(list(r.obj.procs), r.obj.name)

    def _menu(self, r, pos):
        m = FluentMenu(self)
        if r.kids:
            m.item("Collapse" if r.open else "Expand", lambda: self._toggle(r))
        else:
            g = r.obj
            m.item("End task", lambda: self.win.end(list(g.procs), g.name), "end", "Delete")
            m.addSeparator()
            m.item("Go to details", lambda: self.win.go_details(g.main.pid), "details")
        m.addSeparator()
        m.item("Copy", lambda: QApplication.clipboard().setText(self.table.line(r)), "copy", "Ctrl+C")
        m.open_at(pos)


# -------------------------------------------------------------------------- details
class Details(Page):
    title = "Details"
    SHOWN = ["name", "pid", "status", "user", "cpu", "mem", "cmdline"]

    def __init__(self, window):
        super().__init__(window)
        self.run_button()
        self.c_end = self.command("end", "End task", "End the selected process (Alt+E or Delete)", self.end_task)
        self.command("view", "View", "Choose columns", menu=self._columns_menu)
        self.boot = procfs.boot_time()
        self.all = [
            Column("name", "Name", 200, lambda p: p.name, least=100),
            Column("pid", "PID", 76, lambda p: str(p.pid), lambda p: p.pid, True),
            Column("ppid", "Parent PID", 80, lambda p: str(p.ppid), lambda p: p.ppid, True),
            Column("status", "Status", 116, lambda p: p.status, tip="Most programs are 'Sleeping': they wait for something to do."),
            Column("user", "User name", 104, lambda p: p.user),
            Column("cpu", "CPU", 58, lambda p: f"{p.cpu:02.0f}", lambda p: p.cpu, True, tip="Percent of all processor cores together", down=True),
            Column("time", "CPU time", 84, lambda p: fmt.clock(p.ticks / procfs.TICK), lambda p: p.ticks, True, tip="Processor time since the process started", down=True),
            Column("mem", "Memory", 100, lambda p: fmt.kb(p.mem), lambda p: p.mem, True, tip="Memory used by the process itself, without what it shares", down=True),
            Column("rss", "Working set", 100, lambda p: fmt.kb(p.rss), lambda p: p.rss, True, tip="All memory in use by the process, with what it shares ('RSS')", down=True),
            Column("threads", "Threads", 72, lambda p: str(p.threads), lambda p: p.threads, True, down=True),
            Column("priority", "Base priority", 104, lambda p: actions.priority_name(p.nice, p.rt), lambda p: -100 if p.rt else p.nice),
            Column("read", "Disk read", 96, lambda p: fmt.size(p.read_total), lambda p: p.read_total, True, tip="Since the process started", down=True, missing=NO_DISK),
            Column("written", "Disk written", 96, lambda p: fmt.size(p.write_total), lambda p: p.write_total, True, tip="Since the process started", down=True, missing=NO_DISK),
            Column("gpu", "GPU", 64, lambda p: fmt.pct(p.gpu, 0), lambda p: p.gpu, True, down=True, missing=NO_GPU),
            Column("gpu_mem", "GPU memory", 96, lambda p: fmt.kb(p.gpu_mem), lambda p: p.gpu_mem, True, down=True, missing=NO_GPU),
            Column("started", "Started", 130, lambda p: time.strftime("%d %b, %H:%M:%S", time.localtime(self.boot + p.start / procfs.TICK)), lambda p: p.start, down=True),
            Column("exe", "Image path", 260, lambda p: p.exe or "—", lambda p: p.exe, missing="Linux shows the program file only for your own programs."),
            Column("cmdline", "Command line", 420, lambda p: p.cmdline or ("Kernel thread" if p.kernel else "")),
        ]
        shown = S["details_columns"] if isinstance(S["details_columns"], list) else self.SHOWN
        self.table = Table("details", self._chosen(shown), ("name", False))
        self.table.sorted.connect(self.show_data)
        self.table.selected.connect(lambda r: self.c_end.setEnabled(r is not None))
        self.table.remove.connect(lambda r: self.end_task())
        self.table.menu_for.connect(self._menu)
        self.table.header_menu.connect(lambda pos: self._columns_menu().open_at(pos))
        self.box.addWidget(self.table, 1)
        self.c_end.setEnabled(False)
        self.goal = None

    def main(self):
        return self.table

    def _chosen(self, keys):
        return [c for c in self.all if c.key in keys or c.key == "name"]

    def _columns_menu(self):
        m, on = FluentMenu(self), {c.key for c in self.table.columns}
        for c in self.all[1:]:
            m.item(c.title, lambda k=c.key: self._column(k), mark="check", checked=c.key in on)
        return m

    def _column(self, key):
        on = {c.key for c in self.table.columns} ^ {key}
        S["details_columns"] = [c.key for c in self.all if c.key in on]
        self.table.set_columns(self._chosen(on))
        self.show_data()

    def show_data(self):
        s, t = self.snap, self.table
        if s is None:
            return
        procs = list(s.procs.values())
        if self.find:
            procs = [p for p in procs if matches(self.find, p.name, p.pid, p.cmdline, p.user, p.app.name if p.app else "")]
        t.empty = "No processes match your search." if self.find else ""
        t.set_rows([Row(p.key, p, p.name, (p.app.icon if p.app and p.app.kind != "system" else "", "kernel" if p.kernel else ICON[p.app.kind] if p.app else "exe")) for p in t.sort(procs)])
        if self.goal is not None:
            r = next((r for r in t.rows if r.obj.pid == self.goal), None)
            self.goal = None
            if r:
                t.select(r.id)

    def go(self, pid):
        self.goal = pid
        self.show_data()

    def end_task(self):
        r = self.table.row()
        if r:
            self.win.end([r.obj], r.obj.name, ask=True)

    def _menu(self, r, pos):
        p = r.obj
        m = FluentMenu(self)
        m.item("End task", lambda: self.win.end([p], p.name, ask=True), "end", "Delete")
        m.item("End process tree", lambda: self.win.end_tree(p), "tree")
        m.addSeparator()
        sub, now = m.sub("Set priority", "priority", not p.kernel), actions.priority_name(p.nice, p.rt)
        for name, nice in actions.PRIORITIES:
            sub.item(name, lambda n=nice, t=name: self.win.set_priority(p, n, t), mark="bullet", checked=name == now)
        m.addSeparator()
        m.item("Open file location", lambda: actions.show_file(p.exe), "open", enabled=bool(p.exe))
        m.item("Search online", lambda: self.win.search_online(p.name), "search")
        service = p.cgroup.rpartition("/")[2] if p.cgroup.endswith(".service") else ""
        m.item("Go to service", lambda: self.win.go_service(service, "/user@" in p.cgroup), "services", enabled=bool(service) and not service.startswith("user@"))
        m.addSeparator()
        copy = m.sub("Copy", "copy")
        copy.item("Row", lambda: QApplication.clipboard().setText(self.table.line(r)), shortcut="Ctrl+C")
        copy.item("PID", lambda: QApplication.clipboard().setText(str(p.pid)))
        copy.item("Command line", lambda: QApplication.clipboard().setText(p.cmdline), enabled=bool(p.cmdline))
        copy.item("Path", lambda: QApplication.clipboard().setText(p.exe), enabled=bool(p.exe))
        m.open_at(pos)


# ------------------------------------------------------------------------- services
class Services(Page):
    title = "Services"
    EVERY = 4               # seconds between looks while the page is open

    def __init__(self, window):
        super().__init__(window)
        self.run_button()
        self.c_start = self.command("play", "Start", "Start the selected service", lambda: self._act("Start"))
        self.c_stop = self.command("stop", "Stop", "Stop the selected service", lambda: self._act("Stop"))
        self.c_restart = self.command("refresh", "Restart", "Stop and start the selected service", lambda: self._act("Restart"))
        self.c_more = self.command("info", "Properties", "More about the selected service, and its log", self.properties)
        self.table = Table("services", [
            Column("name", "Name", 270, lambda s: s.title, least=140),
            Column("pid", "PID", 76, lambda s: str(s.pid) if s.pid else "", lambda s: s.pid or None, True),
            Column("description", "Description", 330, lambda s: s.description),
            Column("status", "Status", 88, lambda s: s.status, tip="'Finished' services did their work once and ended, as intended."),
            Column("startup", "Startup type", 104, lambda s: s.startup, tip="Automatic: starts by itself.  Manual: starts only when asked.\nWhen needed: started by another part of the system.  Blocked: cannot be started."),
            Column("scope", "Group", 80, lambda s: s.scope, tip="System services run for the whole computer, user services for you."),
        ], ("name", False))
        self.table.sorted.connect(self.show_data)
        self.table.selected.connect(self._picked)
        self.table.menu_for.connect(self._menu)
        self.table.activated.connect(lambda r: self.properties(r.obj))
        self.box.addWidget(self.table, 1)
        self.items, self.asked, self.asking, self.goal, self.busy = None, -99, False, None, set()
        self.table.empty = "Looking up services…"
        self._picked(None)

    def main(self):
        return self.table

    def opened(self):
        self.reload()

    def reload(self, files=True):
        if self.asking:
            return
        from . import services
        self.asking, self.asked = True, time.monotonic()
        in_background(lambda: services.all_services(files), self._got)

    def _got(self, r, error):
        self.asking = False
        self.items, problems = r if r else ([], [str(error)])
        self.table.empty = "\n".join(problems) or "No services match your search."
        self.show_data()

    def tick(self, s):
        self.snap = s
        if time.monotonic() - self.asked > self.EVERY:
            self.reload(False)

    def show_data(self):
        if self.items is None:
            return
        items = [s for s in self.items if not self.find or matches(self.find, s.name, s.title, s.description, s.pid)]
        self.table.set_rows([Row(s.key, s, icon=("", "gear"), dim=not s.running) for s in self.table.sort(items)])
        if self.goal:
            goal, self.goal = self.goal, None
            if self.table.at(goal) is not None:
                self.table.select(goal)
        self._picked(self.table.row())

    def go(self, name, user):
        self.goal = ("User" if user else "System", name)
        self.show_data()

    def _picked(self, r):
        s = r.obj if r else None
        free = s is not None and s.key not in self.busy
        self.c_start.setEnabled(free and not s.running and s.startup != "Blocked")
        self.c_stop.setEnabled(free and s.running)
        self.c_restart.setEnabled(free and s.running)
        self.c_more.setEnabled(s is not None)

    def properties(self, s=None):
        from .properties import ServiceProperties
        r = self.table.row()
        s = s or (r.obj if r else None)
        if s is not None:
            ServiceProperties(self, s).open()

    def _act(self, verb, s=None):
        r = self.table.row()
        s = s or (r.obj if r else None)
        if s is None or s.key in self.busy:
            return
        name = s.title
        if verb != "Start" and s.critical and not self.win.ask_user("Services", f"Do you want to {verb.lower()} '{name}'?",
                                                                    "The system or your session depends on this service. You could lose your connection, be signed out or lose unsaved work.", verb, True):
            return
        from . import services
        self.busy.add(s.key)
        self._picked(r)

        def done(result, error):
            self.busy.discard(s.key)
            if error:
                text = f"'{name}' could not be {dict(Start='started', Stop='stopped', Restart='restarted')[verb]}."
                if not getattr(error, "has_log", False):
                    self.win.tell("Services", text, str(error))
                elif message(self.win, "Services", text, "error", (("Show log", True, False), ("Close", False, True)), str(error)):
                    self.properties(s)
            self.reload(False)
        in_background(lambda: services.manager(s.scope).act(verb, s.name), done)

    def _menu(self, r, pos):
        s, free = r.obj, r.obj.key not in self.busy
        m = FluentMenu(self)
        m.item("Start", lambda: self._act("Start", s), "play", enabled=free and not s.running and s.startup != "Blocked")
        m.item("Stop", lambda: self._act("Stop", s), "stop", enabled=free and s.running)
        m.item("Restart", lambda: self._act("Restart", s), "refresh", enabled=free and s.running)
        m.addSeparator()
        m.item("Go to details", lambda: self.win.go_details(s.pid), "details", enabled=bool(s.pid))
        m.item("Search online", lambda: self.win.search_online(s.name), "search")
        m.addSeparator()
        m.item("Copy", lambda: QApplication.clipboard().setText(self.table.line(r)), "copy", "Ctrl+C")
        m.addSeparator()
        m.item("Properties", lambda: self.properties(s), "info", "Alt+Enter")
        m.open_at(pos)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.AltModifier:
            self.properties()
        else:
            super().keyPressEvent(e)


# ------------------------------------------------------------------------- settings
class SettingsPage(Page):
    title = "Settings"
    live = False

    def __init__(self, window):
        super().__init__(window)
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(20, 4, 24, 24)
        col.setSpacing(6)

        def section(text):
            lab = QLabel(text)
            lab.setFont(T.font(13, QFont.DemiBold))
            col.addSpacing(8)
            col.addWidget(lab)
            col.addSpacing(2)

        def choice(key, icon, title, text, choices):
            b = DropButton(choices, S[key])
            b.chosen.connect(lambda v: S.__setitem__(key, v))
            col.addWidget(Card(icon, title, text, b))
            return b
        section("General")
        self.start = choice("start", "home_page", "Default start page", "The page Task Manager opens with", [(k, t) for k, _, t in window.PAGES if k != "settings"])
        self.speed = choice("speed", "speed", "Real time update speed", "How often figures are measured. Hold Ctrl to pause for a moment",
                            [("high", "High"), ("normal", "Normal"), ("low", "Low"), ("paused", "Paused")])
        section("Window management")
        self.top = Switch(S["topmost"])
        self.top.toggled.connect(lambda on: S.__setitem__("topmost", on))
        col.addWidget(Card("topmost", "Always on top", "Keep Task Manager above other windows", self.top))
        section("Appearance")
        self.theme = choice("theme", "theme", "App theme", "", [("system", "Use system setting"), ("light", "Light"), ("dark", "Dark")])
        section("What Linux does not show")
        for icon, title, text in (
                ("performance", "Network use counts TCP only", "UDP traffic, such as HTTP/3 video and most calls, is included for each adapter on the Performance page but cannot be told apart per program."),
                ("users", "Programs of other users and the system", "Their disk, network and GPU use is hidden from normal users and is shown as '—'. Processor and memory use are complete."),
                ("history", "App history", "Linux keeps no record per app. Task Manager counts while it is open."),
                ("details", "Memory speed and slots, startup impact", "The first needs administrator rights. The second is not measured on Linux.")):
            col.addWidget(Card(icon, title, text, None))
        section("About")
        col.addWidget(Card("info", "Task Manager for Linux", f"Version {__version__}. In the style of Windows 11. Not made by or connected with Microsoft.", None))
        col.addStretch(1)
        area = QScrollArea()
        area.setFrameShape(QScrollArea.NoFrame)
        area.setVerticalScrollBar(FluentScrollBar(Qt.Vertical, area))
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea { background: transparent; }")
        area.setWidget(body)
        area.setFocusPolicy(Qt.NoFocus)
        area.viewport().setAutoFillBackground(False)
        body.setAutoFillBackground(False)
        self.box.addWidget(area, 1)

    def main(self):
        return self.start

    def filter(self, text):
        pass
