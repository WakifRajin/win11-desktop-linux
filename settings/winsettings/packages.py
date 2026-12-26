"""Programs on this computer: what is installed, how large it is, how to remove it. No Qt in here.

parse_entry, split_command and program_of are those of Task Manager.
"""
import locale
import os
import re
import shlex
import subprocess

from gi.repository import Gio, GLib

# Removing one of these would take the desktop or this program with it.
VITAL = re.compile(r"^(gnome-shell|gnome-session.*|gdm3|ubuntu-session|ubuntu-desktop(-minimal)?|ubuntu-minimal|ubuntu-standard|mutter.*|libmutter.*|xorg|"
                   r"xserver-xorg.*|systemd|systemd-sysv|network-manager|gnome-control-center|gnome-settings-daemon|apt|dpkg|snapd|python3|python3-minimal|"
                   r"python3-gi|python3-pyqt5|sudo|pkexec|polkitd|pipewire|wireplumber|linux-(image|generic|headers).*|grub.*|win11-desktop|bash|coreutils|init|"
                   r"libc6|login|passwd|dbus.*|accountsservice|nautilus)$")


def languages():
    lang = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").split(".")[0].split("@")[0]
    return [x for x in (lang, lang.split("_")[0]) if x]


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


class App:
    """source: deb, snap, flatpak or file (an entry without a package)."""
    __slots__ = ("id", "name", "icon", "path", "source", "package", "size", "version", "publisher", "date", "entry")


def output(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=30, env={**os.environ, "LC_ALL": "C.UTF-8"}).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def installed():
    """All programs with an entry in the Start menu. Slow; call it in the background."""
    apps, debs = [], {}
    for info in Gio.AppInfo.get_all():
        path = info.get_filename() if hasattr(info, "get_filename") else None
        if not path or not info.should_show():
            continue
        a = App()
        a.id, a.name, a.path = info.get_id(), info.get_display_name(), os.path.realpath(path)
        a.entry = path
        icon = info.get_icon()
        a.icon = icon.to_string() if icon else ""
        a.size, a.version, a.publisher, a.package = 0, "", "", ""
        try:
            a.date = os.stat(a.path).st_ctime
        except OSError:
            a.date = 0
        a.source = "file"
        if path.startswith("/var/lib/snapd/"):
            a.source, a.package = "snap", (info.get_string("X-SnapInstanceName") or os.path.basename(path).split("_")[0])
        elif "/flatpak/" in path:
            a.source, a.package = "flatpak", (info.get_string("X-Flatpak") or a.id[:-8])
        elif not path.startswith(GLib.get_user_data_dir()):
            debs.setdefault(a.path, []).append(a)
        apps.append(a)
    if debs:
        owners = {}
        for line in output(["dpkg", "-S"] + list(debs)).splitlines():
            names, _, file = line.partition(": ")
            owners[file] = names.split(",")[0].strip()
        for path, group in debs.items():
            for a in group:
                if path in owners:
                    a.source, a.package = "deb", owners[path]
        names = sorted({a.package for a in apps if a.source == "deb"})
        facts = {}
        if names:
            for line in output(["dpkg-query", "-W", "-f=${binary:Package}\t${Package}\t${Installed-Size}\t${Version}\t${Maintainer}\n"] + names).splitlines():
                full, short, size, version, maker = line.split("\t")
                facts[full] = facts[short] = (int(size or 0) * 1024, version, re.sub(r"\s*<.*", "", maker))
        for a in apps:
            if a.source == "deb" and a.package in facts:
                a.size, a.version, a.publisher = facts[a.package]
                try:
                    a.date = next(os.stat(f"/var/lib/dpkg/info/{n}.list").st_mtime for n in (a.package, a.package + ":amd64", a.package.split(":")[0])
                                  if os.path.exists(f"/var/lib/dpkg/info/{n}.list"))
                except StopIteration:
                    pass
    if any(a.source == "snap" for a in apps):
        info = {}
        for line in output(["snap", "list"]).splitlines()[1:]:
            w = line.split()
            if len(w) >= 5:
                info[w[0]] = (w[1], w[2], w[4].strip("*✓"))
        for a in apps:
            if a.source == "snap" and a.package in info:
                a.version, rev, a.publisher = info[a.package]
                try:
                    a.size = os.stat(f"/var/lib/snapd/snaps/{a.package}_{rev}.snap").st_size
                except OSError:
                    pass
    if any(a.source == "flatpak" for a in apps):
        for line in output(["flatpak", "list", "--app", "--columns=application,version,size,origin"]).splitlines():
            w = line.split("\t")
            for a in apps:
                if a.source == "flatpak" and w and a.package == w[0] and len(w) >= 4:
                    a.version, a.publisher = w[1], w[3]
                    m = re.match(r"([\d.,]+)\s*(\w+)", w[2])
                    if m:
                        a.size = int(float(m.group(1).replace(",", ".")) * {"kB": 1e3, "MB": 1e6, "GB": 1e9}.get(m.group(2), 1))
    return sorted(apps, key=lambda a: locale.strxfrm(a.name.casefold()))


def removal(text):
    """Package names that `apt-get -s remove` would take away."""
    return re.findall(r"^(?:Remv|Purg) (\S+)", text, re.M)


def vital(names):
    return [n for n in names if VITAL.match(n.split(":")[0])]


def remove_command(app):
    """(command, needs admin)"""
    if app.source == "deb":
        return ["apt-get", "remove", "-y", app.package], True
    if app.source == "snap":
        return ["snap", "remove", app.package], False          # snapd asks for the password itself
    if app.source == "flatpak":
        return ["flatpak", "uninstall", "-y", "--noninteractive", app.package], False
    return None, False


# ----------------------------------------------------------------------- default programs
TYPES = [
    ("globe", "Web browser", "Opens links and web pages", ("x-scheme-handler/https", "x-scheme-handler/http", "text/html", "application/xhtml+xml")),
    ("mail", "Email", "Opens email addresses", ("x-scheme-handler/mailto",)),
    ("music", "Music player", "MP3, FLAC, OGG, WAV", ("audio/mpeg", "audio/flac", "audio/ogg", "audio/x-vorbis+ogg", "audio/x-wav", "audio/mp4", "audio/aac")),
    ("video", "Video player", "MP4, MKV, WebM, AVI", ("video/mp4", "video/x-matroska", "video/webm", "video/x-msvideo", "video/quicktime", "video/mpeg")),
    ("picture", "Photo viewer", "JPEG, PNG, GIF, WebP", ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "image/tiff")),
    ("folder", "File manager", "Opens folders", ("inode/directory",)),
    ("document", "Text editor", "TXT and other plain text", ("text/plain",)),
    ("defaults", "PDF reader", "PDF documents", ("application/pdf",)),
    ("calendar", "Calendar", "Calendar files", ("text/calendar",)),
    ("folder", "Archives", "ZIP, 7z, TAR", ("application/zip", "application/x-7z-compressed", "application/x-compressed-tar", "application/x-tar")),
]


def handlers(types):
    """(programs that open the first type, the present default)"""
    now = Gio.AppInfo.get_default_for_type(types[0], False)
    apps = [a for a in Gio.AppInfo.get_all_for_type(types[0]) if a.should_show() or (now and a.equal(now))]
    if now and not any(a.equal(now) for a in apps):
        apps.insert(0, now)
    return apps, now


def set_handler(app, types):
    good = app.get_supported_types() or []
    for t in types:
        if t == types[0] or t in good:
            app.set_as_default_for_type(t)


def all_types():
    """Every file type that a program here opens: (type, description, extensions)."""
    out = set()
    for a in Gio.AppInfo.get_all():
        out.update(a.get_supported_types() or [])
    glob = {}
    for line in _lines("/usr/share/mime/globs2"):
        part = line.strip().split(":")
        if len(part) >= 3 and part[2].startswith("*."):
            glob.setdefault(part[1], []).append(part[2][1:])
    return sorted(((t, Gio.content_type_get_description(t), glob.get(t, [])[:3]) for t in out if t in glob or t.startswith("x-scheme-handler/")),
                  key=lambda x: ((x[2] or [x[0]])[0]))


def _lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [x for x in f if not x.startswith("#")]
    except OSError:
        return []
