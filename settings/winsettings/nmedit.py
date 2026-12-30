"""The parts of a NetworkManager connection: made from what the user typed, and changed without losing anything else.

A connection is {section: {key: GLib.Variant}}. Nothing in here talks to NetworkManager.
"""
import ipaddress
import re
import uuid

from gi.repository import GLib

V = GLib.Variant
WIFI, KEYS, X, WIRED = "802-11-wireless", "802-11-wireless-security", "802-1x", "802-3-ethernet"
OLD = {"ipv4": ("addresses", "routes", "dns"), "ipv6": ("addresses", "routes", "dns")}       # said again, better, by *-data


def typed(variant):
    """a{sa{sv}} with the D-Bus type of every value kept, so that it can be sent back as it came."""
    out = {}
    for i in range(variant.n_children()):
        part = variant.get_child_value(i)
        keys = part.get_child_value(1)
        out[part.get_child_value(0).get_string()] = {
            keys.get_child_value(n).get_child_value(0).get_string(): keys.get_child_value(n).get_child_value(1).get_variant() for n in range(keys.n_children())}
    return out


def packed(parts):
    return V("a{sa{sv}}", parts)


UNUSED = ("address-data", "gateway", "dns", "dns-data", "dns-search")


def merge(parts, changes):
    """changes: {section: {key: Variant, or None to take it away}, or None to take the section away}."""
    out = {name: dict(keys) for name, keys in parts.items()}
    for name, old in OLD.items():
        if name in out:
            _modern(out[name], name)
            for key in old:
                out[name].pop(key, None)
    for name, keys in changes.items():
        if keys is None:
            out.pop(name, None)
            continue
        part = out.setdefault(name, {})
        for key, value in keys.items():
            if value is None:
                part.pop(key, None)
            else:
                part[key] = value
    for name in OLD:
        part = out.get(name, {})
        if "method" in part and part["method"].unpack() in ("disabled", "ignore"):
            for key in UNUSED:          # refused for a kind of address that is off
                part.pop(key, None)
    return out


def _modern(part, name):
    """NetworkManager before 1.42 lists name servers only as numbers."""
    if "dns" in part and "dns-data" not in part:
        part["dns-data"] = V("as", dns_of({"dns": part["dns"].unpack()}, name))


def dns_of(part, name="ipv4"):
    if part.get("dns-data"):
        return [str(x) for x in part["dns-data"]]
    if name == "ipv4":
        return [str(ipaddress.IPv4Address(n.to_bytes(4, "little"))) for n in part.get("dns", [])]
    return [str(ipaddress.IPv6Address(bytes(n))) for n in part.get("dns", [])]


# ------------------------------------------------------------------------------ Wi-Fi
def new(name, kind, auto=True):
    return {"connection": {"id": V("s", name), "uuid": V("s", str(uuid.uuid4())), "type": V("s", kind), "autoconnect": V("b", auto)}}


KINDS = [("open", "None (open)"), ("owe", "Enhanced Open"), ("psk", "WPA2/WPA3-Personal"), ("sae", "WPA3-Personal"), ("eap", "WPA2/WPA3-Enterprise"), ("wep", "WEP")]


def security(kind, password=""):
    """The security section for a kind of KINDS; {} for an open network."""
    how = {"owe": "owe", "psk": "wpa-psk", "sae": "sae", "eap": "wpa-eap", "eap192": "wpa-eap-suite-b-192", "wep": "none"}.get(kind)
    if not how:
        return {}
    out = {"key-mgmt": V("s", how)}
    if password and kind in ("psk", "sae"):
        out["psk"] = V("s", password)
    if password and kind == "wep":
        out["wep-key0"] = V("s", password)
        out["wep-key-type"] = V("u", 1 if len(password) in (5, 10, 13, 26) else 2)
    return {KEYS: out}


def bad_password(text, sae=False):
    if sae or not text:
        return ""
    if re.fullmatch("[0-9a-fA-F]{64}", text):
        return ""
    return "" if 8 <= len(text.encode()) <= 63 else "The network security key must have 8 to 63 characters."


def qr_text(name, key, kind, hidden=False):
    """What phones understand when they scan it."""
    def safe(t):
        return re.sub(r'([\\;,:"])', r"\\\1", t)
    how = {"wep": "WEP", "open": "nopass", "owe": "nopass"}.get(kind, "WPA")
    return f"WIFI:T:{how};S:{safe(name)};" + (f"P:{safe(key)};" if key else "") + ("H:true;" if hidden else "") + ";"


# ------------------------------------------------------------------------ 802.1X sign-in
EAP = [("peap", "PEAP"), ("ttls", "EAP-TTLS"), ("tls", "Certificate (EAP-TLS)"), ("pwd", "EAP-PWD")]
INNER = {"peap": [("mschapv2", "MSCHAPv2"), ("gtc", "GTC"), ("md5", "MD5")],
         "ttls": [("pap", "PAP"), ("mschapv2", "MSCHAPv2"), ("mschap", "MSCHAP"), ("chap", "CHAP"), ("md5", "MD5"), ("gtc", "GTC")]}


def file_blob(path):
    return V("ay", b"file://" + path.encode() + b"\0")


def blob_file(value):
    raw = bytes(value or b"").rstrip(b"\0")
    return raw[7:].decode("utf-8", "replace") if raw.startswith(b"file://") else ""


def sign_in(v):
    """The 802-1x section. v: eap, identity, anonymous, inner, password, ca, system_ca, domain, cert, key, key_password."""
    out = {"eap": V("as", [v["eap"]])}
    for key, name in (("identity", "identity"), ("anonymous-identity", "anonymous"), ("domain-suffix-match", "domain")):
        if v.get(name) and not (key == "anonymous-identity" and v["eap"] not in INNER) and not (name == "domain" and v["eap"] == "pwd"):
            out[key] = V("s", v[name])
    if v["eap"] in INNER:
        out["phase2-auth"] = V("s", v.get("inner") or INNER[v["eap"]][0][0])
    if v["eap"] != "tls" and v.get("password"):
        out["password"] = V("s", v["password"])
    if v["eap"] != "pwd":
        if v.get("ca"):
            out["ca-cert"] = file_blob(v["ca"])
        elif v.get("system_ca"):
            out["system-ca-certs"] = V("b", True)
    if v["eap"] == "tls":
        # A PKCS#12 file holds both, and NetworkManager wants to be told so.
        both = v["key"].lower().endswith((".p12", ".pfx"))
        out["private-key"] = file_blob(v["key"])
        out["client-cert"] = file_blob(v["key"] if both else v["cert"])
        if v.get("key_password"):
            out["private-key-password"] = V("s", v["key_password"])
    return out


def sign_in_of(part):
    """The reverse, for the edit window. Secrets are only there when they were asked for."""
    eap = (part.get("eap") or ["peap"])[0]
    return {"eap": eap, "identity": part.get("identity", ""), "anonymous": part.get("anonymous-identity", ""), "domain": part.get("domain-suffix-match", ""),
            "inner": part.get("phase2-auth") or part.get("phase2-autheap") or "", "password": part.get("password", ""), "ca": blob_file(part.get("ca-cert")),
            "system_ca": bool(part.get("system-ca-certs")), "cert": blob_file(part.get("client-cert")), "key": blob_file(part.get("private-key")),
            "key_password": part.get("private-key-password", "")}


def bad_sign_in(v):
    if v["eap"] == "tls":
        if not v["key"]:
            return "Choose the file with your private key."
        if not v["cert"] and not v["key"].lower().endswith((".p12", ".pfx")):
            return "Choose the file with your certificate."
    if not v["identity"]:
        return "Enter your user name."
    return ""


# -------------------------------------------------------------------------------- IP
def prefix(text, six=False):
    """24 from "24" or "255.255.255.0"; ValueError for anything else."""
    text = text.strip()
    if text.isdigit():
        n = int(text)
    elif six:
        raise ValueError(text)
    else:
        bits = f"{int(ipaddress.IPv4Address(text)):032b}"
        if "01" in bits:
            raise ValueError(text)
        n = bits.count("1")
    if not 1 <= n <= (128 if six else 32):
        raise ValueError(text)
    return n


def mask(n):
    return str(ipaddress.IPv4Network(f"0.0.0.0/{n}").netmask)


def split(text):
    return [x for x in re.split(r"[,;\s]+", text) if x]


def ip_part(six, address, length, gateway, more=()):
    """Addresses set by hand. more: further addresses that were there before. ValueError when something is wrong."""
    kind = ipaddress.IPv6Address if six else ipaddress.IPv4Address
    first = {"address": V("s", str(kind(address.strip()))), "prefix": V("u", prefix(length, six))}
    rest = [{"address": V("s", a["address"]), "prefix": V("u", a["prefix"])} for a in more]
    return {"method": V("s", "manual"), "address-data": V("aa{sv}", [first] + rest), "gateway": V("s", str(kind(gateway.strip()))) if gateway.strip() else None}


def ip_auto(six):
    return {"method": V("s", "auto"), "address-data": None, "gateway": None}


def dns_part(six, servers, auto=None):
    """servers: checked addresses of this family. Without any, the network's own are used."""
    kind = ipaddress.IPv6Address if six else ipaddress.IPv4Address
    good = [str(kind(s.strip())) for s in servers if s.strip()]
    return {"dns-data": V("as", good) if good else None, "ignore-auto-dns": V("b", bool(good) if auto is None else not auto)}


def routes(lines, six):
    """[(destination/length, next hop, metric)] as route-data."""
    out, net = [], ipaddress.IPv6Network if six else ipaddress.IPv4Network
    hop_kind = ipaddress.IPv6Address if six else ipaddress.IPv4Address
    for where, hop, metric in lines:
        if "/" not in where:
            raise ValueError(where)
        n = net(where.strip(), strict=False)
        r = {"dest": V("s", str(n.network_address)), "prefix": V("u", n.prefixlen)}
        if hop.strip():
            r["next-hop"] = V("s", str(hop_kind(hop.strip())))
        if str(metric).strip():
            r["metric"] = V("u", int(metric))
        out.append(r)
    return V("aa{sv}", out)


def routes_of(part):
    return [(f"{r['dest']}/{r['prefix']}", r.get("next-hop", ""), str(r.get("metric", ""))) for r in part.get("route-data", [])]


# ------------------------------------------------------------------------------ the rest
RANDOM = [("", "Off"), ("stable", "On"), ("random", "Change every time I connect")]


def address_kind(part):
    """How the adapter shows itself: '', 'stable', 'random' or an address."""
    now = part.get("assigned-mac-address", "")
    return "" if now in ("", "permanent", "preserve") else "stable" if now == "stable-ssid" else now


def own_address(kind):
    """'permanent' and not nothing, or the default of the system would apply, which may be a random one."""
    return {"assigned-mac-address": V("s", kind or "permanent"), "cloned-mac-address": None}


def good_mac(text):
    return bool(re.fullmatch(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", text)) and not int(text[:2], 16) & 1
