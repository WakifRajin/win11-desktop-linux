"""System > Troubleshoot: what is wrong now, small repairs, and the latest errors."""
from PyQt5.QtWidgets import QApplication

from .. import system, troubles, updates
from ..controls import Page
from ..widgets import PushButton


def button(text, fn):
    b = PushButton(text)
    b.clicked.connect(lambda: fn())
    return b


class Troubleshoot(Page):
    def build(self):
        self.section("Recommended")
        self.status = self.row("refresh", "Looking for problems", "")
        self.failed_box = self.expander("warning", "Services that failed", "", open_=True)
        self.failed_box.hide()

        self.section("Other troubleshooters")
        self.tools = {}
        self.tool("sound", "sound", "Sound", "Restarts the sound services; sound stops for a moment", self.fix_sound)
        self.tool("bluetooth.service", "bluetooth", "Bluetooth", "Restarts the Bluetooth service; connected devices are cut off for a moment", self.fix_bluetooth).hide()
        self.tool("cups.service", "printer", "Printer", "Restarts the printing service", self.fix_printer).hide()
        self.tool("dns", "globe", "Name lookups (DNS)", "Forgets remembered addresses of web sites", self.fix_dns).hide()
        self.link("search", "Search", "Problems with finding files and apps: check the search index", "search")
        self.link("wifi", "Network", "Problems with connections: reset the network", "network-reset")

        self.section("Error messages")
        self.copy = button("Copy", self.copy_errors)
        self.errors = self.expander("warning", "Errors since this PC was started", "Reading", self.copy)
        self.everything = None
        if not troubles.sees_everything():
            self.everything = self.row("shield", "Only your own programs' messages are shown", "Messages of the system need an administrator",
                                       button("Show all", self.read_as_admin))
        self.lines, self.found, self.scopes = [], {}, {}

    def tool(self, key, icon, title, text, fn):
        self.tools[key] = self.row(icon, title, text, button("Run", fn))
        self.tools[key].about = text
        return self.tools[key]

    def opened(self):
        self.look()
        self.read_errors()
        self.present()

    # -- failed services
    def look(self):
        self.found = {}
        for scope, args in (("system", []), ("user", ["--user"])):
            system.run(["systemctl", *args, *troubles.FAILED], lambda text, error, s=scope: self.got_failed(s, text, error))

    def got_failed(self, scope, text, error):
        self.found[scope] = None if error and not text.strip() else troubles.failed_units(text)
        if len(self.found) < 2:
            return
        items = [(s, unit, what) for s in ("system", "user") for unit, what in self.found[s] or []]
        unread = [s for s in self.found if self.found[s] is None]
        self.status.setVisible(not items or bool(unread))
        self.status.set_icon("warning" if unread else "ok")
        self.status.set_title("The services could not be checked" if len(unread) == 2 else
                              f"{'The system’s' if unread == ['system'] else 'Your'} services could not be checked" if unread else "No problems found")
        self.status.set_text("" if unread else "No service has failed.")
        self.failed_box.setVisible(bool(items))
        self.failed_box.set_text(f"{len(items)} service{'s' * (len(items) != 1)} stopped with an error")
        if items == getattr(self, "shown", None):
            return
        self.shown = items
        self.failed_box.clear()
        for scope, unit, what in items:
            buttons = [button("Restart", lambda s=scope, u=unit: self.on_unit(s, "restart", u)), button("Forget", lambda s=scope, u=unit: self.on_unit(s, "reset-failed", u))]
            buttons[0].setAccessibleName(f"Restart {unit}")
            buttons[1].setAccessibleName(f"Forget {unit}")
            self.failed_box.row(troubles.breakable(what), troubles.breakable(f"{unit} · {'your session' if scope == 'user' else 'system'}"), buttons)

    def on_unit(self, scope, verb, unit):
        def done(_, error):
            self.win.complain(error, f"“{unit}” was not {'restarted' if verb == 'restart' else 'forgotten'}.")
            self.look()
        if scope == "user":
            system.run(["systemctl", "--user", verb, "--", unit], done, write=True)
        else:
            system.as_admin(["systemctl", verb, "--", unit], done)

    # -- troubleshooters
    def present(self):
        """Only those for which this PC has something to restart."""
        def listed(text, _):
            found = troubles.units(text)
            for unit in ("bluetooth.service", "cups.service"):
                self.tools[unit].setVisible(unit in found)
        system.run(["systemctl", "list-unit-files", "--no-legend", "--no-pager", "bluetooth.service", "cups.service"], listed)
        if system.has("resolvectl"):
            system.run(["systemctl", "is-active", "systemd-resolved.service"], lambda text, _: self.tools["dns"].setVisible(text.strip() == "active"))

    def say(self, key, text):
        self.tools[key].set_text(text or self.tools[key].about)

    def fixed(self, key, good, error):
        """Reports in the row what happened; a closed password window says nothing."""
        self.say(key, good if not error else f"That did not work: {error}" if str(error) else "")
        self.look()

    def fix_sound(self):
        def listed(text, error):
            names = troubles.sound_units(text)
            if not names:
                self.say("sound", "No sound service was found on this PC.")
                return
            words = ", ".join(n.rsplit(".", 1)[0] for n in names)
            if not self.win.ask("Restart sound?", "Sound stops for a moment. Apps that are playing may have to be started again.", yes="Restart"):
                return
            self.say("sound", "Restarting")
            # A service that failed too often is only started again after it is forgotten.
            system.run(["systemctl", "--user", "reset-failed", *names], lambda *_: system.run(
                ["systemctl", "--user", "restart", *names], lambda _, e: self.fixed("sound", f"Restarted: {words}.", e), write=True), write=True)
        system.run(["systemctl", "--user", "list-units", "--all", "--plain", "--no-legend", "--no-pager", *troubles.SOUND], listed)

    def fix_bluetooth(self):
        if self.win.ask("Restart Bluetooth?", "Connected keyboards, mice and headphones are cut off for a moment.", yes="Restart"):
            self.say("bluetooth.service", "Restarting")
            system.as_admin(["systemctl", "restart", "bluetooth.service"], lambda _, e: self.fixed("bluetooth.service", "The Bluetooth service was restarted.", e))

    def fix_printer(self):
        self.say("cups.service", "Restarting")
        system.as_admin(["systemctl", "restart", "cups.service"], lambda _, e: self.fixed("cups.service", "The printing service was restarted.", e))

    def fix_dns(self):
        good = "Remembered addresses were cleared."

        def done(_, error):
            if error and any(w in str(error).lower() for w in ("denied", "authenticat", "authoriz")):
                system.as_admin(["resolvectl", "flush-caches"], lambda _, e: self.fixed("dns", good, e))
            else:
                self.fixed("dns", good, error)
        system.run(["resolvectl", "flush-caches"], done, write=True)

    # -- error messages
    def read_errors(self):
        if not system.has("journalctl"):
            self.errors.set_text("This system keeps no journal that can be read.")
            self.copy.setEnabled(False)
            return
        system.run(troubles.JOURNAL, self.got_errors)

    def read_as_admin(self):
        system.as_admin(troubles.JOURNAL, self.got_all)

    def got_all(self, text, error):
        if error:
            self.win.complain(error, "The messages could not be read.")
            return
        self.got_errors(text, None)
        self.everything.hide()

    def got_errors(self, text, error):
        found = troubles.errors(text)
        total = sum(g[1] for g in found)
        self.copy.setEnabled(bool(found))
        self.errors.set_text("The journal could not be read." if error and not found else "No errors" if not found else
                             f"{'The last 100 errors' if total >= 100 else f'{total} error' + 's' * (total != 1)} from {len(found)} program{'s' * (len(found) != 1)}")
        self.lines = [f"{updates.ago(when)}  {name}: {said}" for name, _, when, _, lines in found for when, said in lines]
        self.errors.clear()
        for name, count, when, said, _ in found:
            times = f"{count} times, last " if count > 1 else ""
            said = said if len(said) <= 300 else said[:300] + "…"
            self.errors.row(troubles.breakable(name), troubles.breakable(f"{times}{updates.ago(when)}\n{said}"))

    def copy_errors(self):
        QApplication.clipboard().setText("\n".join(self.lines))
