"""The account of the person using this computer, and the other accounts."""
import ctypes
import ctypes.util
import grp
import os
import pwd
import re
import unicodedata

from PyQt5.QtCore import QObject, pyqtSignal

from gi.repository import GLib

from . import system

NAME, IFACE = "org.freedesktop.Accounts", "org.freedesktop.Accounts.User"


class _User(QObject):
    changed = pyqtSignal()


_state = {"props": None, "signals": None}


def props():
    if _state["props"] is None:
        _state["props"] = system.Props(system.SYSTEM, NAME, f"/org/freedesktop/Accounts/User{os.getuid()}", IFACE)
    return _state["props"]


def watch(fn):
    props().changed.connect(fn)


def login():
    return pwd.getpwuid(os.getuid()).pw_name


def full_name():
    return props().get("RealName") or pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0] or login()


def is_admin():
    kind = props().get("AccountType")
    if kind is not None:
        return kind == 1
    mine = os.getgroups()
    return any(g.gr_gid in mine for g in grp.getgrall() if g.gr_name in ("sudo", "admin", "wheel"))


def kind():
    return "Local account"


def picture():
    for path in (props().get("IconFile"), os.path.expanduser("~/.face")):
        if path and os.path.isfile(path) and os.access(path, os.R_OK):
            return path
    return ""


def set_picture(path, done):
    def told(_, error):
        from .window import Avatar
        Avatar.cache.clear()
        props().refresh()
        done(error)
    system.call(*props().where[:3], IFACE, "SetIconFile", GLib.Variant("(s)", (path,)), told, write=True)


def set_name(name, done):
    system.call(*props().where[:3], IFACE, "SetRealName", GLib.Variant("(s)", (name,)), lambda _, e: (props().refresh(), done(e)), write=True)


# ------------------------------------------------------------------ other people's accounts
ACCOUNTS, ROOT = "org.freedesktop.Accounts", "/org/freedesktop/Accounts"
LOGIN = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
STANDARD, ADMIN = 0, 1
NOW, AT_SIGN_IN = 0, 1          # password modes


def local_names():
    """Sign-in names of the people in the password file; services have low numbers or no shell."""
    return [p.pw_name for p in pwd.getpwall() if 1000 <= p.pw_uid < 60000 and not p.pw_shell.endswith(("nologin", "false"))]


def _read(path, done):
    system.get_all(system.SYSTEM, ACCOUNTS, path, IFACE, done)


def list_others(done):
    """done([account], error): every person but the one using this session. An account is its D-Bus properties and 'path', 'online'."""
    paths, out = [], []

    def online():
        def told(value, _):
            here = {u[0] for u in value[0]} if value else set()
            for a in out:
                a["online"] = a.get("Uid") in here
            done(sorted(out, key=lambda a: (a.get("RealName") or a.get("UserName", "")).casefold()), None)
        system.call(system.SYSTEM, *LOGIN, "ListUsers", None, told)

    def read_all():
        left = [len(paths)]
        if not paths:
            done([], None)
            return
        for path in paths:
            def got(values, error, path=path):
                left[0] -= 1
                uid = values.get("Uid") if values else None
                if values and uid != os.getuid() and not values.get("SystemAccount") and all(a.get("Uid") != uid for a in out):
                    out.append({**values, "path": path})
                if not left[0]:
                    online()
            _read(path, got)

    def cached(value, error):
        if error:
            done([], error)
            return
        paths.extend(value[0] if value else [])
        names = local_names()
        left = [len(names)]
        if not names:
            read_all()
            return
        for name in names:
            def found(v, e):
                left[0] -= 1
                if v and v[0] not in paths:
                    paths.append(v[0])
                if not left[0]:
                    read_all()
            system.call(system.SYSTEM, ACCOUNTS, ROOT, ACCOUNTS, "FindUserByName", GLib.Variant("(s)", (name,)), found)
    system.call(system.SYSTEM, ACCOUNTS, ROOT, ACCOUNTS, "ListCachedUsers", None, cached)


def suggest_login(name, taken=()):
    """'Zoë van Dyke' -> 'zoe'."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().split()
    base = re.sub(r"[^a-z0-9_-]", "", plain[0] if plain else "")
    base = re.sub(r"^[^a-z_]+", "", base)[:28]
    out, n = base, 2
    while out and out in taken:
        out, n = f"{base}{n}", n + 1
    return out


def bad_login(text, taken=()):
    if text in taken:
        return "There is already an account with this user name."
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", text):
        return "Use lowercase letters, digits, hyphens and underscores, starting with a letter."
    return ""


def taken_logins():
    return {p.pw_name for p in pwd.getpwall()} | {g.gr_name for g in grp.getgrall()}


def crypt_password(password):
    """The salted hash that the accounts service stores. The password itself goes nowhere else."""
    lib = ctypes.CDLL(ctypes.util.find_library("crypt") or "libcrypt.so.1")
    lib.crypt_gensalt.restype = lib.crypt.restype = ctypes.c_char_p
    lib.crypt_gensalt.argtypes = [ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_int]
    lib.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    salt = lib.crypt_gensalt(None, 0, None, 0)
    out = salt and lib.crypt(password.encode(), salt)
    if not out or out.startswith(b"*"):
        raise system.Failed("The password could not be prepared.")
    return out.decode()


def _admin_call(path, iface, method, args, done):
    system.call(system.SYSTEM, ACCOUNTS, path, iface, method, args, done, write=True, timeout=120000)


def set_password(path, password, done):
    """An empty password means: chosen at the next sign-in."""
    if password:
        try:
            hashed = crypt_password(password)
        except (OSError, system.Failed) as e:
            done(e)
            return
        _admin_call(path, IFACE, "SetPassword", GLib.Variant("(ss)", (hashed, "")), lambda _, e: done(e))
    else:
        _admin_call(path, IFACE, "SetPasswordMode", GLib.Variant("(i)", (AT_SIGN_IN,)), lambda _, e: done(e))


def create(login_name, full, kind, password, done):
    """done(error, made): made is True when the account exists, even if the password was not set."""
    def made(value, error):
        if error:
            done(error, False)
        elif not value:             # a dry run
            done(None, True)
        else:
            set_password(value[0], password, lambda e: done(e, True))
    _admin_call(ROOT, ACCOUNTS, "CreateUser", GLib.Variant("(ssi)", (login_name, full, kind)), made)


def set_type(path, kind, done):
    _admin_call(path, IFACE, "SetAccountType", GLib.Variant("(i)", (kind,)), lambda _, e: done(e))


def delete(uid, remove_files, done):
    _admin_call(ROOT, ACCOUNTS, "DeleteUser", GLib.Variant("(xb)", (uid, remove_files)), lambda _, e: done(e))


def set_automatic_login(on, done):
    _admin_call(props().where[2], IFACE, "SetAutomaticLogin", GLib.Variant("(b)", (on,)), lambda _, e: (props().refresh(), done(e)))


def set_full_name(path, name, done):
    _admin_call(path, IFACE, "SetRealName", GLib.Variant("(s)", (name,)), lambda _, e: done(e))


def set_icon(path, file, done):
    _admin_call(path, IFACE, "SetIconFile", GLib.Variant("(s)", (file,)), lambda _, e: done(e))


def set_language(path, code, done):
    """'' means the system's language."""
    _admin_call(path, IFACE, "SetLanguage", GLib.Variant("(s)", (code,)), lambda _, e: done(e))


def set_automatic_login_of(path, on, done):
    _admin_call(path, IFACE, "SetAutomaticLogin", GLib.Variant("(b)", (on,)), lambda _, e: done(e))
