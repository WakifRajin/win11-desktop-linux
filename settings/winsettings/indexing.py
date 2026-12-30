"""Which apps answer a search, and which folders are indexed. Start and GNOME's overview read the same settings. No widgets in here."""
import configparser
import glob
import os

from gi.repository import Gio, GLib

from . import disk, system
from .system import G

PROVIDERS = "org.gnome.desktop.search-providers"
INDEX = ("org.freedesktop.Tracker3.Miner.Files", "org.freedesktop.LocalSearch.Miner.Files", "org.freedesktop.Tracker.Miner.Files")
DEEP, FLAT, SKIP = "index-recursive-directories", "index-single-directories", "ignored-directories"
NAMES = {"&DESKTOP": ("Desktop", "DESKTOP"), "&DOCUMENTS": ("Documents", "DOCUMENTS"), "&DOWNLOAD": ("Downloads", "DOWNLOAD"), "&MUSIC": ("Music", "MUSIC"),
         "&PICTURES": ("Pictures", "PICTURES"), "&VIDEOS": ("Videos", "VIDEOS"), "&PUBLIC_SHARE": ("Public", "PUBLICSHARE"), "&TEMPLATES": ("Templates", "TEMPLATES")}


def index():
    return next((G(s) for s in INDEX if G(s)), G(INDEX[0]))


# ------------------------------------------------------------------------- apps
class Provider:
    def __init__(self, app_id, name, icon, off_at_first):
        self.id, self.name, self.icon, self.off_at_first = app_id, name, icon, off_at_first


def parse_provider(path):
    """(desktop file, off unless chosen) or None."""
    c = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        c.read(path, encoding="utf-8")
        s = c["Shell Search Provider"]
        return s["DesktopId"], s.get("DefaultDisabled", "false").strip().lower() == "true"
    except (OSError, KeyError, configparser.Error, UnicodeDecodeError):
        return None


def providers():
    """The apps that can answer. Slow; call it in the background."""
    out = {}
    for base in (GLib.get_user_data_dir(), *GLib.get_system_data_dirs()):
        for path in sorted(glob.glob(os.path.join(base, "gnome-shell/search-providers/*.ini"))):
            found = parse_provider(path)
            if not found or found[0] in out:
                continue
            try:
                app = Gio.DesktopAppInfo.new(found[0])
            except TypeError:
                continue            # what is left of an app that was removed
            if app:
                out[found[0]] = Provider(found[0], app.get_display_name(), app.get_icon().to_string() if app.get_icon() else "application-x-executable", found[1])
    return list(out.values())


def sort(found):
    """In the order in which their results are shown: chosen ones first, then by name, as GNOME does."""
    order = G(PROVIDERS).get("sort-order", [])
    return sorted(found, key=lambda p: (order.index(p.id) if p.id in order else len(order), p.name.casefold()))


def is_on(p):
    s = G(PROVIDERS)
    return p.id in s.get("enabled", []) if p.off_at_first else p.id not in s.get("disabled", [])


def turn(p, on):
    s = G(PROVIDERS)
    key, listed = ("enabled", on) if p.off_at_first else ("disabled", not on)
    rest = [x for x in s.get(key, []) if x != p.id]
    s.set(key, rest + [p.id] if listed else rest)


def move(found, p, by):
    ids = [x.id for x in sort(found)]
    at = ids.index(p.id)
    to = max(0, min(len(ids) - 1, at + by))
    ids.insert(to, ids.pop(at))
    # Apps that are not installed now keep their place at the end.
    G(PROVIDERS).set("sort-order", ids + [x for x in G(PROVIDERS).get("sort-order", []) if x not in ids])


# ---------------------------------------------------------------------- folders
def real(entry):
    """The path of an entry such as '&MUSIC', '$HOME/Work' or '/srv'."""
    if entry in NAMES:
        try:
            return disk.user_folder(NAMES[entry][1]) or ""
        except KeyError:            # Public and Templates have no usual place
            return ""
    return os.path.expandvars(entry)


def title(entry):
    if entry in NAMES:
        return NAMES[entry][0]
    path = real(entry).rstrip("/")
    return "Home folder" if path == os.path.expanduser("~") else os.path.basename(path) or path or entry


def folders():
    """[(entry, with subfolders)]"""
    s = index()
    return [(x, True) for x in s.get(DEEP, [])] + [(x, False) for x in s.get(FLAT, [])]


def add(path):
    """Adds a folder with its subfolders. Says what is in the way, or ''."""
    path = os.path.normpath(path)
    s = index()
    for entry in s.get(DEEP, []):
        there = real(entry)
        if there and (path == there or path.startswith(there.rstrip("/") + "/")):
            return f"This folder is already searched, with “{title(entry)}”."
    s.set(FLAT, [x for x in s.get(FLAT, []) if real(x) != path])
    s.set(DEEP, s.get(DEEP, []) + [path])
    return ""


def remove(entry):
    s = index()
    for key in (DEEP, FLAT):
        now = s.get(key, [])
        if entry in now:
            s.set(key, [x for x in now if x != entry])


def tool():
    """The indexer's program under its old or its new name."""
    return next((t for t in ("localsearch", "tracker3") if system.has(t)), "")


def parse_status(text):
    """The lines of `tracker3 status` that say how far it is, without the list of failures."""
    keep = [x.strip() for x in text.splitlines() if x.strip()]
    said = [x for x in keep if x.startswith("Currently indexed") or "miners are" in x or "remaining" in x.lower() and "space" not in x.lower()]
    return ". ".join(x.replace("All data miners are idle, indexing complete", "Indexing complete").replace("Data miners are", "The indexer is") for x in said)
