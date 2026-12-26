"""Updates of the system's packages and snaps. Nothing is installed from here; that is the work of the system's updater."""
import gzip
import os
import re
import time

from PyQt5.QtCore import QObject, pyqtSignal

from . import system

STAMPS = ("/var/lib/apt/periodic/update-success-stamp", "/var/lib/apt/periodic/update-stamp", "/var/cache/apt/pkgcache.bin")
HISTORY = "/var/log/apt/history.log"


class Update:
    def __init__(self, name, old, new, source, security=False):
        self.name, self.old, self.new, self.source, self.security = name, old, new, source, security


def parse_apt(text):
    out = []
    for line in text.splitlines():
        m = re.match(r"Inst (\S+) (?:\[(\S+)\] )?\((\S+) (.*?)(?: \[\w+\])?\)", line)
        if m:
            out.append(Update(m.group(1), m.group(2) or "", m.group(3), "System", "-security" in m.group(4)))
    return out


def parse_snaps(text):
    out = []
    for line in text.splitlines()[1:]:
        w = line.split()
        if len(w) >= 3:
            out.append(Update(w[0], "", w[1], "Snap"))
    return out


def ago(stamp):
    if not stamp:
        return "never"
    d = time.localtime(stamp)
    clock = time.strftime("%H:%M" if system.G(system.INTERFACE).get("clock-format") == "24h" else "%-I:%M %p", d)
    days = (time.mktime(time.localtime()[:3] + (0,) * 6) - time.mktime(d[:3] + (0,) * 6)) / 86400
    if days <= 0:
        return "Today, " + clock
    if days < 1.5:
        return "Yesterday, " + clock
    return time.strftime("%B %-d, %Y, ", d) + clock


class Updates(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.list, self.busy, self.known, self.error = [], False, False, ""

    def stamp(self):
        for p in STAMPS:
            try:
                return os.stat(p).st_mtime
            except OSError:
                pass
        return None

    def when(self):
        if self.busy:
            return "Checking for updates"
        if self.restart_needed():
            return "Restart required"
        if self.known and self.list:
            return f"{len(self.list)} update{'s' * (len(self.list) != 1)} available"
        return "Last checked: " + ago(self.stamp()).split(",")[0].lower()

    @staticmethod
    def restart_needed():
        return os.path.exists("/var/run/reboot-required")

    def look(self, refresh=False):
        """refresh: fetch the lists from the internet first."""
        if self.busy:
            return
        self.busy, self.error, self.found, self.left = True, "", [], 2
        self.changed.emit()
        if refresh and system.has("pkcon"):
            system.run(["pkcon", "refresh", "--plain", "--noninteractive"], self._fetched, write=True)
        else:
            self._fetched("", None)

    def _fetched(self, _, error):
        if error:
            self.error = "The lists of available updates could not be fetched. Check your internet connection."
        if system.has("apt-get"):
            system.run(["apt-get", "-s", "-o", "Debug::NoLocking=true", "dist-upgrade"], lambda t, e: self._part(parse_apt(t)))
        else:
            self._part([])
        if system.has("snap"):
            system.run(["snap", "refresh", "--list"], lambda t, e: self._part(parse_snaps(t)))
        else:
            self._part([])

    def _part(self, found):
        self.found += found
        self.left -= 1
        if not self.left:
            self.list = sorted(self.found, key=lambda u: (not u.security, u.source, u.name))
            self.busy, self.known = False, True
            self.changed.emit()


def history():
    """[(time text, what happened, [packages])], newest first."""
    text = ""
    for path in (HISTORY + ".1.gz", HISTORY):
        try:
            with (gzip.open(path, "rt", errors="replace") if path.endswith("gz") else open(path, encoding="utf-8", errors="replace")) as f:
                text += f.read() + "\n\n"
        except OSError:
            pass
    out = []
    for block in text.split("\n\n"):
        start = re.search(r"^Start-Date: (\S+)\s+(\S+)", block, re.M)
        if not start:
            continue
        for word, said in (("Upgrade", "Updated"), ("Install", "Installed"), ("Remove", "Removed"), ("Purge", "Removed")):
            m = re.search(rf"^{word}: (.*)$", block, re.M)
            if not m:
                continue
            names = []
            for item in re.findall(r"([^\s,(]+):\w+ \(([^)]*)\)", m.group(1)):
                if "automatic" in item[1]:
                    continue
                version = item[1].split(", ")
                names.append((item[0], version[-1]))
            if names:
                out.append((time.mktime(time.strptime(" ".join(start.groups()), "%Y-%m-%d %H:%M:%S")), said, names))
    return out[::-1]


U = Updates()
