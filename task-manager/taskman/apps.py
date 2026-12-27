"""Which processes make up which app: desktop entries, open windows and grouping. No Qt in here."""
import glob
import locale
import os
import re
import shlex
import time

from . import wayland
from .procfs import ME

DATA_DIRS = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")] + \
    (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") + ["/var/lib/snapd/desktop", "/var/lib/flatpak/exports/share"]
LAUNCHERS = {"env", "sh", "bash", "python3", "python", "gjs", "java", "node", "electron", "flatpak", "snap", "pkexec", "sudo", "perl", "ruby", "mono", "wine"}
# Parts of the desktop session. They belong to the user but are not apps, as "Windows processes" on Windows.
SESSION = {"systemd", "(sd-pam)", "gnome-shell", "Xorg", "Xwayland", "gnome-session-binary", "gnome-session-ctl", "gnome-session", "dbus-daemon", "dbus-broker",
           "dbus-broker-launch", "gdm-x-session", "gdm-wayland-session", "mutter-x11-frames", "pipewire", "pipewire-pulse", "wireplumber", "pulseaudio",
           "gnome-keyring-daemon", "xdg-desktop-portal", "xdg-desktop-portal-gnome", "xdg-desktop-portal-gtk", "xdg-document-portal", "xdg-permission-store",
           "ibus-daemon", "ibus-x11", "ibus-portal", "ibus-dconf", "ibus-extension-gtk3", "ibus-engine-simple", "ibus-memconf", "dconf-service", "goa-daemon",
           "goa-identity-service", "at-spi-bus-launcher", "at-spi2-registryd", "kwin_x11", "kwin_wayland", "plasmashell", "fusermount3", "gnome-shell-calendar-server"}


def languages():
    lang = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or locale.getlocale()[0] or "").split(".")[0]
    return [x for x in (lang, lang.split("_")[0]) if x and x not in ("C", "POSIX")]


def parse_entry(path):
    """The [Desktop Entry] part of a .desktop file as a dict, names in the user's language."""
    out, inside, best = {}, False, {}
    langs = languages()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line.startswith("["):
                if inside:
                    break
                inside = line == "[Desktop Entry]"
            elif inside and "=" in line and not line.startswith("#"):
                k, _, v = line.partition("=")
                k, v = k.strip(), v.strip()
                if "[" in k:
                    k, _, lang = k.rstrip("]").partition("[")
                    if lang in langs and langs.index(lang) < best.get(k, 99):
                        best[k] = langs.index(lang)
                        out[k] = v
                elif k not in best:
                    out[k] = v
    return out


def split_command(text):
    """Exec line -> list, without field codes such as %U."""
    try:
        words = shlex.split(text.replace("\\\\", "\\"))
    except ValueError:
        words = text.split()
    return [w for w in words if not re.fullmatch(r"%[a-zA-Z]", w)]


def program_of(words):
    """The word that names the program, past 'env A=b' and the like."""
    i = 0
    while i < len(words) and (os.path.basename(words[i]) in ("env",) or re.match(r"\w+=", words[i])):
        i += 1
    return words[i] if i < len(words) else ""


class Entry:
    __slots__ = ("id", "path", "name", "icon", "hidden", "program")

    def __init__(self, id_, path, d):
        self.id, self.path = id_, path
        self.name, self.icon = d.get("Name", id_), d.get("Icon", "")
        self.hidden = d.get("NoDisplay") == "true" or d.get("Hidden") == "true"
        self.program = program_of(split_command(d.get("Exec", "")))


class Index:
    """Finds the desktop entry for a program."""

    def __init__(self):
        self.stamp = None
        self.checked = 0
        self.by_id, self.by_class, self.by_program = {}, {}, {}

    def refresh(self, force=False):
        now = time.monotonic()
        if not force and self.checked and now - self.checked < 20:
            return False
        self.checked = now
        dirs = [d + "/applications" for d in dict.fromkeys(DATA_DIRS)]
        stamp = tuple(os.stat(d).st_mtime_ns if os.path.isdir(d) else 0 for d in dirs)
        if stamp == self.stamp:
            return False
        self.stamp = stamp
        self.by_id, self.by_class, self.by_program = {}, {}, {}
        for d in dirs:
            for path in sorted(glob.glob(d + "/**/*.desktop", recursive=True)):
                id_ = os.path.relpath(path, d).replace("/", "-")[:-8]
                if id_ in self.by_id:
                    continue
                try:
                    data = parse_entry(path)
                except OSError:
                    continue
                if data.get("Type", "Application") != "Application":
                    continue
                e = self.by_id[id_] = Entry(id_, path, data)
                for name in filter(None, (data.get("StartupWMClass"), id_)):
                    self._put(self.by_class, name.lower(), e)
                base = os.path.basename(e.program)
                if base and base not in LAUNCHERS:
                    self._put(self.by_program, base, e)
        return True

    @staticmethod
    def _put(table, key, e):
        if key not in table or (table[key].hidden and not e.hidden):
            table[key] = e

    def find(self, proc=None, window_class=()):
        for c in window_class:
            e = self.by_class.get(c.lower())
            if e:
                return e
        if proc is None:
            return None
        app = scope_app(proc.cgroup)
        if app:
            e = self.by_id.get(app) or self.by_class.get(app.lower())
            if e and (window_class or proc.argv and os.path.basename(e.program) in (proc.name, os.path.basename(proc.argv[0]))):
                return e
        for name in (os.path.basename(proc.exe), proc.name, *(os.path.basename(a) for a in proc.argv[:2])):
            e = self.by_program.get(name)
            if e:
                return e
        return None


def scope_app(cgroup):
    """'.../app-gnome-google\\x2dchrome-595252.scope' -> 'google-chrome'"""
    last = cgroup.rpartition("/")[2]
    if last.startswith("snap."):
        p = last.split(".")
        return f"{p[1]}_{p[2].split('-')[0]}" if len(p) > 2 else ""
    if not last.startswith("app-"):
        return ""
    last = re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), last)
    m = re.fullmatch(r"app-(?:gnome-|flatpak-|KDE-|dbus-)?(.+?)(?:-\d+\.scope|@[^/]*\.service|\.service|-[0-9a-f]+\.scope)", last)
    return m.group(1) if m else ""


# -------------------------------------------------------------------------- windows
class Windows:
    """Open windows, from the taskbar extension in a Wayland session, else from the window manager's own list (X11 and XWayland)."""

    def __init__(self):
        self.ok = False
        self.partial = bool(os.environ.get("WAYLAND_DISPLAY"))      # Wayland programs' own windows are not in the list
        self.why = ""
        self.known = {}             # window id -> (pid, class, wanted)
        self.titles = {}
        self.list = {}              # pid -> [titles]
        self.classes = {}           # pid -> window class
        self.turn = 0
        self.d = None
        try:
            from Xlib import X, display, error
            self.any, self.error = X.AnyPropertyType, error
            self.d = display.Display()
            self.d.set_error_handler(lambda *a: None)
            self.root = self.d.screen().root
            self.ok = True
        except Exception as e:      # no X server, or no python3-xlib
            self.why = str(e) or type(e).__name__

    def _get(self, w, name):
        p = w.get_full_property(self.d.intern_atom(name), self.any)
        return p.value if p else None

    def update(self):
        answer = wayland.ask("Windows") if os.environ.get("WAYLAND_DISPLAY") and wayland.native() else None
        self.partial = bool(os.environ.get("WAYLAND_DISPLAY")) and answer is None
        if answer:
            self.ok, self.list, self.classes = True, {}, {}
            for pid, title, cls in answer[0]:
                self.list.setdefault(pid, []).append(title)
                self.classes.setdefault(pid, (cls,))
            return
        if not self.ok:
            return
        try:
            ids = list(self._get(self.root, "_NET_CLIENT_LIST") or [])
        except Exception:
            self.ok, self.why = False, "The connection to the display was lost."
            return
        self.turn += 1
        fresh = {}
        for wid in ids:
            try:
                w = self.d.create_resource_object("window", wid)
                if wid not in self.known:
                    kinds = [self.d.get_atom_name(a) for a in self._get(w, "_NET_WM_WINDOW_TYPE") or []]
                    pid = self._get(w, "_NET_WM_PID")
                    states = [self.d.get_atom_name(a) for a in self._get(w, "_NET_WM_STATE") or []]
                    wanted = not ({"_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_DOCK"} & set(kinds)) and "_NET_WM_STATE_SKIP_TASKBAR" not in states
                    self.known[wid] = (pid[0] if pid else None, tuple(w.get_wm_class() or ()), wanted)
                if wid not in self.titles or self.turn % 3 == 0:
                    t = self._get(w, "_NET_WM_NAME") or w.get_wm_name() or b""
                    self.titles[wid] = t.decode("utf-8", "replace") if isinstance(t, bytes) else str(t)
                fresh[wid] = self.known[wid]
            except Exception:       # the window closed while we were asking
                continue
        self.known = fresh
        self.titles = {k: v for k, v in self.titles.items() if k in fresh}
        self.list, self.classes = {}, {}
        for wid, (pid, cls, wanted) in fresh.items():
            if pid and wanted:
                self.list.setdefault(pid, []).append(self.titles.get(wid, ""))
                self.classes.setdefault(pid, cls)


# ------------------------------------------------------------------------- grouping
def total(values):
    """Sum of what is known; None when nothing is."""
    known = [v for v in values if v is not None]
    return sum(known) if known else None


class Group:
    """A line on the Processes page: an app, or a background program with its helpers."""
    __slots__ = ("key", "kind", "name", "icon", "main", "procs", "titles", "cpu", "mem", "disk", "net", "gpu", "gpu_engine", "entry")

    def __init__(self, kind, main, name, icon="", titles=(), entry=None):
        self.kind, self.main, self.name, self.icon, self.titles, self.entry = kind, main, name, icon, list(titles), entry
        self.key = (kind == "app", main.pid, main.start)
        self.procs = []

    def add_up(self):
        self.procs.sort(key=lambda p: (p is not self.main, p.pid))
        self.cpu = sum(p.cpu for p in self.procs)
        self.mem = sum(p.mem for p in self.procs)
        self.disk = total(p.disk for p in self.procs)
        self.net = total(p.net for p in self.procs)
        self.gpu = total(p.gpu for p in self.procs)
        self.gpu_engine = max(self.procs, key=lambda p: p.gpu or 0).gpu_engine


def _ancestor(p, procs, test, stop=60):
    """The nearest of p and its parents that passes the test."""
    while p is not None and stop:
        if test(p):
            return p
        p = procs.get(p.ppid)
        stop -= 1
    return None


def group(procs, windows, index):
    """-> [Group], kinds 'app', 'background' and 'system'."""
    index.refresh()
    shown = {pid for pid in windows.list if pid in procs}
    if not windows.ok or windows.partial:       # Wayland: go by what was started from the menu, too
        shown |= {p.pid for p in procs.values() if p.uid == ME and (e := index.find(p)) and not e.hidden and scope_app(p.cgroup)
                 and scope_app(p.cgroup) in (e.id, e.id.lower()) and scope_app(getattr(procs.get(p.ppid), "cgroup", "")) != scope_app(p.cgroup)}
    scopes = {}                     # cgroup -> the app it was made for; others in there were only opened by that one
    for pid in shown:
        s = procs[pid].cgroup
        if app := scope_app(s):
            e = index.find(procs[pid], windows.classes.get(pid, ()))
            scopes.setdefault(s, {})[pid] = bool(e) and app.lower() == e.id.lower()
    scopes = {s: next((pid for pid in sorted(pids) if pids[pid]), min(pids) if len(pids) == 1 else None) for s, pids in scopes.items()}
    groups, owner = {}, {}

    def new(kind, main, name, **kw):
        g = groups[main.pid] = Group(kind, main, name, **kw)
        return g

    # Apps. A window whose parent process shows a window of the same program belongs to that one.
    for pid in sorted(shown):
        p = procs[pid]
        up = _ancestor(procs.get(p.ppid), procs, lambda q: q.pid in shown)
        if up is not None and up.exe and up.exe == p.exe:
            continue
        e = index.find(p, windows.classes.get(pid, ()))
        new("app", p, e.name if e else p.name, icon=e.icon if e else "", titles=windows.list.get(pid, ()), entry=e)
    entries = {id(g.entry): g for g in groups.values() if g.entry}
    for p in procs.values():
        up = _ancestor(p, procs, lambda q: q.pid in groups)
        if up is None and scopes.get(p.cgroup) and p.name not in SESSION:
            up = _ancestor(procs[scopes[p.cgroup]], procs, lambda q: q.pid in groups)       # started by the app, then let go
        if up is None and p.uid == ME and (app := scope_app(p.cgroup)):
            e = index.by_id.get(app) or index.by_class.get(app.lower())
            up = entries[id(e)].main if e and id(e) in entries else None
        if up is not None:
            owner[p.pid] = groups[up.pid]
    taken = set(owner)          # processes that belong to an app

    # Everything else: a program and its children of the same name share a line.
    kernel = procs.get(2)
    for p in procs.values():
        if p.pid in taken:
            continue
        if p.kernel and kernel is not None:
            main = kernel
        else:
            main, q = p, procs.get(p.ppid)
            while q is not None and q.pid not in taken and q.name == main.name and q.uid == main.uid and not q.kernel:
                main, q = q, procs.get(q.ppid)
        g = groups.get(main.pid)
        if g is None:
            system = main.uid != ME or main.kernel or main.name in SESSION or main.name.startswith(("gsd-", "gvfs", "systemd"))
            e = None if main.kernel or system else index.find(main)
            name = "Kernel threads" if main is kernel and kernel.pid == 2 else e.name if e else script_name(main)
            g = new("system" if system else "background", main, name, icon=e.icon if e else "", entry=e)
        owner[p.pid] = g
    for pid, g in owner.items():
        procs[pid].app = g
        g.procs.append(procs[pid])
    out = list(groups.values())
    for g in out:
        g.add_up()
    return out


def script_name(p):
    """'python3 /x/tool.py' is better known as tool.py."""
    if p.state == "Z":
        return f"{p.name} (ended)"          # only its entry is left, until its parent takes note
    if re.fullmatch(r"(python|perl|ruby|node|gjs|bash|sh)[\d.]*", p.name) and len(p.argv) > 1:
        for a in p.argv[1:]:
            if not a.startswith("-"):
                return f"{os.path.basename(a)} ({p.name})" if "/" in a or "." in a else p.name
            if a in ("-c", "-m"):
                break
    return p.name


def child_name(g, p, windows=None):
    """What to call one process inside an app."""
    kind = next((a[7:] for a in p.argv if a.startswith("--type=")), "")
    if p is g.main and len(g.titles) == 1 and g.titles[0]:
        return g.titles[0]
    return f"{p.name} ({kind})" if kind else script_name(p)
