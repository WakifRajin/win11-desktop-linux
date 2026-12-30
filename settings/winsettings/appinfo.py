"""What can be known and changed about one app: where it comes from, its sandbox permissions, its data. No Qt."""
import os
import re
import shutil

from gi.repository import GLib

from . import system

# ------------------------------------------------------------------------- Flatpak
# (key, value, title, text): the parts of the sandbox that people understand.
SANDBOX = [
    ("shared", "network", "Network", "Use the internet and your local network"),
    ("sockets", "pulseaudio", "Sound and microphone", "Play and record sound"),
    ("devices", "all", "Camera and other devices", "Cameras, game controllers, USB devices"),
    ("features", "bluetooth", "Bluetooth", "Use Bluetooth devices directly"),
    ("sockets", "cups", "Printers", "Print without asking"),
    ("sockets", "ssh-auth", "SSH keys", "Sign in to other computers with your keys"),
    ("sockets", "pcsc", "Smart cards", ""),
    ("sockets", "x11", "Old window system (X11)", "Apps that use it can see what other windows show and type"),
]
OPTION = {"shared": ("share", "unshare"), "sockets": ("socket", "nosocket"), "devices": ("device", "nodevice"), "features": ("allow", "disallow"),
          "filesystems": ("filesystem", "nofilesystem")}
FOLDERS = {"host": "All files", "home": "Home folder", "host-os": "System programs", "host-etc": "System settings", "xdg-desktop": "Desktop", "xdg-documents": "Documents",
           "xdg-download": "Downloads", "xdg-music": "Music", "xdg-pictures": "Pictures", "xdg-videos": "Videos", "xdg-public-share": "Public folder", "xdg-templates": "Templates"}


def context(text):
    """The [Context] group of flatpak's permissions as {key: [values]}; '!x' means taken away."""
    keys = GLib.KeyFile()
    try:
        keys.load_from_data(text, len(text.encode()), GLib.KeyFileFlags.NONE)
        names = keys.get_keys("Context")[0]
        return {k: [v for v in keys.get_value("Context", k).split(";") if v] for k in names}
    except GLib.Error:
        return {}


def base_of(value):
    """'xdg-download:ro' -> 'xdg-download'."""
    return re.sub(r":(ro|rw|create)$", "", value.lstrip("!"))


def effective(*layers):
    """The permissions of the app with the overrides on top, {key: {name: value as written}}."""
    out = {}
    for layer in layers:
        for key, values in layer.items():
            have = out.setdefault(key, {})
            for v in values:
                if v.startswith("!"):
                    have.pop(base_of(v), None)
                else:
                    have[base_of(v)] = v
    return out


def folder_title(name):
    if name in FOLDERS:
        return FOLDERS[name]
    first, sep, rest = name.partition("/")
    return f"{FOLDERS[first]}/{rest}" if sep and first in FOLDERS else name


def switches(app_context, overrides):
    """[(key, value to give, title, text, on)] for what the app asks for, or what was changed by hand."""
    now = effective(app_context, *overrides)
    mentioned = effective(*({k: [v.lstrip("!") for v in vs] for k, vs in c.items()} for c in (app_context, *overrides)))
    out = [(k, v, title, text, v in now.get(k, {})) for k, v, title, text in SANDBOX if v in mentioned.get(k, {}) or (k, v) == ("shared", "network")]
    for name, written in mentioned.get("filesystems", {}).items():
        out.append(("filesystems", now.get("filesystems", {}).get(name, written), folder_title(name), "Read only" if written.endswith(":ro") else "", name in now.get("filesystems", {})))
    return out


def override_command(app_id, key, value, on):
    yes, no = OPTION[key]
    return ["flatpak", "override", "--user", f"--{yes}={value}" if on else f"--{no}={base_of(value)}", app_id]


# ------------------------------------------------------------------------- portal permissions
STORE = (system.SESSION, "org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore")
# (table, id, title, text)
PORTAL = [("notifications", "notification", "Notifications from its sandbox", ""), ("devices", "camera", "Camera", ""), ("devices", "microphone", "Microphone", ""),
          ("devices", "speakers", "Speakers", ""), ("location", "location", "Location", ""), ("screenshot", "screenshot", "Screenshots", "Take pictures of the screen"),
          ("wallpaper", "wallpaper", "Desktop background", "Change the picture of the desktop")]


def lookup(table, ident, done):
    """done({app: [rights]})"""
    system.call(*STORE, "Lookup", GLib.Variant("(ss)", (table, ident)), lambda v, e: done(v[0] if v else {}))


def rights(table, old, on):
    if table == "location":
        return ["EXACT" if on else "NONE"] + list(old[1:2] or ["0"])
    return ["yes" if on else "no"]


def allowed(values):
    return bool(values) and values[0] not in ("no", "NONE")


def permit(table, ident, app_id, values, done):
    system.call(*STORE, "SetPermission", GLib.Variant("(sbssas)", (table, True, ident, app_id, values)), lambda _, e: done(e), write=True)


# ------------------------------------------------------------------------- snap
SNAP = {"network": "Network", "network-bind": "Offer services on the network", "home": "Files in your home folder", "removable-media": "Removable drives", "camera": "Camera",
        "audio-record": "Microphone", "audio-playback": "Play sound", "pulseaudio": "Sound and microphone", "location-observe": "Location", "location-control": "Control location services",
        "cups": "Printers", "cups-control": "Manage printers", "raw-usb": "USB devices", "joystick": "Game controllers", "bluez": "Bluetooth", "bluetooth-control": "Control Bluetooth",
        "serial-port": "Serial ports", "optical-drive": "CD and DVD drives", "password-manager-service": "Saved passwords", "ssh-keys": "SSH keys", "gpg-keys": "GPG keys",
        "network-manager": "Manage networks", "network-manager-observe": "See network settings", "network-observe": "See network activity", "hardware-observe": "See information about this PC",
        "system-observe": "See system information", "process-control": "End other programs", "u2f-devices": "Security keys", "modem-manager": "Mobile broadband",
        "account-control": "Manage user accounts", "shutdown": "Restart or shut down", "screen-inhibit-control": "Keep the screen on", "upower-observe": "See battery information",
        "system-backup": "Read all files to back them up", "log-observe": "Read system logs", "mount-observe": "See mounted drives", "personal-files": "Some of your own files",
        "system-files": "Some system files"}


def parse_connections(text, snap):
    """[(plug, interface, connected)] of `snap connections APP`, only what people understand."""
    out = []
    for line in text.splitlines():
        w = line.split()
        if len(w) >= 3 and w[1].partition(":")[0] == snap and w[0].partition("[")[0] in SNAP:
            out.append((w[1].partition(":")[2], w[0].partition("[")[0], w[2] != "-"))
    return sorted(out, key=lambda x: SNAP[x[1]].casefold())


def parse_tracking(text, snap):
    """(channel, publisher) of one snap in `snap list`."""
    for line in text.splitlines()[1:]:
        w = line.split()
        if len(w) >= 5 and w[0] == snap:
            return w[3], w[4].strip("*✓")
    return "", ""


# ------------------------------------------------------------------------- where it comes from
def origin_command(source, package, manager):
    if source == "system":
        return {"apt": ["apt-cache", "policy", package], "dnf": ["dnf", "-C", "-q", "repoquery", "--installed", "--qf", "%{from_repo}\n", package],
                "pacman": ["pacman", "-Si", package]}.get(manager)
    return None


def parse_origin(text, manager):
    """The repository that the installed package is from, or ''."""
    if manager == "apt":
        mine = False
        for line in text.splitlines():
            if line.startswith(" *** "):
                mine = True
            elif mine:
                w = line.split()
                if len(w) >= 3 and "://" in w[1]:
                    return f"{w[1].split('://')[1].strip('/')} ({w[2]})"
                if len(w) >= 2 and w[1].startswith("/var/lib/dpkg"):
                    return "Installed from a file, or no longer in any source"
                if not line.startswith("        "):
                    break
        return ""
    if manager == "dnf":
        return next((x.strip() for x in text.splitlines() if x.strip()), "")
    if manager == "pacman":
        m = re.search(r"^Repository\s*:\s*(\S+)", text, re.M)
        return m.group(1) if m else ""
    return ""


# ------------------------------------------------------------------------- the app's own folders
def home():
    return os.path.expanduser("~")


def data_folders(source, package):
    """(folders with everything the app saved, folders with its cache): only where the sandbox makes that certain."""
    if source == "flatpak" and re.fullmatch(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+", package):
        base = os.path.join(home(), ".var/app", package)
        return [p for p in (base,) if _real(p, base)], [p for p in (os.path.join(base, "cache"),) if _real(p, base)]
    if source == "snap" and re.fullmatch(r"[a-z0-9][a-z0-9_-]*", package):
        base = os.path.join(home(), "snap", package)
        both = [p for p in (os.path.join(base, "common"), os.path.realpath(os.path.join(base, "current"))) if _real(p, base)]
        return both, [os.path.join(p, ".cache") for p in both if _real(os.path.join(p, ".cache"), base)]
    return [], []


def _real(path, base):
    """A folder that is really inside base: a link must not lead the deleting elsewhere."""
    real, root = os.path.realpath(path), os.path.realpath(os.path.dirname(base)) + "/" + os.path.basename(base)
    return os.path.isdir(real) and (real == root or real.startswith(root + "/"))


def folder_size(paths):
    """Bytes in these folders; links are not followed. Slow."""
    total, todo = 0, list(paths)
    while todo:
        try:
            with os.scandir(todo.pop()) as found:
                for e in found:
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    elif not e.is_symlink():
                        total += e.stat(follow_symlinks=False).st_blocks * 512
        except OSError:
            pass
    return total


def empty(paths):
    """Deletes what is inside these folders, not the folders themselves."""
    if system.DRY:
        system.log.append(["empty", *paths])
        return
    failed = []
    for folder in paths:
        try:
            with os.scandir(folder) as found:
                entries = list(found)
        except FileNotFoundError:
            continue
        for e in entries:
            try:
                shutil.rmtree(e.path) if e.is_dir(follow_symlinks=False) else os.remove(e.path)
            except OSError as error:
                failed.append(str(error))
    if failed:
        raise system.Failed(failed[0])


# ------------------------------------------------------------------------- notifications
def notification_child(app_id):
    """The name under which GNOME keeps the notification settings of an app."""
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", app_id.removesuffix(".desktop").lower()))
