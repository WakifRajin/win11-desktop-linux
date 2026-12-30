"""The permission store of the desktop portals: what sandboxed apps have asked for and were told."""
from gi.repository import Gio, GLib

from . import system

NAME = "org.freedesktop.impl.portal.PermissionStore"
AT = (system.SESSION, NAME, "/org/freedesktop/impl/portal/PermissionStore", NAME)


def lookup(table, entry, done):
    """done({app: rights}); an entry or a table that is not there counts as empty."""
    system.call(*AT, "Lookup", GLib.Variant("(ss)", (table, entry)), lambda v, e: done(v[0] if v else {}))


def entries(table, done):
    system.call(*AT, "List", GLib.Variant("(s)", (table,)), lambda v, e: done(sorted(v[0]) if v else []))


def put(table, entry, app, rights, done):
    system.call(*AT, "SetPermission", GLib.Variant("(sbssas)", (table, True, entry, app, rights)), lambda _, e: done(e), write=True)


def forget_app(table, entry, app, done):
    system.call(*AT, "DeletePermission", GLib.Variant("(sss)", (table, entry, app)), lambda _, e: done(e), write=True)


def forget_entry(table, entry, done):
    system.call(*AT, "Delete", GLib.Variant("(ss)", (table, entry)), lambda _, e: done(e), write=True)


def app_name(app):
    """The name and icon by which people know an app, from the id the portals use."""
    try:
        info = Gio.DesktopAppInfo.new(app + ".desktop")
    except TypeError:
        info = None
    icon = info.get_icon().to_string() if info and info.get_icon() else ""
    return (info.get_display_name() if info else app), icon or "application-x-executable"


def allowed(rights):
    return bool(rights) and rights[0] not in ("no", "NONE")
