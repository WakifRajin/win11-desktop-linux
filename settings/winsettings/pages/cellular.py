"""Mobile broadband: only of use with a modem in this PC."""
from gi.repository import GLib

from .. import system
from ..controls import Switch, ask_text
from ..forms import Facts, Form
from ..net import BROADBAND, N, addresses
from ..nmedit import V, new
from .netbase import NetPage, change, dns_form, dns_text, push

MM, MODEM, GSM = "org.freedesktop.ModemManager1", "org.freedesktop.ModemManager1.Modem", "org.freedesktop.ModemManager1.Modem.Modem3gpp"
TECH = [(0x8000, "5G"), (0x4000, "4G (LTE)"), (0x3E0, "3G"), (0x1E, "2G")]
STATES = {-1: "Failed", 1: "Starting", 2: "The SIM card is locked", 3: "Off", 4: "Turning off", 5: "Turning on", 6: "Searching for a network", 7: "Searching for a network", 8: "Registered", 9: "Disconnecting",
          10: "Connecting", 11: "Connected"}


class Cellular(NetPage):
    def build(self):
        self.mm = system.Tree(system.SYSTEM, MM, "/org/freedesktop/ModemManager1", self)
        self.none = self.row("cellular", "No cellular modem", "This PC has no modem for mobile networks, or no driver for it.")
        self.sw = Switch()
        self.sw.clicked.connect(N.set_wwan)
        self.pin = self.row("lock", "The SIM card is locked", "Enter its PIN to use the mobile network", push("Enter PIN", self.unlock, True))
        self.main = self.row("cellular", "Cellular", "", self.sw)
        self.go = push("Connect", self.flip, True)
        self.link_ = self.row("globe", "", "", self.go)
        self.roam = Switch()
        self.roam.clicked.connect(lambda v: self.put({"gsm": {"home-only": V("b", not v)}}))
        self.auto = Switch()
        self.auto.clicked.connect(lambda v: self.put({"connection": {"autoconnect": V("b", v)}}, False))
        self.meter = Switch()
        self.meter.clicked.connect(lambda v: self.put({"connection": {"metered": V("i", 1 if v else 2)}}))
        self.own = [self.row("plug", "Connect automatically", "", self.auto), self.row("globe", "Data roaming", "Use data in the networks of other operators. This may cost extra.", self.roam),
                    self.row("rate", "Metered connection", "Some apps might work differently to reduce data usage", self.meter)]
        self.apn = self.row("sliders", "Internet APN", "", push("Edit", self.edit_apn))
        self.dns = self.row("globe", "DNS server assignment", "", push("Edit", self.edit_dns))
        self.card = self.expander("info", "Properties", "", open_=True)
        self.facts = Facts()
        self.card.add(self.facts)
        self.mm.changed.connect(self.sync)
        self.mm.start()
        self.watch()

    dev = property(lambda s: next(iter(N.devices(BROADBAND)), None))

    def con(self):
        dev = self.dev
        return dev.con if dev and dev.con in N.saved else next((p for p, _ in N.connections("gsm")), None)

    def put(self, changes, apply=True):
        change(self.win, self.con(), changes, apply)

    def sync(self):
        dev, con = self.dev, self.con()
        self.path, m = next(iter(self.mm.all(MODEM).items()), (None, {}))
        there = bool(dev or self.path)
        self.none.setVisible(not there)
        for w in (self.main, self.link_, self.apn, self.card):
            w.setVisible(there)
        s = N.saved.get(con, {})
        for w in (*self.own, self.dns):
            w.setVisible(there and bool(s))
        self.pin.setVisible(there and m.get("State") == 2)
        if not there:
            return
        self.sw.setChecked(bool(N.manager.get("WwanEnabled")))
        net = self.mm.get(self.path, GSM)
        tech = next((t for bit, t in TECH if m.get("AccessTechnologies", 0) & bit), "")
        name = net.get("OperatorName") or "Mobile network"
        self.main.set_text(STATES.get(m.get("State"), ""))
        up = bool(dev and (dev.on or dev.connecting))
        self.link_.set_title(name)
        self.link_.set_text(", ".join(x for x in (dev.status() if dev else "", tech, f"signal {m['SignalQuality'][0]}%" if m.get("SignalQuality") else "") if x))
        self.go.setText("Disconnect" if up else "Connect")
        self.go.accent = not up
        self.go.updateGeometry()
        self.go.setEnabled(bool(dev))
        c, g = s.get("connection", {}), s.get("gsm", {})
        self.auto.setChecked(c.get("autoconnect", True))
        self.roam.setChecked(not g.get("home-only"))
        self.meter.setChecked(c.get("metered", 0) == 1)
        self.apn.set_text(g.get("apn") or ("Automatic" if s else "Not set up yet"))
        self.dns.set_text(dns_text(s))
        self.facts.set_pairs([(k, v) for k, v in (("Operator", name), ("Network type", tech), ("Manufacturer", m.get("Manufacturer")), ("Model", m.get("Model")), ("Firmware version", m.get("Revision")),
                                                  ("IMEI", m.get("EquipmentIdentifier")), ("Phone number", ", ".join(m.get("OwnNumbers", [])))) if v] + (addresses(N.tree, dev.p) if dev else []))

    def flip(self):
        dev, con = self.dev, self.con()
        if dev.on or dev.connecting:
            N.disconnect(dev, self.tell)
        elif con:
            N.activate(con, self.tell, dev.path)
        else:
            self.edit_apn(lambda path: N.activate(path, self.tell, dev.path))

    def edit_apn(self, then=None):
        con = self.con()
        g = N.saved.get(con, {}).get("gsm", {})
        f = Form(self.win, "Internet APN", text="Your operator tells you these. Leave the access point empty to have it chosen by the SIM card.")
        f.field("apn", "Access point name (APN)", g.get("apn", ""))
        f.field("user", "User name", g.get("username", ""), hint="Optional")
        f.field("word", "Password", "", secret=True, hint="Unchanged" if g.get("username") else "Optional")
        v = f.run()
        if v is None:
            return
        part = {"apn": V("s", v["apn"]) if v["apn"] else None, "auto-config": None if v["apn"] else V("b", True), "username": V("s", v["user"]) if v["user"] else None}
        if v["word"]:
            part["password"] = V("s", v["word"])
        if con:
            change(self.win, con, {"gsm": part}, secrets=["gsm"] if v["word"] else ())
        else:
            N.add({**new("Cellular", "gsm"), "gsm": {k: x for k, x in part.items() if x is not None}},
                  lambda p, e: (self.win.complain(e, "The access point was not saved."), p and callable(then) and then(p)))

    def edit_dns(self):
        got = dns_form(self.win, N.saved.get(self.con(), {}))
        if got:
            self.put(got)

    def unlock(self):
        pin = ask_text(self.win, "Unlock the SIM card", "Enter the PIN of the SIM card. After three wrong tries it is blocked.", ok="Unlock", password=True,
                       check=lambda t: "" if t.isdigit() and 4 <= len(t) <= 8 else "A PIN has 4 to 8 digits.")
        sim = self.mm.get(self.path, MODEM).get("Sim")
        if pin and sim:
            system.call(system.SYSTEM, MM, sim, MM + ".Sim", "SendPin", GLib.Variant("(s)", (pin,)), lambda v, e: (self.win.complain(e, "The SIM card was not unlocked."), self.mm.refresh()), write=True)


