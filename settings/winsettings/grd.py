"""What Remote Desktop needs besides its settings: a certificate, sign-in words, addresses. No Qt."""
import hashlib
import json
import os
import secrets
import shutil
import ssl
import string
import tempfile

from gi.repository import GLib

from . import machine, system

SCHEMA = "org.gnome.RemoteDesktop.RdpCredentials"
LABEL = "GNOME Remote Desktop RDP credentials"
VIRTUAL = ("lo", "docker", "br-", "veth", "virbr", "vnet", "lxc", "cni", "flannel", "podman")


def pack(name, password):
    """The text form in which gnome-remote-desktop keeps them."""
    return GLib.Variant("a{sv}", {"username": GLib.Variant("s", name), "password": GLib.Variant("s", password)}).print_(True)


def unpack(text):
    """(name, password), or ("", "") when the text is not what is expected."""
    try:
        found = GLib.Variant.parse(GLib.VariantType("a{sv}"), text, None, None).unpack()
        return str(found.get("username", "")), str(found.get("password", ""))
    except (GLib.Error, TypeError):
        return "", ""


def new_password(length=12):
    letters = "".join(c for c in string.ascii_letters + string.digits if c not in "Il1O0")     # they are typed by hand
    return "".join(secrets.choice(letters) for _ in range(length))


def good_words(name, password):
    """What is wrong with a user name and password, or ""."""
    if not name or not password:
        return "Enter a user name and a password."
    if any(ord(c) < 32 or ord(c) == 127 for c in name + password):
        return "Line breaks and other control characters cannot be used."
    if len(name) > 64 or len(password) > 128:
        return "This is too long."
    return ""


def cert_folder():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "gnome-remote-desktop", "certificates")


def openssl_args(key, cert, host):
    host = "".join(c for c in host if c.isalnum() or c in ".-")[:60] or "localhost"
    return ["openssl", "req", "-x509", "-newkey", "rsa:4096", "-nodes", "-days", "3650", "-subj", f"/O=GNOME/CN={host}", "-keyout", key, "-out", cert]


def make_certificate(folder, done):
    """done(key path, certificate path, error)."""
    key, cert = os.path.join(folder, "rdp-tls.key"), os.path.join(folder, "rdp-tls.crt")
    if not (system.has("openssl") or "openssl" in system.fakes):
        return done(key, cert, system.Failed("A certificate is needed, and “openssl” is not installed to make one."))
    if not system.DRY:
        os.makedirs(folder, mode=0o700, exist_ok=True)

    def made(_, error):
        if not error and not system.DRY:
            os.chmod(key, 0o600)
        done(key, cert, error)
    system.run(openssl_args(key, cert, machine.host()), made, write=True)


def temporary_folder():
    return tempfile.mkdtemp(prefix="win11-rdp-", dir=os.environ.get("XDG_RUNTIME_DIR") or None)


def remove_folder(path):
    shutil.rmtree(path, ignore_errors=True)


def fingerprint(path):
    """SHA-256 of the certificate, as remote desktop apps show it, or ""."""
    try:
        with open(path, encoding="ascii") as f:
            text = f.read()
        start, end = text.index("-----BEGIN CERTIFICATE-----"), text.index("-----END CERTIFICATE-----") + 25
        der = ssl.PEM_cert_to_DER_cert(text[start:end])
    except (OSError, ValueError):
        return ""
    return ":".join(f"{b:02x}" for b in hashlib.sha256(der).digest())


def addresses(text):
    """The addresses of real network connections, out of "ip -j addr show scope global"."""
    try:
        links = json.loads(text or "[]")
        return [a["local"] for link in links if not link.get("ifname", "").startswith(VIRTUAL) and link.get("operstate") != "DOWN"
                for a in link.get("addr_info", []) if a.get("local") and not a.get("temporary") and a.get("scope") == "global"]
    except (ValueError, TypeError, KeyError, AttributeError):
        return []


def ip_addresses(done):
    def got(text, error):
        found = addresses(text)
        done(sorted(found, key=lambda a: ":" in a))
    system.run(["ip", "-j", "addr", "show", "scope", "global"], got)
