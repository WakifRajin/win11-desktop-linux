"""Answers "Show in folder" from other programs (the org.freedesktop.FileManager1 D-Bus service), and their requests for
an Open or Save window (see portal.py).

Started at login, or by the session bus when first needed: `file-explorer --service`. It keeps running,
because while it holds the name no other file manager can take it. If one was faster (GNOME's Files takes
the name whenever something wakes it, such as a search), it waits in line until that one is gone. It uses only GLib, so it stays small;
every request opens File Explorer as a separate program.
"""
import os
import subprocess
import sys
import threading

from gi.repository import Gio, GLib

from . import defaults, portal

NAME, PATH = "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1"
METHODS = {"ShowFolders": [], "ShowItems": ["--select"], "ShowItemProperties": ["--properties"]}
XML = f"<node><interface name='{NAME}'>" + "".join(
    f"<method name='{m}'><arg type='as' name='URIs' direction='in'/><arg type='s' name='StartupId' direction='in'/></method>"
    for m in METHODS) + "</interface></node>"
LOOP = GLib.MainLoop()
LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "file-explorer")


def command(method, uris):
    """The command line that answers a request, or None when no address in it is reachable as a path."""
    paths = [p for p in (Gio.File.new_for_uri(u).get_path() for u in uris) if p]
    return [sys.executable, LAUNCHER, *METHODS[method], "--", *paths] if paths else None


def handle(_conn, _sender, _path, _iface, method, params, call):
    uris, startup_id = params.unpack()
    if not os.path.exists(LAUNCHER):        # uninstalled meanwhile: let another file manager take over
        call.return_dbus_error("org.freedesktop.DBus.Error.ServiceUnknown", "File Explorer is no longer installed.")
        LOOP.quit()
        return
    cmd = command(method, uris)
    if not cmd:
        call.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", "No local files or folders were given.")
        return
    env = dict(os.environ)
    env.pop("DBUS_STARTER_ADDRESS", None)
    env.pop("DBUS_STARTER_BUS_TYPE", None)
    if startup_id:
        env["DESKTOP_STARTUP_ID"] = startup_id
    try:
        child = subprocess.Popen(cmd, env=env, cwd=os.path.expanduser("~"), start_new_session=True)
    except OSError as exc:
        call.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(exc))
        return
    threading.Thread(target=child.wait, daemon=True).start()        # collects it when it closes
    call.return_value(None)


def main():
    iface = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
    waiting = []

    def acquired(*_):
        if not defaults.is_ours(defaults.service_path()):       # switched off while waiting
            LOOP.quit()

    def lost(conn, _):
        if conn is None or waiting or defaults.service_running():
            LOOP.quit()         # no bus, replaced, or one of us is enough
        waiting.append(True)

    Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE,
                     lambda conn, _: (conn.register_object(PATH, iface, handle, None, None), portal.serve(conn)),
                     acquired, lost)
    try:
        if defaults.is_ours(defaults.service_path()) and portal.set_up():      # other backends may have come or gone
            threading.Thread(target=portal.restart, daemon=True).start()
    except OSError as exc:
        print("The Open and Save windows stay as they are:", exc, file=sys.stderr)
    LOOP.run()
    return 0
