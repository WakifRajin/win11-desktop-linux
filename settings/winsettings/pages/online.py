"""Accounts > Email & accounts: the accounts of GNOME Online Accounts."""
from gi.repository import GLib

from .. import system
from ..controls import InfoBar, Page, Spinner, Switch
from ..widgets import PushButton

NAME, ROOT = "org.gnome.OnlineAccounts", "/org/gnome/OnlineAccounts"
ACCOUNT = NAME + ".Account"
# property that turns it off, the interface that is there while it is on, title
SERVICES = [("Mail", "Email"), ("Calendar", "Calendar"), ("Contacts", "Contacts"), ("Files", "Files"), ("Photos", "Photos"), ("Documents", "Documents"),
            ("Music", "Music"), ("Todo", "Tasks"), ("Printers", "Printers"), ("Ticketing", "Network sign-in (Kerberos)")]


def services(objects):
    """[(key, title, on)] of one account: a service is shown when it is on (its interface is there) or was turned off."""
    account = objects.get(ACCOUNT, {})
    out = []
    for key, title in SERVICES:
        off = account.get(key + "Disabled", False)
        if off or f"{NAME}.{key}" in objects:
            out.append((key, title, not off))
    return out


class Online(Page):
    def build(self):
        self.tree = None
        self.can_add = system.has("gnome-control-center")
        self.trouble = self.add(InfoBar())
        self.section("Accounts used by email, calendar and contacts")
        self.wait = self.row("mail", "Looking for accounts", "", Spinner(18))
        self.none = self.row("person", "No accounts yet", "Accounts that you add are listed here.")
        self.none.hide()
        self.spot = self.add(InfoBar())
        self.cards, self.seen = [], None
        if self.can_add:
            self.section("Add an account")
            self.button_row("add", "Add account", "The sign-in page of Google, Microsoft and others can only be shown by GNOME’s window for online accounts, which opens for this.",
                            "Add account", lambda: system.gnome_panel("online-accounts"))

    def opened(self):
        if self.tree is None:
            self.tree = system.Tree(system.SESSION, NAME, ROOT, self)
            self.tree.changed.connect(self.sync)
            self.tree.start()
        else:
            self.tree.refresh()

    def accounts(self):
        """[(path, objects)] without those that are being set up."""
        found = [(p, o) for p, o in self.tree.objects.items() if ACCOUNT in o and not o[ACCOUNT].get("IsTemporary")]
        return sorted(found, key=lambda x: (x[1][ACCOUNT].get("ProviderName", ""), x[1][ACCOUNT].get("PresentationIdentity", "")))

    def sync(self):
        if not self.tree.ready:
            return
        self.wait.hide()
        there = "/org/gnome/OnlineAccounts/Manager" in self.tree.objects or bool(self.accounts())
        self.trouble.say("" if there else "The service for online accounts is not available. It is part of GNOME Online Accounts (gnome-online-accounts).", "caution")
        found = self.accounts()
        self.none.setVisible(there and not found)
        now = [(p, sorted(o[ACCOUNT].items(), key=lambda x: x[0]), services(o)) for p, o in found]
        if now == self.seen:
            return
        self.seen = now
        was_open = {c.path for c in self.cards if c.is_open}
        for c in self.cards:
            c.hide()
            self.col.removeWidget(c)
            c.deleteLater()
        self.cards = [self.card(p, o, p in was_open) for p, o in found]
        for c in self.cards:
            self.col.removeWidget(c)
            self.col.insertWidget(self.col.indexOf(self.spot), c)

    def card(self, path, objects, open_):
        a = objects[ACCOUNT]
        attention = a.get("AttentionNeeded", False)
        c = self.expander("warning" if attention else "mail", a.get("PresentationIdentity") or a.get("Identity", "Account"),
                          a.get("ProviderName", "") + ("  |  Needs your attention" if attention else ""), open_=open_ or attention)
        c.path = path
        if attention:
            again = PushButton("Sign in again", True)
            again.clicked.connect(lambda: self.sign_in_again(path, a.get("Id", "")))
            c.row("This account needs attention", "The sign-in has expired or was refused.", again)
        for key, title, on in services(objects):
            s = Switch(on)
            s.setEnabled(not a.get("IsLocked"))
            s.clicked.connect(lambda v, key=key, s=s: self.put(path, key, v, s))
            c.row(title, "", s)
        gone = PushButton("Remove")
        gone.clicked.connect(lambda: self.remove(path, a))
        gone.setEnabled(not a.get("IsLocked"))
        c.row("Remove this account from this PC", "Set up by your organization" if a.get("IsLocked") else "What is stored online stays.", gone)
        return c

    def put(self, path, key, on, switch):
        def done(_, error):
            if error:
                switch.setChecked(not on)
                self.win.complain(error, "The account was not changed.")
            self.tree.refresh()
        system.set_prop(system.SESSION, NAME, path, ACCOUNT, key + "Disabled", GLib.Variant("b", not on), done)

    def sign_in_again(self, path, ident):
        def checked(_, error):
            if error and self.can_add:          # it is really expired: GNOME's window has the sign-in page
                system.gnome_panel("online-accounts", ident)
            elif error:
                self.win.complain(error, "The account could not be checked.")
            self.tree.refresh()
        self.tree.method(path, ACCOUNT, "EnsureCredentials", None, checked)

    def remove(self, path, a):
        if not self.win.ask("Remove this account?", f"{a.get('PresentationIdentity', '')} ({a.get('ProviderName', '')}) is no longer used by mail, calendar and other apps on this PC.",
                            yes="Remove", danger=True):
            return
        self.tree.method(path, ACCOUNT, "Remove", None, lambda _, e: (self.win.complain(e, "The account was not removed."), self.tree.refresh()))
