"""Kinds of VPN: which ones this computer can use, what they ask for, and WireGuard's own file format."""
import base64
import glob
import os
import re

from .nmedit import V, dns_part, split

SERVICE = "org.freedesktop.NetworkManager."
CERTS = "Certificates (*.pem *.crt *.cer *.key *.p12);;All files (*)"

# Fields: (key in the data of the plug-in, label, sort). sort: text, need (must be filled in), file, yes (a check box), or a list of choices.
# A key that starts with "!" is a secret.
KINDS = {
    "openvpn": ("OpenVPN", [
        ("remote", "Server name or address", "need"), ("port", "Port", "text"),
        ("connection-type", "Type of sign-in info", [("tls", "Certificate"), ("password", "User name and password"), ("password-tls", "Password with certificate")]),
        ("username", "User name", "text"), ("!password", "Password", "text"), ("ca", "Certificate of the authority", "file"), ("cert", "Your certificate", "file"),
        ("key", "Your private key", "file"), ("!cert-pass", "Password of the private key", "text"), ("ta", "TLS authentication key", "file"),
        ("ta-dir", "Key direction", [("", "None"), ("0", "0"), ("1", "1")]), ("proto-tcp", "Use TCP", "yes")]),
    "l2tp": ("L2TP/IPsec with a key", [
        ("gateway", "Server name or address", "need"), ("user", "User name", "text"), ("!password", "Password", "text"), ("domain", "Domain", "text"),
        ("ipsec-enabled", "Use IPsec", "yes"), ("!ipsec-psk", "Pre-shared key", "text")]),
    "pptp": ("PPTP (old, not secure)", [
        ("gateway", "Server name or address", "need"), ("user", "User name", "text"), ("!password", "Password", "text"), ("domain", "Domain", "text"),
        ("require-mppe", "Require encryption", "yes")]),
    "strongswan": ("IKEv2", [
        ("address", "Server name or address", "need"), ("certificate", "Certificate of the server", "file"),
        ("method", "Type of sign-in info", [("eap", "User name and password"), ("cert", "Certificate"), ("psk", "Pre-shared key")]),
        ("user", "User name", "text"), ("!password", "Password", "text"), ("usercert", "Your certificate", "file"), ("userkey", "Your private key", "file"),
        ("virtual", "Ask for an address inside the network", "yes")]),
    "openconnect": ("Cisco AnyConnect and others (OpenConnect)", [
        ("gateway", "Server name or address", "need"),
        ("protocol", "VPN protocol", [("anyconnect", "Cisco AnyConnect"), ("gp", "Palo Alto GlobalProtect"), ("pulse", "Pulse Connect Secure"), ("nc", "Juniper Network Connect"),
                                      ("f5", "F5 BIG-IP"), ("fortinet", "Fortinet"), ("array", "Array Networks")]),
        ("cacert", "Certificate of the authority", "file"), ("usercert", "Your certificate", "file"), ("userkey", "Your private key", "file")]),
    "vpnc": ("Cisco IPsec (vpnc)", [
        ("IPSec gateway", "Server name or address", "need"), ("IPSec ID", "Group name", "text"), ("!IPSec secret", "Group password", "text"),
        ("Xauth username", "User name", "text"), ("!Xauth password", "Password", "text"), ("Domain", "Domain", "text")]),
    "sstp": ("SSTP", [
        ("gateway", "Server name or address", "need"), ("user", "User name", "text"), ("!password", "Password", "text"), ("domain", "Domain", "text"), ("ca-cert", "Certificate of the authority", "file")]),
    "fortisslvpn": ("Fortinet SSL VPN", [
        ("gateway", "Server name or address", "need"), ("user", "User name", "text"), ("!password", "Password", "text"), ("ca", "Certificate of the authority", "file")]),
}
ON = {"ipsec-enabled", "require-mppe", "virtual"}       # what a new connection starts with
SHOW = {        # which fields belong to which choice
    "openvpn": ("connection-type", {"username": "password", "!password": "password", "cert": "tls", "key": "tls", "!cert-pass": "tls"}),
    "strongswan": ("method", {"user": "eap psk", "!password": "eap psk", "usercert": "cert", "userkey": "cert"}),
}


def installed():
    """The plug-ins that are there; WireGuard needs none."""
    found = {os.path.basename(p).split("-service")[0].replace("nm-", "") for d in ("/usr/lib/NetworkManager/VPN", "/etc/NetworkManager/VPN") for p in glob.glob(d + "/*.name")}
    return ["wireguard"] + [k for k in KINDS if k in found]


def name(kind):
    return "WireGuard" if kind == "wireguard" else KINDS[kind][0] if kind in KINDS else kind


def kind_of(settings):
    if settings["connection"].get("type") == "wireguard":
        return "wireguard"
    return settings.get("vpn", {}).get("service-type", "").replace(SERVICE, "")


def shown(kind, key, values):
    """False for a field that the chosen way to sign in has no use for."""
    by, which = SHOW.get(kind, ("", {}))
    if key not in which:
        return True
    chosen = values.get(by, "")
    return any(w in chosen for w in which[key].split())


def plugin_part(kind, values, old=None):
    """The vpn section. old: data that was there before; what the form does not know stays."""
    data, secrets = dict(old or {}), {}
    for key, _, sort in KINDS[kind][1]:
        value = values.get(key, "")
        if key.startswith("!"):
            if value:
                secrets[key[1:]] = value
                data[key[1:] + "-flags"] = "0"
            elif shown(kind, key, values):
                data.setdefault(key[1:] + "-flags", "2")        # asked for when connecting
        elif sort == "yes":
            data.pop(key, None)
            if value:
                data[key] = "yes"
        elif value and shown(kind, key, values):
            data[key] = value
        else:
            data.pop(key, None)
    if kind == "openconnect":
        data.update({k: "2" for k in ("cookie-flags", "gateway-flags", "gwcert-flags")})
    out = {"service-type": V("s", SERVICE + kind), "data": V("a{ss}", data)}
    if secrets:
        out["secrets"] = V("a{ss}", secrets)
    return out


# -------------------------------------------------------------------------- WireGuard
P = 2 ** 255 - 19


def public_key(private):
    """The key to give to the other side, from the private one (RFC 7748)."""
    raw = bytearray(base64.b64decode(private, validate=True))
    if len(raw) != 32:
        raise ValueError("a key has 32 bytes")
    raw[0] &= 248
    raw[31] = raw[31] & 127 | 64
    k = int.from_bytes(raw, "little")
    x2, z2, x3, z3, swap = 1, 0, 9, 1, 0
    for t in range(254, -1, -1):
        bit = k >> t & 1
        if swap ^ bit:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b, c, d = x2 + z2, x2 - z2, x3 + z3, x3 - z3
        aa, bb, da, cb = a * a % P, b * b % P, d * a % P, c * b % P
        e = aa - bb
        x3, z3 = (da + cb) ** 2 % P, 9 * (da - cb) ** 2 % P
        x2, z2 = aa * bb % P, e * (aa + 121665 * e) % P
    if swap:
        x2, z2 = x3, z3
    return base64.b64encode((x2 * pow(z2, P - 2, P) % P).to_bytes(32, "little")).decode()


def new_key():
    raw = bytearray(os.urandom(32))
    raw[0] &= 248
    raw[31] = raw[31] & 127 | 64
    return base64.b64encode(bytes(raw)).decode()


def good_key(text):
    try:
        return len(base64.b64decode(text, validate=True)) == 32
    except ValueError:
        return False


def read_conf(text):
    """{private, address, dns, port, mtu, peers: [{public, shared, endpoint, allowed, alive}]} from a WireGuard file."""
    out, peers, part = {}, [], None
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if line.casefold() == "[interface]":
            part = out
        elif line.casefold() == "[peer]":
            part = {}
            peers.append(part)
        elif "=" in line and part is not None:
            k, v = (x.strip() for x in line.split("=", 1))
            k = k.casefold()
            part[k] = f"{part[k]}, {v}" if k in part and k in ("address", "dns", "allowedips") else v
    if "privatekey" not in out or not peers:
        raise ValueError("This is not a WireGuard file.")
    return {"private": out["privatekey"], "address": out.get("address", ""), "dns": out.get("dns", ""), "port": out.get("listenport", ""), "mtu": out.get("mtu", ""),
            "peers": [{"public": p.get("publickey", ""), "shared": p.get("presharedkey", ""), "endpoint": p.get("endpoint", ""), "allowed": p.get("allowedips", ""),
                       "alive": p.get("persistentkeepalive", "").replace("off", "")} for p in peers]}


def bad_wireguard(v):
    import ipaddress
    if not good_key(v["private"]):
        return "The private key is not a WireGuard key."
    try:
        for a in split(v["address"]):
            ipaddress.ip_interface(a)
        for p in v["peers"]:
            for a in split(p["allowed"]):
                ipaddress.ip_network(a, strict=False)
    except ValueError as e:
        return f"An address is not right: {e}"
    if not v["address"]:
        return "Enter the address of this PC in the VPN."
    for p in v["peers"]:
        if not good_key(p["public"]) or p["shared"] and not good_key(p["shared"]):
            return "The key of the server is not a WireGuard key."
        if p["endpoint"] and not re.fullmatch(r"(\[[0-9A-Fa-f:.%\w]+\]|[^:\s]+):\d{1,5}", p["endpoint"]):
            return "Enter the server with its port, such as vpn.example.com:51820."
        if p["alive"] and not (p["alive"].isdigit() and int(p["alive"]) < 65536):
            return "The keep-alive time is a number of seconds."
    if any(v[k] and not (v[k].isdigit() and int(v[k]) < 65536) for k in ("port", "mtu")):
        return "Port and MTU are numbers."
    return ""


def wireguard_parts(v):
    """The sections of a connection, for checked values."""
    import ipaddress
    peers = []
    for p in v["peers"]:
        one = {"public-key": V("s", p["public"]), "allowed-ips": V("as", [str(ipaddress.ip_network(a, strict=False)) for a in split(p["allowed"])])}
        if p["endpoint"]:
            one["endpoint"] = V("s", p["endpoint"])
        if p["shared"]:
            one.update({"preshared-key": V("s", p["shared"]), "preshared-key-flags": V("u", 0)})
        if p["alive"]:
            one["persistent-keepalive"] = V("u", int(p["alive"]))
        peers.append(one)
    mine = [ipaddress.ip_interface(a) for a in split(v["address"])]
    out = {"wireguard": {"private-key": V("s", v["private"]), "private-key-flags": V("u", 0), "listen-port": V("u", int(v["port"] or 0)), "mtu": V("u", int(v["mtu"] or 0)),
                         "peers": V("aa{sv}", peers)}}
    servers, names = [], []
    for x in split(v["dns"]):
        try:
            servers.append(ipaddress.ip_address(x))
        except ValueError:
            names.append(x)         # a search domain
    for n, version in (("ipv4", 4), ("ipv6", 6)):
        own = [a for a in mine if a.version == version]
        out[n] = {"method": V("s", "manual" if own else "disabled"), "address-data": V("aa{sv}", [{"address": V("s", str(a.ip)), "prefix": V("u", a.network.prefixlen)} for a in own]) if own else None,
                  "gateway": None, **dns_part(version == 6, [str(s) for s in servers if s.version == version and own]), "dns-search": V("as", names) if names and own else None}
    return out


def wireguard_values(s, secrets=None):
    """The reverse, for the edit window."""
    w = {**s.get("wireguard", {}), **(secrets or {})}
    keys = {p.get("public-key"): p.get("preshared-key", "") for p in (secrets or {}).get("peers", [])}
    from .nmedit import dns_of
    return {"private": w.get("private-key", ""), "port": str(w.get("listen-port") or ""), "mtu": str(w.get("mtu") or ""),
            "address": ", ".join(f"{a['address']}/{a['prefix']}" for n in ("ipv4", "ipv6") for a in s.get(n, {}).get("address-data", [])),
            "dns": ", ".join(dns_of(s.get("ipv4", {})) + dns_of(s.get("ipv6", {}), "ipv6") + s.get("ipv4", {}).get("dns-search", [])),
            "peers": [{"public": p.get("public-key", ""), "shared": p.get("preshared-key") or keys.get(p.get("public-key"), ""), "endpoint": p.get("endpoint", ""),
                       "allowed": ", ".join(p.get("allowed-ips", [])), "alive": str(p.get("persistent-keepalive") or "")} for p in s.get("wireguard", {}).get("peers", [])]}


def interface_name(title, taken):
    """A name for the tunnel that the kernel takes: at most 15 characters and not in use."""
    base = re.sub(r"[^A-Za-z0-9_-]", "", title)[:12] or "wg"
    return next(n for n in [base] + [f"{base}{i}" for i in range(1, 99)] if n not in taken)
