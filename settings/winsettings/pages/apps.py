"""Apps: installed apps, default apps, startup apps."""
import os

from gi.repository import Gio
from PyQt5.QtCore import QDateTime, QLocale, QTimer
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import packages, startup, system
from ..controls import DropButton, Expander, InfoBar, Label, Page, PickDialog, Row, Spinner, Switch, clear_layout
from ..forms import Form
from ..machine import size_text
from ..manager import M
from ..widgets import FlatButton, FluentMenu, PushButton, TextField
from . import appoptions
from .notifications import app_icon

FOUND = {"apps": None}


def type_name(mime, extensions):
    """'.pdf' for a file type, 'mailto:' for a link type."""
    if mime.startswith("x-scheme-handler/"):
        return mime.split("/", 1)[1] + ":"
    return "  ".join(dict.fromkeys(extensions)) or mime


def matching_types(types, text):
    """Types whose extension, name or description has what was typed; exact and leading matches first."""
    want = text.strip().casefold().rstrip(":")
    if not want:
        return []
    bare = want.lstrip(".*")
    ranked = []
    for t, about, ext in types:
        names = [e.lstrip(".").casefold() for e in ext]
        if t.startswith("x-scheme-handler/"):
            names.append(t.split("/", 1)[1].casefold())
        if bare in names:
            rank = 0
        elif any(n.startswith(bare) for n in names):
            rank = 1
        elif not want.startswith(".") and (want in (about or "").casefold() or want in t.casefold()):
            rank = 2
        else:
            continue
        ranked.append((rank, type_name(t, ext), (t, about, ext)))
    return [x for _, _, x in sorted(ranked, key=lambda x: x[:2])]


def type_picture(app):
    icon = app.get_icon() if app else None
    return app_icon(icon.to_string() if icon else "application-x-executable")


class Apps(Page):
    def build(self):
        self.link("apps", "Installed apps", "Uninstall, find and sort the apps on your PC", "installed-apps")
        self.link("defaults", "Default apps", "Defaults for file and link types, other defaults", "default-apps")
        self.link("startup", "Startup", "Apps that start automatically when you sign in", "startup")
        if system.has("snap-store") or system.has("gnome-software") or os.path.exists("/snap/bin/snap-store"):
            self.link("download", "Get more apps", "Open App Center",
                      lambda: system.start(["snap-store" if system.has("snap-store") else "gnome-software"]))
        self.link("globe", "File types and links", "Which app opens each kind of file", "default-apps")


class Installed(Page):
    SORTS = [("name", "Name (A to Z)"), ("size", "Size (Large to small)"), ("date", "Date installed")]
    STEP = 40

    def build(self):
        bar = self.add(Row("", "", ""))
        bar.paintEvent = lambda e: None
        bar.setMinimumHeight(48)
        bar.lay.setContentsMargins(0, 6, 0, 6)
        self.find = TextField()
        self.find.setPlaceholderText("Search apps")
        self.find.setMinimumWidth(160)
        self.find.setMaximumWidth(320)
        self.sort = DropButton(self.SORTS, "name")
        self.sort.setAccessibleName("Sort by")
        bar.lay.insertWidget(0, self.find, 3)
        bar.lay.addWidget(self.only_wide(Label("Sort by:", 14, "text2"), 560))
        bar.lay.addWidget(self.sort)
        self.count = self.add(Label("", 12, "text2"))
        self.count.setContentsMargins(2, 4, 0, 6)
        self.wait = self.row("apps", "Looking for apps", "", Spinner(18))
        self.none = self.row("search", "No apps found", "Try another word.")
        self.none.hide()
        self.rows, self.apps, self.busy, self.shown = {}, FOUND["apps"], set(), self.STEP
        self.typing = QTimer(self, singleShot=True, interval=120, timeout=self.fill)
        self.find.textChanged.connect(lambda: self.typing.start())
        self.sort.chosen.connect(lambda v: self.fill())
        self.verticalScrollBar().valueChanged.connect(self._more)
        if self.apps:
            self.fill()

    def opened(self):
        system.work(packages.installed, self._have)

    def _have(self, apps, error):
        if error:
            self.win.complain(error, "The list of apps could not be read.")
            return
        self.apps = FOUND["apps"] = apps
        self.wait.hide()
        have = {a.id for a in apps}
        for gone in set(self.rows) - have:
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for a in apps:
            if a.id in self.rows:
                self.rows[a.id].app = a
        self.fill()

    def _more(self, v):
        """Rows are made as they are scrolled to: a computer can have hundreds of apps."""
        if v > self.verticalScrollBar().maximum() - 400 and self.shown < self.total:
            self.shown += self.STEP
            self.fill(keep=True)

    total = 0

    def fill(self, keep=False):
        if self.apps is None:
            return
        if not keep:
            self.shown = self.STEP
        words = self.find.text().casefold().split()
        apps = [a for a in self.apps if all(w in f"{a.name} {a.publisher} {a.package}".casefold() for w in words)]
        if self.sort.value == "size":
            apps.sort(key=lambda a: -a.size)
        elif self.sort.value == "date":
            apps.sort(key=lambda a: -a.date)
        self.total = len(apps)
        self.wait.hide()
        self.none.setVisible(not apps)
        self.count.setText(f"{len(apps)} app{'s' * (len(apps) != 1)} found")
        base = self.col.indexOf(self.none) + 1
        wanted = [a.id for a in apps[:self.shown]]
        for i, r in self.rows.items():
            r.setVisible(i in wanted)
        for n, a in enumerate(apps[:self.shown]):
            r = self.rows.get(a.id) or self._row(a)
            if self.col.indexOf(r) != base + n:
                self.col.removeWidget(r)
                self.col.insertWidget(base + n, r)
            r.show()

    def _row(self, a):
        more = FlatButton("more", "", "More options", mono=True, pad=8)
        size = Label(size_text(a.size) if a.size else "", 12, "text2")
        r = Row("", a.name, self.describe(a), [size, more], picture=app_icon(a.icon))
        r.app = a
        more.setAccessibleName(f"More options for {a.name}")
        more.attach_menu(lambda: self.menu(r.app))
        self.rows[a.id] = r
        return r

    @staticmethod
    def describe(a):
        kind = {"system": "", "snap": "Snap", "flatpak": "Flatpak", "file": "Added by hand"}[a.source]
        maker = "" if a.publisher.startswith("Ubuntu Developers") else a.publisher
        version = a.version.split("-")[0].split("+")[0].split(":")[-1] if a.source == "system" else a.version
        when = QLocale().toString(QDateTime.fromSecsSinceEpoch(int(a.date)).date(), QLocale.ShortFormat) if a.date else ""
        return "  |  ".join(x for x in (version, maker, when, kind) if x)

    def menu(self, a):
        m = FluentMenu(self)
        m.item("Open", lambda: self.launch(a), icon="open")
        m.item("Advanced options", lambda: appoptions.open_for(self.win, a), icon="gear")
        if a.source == "file":
            m.item("Open file location", lambda: system.open_path(os.path.dirname(a.entry)), icon="folder")
        else:
            m.item("Uninstall", lambda: self.uninstall(a), icon="delete", enabled=a.id not in self.busy)
        return m

    def launch(self, a):
        if system.DRY:
            system.log.append(["launch", a.id])
            return
        try:
            Gio.DesktopAppInfo.new_from_filename(a.entry).launch([], None)
        except Exception as e:
            self.win.complain(e, f"{a.name} could not be started.")

    def uninstall(self, a):
        uninstall(self.win, a, lambda text: self._mark(a, text), lambda error: system.work(packages.installed, self._have))

    def _mark(self, a, text):
        (self.busy.add if text else self.busy.discard)(a.id)
        if a.id in self.rows:
            self.rows[a.id].set_text(text or self.describe(a))


def uninstall(win, a, mark, after):
    """Asks, then removes. mark(text or None) says what is going on; after(error) once it was tried."""
    def remove():
        args, admin = packages.remove_command(a)
        mark("Uninstalling")

        def done(_, error):
            mark(None)
            win.complain(error, f"{a.name} was not uninstalled.")
            after(error)
        if admin:
            system.as_admin(args, done)
        else:
            system.run(args, done, write=True)

    if a.source != "system":
        if win.ask(f"Uninstall {a.name}?", "This app and its related info will be uninstalled.", yes="Uninstall", danger=True):
            remove()
        return
    mark("Checking what belongs to it")

    def simulated(gone, error):
        mark(None)
        if error or not gone:
            win.tell("Uninstall", f"{a.name} cannot be uninstalled now.", str(error or ""))
            return
        bad = packages.vital(gone)
        if bad:
            win.tell("Uninstall", f"{a.name} is part of the system. Removing it would also remove the desktop or something that it needs.", "Would be removed: " + ", ".join(bad[:12]))
            return
        others = [g for g in gone if g != a.package.split(":")[0]]
        more = ("\n\nThese packages need it and will be removed too:\n" + ", ".join(others[:30]) + (f" and {len(others) - 30} more" if len(others) > 30 else "")) if others else ""
        if win.ask(f"Uninstall {a.name}?", "This app and its related info will be uninstalled." + more, yes="Uninstall", danger=True):
            remove()
    system.work(lambda: M.goes_with(a.package), simulated)


class Defaults(Page):
    def build(self):
        self.types, self.matches, self.loading = None, [], False
        self.section("Set a default for a file type or link type")
        self.find = TextField()
        self.find.setPlaceholderText("Enter a file type or link type, for example .pdf or mailto")
        self.find.setAccessibleName("File type or link type")
        self.find.setMaximumWidth(480)
        self.add(self.find)
        self.typing = QTimer(self, singleShot=True, interval=150, timeout=self.look)
        self.find.textChanged.connect(lambda: self.typing.start())
        self.result_box = QWidget()
        self.results = QVBoxLayout(self.result_box)
        self.results.setContentsMargins(0, 0, 0, 0)
        self.results.setSpacing(4)
        self.add(self.result_box)
        self.result_box.hide()
        self.section("Set defaults for applications")
        self.note("Choose which app opens links and files. When there is only one app for something, install another one to have a choice.")
        self.wait = self.row("defaults", "Looking for apps", "", Spinner(18))
        self.boxes = {}
        self.terminal = None
        if system.has("xdg-terminal-exec"):
            self.terminal = DropButton()
            self.terminal.chosen.connect(self.put_terminal)
            self.terminal_row = self.row("window_new", "Terminal", "Opens command-line programs", self.terminal)
        self.section("Related settings")
        self.button_row("apps", "Set defaults by app", "See and choose what one app opens", "Choose an app", self.by_app)
        self.button_row("update", "Reset all default apps", "Back to what the system recommends for every file type and link type", "Reset", self.reset_all)

    def opened(self):
        system.work(lambda: [packages.handlers(t[3]) for t in packages.TYPES], self._have)
        if self.terminal:
            found, now = packages.terminals()
            self.terminal_row.setVisible(bool(found))
            self.terminal.set_choices([(a.get_id(), a.get_display_name()) for a in found], now)

    def put_terminal(self, app_id):
        try:
            packages.set_terminal(app_id)
        except OSError as e:
            self.win.complain(e, "The default app was not changed.")

    def by_app(self):
        def have(apps, error):
            if error:
                self.win.complain(error, "The list of apps could not be read.")
                return
            chosen = PickDialog(self.win, "Set defaults by app", [(a.id, a.name, a.publisher) for a in apps], ok="Open").run()
            app = next((a for a in apps if a.id == chosen), None)
            if app:
                appoptions.open_for(self.win, app)
        system.work(packages.installed, have)

    def reset_all(self):
        if not self.win.ask("Reset all default apps?", "Every choice you made about which app opens which file or link is forgotten.", yes="Reset", danger=True):
            return
        packages.reset_types(packages.chosen_types())
        self.opened()
        if self.find.text().strip() and self.types is not None:
            self.show_types()

    def _have(self, found, error):
        self.wait.hide()
        if error:
            return
        if not self.boxes:
            self.into = self.col
            at = self.col.indexOf(self.wait)                    # above what follows the list
            for n, (icon, name, text, types) in enumerate(packages.TYPES):
                d = DropButton()
                row = self.row(icon, name, text, d)
                self.boxes[name] = (d, row)
                self.col.removeWidget(row)
                self.col.insertWidget(at + n, row)
                d.chosen.connect(lambda v, t=types: self.put(v, t))
        for (icon, name, text, types), (apps, now) in zip(packages.TYPES, found):
            d, r = self.boxes[name]
            r.setVisible(bool(apps))
            d.set_choices([(a.get_id(), a.get_display_name()) for a in apps], now.get_id() if now else None)
            d.setEnabled(len(apps) > 1 or not now)

    def put(self, app_id, types):
        if system.DRY:
            system.log.append(["default", app_id, *types])
            return
        try:
            packages.set_handler(Gio.DesktopAppInfo.new(app_id), types)
        except Exception as e:
            self.win.complain(e, "The default app was not changed.")

    # -- by type
    def look(self):
        if not self.find.text().strip():
            clear_layout(self.results)
            self.result_box.hide()
        elif self.types is not None:
            self.show_types()
        elif not self.loading:
            self.loading = True
            self.result_box.show()
            clear_layout(self.results)
            self.results.addWidget(Row("search", "Looking for file types", "", Spinner(18)))

            def have(types, error):
                self.types, self.loading = types or [], False
                self.look()
            system.work(packages.all_types, have)

    def show_types(self, most=8):
        clear_layout(self.results)
        self.result_box.show()
        found = matching_types(self.types, self.find.text()) or packages.unclaimed(self.find.text())
        self.matches = found[:most]
        for t, text, ext in self.matches:
            now = Gio.AppInfo.get_default_for_type(t, False)
            r = Row("", type_name(t, ext), f"{text}  |  {now.get_display_name() if now else 'No default app'}", link="page", picture=type_picture(now))
            r.clicked.connect(lambda t=t, name=type_name(t, ext): self.choose(t, name))
            self.results.addWidget(r)
        if not found:
            self.results.addWidget(Row("search", "No file type or link type found", "Only types that an installed app can open are listed."))
        elif len(found) > most:
            more = Label(f"{len(found) - most} more. Type more to narrow the list.", 12, "text2")
            self.results.addWidget(more)

    def choose(self, t, name):
        apps, now = packages.handlers((t,))
        apps = apps or Gio.AppInfo.get_all_for_type(t)
        # Nothing says that it opens this type: then any app can be chosen.
        apps = apps or sorted((a for a in Gio.AppInfo.get_all() if a.should_show()), key=lambda a: a.get_display_name().casefold())
        if not apps:
            self.win.tell("Default apps", "No installed app opens this type.")
            return
        items = [(a.get_id(), a.get_display_name(), a.get_description() or "") for a in apps]
        app_id = PickDialog(self.win, f"Select a default app for {name}", items, now.get_id() if now else None, ok="Set default").run()
        if app_id:
            self.put(app_id, (t,))
            self.show_types()
            self.opened()


DELAYS = [(0, "No delay"), (5, "5 seconds"), (10, "10 seconds"), (30, "30 seconds"), (60, "1 minute"), (120, "2 minutes")]


class Startup(Page):
    def build(self):
        self.info = self.note("Apps can be configured to start when you sign in. In most cases, apps will start minimized or may only start a background task.")
        self.all = Switch()
        self.all.clicked.connect(self.load)
        self.none = self.row("startup", "No startup apps", "Add one with the buttons below.")
        self.rows = {}
        self.delays = startup.honors_delay()
        self.section("More")
        self.system_row = self.row("eye", "Show parts of the system", "Services of the desktop. Turning them off can break something.", self.all)
        self.button_row("add", "Add an app", "Start one of your apps when you sign in", "Add", self.add_app)
        self.button_row("window_new", "Add a command", "Start a program or script with its own options", "Add", self.add_command)
        self.link("speed", "See their effect in Task Manager", "Startup apps with what they start", lambda: system.start(["win11-task-manager"])) if system.has("win11-task-manager") else None
        self.trouble = self.add(InfoBar())

    def opened(self):
        self.load()

    def load(self, *_):
        items = {i.file: i for i in startup.items() if self.all.isChecked() or not i.hidden}
        for gone in set(self.rows) - set(items):
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for n, i in enumerate(sorted(items.values(), key=lambda i: i.name.casefold())):
            r = self.rows.get(i.file) or self._card(i)
            r.item = i
            r.s.setChecked(i.enabled)
            r.set_title(i.name)
            r.set_text(i.reason or "  |  ".join(x for x in (i.comment or i.command, "System" if i.system_path else "") if x))
            r.command.set_text(i.command or "None")
            r.where.set_text("Comes with the system. It can be turned off, not removed." if i.system_path else "Added for your account")
            if r.delay:
                r.delay.set_choices(DELAYS if i.delay in dict(DELAYS) else DELAYS + [(i.delay, f"{i.delay} seconds")], i.delay)
            r.remove.setVisible(not i.system_path)
            self.col.removeWidget(r)
            self.col.insertWidget(self.col.indexOf(self.none) + n, r)
        self.none.setVisible(not items)

    def _card(self, i):
        s = Switch(i.enabled)
        r = Expander("", i.name, "", s, picture=app_icon(i.icon or "application-x-executable"))
        r.s = s
        s.clicked.connect(lambda v: self.put(r, v))
        r.command = r.row("Command")
        r.delay = DropButton(DELAYS, i.delay) if self.delays else None
        if r.delay:
            r.delay.chosen.connect(lambda v: self.change(lambda: startup.set_delay(r.item, v)))
            r.row("Delay after sign-in", "Wait this long before starting it", r.delay)
        r.remove = PushButton("Remove")
        r.remove.clicked.connect(lambda: self.remove(r.item))
        r.where = r.row("Source", "", r.remove)
        self.rows[i.file] = r
        return r

    def change(self, what):
        try:
            what()
        except (OSError, ValueError) as e:
            self.win.complain(e, "This startup app was not changed.")
        self.load()

    def put(self, r, on):
        self.change(lambda: startup.set_enabled(r.item, on))

    def remove(self, item):
        if self.win.ask(f"Remove {item.name}?", "It is no longer started when you sign in. The program itself stays installed.", yes="Remove", danger=True):
            self.change(lambda: startup.remove(item))

    def add_app(self):
        apps = sorted((a for a in Gio.AppInfo.get_all() if a.should_show() and a.get_filename()), key=lambda a: a.get_display_name().casefold())
        path = PickDialog(self.win, "Add a startup app", [(a.get_filename(), a.get_display_name(), a.get_description() or "") for a in apps], ok="Add").run()
        if path:
            self.change(lambda: startup.add(path))

    def add_command(self):
        form = Form(self.win, "Add a command", ok="Add", text="The command is run as written, not by a shell.",
                    check=lambda v: "Enter a name and a command." if not (v["name"] and v["command"]) else startup.bad_command(v["command"]))
        form.field("name", "Name")
        form.field("command", "Command", hint="/usr/bin/program --option")
        got = form.run()
        if got:
            self.change(lambda: startup.add_command(got["name"], got["command"]))
