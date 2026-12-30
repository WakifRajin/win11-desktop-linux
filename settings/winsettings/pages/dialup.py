"""Dial-up: connections that sign in to the provider with a name and password over a network cable (PPPoE)."""
from .. import nmedit, system
from ..controls import Expander, Row, Switch
from ..forms import Form
from ..net import ETHERNET, N
from ..nmedit import V
from .netbase import NetPage, change, discard, push
from .vpn import VpnProperties

CANT = "Can't connect to the internet"
KIND = "pppoe"


def parts(v):
    """The settings NetworkManager wants, from the values of the form."""
    return {KIND: {"username": V("s", v["user"]), "password": V("s", v["word"]) if v["word"] else None, "service": V("s", v["service"]) if v["service"] else None,
                   "parent": V("s", v["over"]) if v["over"] else None}}


class Dialup(NetPage):
    def build(self):
        self.row("dial", "Dial-up connections", "Sign in to your internet provider with a user name and password (PPPoE)", push("Set up a new connection", self.create, True))
        self.none = self.row("ethernet", "No dial-up connections", "You need one if your modem is connected by a network cable and your provider gave you a user name and password.")
        self.cards, self.busy = {}, set()
        if not system.tool("pppd"):
            self.note("Connecting needs the package “ppp” of your system.")
        self.note("Modems that dial a telephone number are not supported by the network service of Linux. For a modem with a SIM card, use Cellular.")
        self.section("Related settings")
        self.link("ethernet", "Ethernet", "The cable this connection goes over", "ethernet")
        self.link("cellular", "Cellular", "Modems with a SIM card", "cellular")
        self.watch()

    def sync(self):
        have = dict(N.connections(KIND))
        for gone in set(self.cards) - set(have):
            discard(self.cards.pop(gone))
        base = self.col.indexOf(self.none) - len(self.cards)
        for i, (path, s) in enumerate(have.items()):
            c = s["connection"]
            e = self.cards.get(path)
            if not e:
                e = self.cards[path] = self.card(path)
            if self.col.indexOf(e) != base + i:
                self.col.insertWidget(base + i, e)
            state = N.active_of(path)
            user = s.get(KIND, {}).get("username", "")
            e.set_title(c.get("id", ""))
            e.set_text(("Connected" if state == 2 else "Connecting" if state == 1 or path in self.busy else "Not connected") + (f", {user}" if user else ""))
            e.go.setText("Disconnect" if state else "Connect")
            e.go.accent = not state
            e.go.updateGeometry()
            e.auto.setChecked(c.get("autoconnect", True))
        self.none.setVisible(not have)

    def card(self, path):
        go = push("Connect", lambda: self.toggle(path), True)
        e = Expander("dial", "", "", go)
        e.go, e.auto = go, Switch()
        e.row("Connect automatically", "", e.auto)
        e.auto.clicked.connect(lambda v: change(self.win, path, {"connection": {"autoconnect": V("b", v)}}, False))
        e.row("Connection properties", "User name, password and network adapter", push("Edit", lambda: self.edit(path)))
        more = e.add(Row("", "Advanced options", "Addresses, DNS, routes, metered connection", link="page", inside=True))
        more.clicked.connect(lambda: self.open(path))
        e.row("Remove this connection", "", push("Remove", lambda: self.remove(path)))
        return e

    def open(self, path):
        self.win.make("dialup-properties").show_one(path)
        self.win.go("dialup-properties")

    def toggle(self, path):
        if N.active_of(path):
            N.deactivate(path, lambda e: self.tell(e, CANT))
            return
        self.busy.add(path)

        def done(e):
            self.busy.discard(path)
            self.tell(e, CANT)
            self.sync()
        N.activate(path, done)
        self.sync()

    def remove(self, path):
        name = N.saved[path]["connection"].get("id", "")
        if self.win.ask("Remove this connection?", f"“{name}” and its password will be deleted.", yes="Remove"):
            N.forget(path, self.tell)

    def ask(self, title, ok, name="", old=None):
        """The form for a new connection or an old one: its values, or None."""
        old = old or {}
        f = Form(self.win, title, ok=ok, text="Your internet provider gave you these.",
                 check=lambda v: "Enter a name for this connection." if not v["name"] else "" if v["user"] else "Enter the user name.")
        f.field("name", "Connection name", name)
        f.field("user", "User name", old.get("username", ""))
        f.field("word", "Password", old.get("password", ""), secret=True)
        cards = [(d.iface, f"Ethernet ({d.iface})") for d in N.devices(ETHERNET)]
        over = old.get("parent", "") or (cards[0][0] if cards and not old else "")
        if over and over not in dict(cards):
            cards.append((over, over))
        f.choice("over", "Network adapter", cards + ([] if over else [("", "Automatic")]), over)
        f.field("service", "Service name (optional)", old.get("service", ""), hint="Only if your provider asks for it")
        return f.run()

    def create(self):
        if not N.devices(ETHERNET):
            self.win.complain(system.Failed("This kind of connection goes over a network cable, and this PC has no Ethernet adapter."), "No Ethernet adapter")
            return
        v = self.ask("Set up a new connection", "Connect", "Broadband connection")
        if not v:
            return

        def added(path, e):
            self.tell(e, "The connection was not added.")
            if path and not e:
                self.busy.add(path)

                def done(error):
                    self.busy.discard(path)
                    self.tell(error, CANT)
                    self.sync()
                N.activate(path, done)
        own = {k: x for k, x in parts(v)[KIND].items() if x is not None}
        # Not by itself at first: it would dial again and again with a wrong password.
        N.add({**nmedit.new(v["name"], KIND, False), KIND: own, "ipv4": {"method": V("s", "auto")}, "ipv6": {"method": V("s", "auto")}}, added)

    def edit(self, path):
        s = N.saved.get(path)
        if not s:
            return

        def go(kept, e):
            if e and not str(e):
                return      # the user did not allow it
            v = self.ask("Connection properties", "Save", s["connection"].get("id", ""), {**s.get(KIND, {}), **kept})
            if v:
                change(self.win, path, {**parts(v), "connection": {"id": V("s", v["name"])}})
        N.secrets(path, KIND, go)


class DialupProperties(VpnProperties):
    ID, KINDS, NONE = "dialup-properties", (KIND,), ("dial", "No connection is chosen", "Choose one on the Dial-up page.")

    def build(self):
        super().build()
        self.view.meter_row.show()
