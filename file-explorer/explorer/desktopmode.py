"""Lets File Explorer show the desktop icons for the current user, and undoes it.

Two things change: an autostart entry, and "disabled-extensions" of GNOME, where the extension that
showed the icons until now is added. That works too when Ubuntu itself switches the extension on.
What was added is noted, so that switching off removes exactly that.
"""
import json
import os
import subprocess
import sys
import time

from gi.repository import Gio, GLib

LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "file-explorer")
NAME, PATH = "io.github.WakifRajin.Win11DesktopIcons", "/io/github/WakifRajin/Win11DesktopIcons"
OTHERS = ("ding@rastersoft.com", "gtk4-ding@smedius.gitlab.com", "desktop-icons@csoriano")


def autostart():
    return os.path.join(GLib.get_user_config_dir(), "autostart/win11-desktop-icons.desktop")


def note():
    return os.path.join(GLib.get_user_data_dir(), "win11-file-explorer/desktop-icons.json")


def is_on():
    return os.path.exists(autostart())


# -- the running program ----------------------------------------------------
def _call(name, path, iface, method, args=None):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    return bus.call_sync(name, path, iface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None)


def is_running():
    try:
        return _call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (NAME,))).unpack()[0]
    except GLib.Error:
        return False


def _wait(running, seconds):
    end = time.monotonic() + seconds
    while is_running() != running and time.monotonic() < end:
        time.sleep(.05)
    return is_running() == running


def start():
    if is_running():
        return True
    subprocess.Popen([sys.executable, LAUNCHER, "--desktop"], cwd=os.path.expanduser("~"), start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return _wait(True, 10)


def stop():
    try:
        _call(NAME, PATH, NAME, "Quit")
    except GLib.Error:
        pass        # not running
    return _wait(False, 5)


def icon_settings():
    """Opens the window to choose which system icons are on the desktop."""
    try:
        _call(NAME, PATH, NAME, "IconSettings")
        return 0
    except GLib.Error:
        print("File Explorer does not show the desktop icons. Turn them on with --desktop-on.", file=sys.stderr)
        return 1


def restart():
    """So that the icons run the version that was just installed."""
    return 0 if not is_running() or stop() and start() else 1


# -- the other desktop icons -----------------------------------------------------
def _shell():
    source = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new("org.gnome.shell") if source and source.lookup("org.gnome.shell", True) else None


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)


def _noted():
    try:
        with open(note(), encoding="utf-8") as f:
            return [u for u in json.load(f)["paused"] if u in OTHERS]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _installed(uuid):
    folders = [GLib.get_user_data_dir(), *GLib.get_system_data_dirs()]
    return any(os.path.exists(os.path.join(d, "gnome-shell/extensions", uuid, "metadata.json")) for d in folders)


def pause_others():
    shell = _shell()
    if not shell:
        return
    disabled = shell.get_strv("disabled-extensions")
    now = [u for u in OTHERS if u not in disabled and (u in shell.get_strv("enabled-extensions") or _installed(u))]
    if now:
        # Noted first: were this to stop halfway, switching off still knows what to do.
        _write(note(), json.dumps({"paused": sorted({*_noted(), *now})}))
        shell.set_strv("disabled-extensions", disabled + now)
        Gio.Settings.sync()


def resume_others():
    shell, paused = _shell(), _noted()
    if shell and paused:
        disabled = shell.get_strv("disabled-extensions")
        shell.set_strv("disabled-extensions", [u for u in disabled if u not in paused])
        Gio.Settings.sync()
    if os.path.exists(note()):
        os.remove(note())


# -- commands ----------------------------------------------------------------------
def command():
    """How a login starts it. A link without spaces in its path is best: not every desktop copes with those."""
    for path in (os.path.expanduser("~/.local/bin/win11-file-explorer"), "/usr/bin/win11-file-explorer"):
        if os.path.realpath(path) == LAUNCHER and " " not in path:
            return path, path
    text = LAUNCHER
    for char in '\\"`$':
        text = text.replace(char, "\\" + char)
    return LAUNCHER, '"' + text.replace("\\", "\\\\").replace("%", "%%") + '"'


def turn_on():
    path, quoted = command()
    _write(autostart(), "[Desktop Entry]\nType=Application\nName=Desktop icons\nComment=The icons on the desktop, by File Explorer\n"
                        f"TryExec={path}\nExec={quoted} --desktop\nIcon=win11-file-explorer\nNoDisplay=true\n")
    pause_others()
    if (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and not start():
        turn_off()          # better the other icons than none
        print("The desktop icons did not start, so your desktop keeps its own. Log out and in, then try again.", file=sys.stderr)
        return 1
    print("File Explorer shows the desktop icons.")
    return 0


def turn_off():
    was = is_on() or bool(_noted())
    if os.path.exists(autostart()):
        os.remove(autostart())
    stop()
    resume_others()
    if was:
        print("Your desktop's own icons are back.")
    return 0


def status():
    print("on" if is_on() else "off")
    return 0 if is_on() else 1
