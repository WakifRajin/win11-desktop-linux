"""What the network pages share: keeping up to date, and the windows for addresses, sign-in and keys."""
import os

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout

from .. import nmedit, qr
from ..controls import DropButton, Label, Page
from ..forms import Form, QrPicture
from ..net import N
from ..nmedit import V
from ..widgets import FluentDialog, PushButton

CERTS = "Certificates (*.pem *.crt *.cer *.der *.p12 *.pfx *.key);;All files (*)"


class NetPage(Page):
    """Keeps itself up to date with NetworkManager."""

    def watch(self):
        N.changed.connect(self.sync)
        N.start()
        self.sync()

    def sync(self):
        pass

    def tell(self, error, what="Can't connect to this network"):
        self.win.complain(error, what)


def push(text, fn, accent=False):
    b = PushButton(text, accent)
    b.clicked.connect(lambda: fn())
    return b


def drop_list(choices, value, fn):
    d = DropButton(choices, value)
    d.chosen.connect(fn)
    return d


def discard(widget):
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()


def change(win, con, changes, apply=True, what="These settings were not saved.", after=lambda: None, secrets=()):
    """Saves, and lets a connection that is in use take them over."""
    def saved(e):
        if e:
            win.complain(e, what)
        elif apply and N.active_of(con):
            N.refresh(con, lambda e: win.complain(e, "The connection could not be started again."))
        after()
        if e:
            N.changed.emit()        # the controls go back to what is true
    N.edit(con, changes, saved, secrets)


# --------------------------------------------------------------------------- addresses
def _addresses(part):
    return part.get("address-data") or []


def manual(part):
    return part.get("method") == "manual"


def ip_text(s):
    """How this connection gets its addresses, for one line."""
    out = [f"{a['address']}/{a['prefix']}" for name in ("ipv4", "ipv6") if manual(s.get(name, {})) for a in _addresses(s[name])]
    return "Manual: " + ", ".join(out) if out else "Automatic (DHCP)"


def dns_text(s):
    out = nmedit.dns_of(s.get("ipv4", {})) + nmedit.dns_of(s.get("ipv6", {}), "ipv6")
    return "Manual: " + ", ".join(out) if out else "Automatic (DHCP)"


BAD = "Check one or more settings and try again."


def ip_form(win, s):
    """Automatic or manual addresses for both families: changes for N.edit, or None."""
    four, six = s.get("ipv4", {}), s.get("ipv6", {})
    a4, a6 = (_addresses(four) or [{}])[0], (_addresses(six) or [{}])[0]
    d4, d6 = nmedit.dns_of(four), nmedit.dns_of(six, "ipv6")

    def shape(v):
        by_hand = v["how"] == "manual"
        f.show_only(on4=by_hand, on6=by_hand, **{k: by_hand and v["on4"] for k in ("ip4", "mask4", "gate4", "dns4", "more4")},
                    **{k: by_hand and v["on6"] for k in ("ip6", "mask6", "gate6", "dns6", "more6")})

    def check(v):
        try:
            return "" if read(v) else "Turn on IPv4 or IPv6."
        except ValueError:
            return BAD

    def read(v):
        if v["how"] == "auto":
            return {"ipv4": {**nmedit.ip_auto(False), **(nmedit.dns_part(False, []) if manual(four) else {})},
                    "ipv6": {**nmedit.ip_auto(True), **(nmedit.dns_part(True, []) if manual(six) else {})}}
        if not v["on4"] and not v["on6"]:
            return None
        out = {}
        for n, part, is6 in (("4", four, False), ("6", six, True)):
            if v["on" + n]:
                out["ipv" + n] = {**nmedit.ip_part(is6, v["ip" + n], v["mask" + n], v["gate" + n], _addresses(part)[1:]),
                                  **nmedit.dns_part(is6, [v["dns" + n]] + nmedit.split(v["more" + n]))}
            elif manual(part):
                out["ipv" + n] = {**nmedit.ip_auto(is6), **nmedit.dns_part(is6, [])}
        return out

    f = Form(win, "Edit IP settings", check=check, shape=shape)
    f.choice("how", "", [("auto", "Automatic (DHCP)"), ("manual", "Manual")], "manual" if manual(four) or manual(six) else "auto").setAccessibleName("Edit IP settings")
    f.switch("on4", "IPv4", manual(four) or not manual(six))
    f.field("ip4", "IP address", a4.get("address", ""))
    f.field("mask4", "Subnet mask", nmedit.mask(a4["prefix"]) if a4 else "", hint="255.255.255.0")
    f.field("gate4", "Gateway", four.get("gateway", ""))
    f.field("dns4", "Preferred DNS", (d4 or [""])[0])
    f.field("more4", "Alternate DNS", ", ".join(d4[1:]))
    f.switch("on6", "IPv6", manual(six))
    f.field("ip6", "IP address", a6.get("address", ""))
    f.field("mask6", "Subnet prefix length", a6.get("prefix", "") if a6 else "", hint="64")
    f.field("gate6", "Gateway", six.get("gateway", ""))
    f.field("dns6", "Preferred DNS", (d6 or [""])[0])
    f.field("more6", "Alternate DNS", ", ".join(d6[1:]))
    v = f.run()
    return read(v) if v else None


def encrypts_dns():
    """Only systemd-resolved can encrypt what NetworkManager asks."""
    return "systemd/resolve" in os.path.realpath("/etc/resolv.conf")


def dns_form(win, s):
    four, six = s.get("ipv4", {}), s.get("ipv6", {})
    d4, d6 = nmedit.dns_of(four), nmedit.dns_of(six, "ipv6")
    suffix = list(dict.fromkeys(four.get("dns-search", []) + six.get("dns-search", [])))

    def shape(v):
        by_hand = v["how"] == "manual"
        f.show_only(on4=by_hand, on6=by_hand, dns4=by_hand and v["on4"], more4=by_hand and v["on4"], dns6=by_hand and v["on6"], more6=by_hand and v["on6"])

    def check(v):
        try:
            got = read(v)
        except ValueError:
            return BAD
        if v["how"] == "manual" and not (got["ipv4"]["dns-data"] or got["ipv6"]["dns-data"]):
            return "Enter at least one DNS server."
        return ""

    def read(v):
        by_hand, names = v["how"] == "manual", nmedit.split(v["suffix"])
        out = {}
        for n, is6 in (("4", False), ("6", True)):
            servers = [v["dns" + n]] + nmedit.split(v["more" + n]) if by_hand and v["on" + n] else []
            out["ipv" + n] = {**nmedit.dns_part(is6, servers, auto=not by_hand), "dns-search": V("as", names) if names else None}
        if "tls" in v:
            out["connection"] = {"dns-over-tls": V("i", v["tls"]) if v["tls"] >= 0 else None}
        return out
    f = Form(win, "Edit DNS settings", check=check, shape=shape)
    f.choice("how", "", [("auto", "Automatic (DHCP)"), ("manual", "Manual")], "manual" if d4 or d6 else "auto").setAccessibleName("Edit DNS settings")
    f.switch("on4", "IPv4", bool(d4) or not d6)
    f.field("dns4", "Preferred DNS", (d4 or [""])[0])
    f.field("more4", "Alternate DNS", ", ".join(d4[1:]))
    f.switch("on6", "IPv6", bool(d6))
    f.field("dns6", "Preferred DNS", (d6 or [""])[0])
    f.field("more6", "Alternate DNS", ", ".join(d6[1:]))
    f.field("suffix", "Search domains, separated by commas", ", ".join(suffix))
    if encrypts_dns():
        f.choice("tls", "DNS encryption (DNS over TLS)", [(-1, "As the system is set"), (0, "Off"), (1, "On if the server offers it"), (2, "Always on")],
                 s.get("connection", {}).get("dns-over-tls", -1))
    v = f.run()
    return read(v) if v else None


def routes_form(win, s):
    """Routes as lines of text: 10.0.0.0/8 via 192.168.1.1 metric 50"""
    def line(where, hop, metric):
        return where + (f" via {hop}" if hop else "") + (f" metric {metric}" if metric else "")

    def parse(text, is6):
        out = []
        for one in filter(None, (x.strip() for x in text.split(","))):
            w = one.split()
            got = dict(zip(w[1::2], w[2::2]))
            if len(w) % 2 == 0 or set(got) - {"via", "metric"}:
                raise ValueError(one)
            out.append((w[0], got.get("via", ""), got.get("metric", "")))
        return nmedit.routes(out, is6)

    def read(v):
        return {"ipv4": {"route-data": parse(v["r4"], False), "ignore-auto-routes": V("b", v["only"])},
                "ipv6": {"route-data": parse(v["r6"], True), "ignore-auto-routes": V("b", v["only"])}}

    def check(v):
        try:
            read(v)
            return ""
        except ValueError:
            return BAD
    f = Form(win, "Edit routes", check=check, width=520,
             text="Which addresses are reached through this connection. Separate several routes with commas.")
    for key, name, hint in (("r4", "ipv4", "10.0.0.0/8 via 192.168.1.1 metric 50"), ("r6", "ipv6", "2001:db8::/32 via fe80::1")):
        f.field(key, "IPv4 routes" if name == "ipv4" else "IPv6 routes", ", ".join(line(*r) for r in nmedit.routes_of(s.get(name, {}))), hint=hint)
    f.check("only", "Ignore the routes that the network sends", s.get("ipv4", {}).get("ignore-auto-routes"))
    v = f.run()
    return read(v) if v else None


# ----------------------------------------------------------------------------- sign-in
def sign_in_fields(f, v):
    """The fields for a network of a company or school. v: values of nmedit.sign_in_of."""
    f.choice("eap", "EAP method", nmedit.EAP, v.get("eap", "peap"))
    f.choice("inner_peap", "Authentication method", nmedit.INNER["peap"], v.get("inner") or "mschapv2")
    f.choice("inner_ttls", "Authentication method", nmedit.INNER["ttls"], v.get("inner") or "pap")
    f.field("identity", "User name", v.get("identity", ""))
    f.field("password", "Password", v.get("password", ""), secret=True)
    f.file("cert", "Your certificate", v.get("cert", ""), CERTS)
    f.file("key", "Your private key, or a .p12 file with both", v.get("key", ""), CERTS)
    f.field("key_password", "Password of the private key", v.get("key_password", ""), secret=True)
    f.choice("trust", "Verify the server with", [("system", "The certificates of this PC"), ("file", "A certificate file"), ("none", "Nothing (not secure)")],
             "file" if v.get("ca") else "system" if v.get("system_ca") or not v.get("identity") else "none")
    f.file("ca", "Certificate of the server's authority", v.get("ca", ""), CERTS)
    f.field("domain", "Name of the server", v.get("domain", ""), hint="Optional, such as radius.example.org")
    f.field("anonymous", "Anonymous identity", v.get("anonymous", ""), hint="Optional, sent before the connection is encrypted")


SIGN_IN = ("eap", "inner_peap", "inner_ttls", "identity", "password", "cert", "key", "key_password", "trust", "ca", "domain", "anonymous")


def shape_sign_in(f, v, on=True):
    tls, pwd = v["eap"] == "tls", v["eap"] == "pwd"
    f.show_only(eap=on, identity=on, inner_peap=on and v["eap"] == "peap", inner_ttls=on and v["eap"] == "ttls", password=on and not tls, cert=on and tls,
                key=on and tls, key_password=on and tls, trust=on and not pwd, ca=on and not pwd and v["trust"] == "file", domain=on and not pwd,
                anonymous=on and v["eap"] in nmedit.INNER)


def read_sign_in(v):
    return {**v, "inner": v.get("inner_" + v["eap"], ""), "ca": v["ca"] if v["trust"] == "file" else "", "system_ca": v["trust"] == "system"}


def bad_sign_in(v):
    if v["trust"] == "file" and v["eap"] != "pwd" and not v["ca"]:
        return "Choose the certificate of the server's authority."
    return nmedit.bad_sign_in(read_sign_in(v))


def sign_in_form(win, title, now=None, can_be_off=False):
    """The 802-1x section, None when cancelled, {} when signing in was turned off."""
    now = now or {}

    def shape(v):
        shape_sign_in(f, v, v.get("on", True))
    f = Form(win, title, ok="OK" if can_be_off else "Connect", check=lambda v: "" if not v.get("on", True) else bad_sign_in(v), shape=shape)
    if can_be_off:
        f.switch("on", "Use IEEE 802.1X authentication", bool(now))
    sign_in_fields(f, now)
    v = f.run()
    if v is None:
        return None
    return nmedit.sign_in(read_sign_in(v)) if v.get("on", True) else {}


# -------------------------------------------------------------------------------- keys
def show_key(win, con):
    """The key of a Wi-Fi network, as text and for a phone's camera."""
    s = N.saved.get(con, {})
    name = bytes(s.get(nmedit.WIFI, {}).get("ssid", b"")).decode("utf-8", "replace")
    how = s.get(nmedit.KEYS, {}).get("key-mgmt", "")
    kind = {"none": "wep", "owe": "owe", "": "open"}.get(how, "psk")

    def got(key, error):
        if error and not str(error):
            return      # the password window was closed
        if not key and kind in ("psk", "wep"):
            win.tell("Wi-Fi security key", "The key of this network could not be read.", str(error or "It may be kept in the keyring of another user."))
            return
        d = FluentDialog("Wi-Fi security key" if key else "Share this network", win, width=440)
        d.text("Scan this QR code with a phone or another PC to join the network.")
        row = QHBoxLayout()
        row.setSpacing(20)
        try:
            row.addWidget(QrPicture(qr.matrix(nmedit.qr_text(name, key, kind, bool(s.get(nmedit.WIFI, {}).get("hidden"))))), 0, Qt.AlignTop)
        except ValueError:
            pass        # too long for a code; the text is still there
        words = QVBoxLayout()
        words.setSpacing(2)
        for a, b in (("Network name", name), ("Security key", key)):
            if b:
                words.addWidget(Label(a, 12, "text2"))
                lab = Label(b, 14, weight=QFont.DemiBold, wrap=True)
                lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lab.setMinimumWidth(150)
                words.addWidget(lab)
                words.addSpacing(8)
        words.addStretch(1)
        row.addLayout(words, 1)
        d.body.addLayout(row)
        if key:
            d.button("Copy key", fn=lambda: QApplication.clipboard().setText(key))
        d.button("Close", accent=True)
        d.run()
    if kind in ("psk", "wep"):
        N.key(con, got)
    else:
        got("", None)
