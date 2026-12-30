"""The secrets the desktop keeps for Remote Desktop, over the Secret Service on the session bus.

grdctl could set them too, but only as words of its command line, where every program on this PC can read them.
"""
from gi.repository import Gio, GLib

from . import system

NAME, ROOT = "org.freedesktop.secrets", "/org/freedesktop/secrets"
SERVICE, ITEM, COLLECTION, PROMPT = (f"org.freedesktop.Secret.{x}" for x in ("Service", "Item", "Collection", "Prompt"))
DEFAULT = ROOT + "/aliases/default"


def _call(path, iface, method, args, done, write=False):
    system.call(system.SESSION, NAME, path, iface, method, args, done, write=write, timeout=120000)


def _session(done):
    _call(ROOT, SERVICE, "OpenSession", GLib.Variant("(sv)", ("plain", GLib.Variant("s", ""))), lambda v, e: done(v[1] if v else None, e))


class Locked(system.Failed):
    """The keyring holds it, and is locked."""


def lookup(schema, done, unlock=False):
    """done(secret text or None, error). unlock: the keyring may ask for its password."""
    def search():
        def found(value, error):
            unlocked, locked = value if value else ([], [])
            if error or not (unlocked or locked):
                return done(None, error)
            if not unlocked:
                if not unlock:
                    return done(None, Locked("The keyring is locked."))
                return _unlock(locked, lambda error: done(None, error) if error else read(locked[0]))
            read(unlocked[0])
        _call(ROOT, SERVICE, "SearchItems", GLib.Variant("(a{ss})", ({"xdg:schema": schema},)), found)

    def read(item):
        def with_session(session, error):
            if error:
                return done(None, error)
            _call(item, ITEM, "GetSecret", GLib.Variant("(o)", (session,)), lambda v, e: done(bytes(v[0][2]).decode("utf-8", "replace") if v else None, e))
        _session(with_session)
    search()


def _unlock(objects, done):
    _call(ROOT, SERVICE, "Unlock", GLib.Variant("(ao)", (objects,)), lambda v, e: done(e) if e else _prompt(v[1] if v else "/", done), write=True)


def _prompt(path, done):
    """Lets the keyring ask for its password; done(error)."""
    if path in (None, "/"):
        return done(None)
    if system.DRY:
        return done(None)

    def go(con):
        def completed(c, sender, p, iface, signal, params):
            con.signal_unsubscribe(sub)
            done(system.Failed("") if params.unpack()[0] else None)
        sub = con.signal_subscribe(NAME, PROMPT, "Completed", path, None, Gio.DBusSignalFlags.NONE, completed)
        _call(path, PROMPT, "Prompt", GLib.Variant("(s)", ("",)), lambda v, e: e and (con.signal_unsubscribe(sub), done(e)), write=True)
    system.bus(system.SESSION, go)


def store(schema, label, secret, done):
    """Keeps the secret in place of the one before; done(error)."""
    def create(error):
        if error:
            return done(error)

        def with_session(session, error):
            if error:
                return done(error)
            props = {"org.freedesktop.Secret.Item.Label": GLib.Variant("s", label),
                     "org.freedesktop.Secret.Item.Attributes": GLib.Variant("a{ss}", {"xdg:schema": schema})}
            args = GLib.Variant("(a{sv}(oayays)b)", (props, (session, b"", secret.encode(), "text/plain"), True))
            _call(DEFAULT, COLLECTION, "CreateItem", args, lambda v, e: done(e) if e else _prompt(v[1] if v else "/", done), write=True)
        _session(with_session)
    _unlock([DEFAULT], create)
