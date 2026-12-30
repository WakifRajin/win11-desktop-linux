"""Wi-Fi: the networks in reach with joining in place, known networks, and adding one by hand."""
from PyQt5.QtCore import QTimer, pyqtSignal
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .. import nmedit
from ..controls import Bar, Label, Row, Switch
from ..forms import Form, SecretField
from ..net import N, bad_password
from ..nmedit import V
from ..tip import Tip
from ..widgets import Check, FlatButton, FluentMenu, TextField
from .connection import open_properties
from .netbase import SIGN_IN, NetPage, bad_sign_in, discard, drop_list, push, read_sign_in, shape_sign_in, show_key, sign_in_fields, sign_in_form


class SpotItem(QWidget):
    """One network. A click opens it, and joining goes on in there, as on Windows."""
    opened = pyqtSignal(object)

    def __init__(self, page, spot):
        super().__init__()
        self.page, self.spot, self.stage, self.first, self.inside = page, spot, "", False, True
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.row = Row(spot.icon, spot.ssid, "", link="open", inside=True)
        self.row.lay.setContentsMargins(52, 8, 16, 8)
        self.row.clicked.connect(lambda: self.opened.emit(self))
        self.props = FlatButton("info", "", "Properties", mono=True, pad=8)
        self.props.clicked.connect(lambda: open_properties(page.win, self.spot.saved))
        self.share = FlatButton("qr", "", "Share this network with a QR code", mono=True, pad=8)
        self.share.clicked.connect(lambda: show_key(page.win, self.spot.saved))
        self.more = FlatButton("more", "", "More options", mono=True, pad=8)
        self.more.attach_menu(self.menu)
        self.link = push("Connect", self.act, True)     # beside the name; while a key is typed the buttons are below it
        self.row.put(self.link)
        self.row.put(self.share)
        self.row.put(self.props)
        self.row.put(self.more)
        lay.addWidget(self.row)
        self.box = QWidget()
        inner = QVBoxLayout(self.box)
        inner.setContentsMargins(52, 0, 16, 14)
        inner.setSpacing(8)
        self.line = Label("", wrap=True)
        self.field = SecretField()
        self.field.setAccessibleName("Network security key")
        self.field.setMaximumWidth(420)
        self.wrong = Label("", 12, "danger", wrap=True)
        self.auto = Check("Connect automatically")
        self.auto.setChecked(True)
        self.busy = Bar(None, 3)
        self.busy.setMaximumWidth(420)
        for w in (self.line, self.field, self.wrong, self.auto, self.busy):
            inner.addWidget(w)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.next, self.no = push("Next", self.act, True), push("Cancel", self.cancel)
        self.go = self.link
        buttons.addWidget(self.next)
        buttons.addWidget(self.no)
        buttons.addStretch(1)
        inner.addLayout(buttons)
        lay.addWidget(self.box)
        self.field.textChanged.connect(self.look)
        self.field.returnPressed.connect(lambda: self.go.isEnabled() and self.act())
        self.show_stage("")

    def menu(self):
        m = FluentMenu(self)
        m.item("Properties", lambda: open_properties(self.page.win, self.spot.saved), icon="info")
        if not self.spot.enterprise:
            m.item("Share", lambda: show_key(self.page.win, self.spot.saved), icon="qr")
        m.item("Forget", lambda: N.forget(self.spot.saved, self.page.tell), icon="delete")
        return m

    def update_from(self, spot, dev):
        self.spot = spot
        mine = spot.active or self.stage == "busy"
        up = spot.active and dev.on
        state = "Connected" if up else "Connecting" if mine else ""
        safe = "secured" if spot.locked else "open"
        words = f"{state}, {safe}" if state else safe.capitalize()
        self.row.set_text(words)
        self.row.set_icon(spot.icon)
        self.row.setAccessibleDescription(f"{words}, signal {spot.strength}%, {spot.band}")
        self.row.setToolTip(f"{spot.security}\n{spot.band}, signal {spot.strength}%")
        Tip.watch(self.row)
        self.props.setVisible(bool(spot.active and spot.saved))
        self.share.setVisible(bool(spot.active and spot.saved and not spot.enterprise))     # a code cannot hold a user name
        self.more.setVisible(bool(spot.saved))
        if spot.active and self.stage in ("", "connect", "key"):
            self.show_stage("on")
        elif not spot.active and self.stage == "on":
            self.show_stage("")
        elif self.stage == "on":
            self.show_stage("on")

    def show_stage(self, stage, wrong=""):
        """"" closed, connect, key, busy, on (the network in use)"""
        self.stage = stage
        key = stage == "key"
        new = stage == "connect" and not self.spot.saved
        self.box.setVisible(key or stage == "busy" or new or bool(wrong))
        self.line.setVisible(key or stage == "busy")
        self.line.setText("Enter the network security key" if key else "Checking network requirements")
        self.field.setVisible(key)
        self.auto.setVisible(new)
        self.busy.setVisible(stage == "busy")
        self.no.setVisible(stage in ("key", "busy"))
        self.go = self.next if key else self.link
        self.next.setVisible(key)
        self.link.setVisible(stage in ("connect", "on"))
        self.link.accent = stage != "on"
        self.link.setText("Connect" if stage != "on" else "Disconnect" if self.connected() else "Cancel")
        self.wrong.setText(wrong)
        self.wrong.setVisible(bool(wrong))
        self.go.updateGeometry()
        self.look() if key else self.go.setEnabled(True)
        if key:
            QTimer.singleShot(0, self.field.setFocus)

    def connected(self):
        dev = N.wifi()
        return bool(dev and dev.on)

    def look(self):
        text = self.field.text()
        bad = "" if self.spot.wep else bad_password(text, self.spot.kind == "sae")
        self.go.setEnabled(bool(text) and not bad)
        if self.field.isModified():
            self.wrong.setText("")
            self.wrong.hide()

    def cancel(self):
        if self.stage == "busy":
            dev = N.wifi()
            if dev and dev.connecting:
                N.disconnect(dev, lambda e: None)
        self.field.clear()
        self.show_stage("")

    def act(self):
        dev = N.wifi()
        if not dev:
            return
        s = self.spot
        if self.stage == "on":
            N.disconnect(dev, self.page.tell)
        elif self.stage == "connect" and s.saved:
            self.show_stage("busy")
            N.activate(s.saved, self.done, dev.path, s.path)
        elif self.stage == "connect" and s.enterprise:
            who = sign_in_form(self.page.win, f"Sign in to {s.ssid}")
            if who:
                self.show_stage("busy")
                N.join(s, "", self.auto.isChecked(), self.done, who)
        elif self.stage == "connect" and s.locked:
            self.show_stage("key")
        else:
            word = self.field.text() if self.stage == "key" else ""
            self.show_stage("busy")
            N.join(s, word, self.auto.isChecked(), self.done)

    def done(self, error):
        try:
            if error is None:
                self.field.clear()
                self.show_stage("on")
            elif not str(error):
                self.show_stage("")
            elif "security key" in str(error) and self.spot.saved:
                self.show_stage("connect")
                self.fix()
            elif "security key" in str(error):
                self.field.setModified(False)
                self.show_stage("key", str(error))
                self.field.selectAll()
            else:
                self.show_stage("connect", f"Can't connect to this network. {error}")
        except RuntimeError:
            pass        # the network left the list in the meantime
        self.page.sync()

    def fix(self):
        """The key of a known network was changed at the router."""
        con, s = self.spot.saved, self.spot
        f = Form(self.page.win, s.ssid, ok="Connect", text=str("The network security key isn't correct. Enter the new one."),
                 check=lambda v: ("Enter the key." if not v["key"] else "") if s.wep else bad_password(v["key"], s.kind == "sae") or ("" if v["key"] else "Enter the key."))
        f.field("key", "Network security key", secret=True)
        v = f.run()
        if not v:
            return
        self.show_stage("busy")
        dev = N.wifi()
        N.edit(con, {nmedit.KEYS: {"wep-key0" if s.wep else "psk": V("s", v["key"])}}, lambda e: self.done(e) if e or not dev else N.activate(con, self.done, dev.path, s.path))


class Wifi(NetPage):
    def build(self):
        self.sw = Switch()
        self.sw.clicked.connect(N.set_wifi)
        self.power = self.row("wifi", "Wi-Fi", "", self.sw)
        self.now = self.link("info", "Network properties", "", lambda: None)
        self.now.link = "page"
        self.now.clicked.disconnect()
        self.now.clicked.connect(lambda: open_properties(self.win, N.wifi() and N.wifi().con))
        self.list = self.expander("wifi", "Show available networks", "", open_=True)
        self.items = {}
        self.hidden = Row("add", "Hidden network", "Connect to a network that does not show its name", link="open", inside=True)
        self.hidden.lay.setContentsMargins(52, 8, 16, 8)
        self.hidden.clicked.connect(lambda: add_network(self.win, hidden=True))
        self.list.add(self.hidden)
        self.link("star", "Manage known networks", "Add, remove, and edit networks", "known-networks")
        self.link("chip", "Hardware properties", "View and manage Wi-Fi adapter properties", "hardware")
        self.scan = QTimer(self, interval=10000, timeout=N.scan)
        self.watch()

    def opened(self):
        N.scan()
        self.scan.start()

    def closed(self):
        self.scan.stop()

    def sync(self):
        on, dev = N.wifi_on, N.wifi()
        self.sw.setChecked(on)
        self.sw.setEnabled(bool(dev) and not N.wifi_blocked)
        self.power.set_text("This PC has no Wi-Fi adapter, or it is disabled" if N.tree.ready and not dev else "Turned off by a switch on this PC" if N.wifi_blocked else "")
        spots = {s.ssid: s for s in N.spots()} if on and dev else {}
        active = next((s for s in spots.values() if s.active), None)
        self.now.setVisible(bool(active and active.saved))
        if active:
            self.now.set_title(f"{active.ssid.strip()} properties")
            self.now.set_text(f"Connected, {'secured' if active.locked else 'open'}" if dev.on else "Connecting")
        self.list.setVisible(on and bool(dev))
        self.list.set_text("" if spots else "Looking for networks")
        for gone in set(self.items) - set(spots):
            if self.items[gone].stage not in ("key", "busy"):      # a weak network comes and goes; what is typed stays
                discard(self.items.pop(gone))
        order = [*spots, *(k for k in self.items if k not in spots)]
        for i, name in enumerate(order):
            item = self.items.get(name)
            if not item:
                item = self.items[name] = SpotItem(self, spots[name])
                item.opened.connect(self.open_one)
            if self.list.lines.indexOf(item) != i:
                self.list.lines.insertWidget(i, item)
                item.show()
            if name in spots:
                item.update_from(spots[name], dev)
        self.list._fit()

    def open_one(self, item):
        for other in self.items.values():
            if other is not item and other.stage in ("connect", "key"):
                other.show_stage("")
        if item.stage == "":
            item.show_stage("on" if item.spot.active else "connect")
        elif item.stage == "connect":
            item.show_stage("")


def add_network(win, hidden=False):
    """A network whose name is typed in. It is joined at once when it is in reach, or kept for later."""
    def shape(v):
        f.show_only(key=v["kind"] in ("psk", "sae", "wep"))
        shape_sign_in(f, v, v["kind"] == "eap")

    def check(v):
        if not v["name"]:
            return "Enter the name of the network."
        if len(v["name"].encode()) > 32:
            return "The name is too long."
        if v["kind"] in ("psk", "sae", "wep") and not v["key"]:
            return "Enter the network security key."
        if v["kind"] == "psk":
            return bad_password(v["key"])
        if v["kind"] == "wep" and len(v["key"]) not in (5, 10, 13, 26):
            return "A WEP key has 5, 10, 13 or 26 characters."
        return bad_sign_in(v) if v["kind"] == "eap" else ""
    f = Form(win, "Hidden network" if hidden else "Add a new network", ok="Connect" if hidden else "Save", check=check, shape=shape)
    f.field("name", "Network name (SSID)")
    f.choice("kind", "Security type", nmedit.KINDS, "psk")
    f.field("key", "Network security key", secret=True)
    sign_in_fields(f, {})
    f.check("auto", "Connect automatically", True)
    if not hidden:
        f.check("hidden", "Connect even if this network is not broadcasting its name")
    v = f.run()
    if not v:
        return
    who = nmedit.sign_in(read_sign_in({k: v[k] for k in SIGN_IN})) if v["kind"] == "eap" else None
    if hidden:
        N.join_hidden(v["name"], v["kind"], v["key"], v["auto"], lambda e: win.complain(e, "Can't connect to this network."), who)
        return
    parts = {**nmedit.new(v["name"], nmedit.WIFI, v["auto"]), **nmedit.security(v["kind"], v["key"]),
             nmedit.WIFI: {"ssid": V("ay", v["name"].encode()), "hidden": V("b", v["hidden"])}, **({nmedit.X: who} if who else {})}
    N.add(parts, lambda path, e: win.complain(e, "The network was not saved."))


SORTS = [("order", "Preference"), ("name", "A to Z"), ("used", "Last used")]
FILTERS = [("all", "All"), ("auto", "Automatic"), ("hand", "Not automatic"), ("metered", "Metered"), ("open", "Open")]


class Known(NetPage):
    def build(self):
        self.row("add", "Add a new network", "", push("Add network", lambda: add_network(self.win)))
        self.find = TextField()
        self.find.setPlaceholderText("Search known networks")
        self.find.setAccessibleName("Search known networks")
        self.find.setMaximumWidth(320)
        self.find.textChanged.connect(lambda: self.sync())
        self.col.addSpacing(8)
        self.add(self.find)
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 4, 0, 8)
        lay.setSpacing(8)
        self.sort = drop_list(SORTS, "order", lambda _: self.sync())
        self.only = drop_list(FILTERS, "all", lambda _: self.sync())
        for text, d in (("Sort by:", self.sort), ("Filter by:", self.only)):
            lay.addWidget(Label(text, 14, "text2"))
            lay.addWidget(d)
            lay.addSpacing(8)
            d.setAccessibleName(text)
        lay.addStretch(1)
        self.add(bar)
        self.none = self.row("wifi", "No known networks", "Networks you connect to are kept here.")
        self.rows = {}
        self.watch()

    def shown(self):
        words, have = self.find.text().casefold(), {}
        for path, s in N.known():
            c = s["connection"]
            ok = {"auto": c.get("autoconnect", True), "hand": not c.get("autoconnect", True), "metered": c.get("metered", 0) == 1, "open": nmedit.KEYS not in s}.get(self.only.value, True)
            if ok and words in c.get("id", "").casefold():
                have[path] = c
        key = {"name": lambda i: i[1].get("id", "").casefold(), "used": lambda i: -i[1].get("timestamp", 0),
               "order": lambda i: (not N.active_of(i[0]), -i[1].get("autoconnect-priority", 0), -i[1].get("timestamp", 0))}[self.sort.value]
        return dict(sorted(have.items(), key=key))

    def sync(self):
        have = self.shown()
        for gone in set(self.rows) - set(have):
            discard(self.rows.pop(gone))
        base = self.col.indexOf(self.none) - len(self.rows)
        for i, (path, c) in enumerate(have.items()):
            r = self.rows.get(path)
            if not r:
                r = self.rows[path] = Row("wifi", c.get("id", ""), "", push("Forget", lambda p=path, n=c.get("id", ""): self.forget(p, n)), link="page")
                r.clicked.connect(lambda p=path: open_properties(self.win, p))
            if self.col.indexOf(r) != base + i:
                self.col.insertWidget(base + i, r)
            r.set_title(c.get("id", ""))
            r.set_text(", ".join(x for x in ("Connected" if N.active_of(path) == 2 else "", "" if c.get("autoconnect", True) else "Does not connect automatically",
                                             "Metered" if c.get("metered", 0) == 1 else "") if x))
        known = bool(N.known())
        self.none.setVisible(not have)
        self.none.set_title("No results" if known else "No known networks")
        self.none.set_text("" if known else "Networks you connect to are kept here.")

    def forget(self, path, name):
        if self.win.ask("Forget this network?", f"To use “{name}” again you will need its security key.", yes="Forget"):
            N.forget(path, self.tell)

