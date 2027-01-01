"""`win11-desktop doctor`: a report to paste into an issue on GitHub.

It only reads, and leaves out what is personal: no names, folders or networks. It is for when something does not
work, so it must get to its end whatever is missing. Without PyGObject the other files here cannot even be loaded.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import filecmp
import getpass
import importlib
import json
import os
import platform
import pwd
import re
import sys
from pathlib import Path

try:
    from gi.repository import Gio, GLib
    from . import leftovers, parts, update
except (ImportError, ValueError):
    Gio = None

ACTIVE, ERROR, OUT_OF_DATE = 1, 3, 4        # states of an extension in GNOME
KINDS = {"package": "as a package", "bundle": "with the installer", "folder": "from source, with git", "copy": "from source"}
TILERS = ("tilingshell@ferrarodomenico.com", "tiling-assistant@ubuntu.com")        # only in the way while snapping is on
EVERYONE = Path("/usr/share/gnome-shell/extensions")
# What is missed without it, or nothing when it has to be there.
LIBRARIES = (("PyGObject", "gi", None, ""), ("PyQt5", "PyQt5.QtWidgets", None, ""), ("PyQt5 Svg", "PyQt5.QtSvg", None, ""),
             ("PyQt5 Network", "PyQt5.QtNetwork", None, ""), ("python-xlib", "Xlib.display", None, ""),
             ("ECal", "ECal", "2.0", "adding events to the calendar"), ("GWeather", "GWeather", "4.0", "clocks of other places"))


def row(name, text):
    return f"{name + ':':29} {text}"


# -- what is personal ---------------------------------------------------------------------------------
def personal():
    """Words that may say whose computer this is."""
    found = {os.uname().nodename, os.uname().nodename.split(".")[0], Path.home().name}
    try:
        found.add(getpass.getuser())
        entry = pwd.getpwuid(os.getuid())
        found |= {entry.pw_name, *re.split(r"[\s,]+", entry.pw_gecos)}
    except (KeyError, OSError):
        pass
    return sorted((w for w in found if len(w) > 1), key=len, reverse=True)


def name(uuid):
    """An extension as it is shown. Someone's own may carry their name; one that is known or for everyone does not."""
    if uuid in (*leftovers.DOCKS, *TILERS) or (EVERYONE / uuid).exists():
        return uuid
    for word in personal():
        pattern = re.escape(word) if len(word) > 2 else rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])"
        uuid = re.sub(pattern, "...", uuid, flags=re.I)
    return uuid


# -- the sections: each gives its lines, and adds to what looks wrong ----------------------------------------
def version(wrong):
    now, newest = update.version(), update.offered()
    text = f"{now}, installed {KINDS[update.kind()]}"
    if update.unfinished(now):
        wrong.append("An update was fetched, but its installation did not finish. Run: win11-desktop update")
    elif newest:
        text += f" ({newest['version']} is available)"
    if not parts.PACKAGED and Path("/usr/share/win11-desktop/VERSION").exists():
        wrong.append("There is a package and another copy, which takes priority over it. Remove one of them.")
    return [row("Windows 11 Desktop", text)]


def computer(wrong):
    lines = []
    for what, is_, good, more in parts.computer():
        lines.append(row(what, f"{is_} ({more})"))
        if not good and what != "System":       # untested is not wrong
            wrong.append(f"{what}: {more}.")
    if not parts.desktops():
        wrong.append("This terminal does not belong to a desktop. Run it in a terminal on the screen, not over SSH.")
    return lines


def ask(service, path, method, interface=None):
    return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(service, path, interface or service, method, None, None,
                                                           Gio.DBusCallFlags.NO_AUTO_START, 3000).unpack()


def displays(_):
    try:
        _, monitors, logical, _ = ask("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "GetCurrentState")
    except GLib.Error:
        return [row("Displays", "unknown")]
    # Only the connector leads from one list to the other. The makers and serial numbers beside it are left out.
    modes = {who[0]: next((m for m in all_ if m[6].get("is-current")), None) for who, all_, _ in monitors}
    lines = []
    for _, _, scale, _, primary, members, _ in logical:
        for member in members:
            mode = modes.get(member[0])
            if mode:
                lines.append(row(f"Display {len(lines) + 1}", f"{mode[1]} x {mode[2]}, {mode[3]:.0f} Hz, {scale * 100:.0f}%{', main' if primary else ''}"))
    return lines or [row("Displays", "none")]


def libraries(wrong):
    lines = [row("Python", platform.python_version())]
    for title, module, gi_version, use in LIBRARIES:
        try:
            if gi_version:
                importlib.import_module("gi").require_version(module, gi_version)
                module = "gi.repository." + module
            importlib.import_module(module)
            text = "found"
        except Exception as e:      # whatever a broken one does
            there = not isinstance(e, (ModuleNotFoundError, ValueError))
            text = "found, but it does not load" if there else "not found"
            text += f" (only for {use})" if use else ""
            if not use:
                wrong.append(f"{title} {'does not load' if there else 'is missing'}. Starting the installer again adds what is missing.")
        lines.append(row(title, text))
    return lines


def switches(wrong):
    for part in parts.PARTS:
        if part.needs_login:
            wrong.append(f"{part.title} is on, but GNOME has not loaded it yet. Log out and in again.")
    return [row(part.title, parts.state(part)) for part in parts.PARTS]


def same(ours, theirs):
    """Whether two folders hold the same files, apart from what is made on the spot."""
    def files(folder):
        return {p.relative_to(folder) for p in folder.rglob("*") if p.is_file() and p.suffix != ".pyc"
                and p.name != "gschemas.compiled" and p != folder / "LICENSE"}
    found = files(ours)
    return found == files(theirs) and all(filecmp.cmp(ours / f, theirs / f, shallow=False) for f in found)


def copies(wrong):
    """GNOME runs copies of the extensions, and one in the home folder before that of the package."""
    lines = []
    for title, uuid, folder in (("Taskbar", leftovers.TASKBAR, "taskbar"), ("Lock screen", leftovers.LOCK, "lockscreen")):
        there = parts.extension_folder(uuid)
        ours = EVERYONE / uuid if parts.PACKAGED else parts.ROOT / folder / "extension"
        if not there:
            text = "not installed"
            if parts.gnome_version():
                wrong.append(f"{title}: its extension is not installed.")
        elif same(ours, there):
            text = "matches this version"
        else:
            text = "differs from this version"
            wrong.append(f"{title}: GNOME runs another copy of the extension than that of this version. "
                         + ("Remove the one in the home folder." if parts.PACKAGED else "Run install.sh or the installer again."))
        if there and not (there / "schemas/gschemas.compiled").exists():
            wrong.append(f"{title}: the settings of the extension were not compiled, so it cannot start.")
        lines.append(row(f"{title} extension", text))
    return lines


def noted(path, key):
    try:
        return [u for u in json.loads(path.read_text(encoding="utf-8"))[key] if isinstance(u, str)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def extensions(wrong):
    shell = leftovers.settings("org.gnome.shell")
    if not shell:
        return [row("Extensions", "none, as this is not GNOME")]
    off = shell.get_strv("disabled-extensions")
    on = [u for u in dict.fromkeys(shell.get_strv("enabled-extensions")) if u not in off]
    try:
        known = {u: int(info.get("state", 0)) for u, info in ask("org.gnome.Shell", "/org/gnome/Shell", "ListExtensions",
                                                                         "org.gnome.Shell.Extensions")[0].items()}
    except GLib.Error:
        known = None
    # Some belong to the session, like the dock of Ubuntu, and are in no list.
    on += [u for u, state in (known or {}).items() if state == ACTIVE and u not in on]

    ours = {leftovers.TASKBAR: "Taskbar", leftovers.LOCK: "Lock screen", leftovers.GESTURES.name: "Touchpad gestures"}
    for uuid in on:
        if uuid in ours and (known or {}).get(uuid) in (ERROR, OUT_OF_DATE):
            wrong.append(f"{ours[uuid]}: GNOME could not start the extension.")
        elif uuid == leftovers.TASKBAR and uuid in (known or {}) and known[uuid] != ACTIVE:
            wrong.append("The taskbar is on, but not running. Log out and in again.")
    if shell.get_boolean("disable-user-extensions"):
        wrong.append("GNOME has switched all extensions off, as it does after a crash. To switch them on again: win11-desktop on")

    bar = parts.own_settings(leftovers.TASKBAR, "org.gnome.shell.extensions.win11-taskbar")
    groups = (("taskbar", bar.get_strv("parked") if bar else []), ("lock-screen", noted(leftovers.STATE, "lock_parked")),
              ("desktop-icons", noted(leftovers.ICONS_NOTE, "paused")))
    paused = list(dict.fromkeys(u for _, uuids in groups for u in uuids))
    for part, uuids in groups:
        if uuids and not parts.by_id(part).is_on():
            wrong.append(f"{parts.by_id(part).title} is off, but {', '.join(map(name, uuids))} did not come back. Run: win11-desktop off {part}")
    if bar and (known or {}).get(leftovers.TASKBAR) == ACTIVE:
        rivals = [*bar.get_strv("conflicts"), *(TILERS if bar.get_boolean("snap-windows") else ())]
        both = [u for u in on if u in rivals]
        if both:
            wrong.append(f"On at the same time as the taskbar, and in its way: {', '.join(both)}.")

    def told(uuid):
        state = "" if known is None else {None: " (not installed)", ERROR: " (error)", OUT_OF_DATE: " (out of date)"}.get(known.get(uuid), "")
        return f"  {name(uuid)}{state}"
    others = [told(u) for u in sorted(on) if u not in ours]
    return ["Paused by us:", *([f"  {name(u)}" for u in paused] or ["  none"]), "", "Other extensions that are on:", *(others or ["  none"])]


# -- all of it -------------------------------------------------------------------------------------------
def without_gi(_):
    """The little that can be told without PyGObject."""
    here = Path(__file__).resolve().parents[1]
    found = next((p for p in (here / "VERSION", here.parent / "VERSION") if p.exists()), None)
    try:
        system = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except (AttributeError, OSError):       # Python 3.9, or no such file
        system = "Linux"
    return [row("Windows 11 Desktop", found.read_text(encoding="ascii").strip() if found else "unknown"), row("System", system),
            row("Desktop", os.environ.get("XDG_CURRENT_DESKTOP") or "Unknown"), row("Session", os.environ.get("XDG_SESSION_TYPE") or "Unknown")]


def report():
    wrong, blocks = [], []
    for group in ((version, computer, displays), (libraries,), (switches, copies), (extensions,)) if Gio else ((without_gi,), (libraries,)):
        lines = []
        for section in group:
            try:
                lines += section(wrong)
            except Exception as e:      # the message of it may name a folder
                lines.append(row(section.__name__.capitalize(), f"could not be looked at ({type(e).__name__})"))
                wrong.append(f"The {section.__name__} could not be looked at.")
        blocks.append(lines)
    blocks.append(["What looks wrong:", *(f"  - {w}" for w in wrong)] if wrong else ["Nothing looks wrong."])
    return "\n\n".join("\n".join(lines) for lines in blocks)


def main():
    sys.stdout.reconfigure(errors="replace")
    print(report())
    return 0
