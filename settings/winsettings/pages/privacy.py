"""Privacy & security."""
import os

from gi.repository import Gio, GLib

from .. import system
from ..controls import DropButton, Page, Switch
from ..system import NOTIFICATIONS, PRIVACY, SCREENSAVER, G
from ..widgets import PushButton
from .notifications import app_icon

LOCATION = "org.gnome.system.location"
STORE = (system.SESSION, "org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore")
HONEST = "This applies to sandboxed apps, such as Snap and Flatpak apps that ask first. Other desktop apps cannot be held back by it."


class Privacy(Page):
    def build(self):
        self.section("Security")
        self.link("lock", "Screen lock", "When this PC asks for your password again", "screen-lock")
        if system.has("ufw"):
            self.firewall = self.row("shield", "Firewall", "Checking")
            system.run(["systemctl", "is-active", "ufw"], lambda t, e: self._firewall())
        if system.has("software-properties-gtk"):
            self.link("update", "Security updates", "How updates are installed", "update")
        self.section("Permissions of the desktop")
        self.link("history", "File history & trash", "Recent files, how long the trash is kept", "file-history")
        self.link("info", "Diagnostics & feedback", "Problem reports", "diagnostics")
        self.section("App permissions")
        self.link("location", "Location", "Location services, apps that use them", "location")
        self.link("camera", "Camera", "", "camera")
        self.link("mic", "Microphone", "", "microphone")
        self.link("bell", "Notifications", "", "notifications")

    def _firewall(self):
        """ufw keeps its state where everyone can read it."""
        try:
            with open("/etc/ufw/ufw.conf", encoding="utf-8") as f:
                on = any(line.strip().lower() == "enabled=yes" for line in f)
        except OSError:
            on = None
        self.firewall.set_text("Turned on" if on else "The state could not be read" if on is None else "Turned off. Programs on other computers in your network may reach open ports of this PC.")
        if on is not None:
            b = PushButton("Turn off" if on else "Turn on")
            b.clicked.connect(lambda: self.set_firewall(not on, b))
            self.firewall.put(b)
            self.firewall.button = b

    def set_firewall(self, on, button):
        if not on and not self.win.ask("Turn off the firewall?", "Other computers in your network will be able to reach open ports of this PC.", yes="Turn off", danger=True):
            return

        def done(_, error):
            self.win.complain(error, "The firewall was not changed.")
            if not error:
                self.firewall.controls.remove(button)       # or a search result would try to focus it
                button.hide()
                button.deleteLater()
                self._firewall()
        system.as_admin(["ufw", "--force", "enable"] if on else ["ufw", "disable"], done)


class Permission(Page):
    """One permission with its switch and the apps that asked for it."""
    table, entry = "devices", ""
    def master(self):
        pass

    def build(self):
        self.master()
        self.section("Apps")
        self.none = self.row("apps", "No app has asked for this yet", "Apps appear here once they ask.")
        self.rows = {}

    def opened(self):

        system.call(*STORE, "Lookup", GLib.Variant("(ss)", (self.table, self.entry)), self._have)

    def _have(self, value, error):
        have = (value or ({},))[0]
        for gone in set(self.rows) - set(have):
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for app, rights in sorted(have.items()):
            if app in self.rows or not app:
                continue
            try:
                info = Gio.DesktopAppInfo.new(app + ".desktop")
            except TypeError:
                info = None
            s = Switch(self.allowed(rights))
            s.clicked.connect(lambda v, a=app, r=rights: self.put(a, r, v))
            icon = info.get_icon().to_string() if info and info.get_icon() else ""
            r = self.row("", info.get_display_name() if info else app, "", s, picture=app_icon(icon or "application-x-executable"))
            self.col.insertWidget(self.col.indexOf(self.none), r)
            self.rows[app] = r
        self.none.setVisible(not self.rows)

    @staticmethod
    def allowed(rights):
        return bool(rights) and rights[0] not in ("no", "NONE")

    def put(self, app, rights, on):

        rights = self.rights(rights, on)
        system.call(*STORE, "SetPermission", GLib.Variant("(sbssas)", (self.table, True, self.entry, app, rights)), lambda _, e: self.win.complain(e), write=True)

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
        self.bind(s, "lock-delay", lambda v: d.set_choices(times if v in dict(times) else times + [(v, f"After {v} seconds")], v))
        d.chosen.connect(lambda v: s.set("lock-delay", v))
        card.row("If you've been away, when should this PC require you to sign in again?", "", d)
        self.switch("", "Lock when this PC goes to sleep", "", s, "ubuntu-lock-on-suspend", into=card)
        self.link("clock", "Screen timeout", "When the screen turns off", "power")
        self.switch("bell", "Notifications on the lock screen", "", G(NOTIFICATIONS), "show-in-lock-screen")
        p = G(PRIVACY)
        self.switch("plug", "Block new USB devices while locked", "Needs USBGuard, which is not part of every system", p, "usb-protection") if system.has("usbguard") else None
        self.switch("eye", "Privacy screen", "Makes the display hard to read from the side, where it can do that", p, "privacy-screen") if os.path.isdir("/proc/acpi/ibm") else None


class Diagnostics(Page):
    def build(self):
        self.switch("info", "Send problem reports", "Report technical problems to the makers of your system automatically", G(PRIVACY), "report-technical-problems")
        self.switch("apps", "Send software usage statistics", "", G(PRIVACY), "send-software-usage-stats")
        self.link("delete", "Delete stored error reports", "Under Temporary files", "temporary-files")
        self.note("This Settings app itself collects nothing and sends nothing.")
