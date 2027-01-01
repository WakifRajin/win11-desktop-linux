"""Privacy & security."""
import os

from gi.repository import GLib

from .. import firewalls, permstore, system
from ..controls import DropButton, Page, Switch
from ..system import NOTIFICATIONS, PRIVACY, SCREENSAVER, G
from ..widgets import PushButton
from .notifications import app_icon

LOCATION = "org.gnome.system.location"
NM = (system.SYSTEM, "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager")
HONEST = "This applies to sandboxed apps, such as Snap and Flatpak apps that ask first. Other desktop apps cannot be held back by it."


class Privacy(Page):
    def build(self):
        self.section("Security")
        self.link("shield", "Device security", "Secure boot, security processor, data encryption", "device-security")
        self.firewall = self.link("shield", "Firewall", "Checking", "firewall")
        self.link("lock", "Screen lock", "When this PC asks for your password again", "screen-lock")
        self.link("update", "Security updates", "How updates are installed", "update")
        self.section("Permissions of the desktop")
        self.link("history", "File history & trash", "Recent files, how long the trash is kept", "file-history")
        self.link("search", "Search", "Apps that show results, indexed folders", "search")
        self.link("info", "Diagnostics & feedback", "Problem reports", "diagnostics")
        self.checking = Switch()
        self.checking.clicked.connect(self.set_checking)
        self.connectivity = self.row("globe", "Connectivity checking", "Now and then ask a web server whether the internet can be reached, to find sign-in pages of public networks", self.checking)
        self.connectivity.hide()
        self.section("App permissions")
        self.link("location", "Location", "Location services, apps that use them", "location")
        self.link("camera", "Camera", "", "camera")
        self.link("mic", "Microphone", "", "microphone")
        self.link("bell", "Notifications", "", "notifications")
        self.link("apps", "Other permissions", "Background apps, screenshots, screen recording and more", "other-permissions")

    def opened(self):
        firewalls.state(self.show_firewall)
        system.get_all(*NM, self.show_checking)

    def show_firewall(self, kind, on):
        name = {"ufw": "ufw", "firewalld": "firewalld"}.get(kind, "")
        self.firewall.set_text("No firewall is installed" if not kind else "The state could not be read" if on is None else f"{'Turned on' if on else 'Turned off'} ({name})")

    def show_checking(self, values, error):
        there = bool(values.get("ConnectivityCheckAvailable"))
        self.connectivity.setVisible(there)
        self.checking.setChecked(bool(values.get("ConnectivityCheckEnabled")))

    def set_checking(self, on):
        def done(_, error):
            self.win.complain(error, "Connectivity checking was not changed.")
            if error:
                system.get_all(*NM, self.show_checking)
        system.set_prop(*NM, "ConnectivityCheckEnabled", GLib.Variant("b", on), done)


class Permission(Page):
    """One permission with its switch and the apps that asked for it."""
    table, entry = "devices", ""

    def master(self):
        pass

    def build(self):
        self.master()
        self.section("Apps")
        self.none = self.row("apps", "No app has asked for this yet", "Apps appear here once they ask.")
        self.clear_all = self.button_row("delete", "Remove all choices", "The apps will ask again the next time they need it", "Remove", self.forget)
        self.clear_all.hide()
        self.rows = {}

    def opened(self):
        permstore.lookup(self.table, self.entry, self._have)

    def _have(self, have):
        for gone in set(self.rows) - set(have):
            r = self.rows.pop(gone)
            r.hide()
            self.col.removeWidget(r)
            r.deleteLater()
        for app, rights in sorted(have.items()):
            if not app:
                continue
            if app in self.rows:
                self.rows[app].controls[0].setChecked(permstore.allowed(rights))
                self.rows[app].rights = rights
                continue
            name, icon = permstore.app_name(app)
            s = Switch(permstore.allowed(rights))
            s.clicked.connect(lambda v, a=app: self.put(a, v))
            r = self.row("", name, "", s, picture=app_icon(icon))
            r.rights = rights
            self.col.insertWidget(self.col.indexOf(self.none), r)
            self.rows[app] = r
        self.none.setVisible(not self.rows)
        self.clear_all.setVisible(bool(self.rows))

    def put(self, app, on):
        def done(error):
            self.win.complain(error, "The permission was not changed.")
            if error:
                self.opened()
        permstore.put(self.table, self.entry, app, self.rights(self.rows[app].rights, on), done)

    def forget(self):
        if not self.win.ask("Remove all choices?", "The apps will ask again the next time they need it.", yes="Remove"):
            return

        def done(error):
            self.win.complain(error, "The choices were not removed.")
            self.opened()
        permstore.forget_entry(self.table, self.entry, done)

    def rights(self, old, on):
        return ["yes" if on else "no"]


class Location(Permission):
    table, entry = "location", "location"

    def master(self):
        self.switch("location", "Location services", "Apps and the clock can find out where you are, from networks around you", G(LOCATION), "enabled")
        self.choice("search", "Accuracy", "The most exact place that apps may get", G(LOCATION), "max-accuracy-level",
                    [("country", "Country"), ("city", "City"), ("neighborhood", "Neighborhood"), ("street", "Street"), ("exact", "Exact")])

    def rights(self, old, on):
        return ["EXACT" if on else "NONE"] + list(old[1:2] or ["0"])


class Camera(Permission):
    entry = "camera"

    def master(self):
        self.switch("camera", "Camera access", HONEST, G(PRIVACY), "disable-camera", on=False, off=True)


class Microphone(Permission):
    entry = "microphone"

    def master(self):
        self.switch("mic", "Microphone access", HONEST, G(PRIVACY), "disable-microphone", on=False, off=True)
        self.link("sound", "Microphone volume and test", "", "sound")


class History(Page):
    def build(self):
        p = G(PRIVACY)
        self.section("Recent files")
        card = self.expander("history", "Recent files", "Remember the files you have opened, for Start and Quick access", self.switch_for(p, "remember-recent-files"), open_=True)
        self.choice("", "Keep them for", "", p, "recent-files-max-age", [(1, "1 day"), (7, "7 days"), (30, "30 days"), (-1, "Forever")], into=card)
        self.button_row("", "Clear history", "Removes the list. The files themselves are not touched.", "Clear", self.clear, into=card)
        self.switch("apps", "Remember which apps are used", "Puts the most used ones first in Start and in searches", p, "remember-app-usage")
        self.section("Trash and temporary files")
        self.switch("delete", "Delete old trash automatically", "", p, "remove-old-trash-files")
        self.switch("drive", "Delete old temporary files automatically", "", p, "remove-old-temp-files")
        self.choice("clock", "Delete files that are older than", "", p, "old-files-age", [(1, "1 day"), (7, "7 days"), (14, "14 days"), (30, "30 days"), (60, "60 days")])
        self.link("delete", "Temporary files", "Choose what to delete now", "temporary-files")

    def clear(self):
        if not self.win.ask("Clear the history of recent files?", "Your files are not deleted, only the list of what you have opened.", yes="Clear"):
            return
        path = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "recently-used.xbel")
        if system.DRY:
            system.log.append(["clear", "recent"])
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write('<?xml version="1.0" encoding="UTF-8"?>\n<xbel version="1.0"\n      xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks"\n'
                        '      xmlns:mime="http://www.freedesktop.org/standards/shared-mime-info"\n></xbel>\n')
        except OSError as e:
            self.win.complain(e, "The history was not cleared.")


class ScreenLock(Page):
    def build(self):
        s = G(SCREENSAVER)
        card = self.expander("lock", "Lock automatically", "Ask for the password after the screen has turned off", self.switch_for(s, "lock-enabled"), open_=True)
        d = DropButton()
        times = [(0, "Right when the screen turns off"), (30, "After 30 seconds"), (60, "After 1 minute"), (120, "After 2 minutes"), (180, "After 3 minutes"), (300, "After 5 minutes"),
                 (1800, "After 30 minutes"), (3600, "After 1 hour")]
        self.bind(s, "lock-delay", lambda v: d.set_choices(times if v in dict(times) else times + [(v, f"After {v} seconds")], v), d)
        d.chosen.connect(lambda v: s.set("lock-delay", v))
        card.row("If you've been away, when should this PC require you to sign in again?", "", d)
        self.switch("", "Lock when this PC goes to sleep", "", s, "ubuntu-lock-on-suspend", into=card)
        self.link("clock", "Screen timeout", "When the screen turns off", "power")
        self.switch("bell", "Notifications on the lock screen", "", G(NOTIFICATIONS), "show-in-lock-screen")
        self.privacy_screen = self.switch("eye", "Privacy screen", "Makes the display hard to read from the side", G(PRIVACY), "privacy-screen")
        if self.privacy_screen:
            self.privacy_screen.hide()      # until the display says that it has one

    def opened(self):
        if self.privacy_screen:
            system.call(system.SESSION, "org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig", "GetCurrentState", None,
                        lambda v, e: self.privacy_screen.setVisible(has_privacy_screen(v)))


def has_privacy_screen(state):
    try:
        return any("privacy-screen-state" in m[2] for m in state[1])
    except (TypeError, IndexError):
        return False


class Diagnostics(Page):
    REPORTERS = (("apport", "Apport, which collects reports of crashes"), ("abrtd", "ABRT, which collects reports of crashes"), ("whoopsie", "Whoopsie, which sends crash reports to Ubuntu"))

    def build(self):
        self.switch("info", "Send problem reports", "Report technical problems to the makers of your system automatically", G(PRIVACY), "report-technical-problems")
        self.switch("apps", "Send software usage statistics", "", G(PRIVACY), "send-software-usage-stats")
        self.reporters = self.row("chip", "Crash reporting on this PC", "Looking")
        self.link("delete", "Delete stored error reports", "Under Temporary files", "temporary-files")
        self.note("This Settings app itself collects nothing and sends nothing.")

    def opened(self):
        names = [n for n, _ in self.REPORTERS]

        def got(text, error):
            states = dict(zip(names, (text or "").split()))
            on = [words for n, words in self.REPORTERS if states.get(n) == "active"]
            self.reporters.set_text("Running: " + "; ".join(on) if on else "No crash reporting service is running")
        system.run(["systemctl", "is-active", *names], got)
