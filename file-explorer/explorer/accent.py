"""The accent colour that the taskbar extension has worked out (its lib/accent.js), when it is to be used everywhere."""
import os

SCHEMA, FOLDER = "org.gnome.shell.extensions.win11-taskbar", "gnome-shell/extensions/win11-taskbar@azwad.local/schemas"
_settings = None


def _open():
    from gi.repository import Gio, GLib
    for base in (GLib.get_user_data_dir(), "/usr/local/share", "/usr/share"):
        folder = os.path.join(base, FOLDER)
        if not os.path.exists(folder + "/gschemas.compiled"):
            continue
        found = Gio.SettingsSchemaSource.new_from_directory(folder, Gio.SettingsSchemaSource.get_default(), False).lookup(SCHEMA, False)
        return Gio.Settings.new_full(found, None, None) if found and found.has_key("accent-now") else None
    return None


def watch(changed):
    global _settings
    try:
        _settings = _open()
        if _settings:
            for key in ("accent-everywhere", "accent-now"):
                _settings.connect("changed::" + key, lambda *_: changed())
                _settings.get_value(key)        # without this it does not tell about changes
    except Exception:
        _settings = None


def shades():
    """[the colour, the shade for dark surfaces, the one for light ones], or None for the blue of Windows."""
    if not _settings or not _settings.get_boolean("accent-everywhere"):
        return None
    now = _settings.get_strv("accent-now")
    return now if len(now) == 3 else None
