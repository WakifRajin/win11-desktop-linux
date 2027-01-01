"""Puts back what the Windows 11 Desktop changed in someone's settings.

The switches use these functions. They also run at login from a copy in the home folder, once the
package is gone: removing a package cannot touch the settings of the people who used it, and without
this they would be left without a dock. So this file must work alone, without the rest of the project.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from gi.repository import Gio, GLib

DATA = Path(GLib.get_user_data_dir())
FOLDER = DATA / "win11-desktop"
STATE = FOLDER / "state.json"
COPY = FOLDER / "leftovers.py"
AUTOSTART = Path(GLib.get_user_config_dir()) / "autostart/win11-desktop-leftovers.desktop"

TASKBAR = "win11-taskbar@azwad.local"
LOCK = "win11-lockscreen@azwad.local"
OTHER_LOCKS = re.compile(r"lock-?screen|unlock-?dialog", re.I)     # extensions that change the lock screen
TASKBAR_BEFORE = DATA / "win11-taskbar/before.json"
BORROWED = "/org/gnome/shell/extensions/win11-taskbar/borrowed"
DOCKS = ("dash-to-dock@micxgx.gmail.com", "ubuntu-dock@ubuntu.com", "hidetopbar@mathieu.bidon.ca", "openbar@neuromorph",
         "kiwi@kemma", "dash-to-panel@jderose9.github.com", "window-list@gnome-shell-extensions.gcampax.github.com",
         "arcmenu@arcmenu.com",
         "tilingshell@ferrarodomenico.com", "tiling-assistant@ubuntu.com")

EXPLORER = "win11-file-explorer.desktop"
PICKER_SERVICE = DATA / "dbus-1/services/org.freedesktop.impl.portal.desktop.win11explorer.service"
PICKER_FOLDER = DATA / "win11-file-explorer/portals"
PICKER_DROP_IN = Path(GLib.get_user_config_dir()) / "systemd/user/xdg-desktop-portal.service.d/win11-file-explorer.conf"
EXPLORER_SERVICE = DATA / "dbus-1/services/org.freedesktop.FileManager1.service"

# Made by Settings.
GESTURES = DATA / "gnome-shell/extensions/win11-gestures@azwad.local"
FOCUS_AUTOSTART = Path(GLib.get_user_config_dir()) / "autostart/win11-focus-end.desktop"
FOCUS_NOTE = Path(GLib.get_user_state_dir()) / "win11-settings/focus.json"

KEYS = "org.gnome.settings-daemon.plugins.media-keys"
SLOT = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/win11-task-manager/"


def settings(schema):
    source = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new(schema) if source and source.lookup(schema, True) else None


def load():
    try:
        data = json.loads(STATE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**changes):
    """Notes changes; a value of None forgets that note."""
    data = {k: v for k, v in {**load(), **changes}.items() if v is not None}
    FOLDER.mkdir(parents=True, exist_ok=True)
    new = STATE.with_suffix(".new")
    new.write_text(json.dumps(data, indent=2))
    new.replace(STATE)


# -- File Explorer in the place of another file manager on the taskbar --------------------------------
def unpin_explorer():
    before = load().get("pin_replaced")
    shell = settings("org.gnome.shell")
    if not before or not shell:
        return
    pins = shell.get_strv("favorite-apps")
    if EXPLORER in pins:
        shell.set_strv("favorite-apps", [before if p == EXPLORER else p for p in pins if p != before])
        Gio.Settings.sync()
    save(pin_replaced=None)


# -- desktop icons by File Explorer ---------------------------------------------------------------------
ICONS_AUTOSTART = Path(GLib.get_user_config_dir()) / "autostart/win11-desktop-icons.desktop"
ICONS_NOTE = DATA / "win11-file-explorer/desktop-icons.json"   # the icon extensions File Explorer paused


def drop_desktop_icons():
    (ICONS_AUTOSTART.parent / "win11-file-explorer-service.desktop").unlink(missing_ok=True)
    ICONS_AUTOSTART.unlink(missing_ok=True)
    try:
        paused = list(json.loads(ICONS_NOTE.read_text())["paused"])
    except (OSError, ValueError, KeyError, TypeError):
        return
    shell = settings("org.gnome.shell")
    if not shell:
        return
    disabled = shell.get_strv("disabled-extensions")
    shell.set_strv("disabled-extensions", [u for u in disabled if u not in paused])
    Gio.Settings.sync()
    ICONS_NOTE.unlink()
    try:
        ICONS_NOTE.parent.rmdir()
    except OSError:
        pass        # File Explorer keeps more there


# -- Ctrl+Shift+Esc -------------------------------------------------------------------------------------
def shortcut_is_on():
    keys = settings(KEYS)
    return bool(keys) and SLOT in keys.get_strv("custom-keybindings")


def drop_shortcut():
    if not shortcut_is_on():
        return
    keys = settings(KEYS)
    keys.set_strv("custom-keybindings", [k for k in keys.get_strv("custom-keybindings") if k != SLOT])
    mine = Gio.Settings.new_with_path(KEYS + ".custom-keybinding", SLOT)
    for key in ("name", "command", "binding"):
        mine.reset(key)
    Gio.Settings.sync()


# -- the lock screen --------------------------------------------------------------------------------------
def drop_lock_screen():
    """GNOME's own again, and the extensions that made way for ours."""
    shell = settings("org.gnome.shell")
    if not shell:
        return
    parked = load().get("lock_parked") or []
    if LOCK in shell.get_strv("enabled-extensions"):
        shell.set_strv("enabled-extensions", [u for u in shell.get_strv("enabled-extensions") if u != LOCK])
    if parked:
        shell.set_strv("disabled-extensions", [u for u in shell.get_strv("disabled-extensions") if u not in parked])
        save(lock_parked=None)
    Gio.Settings.sync()


def drop_kept():
    """What the taskbar keeps in files: pinned clipboard items, and its colours."""
    (DATA / "win11-taskbar/clipboard.json").unlink(missing_ok=True)
    for path in (Path(GLib.get_user_cache_dir()) / "win11-taskbar").glob("accent-*"):
        path.unlink(missing_ok=True)


# -- after the package was removed ------------------------------------------------------------------------
def give_back_borrowed():
    """GNOME settings the taskbar changed. Its schema is gone, so its note of them is read with dconf."""
    try:
        read = subprocess.run(["dconf", "read", BORROWED], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return
    if read.returncode or not read.stdout.strip():
        return
    try:
        notes = GLib.Variant.parse(GLib.VariantType("a{ss}"), read.stdout.strip(), None, None).unpack()
    except GLib.Error:
        notes = {}
    source = Gio.SettingsSchemaSource.get_default()
    for name, was in notes.items():
        schema_id, _, key = name.partition(" ")
        schema = source.lookup(schema_id, True) if source else None
        # Gio.Settings ends the program on a schema that is not there.
        if not schema or not schema.get_path() or not schema.has_key(key):
            continue
        theirs = Gio.Settings.new(schema_id)
        if not was:     # it had never been changed
            theirs.reset(key)
            continue
        try:
            kind = GLib.VariantType(theirs.get_value(key).get_type_string())
            theirs.set_value(key, GLib.Variant.parse(kind, was, None, None))
        except GLib.Error:
            pass
    Gio.Settings.sync()
    subprocess.run(["dconf", "reset", BORROWED], timeout=10, check=False)


def drop_taskbar():
    give_back_borrowed()
    shell = settings("org.gnome.shell")
    if not shell:
        return
    try:
        before = json.loads(TASKBAR_BEFORE.read_text())
    except (OSError, ValueError):
        before = {}
    # What was switched off before the taskbar came stays off.
    back = set(DOCKS) - set(before.get("disabled-extensions", ()))
    if TASKBAR in shell.get_strv("enabled-extensions"):
        shell.set_strv("disabled-extensions", [u for u in shell.get_strv("disabled-extensions") if u not in back])
        shell.set_strv("enabled-extensions", [u for u in shell.get_strv("enabled-extensions") if u != TASKBAR])
        Gio.Settings.sync()


def installed():
    home = Path.home() / ".local/bin/win11-desktop"
    return Path("/usr/share/win11-desktop").exists() or home.exists()


def drop_picker():
    """The Open and Save windows of other apps come from the desktop again."""
    if PICKER_SERVICE.is_symlink() and not PICKER_SERVICE.exists():
        PICKER_SERVICE.unlink()
    if PICKER_SERVICE.exists():
        return          # another copy, not of the package
    if PICKER_FOLDER.is_dir():
        for path in PICKER_FOLDER.iterdir():
            path.unlink()
        PICKER_FOLDER.rmdir()
    if PICKER_DROP_IN.exists():
        PICKER_DROP_IN.unlink()
        for words in (["daemon-reload"], ["try-restart", "xdg-desktop-portal.service"]):
            subprocess.run(["systemctl", "--user", *words], check=False, timeout=20, stderr=subprocess.DEVNULL)


def drop_gestures():
    """The extension for touchpad gestures: a link into Settings, which is gone."""
    if not GESTURES.is_symlink() or GESTURES.exists():
        return
    GESTURES.unlink()
    shell = settings("org.gnome.shell")
    if shell and GESTURES.name in shell.get_strv("enabled-extensions"):
        shell.set_strv("enabled-extensions", [u for u in shell.get_strv("enabled-extensions") if u != GESTURES.name])
        Gio.Settings.sync()


def drop_focus():
    """Ends a focus session that nothing is left to end, so that notifications come again."""
    if not FOCUS_AUTOSTART.exists():
        return
    try:
        before = json.loads(FOCUS_NOTE.read_text()).get("before")
    except (OSError, ValueError, AttributeError):
        before = False
    banners = settings("org.gnome.desktop.notifications")
    if before and banners:
        banners.set_boolean("show-banners", True)
        Gio.Settings.sync()
    FOCUS_NOTE.unlink(missing_ok=True)
    FOCUS_AUTOSTART.unlink()


def main():
    if installed():
        return 0
    drop_lock_screen()
    drop_taskbar()
    drop_kept()
    drop_shortcut()
    drop_desktop_icons()
    unpin_explorer()
    if EXPLORER_SERVICE.is_symlink() and not EXPLORER_SERVICE.exists():
        EXPLORER_SERVICE.unlink()
    drop_picker()
    drop_gestures()
    drop_focus()
    for path in (AUTOSTART, STATE, TASKBAR_BEFORE, COPY):
        path.unlink(missing_ok=True)
    for folder in (TASKBAR_BEFORE.parent, FOLDER):
        try:
            os.rmdir(folder)
        except OSError:
            pass        # not empty, or not there
    return 0


if __name__ == "__main__":
    sys.exit(main())
