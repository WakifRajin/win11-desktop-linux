"""Apps > Installed apps > Advanced options: one app, as on Windows."""
import os

from gi.repository import Gio
from PyQt5.QtCore import QDateTime, QLocale
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import appinfo, catalog, packages, startup, system
from ..controls import DropButton, Expander, Page, Row, Spinner, Switch
from ..forms import Facts
from ..machine import size_text
from ..manager import M
from ..system import NOTIFICATIONS, G
from ..widgets import PushButton
from .notifications import APP, app_icon

CHOSEN = {"app": None}
KINDS = {"system": "System package", "snap": "Snap", "flatpak": "Flatpak", "file": "Added by hand, without a package"}
BACKGROUND = [("yes", "Allowed"), ("ask", "Ask first"), ("no", "Never")]
MOST_TYPES = 60


def open_for(win, app):
    CHOSEN["app"] = app
    catalog.called["app-options"] = app.name
    win.go("app-options")


def desktop_info(app):
    try:
        return Gio.DesktopAppInfo.new_from_filename(app.entry)
    except TypeError:
        return None


class Options(Page):
    def build(self):
        self.busy, self.round = set(), 0
        self.box = QWidget()
        self.lines = QVBoxLayout(self.box)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setSpacing(4)
        self.add(self.box)

    def opened(self):
        self.round += 1
        while self.lines.count():
            w = self.lines.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.into = self.lines
        app = CHOSEN["app"]
        if app is None:
            self.link("apps", "Choose an app", "Open Installed apps and pick “Advanced options” from the menu of one", "installed-apps")
        else:
            self.fill(app)
        self.into = self.col

    def later(self, fn):
        """fn, but not when the page shows something else by then."""
        mine = self.round

        def call(*args):
            if mine == self.round:
                into, self.into = self.into, self.lines
                try:
                    fn(*args)
                finally:
                    self.into = into
        return call

    def fill(self, a):
        info = desktop_info(a)
        open_ = PushButton("Open")
        open_.clicked.connect(lambda: self.launch(a))
        self.row("", a.name, "  |  ".join(x for x in (a.publisher, a.version) if x), open_, picture=app_icon(a.icon))
        if a.source == "file":
            self.button_row("folder", "Open file location", a.entry, "Open", lambda: system.open_path(os.path.dirname(a.entry)))
        self.about(a)
        self.section("Run at sign-in")
        self.sign_in(a)
        self.notifications(a, info)
        if a.source == "flatpak":
            self.flatpak(a)
        elif a.source == "snap":
            self.snap(a)
        else:
            self.section("App permissions")
            self.row("shield", "This app is not sandboxed", "It can use everything that you can. Permissions can be limited only for Snap and Flatpak apps.")
        self.types(a, info)
        self.data(a)
        if a.source != "file":
            self.section("Uninstall")
            b = self.button_row("delete", "Uninstall", "Uninstall this app and its settings", "Uninstall", lambda: self.uninstall(a))
            b.button.setEnabled(a.id not in self.busy)
        self.section("Related settings")
        self.link("bell", "Notifications", "All apps that send notifications", "notifications")
        self.link("defaults", "Default apps", "Choose which app opens each kind of file", "default-apps")
        self.link("startup", "Startup apps", "Everything that starts when you sign in", "startup")

    def launch(self, a):
        if system.DRY:
            system.log.append(["launch", a.id])
            return
        try:
            desktop_info(a).launch([], None)
        except Exception as e:
            self.win.complain(e, f"{a.name} could not be started.")

    # -- what it is
    def about(self, a):
        self.section("About")
        card = self.add(Expander("info", "App details", "", open_=True))
        facts = Facts()
        card.add(facts)
        known = {"Publisher": a.publisher if a.source != "flatpak" else "", "Version": a.version, "Installed as": KINDS[a.source], "Package": a.package,
                 "Source": f"Flatpak remote “{a.publisher}”" if a.source == "flatpak" and a.publisher else "",
                 "App size": size_text(a.size) if a.size else "Not known", "App data": "", "Entry": a.entry,
                 "Installed on": QLocale().toString(QDateTime.fromSecsSinceEpoch(int(a.date)).date(), QLocale.LongFormat) if a.date else ""}

        def show():
            facts.set_pairs([(k, v) for k, v in known.items() if v])
        everything, _ = appinfo.data_folders(a.source, a.package)
        if a.source in ("flatpak", "snap"):
            known["App data"] = "Calculating" if everything else "None yet"
        show()
        if everything:
            def sized(value, error):
                known["App data"] = "Not known" if error else size_text(value)
                show()
            system.work(lambda: appinfo.folder_size(everything), self.later(sized))
        command = appinfo.origin_command(a.source, a.package, M.name)
        if command:
            def found(text, error):
                known["Source"] = appinfo.parse_origin(text, M.name)
                show()
            system.run(command, self.later(found))
        if a.source == "snap":
            def listed(text, error):
                channel, publisher = appinfo.parse_tracking(text, a.package)
                known["Source"] = f"Snap Store, channel {channel}" if channel else "Snap Store"
                known["Publisher"] = publisher or known["Publisher"]
                show()
            system.run(["snap", "list", a.package], self.later(listed))

    # -- at sign-in and notifications
    def sign_in(self, a):
        item = next((i for i in startup.items() if i.file == a.id), None)
        s = Switch(bool(item and item.enabled))

        def put(on):
            try:
                startup.set_for_app(a.id, a.entry, on)
            except (OSError, ValueError) as e:
                self.win.complain(e, "This was not changed.")
                s.setChecked(not on)
        s.clicked.connect(put)
        self.row("startup", "Run at sign-in", "Start this app when you sign in", s)

    def notifications(self, a, info):
        s = G(NOTIFICATIONS)
        child = appinfo.notification_child(a.id)
        known = child in s.get("application-children", [])
        if not s.has("application-children") or not (known or info and info.get_boolean("X-GNOME-UsesNotifications")):
            return
        self.section("Notifications")
        c = G(APP, f"/org/gnome/desktop/notifications/application/{child}/")
        if not c.has("enable"):
            return
        sw = Switch(bool(c.get("enable", True)))

        def put(on):
            if not known:
                c.set("application-id", a.id)
                s.set("application-children", [*s.get("application-children", []), child])
            c.set("enable", on)
        sw.clicked.connect(put)
        self.held(sw, c, "enable")
        self.row("bell", "Notifications", "Let this app send notifications", sw)

    # -- permissions
    def portal(self, a, card, ident, always_background=True):
        """The answers that the desktop remembers for this app."""
        def background(have):
            old = have.get(ident)
            if old is None and not always_background:
                return
            d = DropButton(BACKGROUND, (old or ["ask"])[0])
            d.chosen.connect(lambda v: appinfo.permit("background", "background", ident, [v], lambda e: self.win.complain(e, "This was not changed.")))
            self.background_row = self.row("power", "Let this app run in the background", "When its window is closed", d)
            self.lines.removeWidget(self.background_row)
            self.lines.insertWidget(self.lines.indexOf(card), self.background_row)
        appinfo.lookup("background", "background", self.later(background))
        for table, entry, title, text in appinfo.PORTAL:
            def got(have, table=table, entry=entry, title=title, text=text):
                if ident not in have:
                    return
                s = Switch(appinfo.allowed(have[ident]))

                def put(on):
                    def done(error):
                        if error:
                            s.setChecked(not on)
                            self.win.complain(error, "The permission was not changed.")
                    appinfo.permit(table, entry, ident, appinfo.rights(table, have[ident], on), done)
                s.clicked.connect(put)
                card.row(title, text, s)
            appinfo.lookup(table, entry, self.later(got))

    def flatpak(self, a):
        self.section("App permissions")
        card = self.add(Expander("shield", "App permissions", "What this app may use", open_=True))
        texts = {}

        def show():
            if len(texts) < 3:
                return
            found = appinfo.switches(appinfo.context(texts["app"]), [appinfo.context(texts["system"]), appinfo.context(texts["user"])])
            card.clear()
            for key, value, title, text, on in found:
                s = Switch(on)
                s.clicked.connect(lambda v, key=key, value=value, s=s: self.override(a, key, value, v, s))
                card.row(title, text, s)
            if not found:
                card.row("This app asks for nothing special", "")
            reset = PushButton("Reset")
            reset.clicked.connect(lambda: self.reset_permissions(a))
            card.row("Reset permissions", "Back to what the app asks for. A change takes effect when the app is started again.", reset)
            self.portal(a, card, a.package)
        card.row("Reading permissions", "", Spinner(16))
        for name, args in (("app", ["flatpak", "info", "--show-permissions", a.package]), ("system", ["flatpak", "override", "--show", a.package]),
                           ("user", ["flatpak", "override", "--user", "--show", a.package])):
            def got(text, error, name=name):
                texts[name] = "" if error else text
                show()
            system.run(args, self.later(got))

    def override(self, a, key, value, on, switch):
        def done(_, error):
            if error:
                switch.setChecked(not on)
                self.win.complain(error, "The permission was not changed.")
        system.run(appinfo.override_command(a.package, key, value, on), done, write=True)

    def reset_permissions(self, a):
        def done(_, error):
            self.win.complain(error, "The permissions were not reset.")
            self.opened()
        system.run(["flatpak", "override", "--user", "--reset", a.package], done, write=True)

    def snap(self, a):
        self.section("App permissions")
        card = self.add(Expander("shield", "App permissions", "What this app may use. Changing one asks for the password.", open_=True))
        card.row("Reading permissions", "", Spinner(16))

        def got(text, error):
            card.clear()
            if error:
                card.row("The permissions could not be read", str(error))
                return
            found = appinfo.parse_connections(text, a.package)
            for plug, interface, on in found:
                s = Switch(on)
                s.clicked.connect(lambda v, plug=plug, s=s: self.connect_plug(a, plug, v, s))
                card.row(appinfo.SNAP[interface], "" if plug == interface else plug, s)
            if not found:
                card.row("This app asks for nothing that can be changed", "")
            self.portal(a, card, "snap." + a.package, always_background=False)
        system.run(["snap", "connections", a.package], self.later(got))

    def connect_plug(self, a, plug, on, switch):
        def done(_, error):
            if error:
                switch.setChecked(not on)
                self.win.complain(error, "The permission was not changed.")
        system.as_admin(["snap", "connect" if on else "disconnect", f"{a.package}:{plug}"], done)

    # -- file types
    def types(self, a, info):
        types = sorted(set(info.get_supported_types() or [])) if info else []
        if not types:
            return
        self.section("File types and links")
        card = self.add(Expander("defaults", "Opens these file types and links", f"{len(types)} kinds"))
        names = {t: (ext, about) for t, about, ext in packages.all_types(set(types))}

        def rows():
            card.clear()
            mine = 0
            for t in types[:MOST_TYPES]:
                ext, about = names.get(t, ([], Gio.content_type_get_description(t)))
                now = Gio.AppInfo.get_default_for_type(t, False)
                name = t.split("/", 1)[1] + ":" if t.startswith("x-scheme-handler/") else "  ".join(ext) or t
                if now and now.get_id() == a.id:
                    mine += 1
                    card.row(name, f"{about}  |  Opens with this app")
                else:
                    b = PushButton("Set default")
                    b.setAccessibleName(f"Set default for {name}")
                    b.clicked.connect(lambda _, t=t: self.make_default(info, t, rows))
                    card.row(name, f"{about}  |  {now.get_display_name() if now else 'No default app'}", b)
            if len(types) > MOST_TYPES:
                card.row(f"{len(types) - MOST_TYPES} more", "Search for them under Default apps.")
            reset = PushButton("Reset")
            reset.clicked.connect(lambda: self.reset_defaults(a, types, rows))
            reset.setEnabled(bool(mine))
            card.row("Reset the defaults of this app", "Forget that you chose it for these types; the system then decides again.", reset)
        rows()

    def make_default(self, info, t, then):
        try:
            packages.set_handler(info, (t,))
        except Exception as e:
            self.win.complain(e, "The default app was not changed.")
        then()

    def reset_defaults(self, a, types, then):
        packages.reset_types([t for t in types if (now := Gio.AppInfo.get_default_for_type(t, False)) and now.get_id() == a.id])
        then()

    # -- data
    def data(self, a):
        everything, cache = appinfo.data_folders(a.source, a.package)
        if not everything:
            return
        self.section("Reset")
        if cache:
            self.button_row("delete", "Clear cache", "Delete temporary files of this app. Your documents and settings stay.", "Clear", lambda: self.clear(a, cache, False))
        self.button_row("update", "Reset", "If this app isn’t working right, reset it. The app’s data will be deleted.", "Reset", lambda: self.clear(a, everything, True))

    def clear(self, a, folders, all_of_it):
        if all_of_it:
            ok = self.win.ask(f"Reset {a.name}?", "This permanently deletes the data of this app on this PC, including your preferences, sign-in details and files that are kept only inside the app. "
                              "Close the app first. This cannot be undone.", "\n".join(folders), yes="Reset", danger=True)
        else:
            ok = self.win.ask(f"Clear the cache of {a.name}?", "Close the app first. The app makes these files again when it needs them.", "\n".join(folders), yes="Clear")
        if not ok:
            return

        def done(_, error):
            self.win.complain(error, "Not everything could be deleted.")
            self.opened()
        system.work(lambda: appinfo.empty(folders), done)

    # -- removing
    def uninstall(self, a):
        from .apps import uninstall

        def removed(error):
            if not error and catalog.called.get("app-options") == a.name and self.isVisible():
                self.win.go("installed-apps")

        def mark(text):
            (self.busy.add if text else self.busy.discard)(a.id)
            for r in self.box.findChildren(Row):
                if r.a.text() == "Uninstall":
                    r.set_text(text or "Uninstall this app and its settings")
                    r.button.setEnabled(not text)
        uninstall(self.win, a, mark, removed)
