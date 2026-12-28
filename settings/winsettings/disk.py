"""Where the space goes. No Qt in here; all of it is slow and belongs in the background."""
import os
import subprocess
import time

from .manager import M

HOME = os.path.expanduser("~")
CACHE = os.environ.get("XDG_CACHE_HOME") or HOME + "/.cache"
DATA = os.environ.get("XDG_DATA_HOME") or HOME + "/.local/share"
TRASH = DATA + "/Trash"
REAL = {"ext2", "ext3", "ext4", "btrfs", "xfs", "zfs", "f2fs", "ntfs", "ntfs3", "fuseblk", "vfat", "exfat", "bcachefs", "jfs", "reiserfs"}


def user_folder(name):
    try:
        with open(os.path.join(os.environ.get("XDG_CONFIG_HOME") or HOME + "/.config", "user-dirs.dirs"), encoding="utf-8") as f:
            for line in f:
                if line.startswith(f"XDG_{name}_DIR="):
                    path = line.split("=", 1)[1].strip().strip('"').replace("$HOME", HOME)
                    return "" if os.path.realpath(path) == os.path.realpath(HOME) else path
    except OSError:
        pass
    return os.path.join(HOME, {"DOWNLOAD": "Downloads", "PICTURES": "Pictures", "DOCUMENTS": "Documents", "MUSIC": "Music", "VIDEOS": "Videos", "DESKTOP": "Desktop"}[name])


def du(paths, more=()):
    """Bytes in use below these folders, on their own disk."""
    paths = [p for p in paths if p and os.path.isdir(p)]
    if not paths:
        return 0
    try:
        out = subprocess.run(["nice", "-n", "15", "du", "-sxB1", "-c", *more, "--"] + paths, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=180).stdout
        return int(out.strip().splitlines()[-1].split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0


def space(path="/"):
    s = os.statvfs(path)
    return s.f_blocks * s.f_frsize, (s.f_blocks - s.f_bfree) * s.f_frsize, s.f_bavail * s.f_frsize


def drives():
    """[(mount point, device, type, total, used, free)], the system's first."""
    out, seen = [], set()
    try:
        with open("/proc/self/mounts", encoding="utf-8") as f:
            lines = [x.split() for x in f]
    except OSError:
        lines = []
    for dev, where, kind, *_ in lines:
        where = where.replace("\\040", " ")
        if kind not in REAL or dev in seen or where.startswith(("/boot", "/snap", "/var/snap")):
            continue
        seen.add(dev)
        try:
            out.append((where, dev, kind, *space(where)))
        except OSError:
            pass
    return sorted(out, key=lambda d: (d[0] != "/", d[0]))


CATEGORIES = [      # key, icon, title, what it is, folders
    ("apps", "apps", "Installed apps", "Programs and their files", lambda: ["/opt", "/var/lib/snapd/snaps", "/var/lib/flatpak", DATA + "/flatpak", "/usr/local", HOME + "/Applications"]),
    ("system", "windows", "System & reserved", "Linux and what comes with it", lambda: ["/usr", "/boot", "/lib/modules"]),
    ("documents", "document", "Documents", "", lambda: [user_folder("DOCUMENTS")]),
    ("pictures", "picture", "Pictures", "", lambda: [user_folder("PICTURES")]),
    ("music", "music", "Music", "", lambda: [user_folder("MUSIC")]),
    ("videos", "video", "Videos", "", lambda: [user_folder("VIDEOS")]),
    ("downloads", "download", "Downloads", "", lambda: [user_folder("DOWNLOAD")]),
    ("desktop", "display", "Desktop", "", lambda: [user_folder("DESKTOP")]),
    ("temp", "delete", "Temporary files", "Caches, trash and leftovers", lambda: [CACHE, TRASH, *M.cache, "/var/crash"]),
]


def measure(key):
    where = next(c[4] for c in CATEGORIES if c[0] == key)()
    return du(where, ("--exclude=/usr/local",) if key == "system" else ())


# ------------------------------------------------------------------------- temporary files
def old_downloads(days=30):
    folder, limit = user_folder("DOWNLOAD"), time.time() - days * 86400
    out = []
    try:
        for e in os.scandir(folder):
            if e.is_file(follow_symlinks=False) and max(e.stat().st_mtime, e.stat().st_atime) < limit:
                out.append((e.path, e.stat().st_size))
    except OSError:
        pass
    return out


CLEAN = [       # key, title, text, chosen at first, folders
    ("trash", "Trash", "Files you have deleted. They cannot be restored after this.", False, [TRASH]),
    ("thumbnails", "Thumbnails", "Small pictures of your files. They are made again when needed.", True, [CACHE + "/thumbnails"]),
    ("packages", "Downloaded update packages", "Already installed; they are only kept for installing them again. Asks for the password.", M.name != "pacman", list(M.cache)),
    ("crash", "Error reports", "Reports of crashed programs that were kept for sending. Asks for the password.", True, ["/var/crash"]),
    ("downloads", "Downloads that have not been opened for 30 days", "These files are moved to the trash, so check that you do not need them.", False, None),
]


def clean_size(key):
    if key == "downloads":
        return sum(s for _, s in old_downloads())
    size = du(next(c[4] for c in CLEAN if c[0] == key))
    return size if size > 64 * 1024 else 0


def clean_thumbnails():
    """Removes the pictures only, never following a link out of the folder."""
    base = CACHE + "/thumbnails"
    if os.path.islink(base):
        return
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for f in files:
            try:
                os.remove(os.path.join(root, f))
            except OSError:
                pass
