"""Makes File Explorer the current user's program for folders, and undoes it.

Two settings are involved: the default app for folders, and the D-Bus service that other programs
use for "Show in folder" (see service.py).
"""
import os
import shutil
import signal
import subprocess
import sys

from gi.repository import Gio, GLib

APP_ID, FOLDER = "win11-file-explorer.desktop", "inode/directory"
SERVICE = "org.freedesktop.FileManager1"
# The Debian package brings a ready service file. It is linked, not copied: when the package is removed
# the link leads nowhere, the session bus skips it, and the desktop's own file manager answers again.
PACKAGED = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "dbus", SERVICE + ".service")


def service_path():
    return os.path.join(GLib.get_user_data_dir(), "dbus-1/services", SERVICE + ".service")


def is_ours(path):
    if os.path.islink(path):
        return os.readlink(path) == PACKAGED
    try:
        with open(path, encoding="utf-8") as f:
            return "win11-file-explorer --service" in f.read()
    except OSError:
        return False


def drop_association(path):
    """Take File Explorer out of the folder entries in a mimeapps.list, leaving the rest as it is."""
    kf, changed = GLib.KeyFile(), False
    try:
        kf.load_from_file(path, GLib.KeyFileFlags.KEEP_COMMENTS | GLib.KeyFileFlags.KEEP_TRANSLATIONS)
    except GLib.Error:
        return False
    for group in ("Default Applications", "Added Associations"):
        try:
            apps = [a for a in kf.get_value(group, FOLDER).split(";") if a]
        except GLib.Error:
            continue
        if APP_ID in apps:
            changed = True
            rest = [a for a in apps if a != APP_ID]
            if rest:
                kf.set_value(group, FOLDER, ";".join(rest) + ";")
            else:
                kf.remove_key(group, FOLDER)
    if changed:
        kf.save_to_file(os.path.realpath(path))
    return changed


def previous():
    return os.path.join(GLib.get_user_config_dir(), "win11-file-explorer/previous-file-manager")


def note_previous():
    """Only what the user had chosen; the system's own comes back by itself."""
    kf = GLib.KeyFile()
    try:
        kf.load_from_file(os.path.join(GLib.get_user_config_dir(), "mimeapps.list"), GLib.KeyFileFlags.NONE)
        app = next(a for a in kf.get_value("Default Applications", FOLDER).split(";") if a)
        if app == APP_ID:
            return
        os.makedirs(os.path.dirname(previous()), exist_ok=True)
        with open(previous(), "w", encoding="utf-8") as f:
            f.write(app)
    except (GLib.Error, StopIteration, OSError):
        pass


def give_back_previous():
    try:
        with open(previous(), encoding="utf-8") as f:
            app = f.read().strip()
        os.remove(previous())
    except OSError:
        return
    if app and Gio.DesktopAppInfo.new(app):
        subprocess.run(["xdg-mime", "default", app, FOLDER], check=False)


def autostart():
    return os.path.join(GLib.get_user_config_dir(), "autostart/win11-file-explorer-service.desktop")


def service_running():
    """Whether the one that answers "Show in folder" now is ours."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        pid = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetConnectionUnixProcessID",
                            GLib.Variant("(s)", (SERVICE,)), None, 0, 5000, None).unpack()[0]
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return pid != os.getpid() and b"file-explorer\0--service" in f.read()
    except (GLib.Error, OSError):
        return False


def refresh_bus():
    """Make the session bus read its service files again, and stop a running copy of our service."""
    def call(method, args=None):
        return bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", method, args, None, 0, 5000, None)
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        call("ReloadConfig")
        pid = call("GetConnectionUnixProcessID", GLib.Variant("(s)", (SERVICE,))).unpack()[0]
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            if b"file-explorer\0--service" in f.read():
                os.kill(pid, signal.SIGTERM)
    except (GLib.Error, OSError):
        pass        # no session bus, or nothing is answering at the moment


def make_default():
    info = Gio.DesktopAppInfo.new(APP_ID)
    command = info and shutil.which(info.get_executable())
    if not command:
        print("File Explorer is not in your applications menu yet. Run install.sh first.", file=sys.stderr)
        return 1
    note_previous()
    subprocess.run(["xdg-mime", "default", APP_ID, FOLDER], check=True)
    from . import portal
    path, changed = service_path(), False
    if os.path.lexists(path) and not is_ours(path):
        print(f'Left "Show in folder" alone: another program already set it in {path}', file=sys.stderr)
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.lexists(path):
            os.remove(path)
        if os.path.exists(PACKAGED):
            os.symlink(PACKAGED, path)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"[D-BUS Service]\nName={SERVICE}\nExec={command} --service\n")
        os.makedirs(os.path.dirname(autostart()), exist_ok=True)
        with open(autostart(), "w", encoding="utf-8") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName=File Explorer service\nComment=Answers “Show in folder” from other apps\n"
                    f"TryExec={command}\nExec=\"{command}\" --service\nIcon=win11-file-explorer\nNoDisplay=true\n")
        try:
            changed = portal.set_up(command)
        except OSError as exc:
            print(f"The Open and Save windows of other apps stay as they are: {exc}", file=sys.stderr)
        refresh_bus()
        if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            subprocess.Popen([command, "--service"], cwd=os.path.expanduser("~"), start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if changed:
        portal.restart()
    print("Folders now open with File Explorer.")
    return 0


def undo_default():
    from . import portal
    if portal.take_down():
        portal.restart()
    if drop_association(os.path.join(GLib.get_user_config_dir(), "mimeapps.list")):
        give_back_previous()
        print("Folders open with your desktop's own file manager again.")
    if os.path.exists(autostart()):
        os.remove(autostart())
    if is_ours(service_path()):
        os.remove(service_path())
        refresh_bus()
    return 0
