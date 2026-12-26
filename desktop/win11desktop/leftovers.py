"""Puts back what the Windows 11 Desktop changed in someone's settings.

The switches use these functions. They also run at login from a copy in the home folder, once the
package is gone: removing a package cannot touch the settings of the people who used it, and without
this they would be left without a dock. So this file must work alone, without the rest of the project.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import sys
from pathlib import Path

from gi.repository import Gio, GLib

DATA = Path(GLib.get_user_data_dir())
FOLDER = DATA / "win11-desktop"
STATE = FOLDER / "state.json"
COPY = FOLDER / "leftovers.py"
AUTOSTART = Path(GLib.get_user_config_dir()) / "autostart/win11-desktop-leftovers.desktop"

TASKBAR = "win11-taskbar@azwad.local"
TASKBAR_BEFORE = DATA / "win11-taskbar/before.json"
DOCKS = ("dash-to-dock@micxgx.gmail.com", "ubuntu-dock@ubuntu.com", "hidetopbar@mathieu.bidon.ca", "openbar@neuromorph",
         "kiwi@kemma", "dash-to-panel@jderose9.github.com", "window-list@gnome-shell-extensions.gcampax.github.com")

EXPLORER = "win11-file-explorer.desktop"
EXPLORER_SERVICE = DATA / "dbus-1/services/org.freedesktop.FileManager1.service"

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


# -- after the package was removed ------------------------------------------------------------------------
def drop_taskbar():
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


def main():
    if installed():
        return 0
    drop_taskbar()
    drop_shortcut()
    unpin_explorer()
    if EXPLORER_SERVICE.is_symlink() and not EXPLORER_SERVICE.exists():
        EXPLORER_SERVICE.unlink()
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
