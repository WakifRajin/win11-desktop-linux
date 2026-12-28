"""Updates of the system's packages and snaps. Nothing is installed from here; that is the work of the system's updater."""
import time

from PyQt5.QtCore import QObject, pyqtSignal

from . import system
from .manager import M


class Update:
    def __init__(self, name, old, new, source, security=False):
        self.name, self.old, self.new, self.source, self.security = name, old, new, source, security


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
        return M.stamp()

    @staticmethod
    def can_look():
        """Some systems are updated as a whole, by themselves."""
        return bool(M.name) or system.has("snap")

    def when(self):
        if self.busy:
            return "Checking for updates"
        if self.restart_needed():
            return "Restart required"
        if self.known and self.list:
            return f"{len(self.list)} update{'s' * (len(self.list) != 1)} available"
        if not self.can_look():
            return "Your system updates itself"
        return "Last checked: " + ago(self.stamp()).split(",")[0].lower()

    @staticmethod
    def restart_needed():
        return M.restart_needed()

    def look(self, refresh=False):
        """refresh: fetch the lists from the internet first."""
        if self.busy:
            return
        self.busy, self.error, self.found, self.left = True, "", [], 2
        self.changed.emit()
        self.refresh = refresh
        if refresh and M.refresh and system.has("pkcon"):
            system.run(M.refresh, self._fetched, write=True)
        else:
            self._fetched("", None)

    def _fetched(self, _, error):
        if error:
            self.error = "The lists of available updates could not be fetched. Check your internet connection."
        check = M.check(self.refresh)
        if check:       # some say with an exit code that there are updates, so that is no trouble
            system.run(check, lambda t, e: self._part([Update(n, old, new, "System", safe) for n, old, new, safe in M.updates(t)]))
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


history = M.history


U = Updates()
