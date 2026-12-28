"""The package manager of this system: apt, dnf, zypper or pacman. What each of them says is understood in here. No Qt.

Nothing in here changes the system: commands that do are only returned, for the caller to run after asking.
"""
import glob
import gzip
import os
import re
import shutil
import subprocess
import time


def output(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=30, errors="replace", env={**os.environ, "LC_ALL": "C.UTF-8"}).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def errors(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=30, errors="replace", env={**os.environ, "LC_ALL": "C.UTF-8"}).stderr
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _read(path):
    try:
        with (gzip.open(path, "rt", errors="replace") if path.endswith("gz") else open(path, encoding="utf-8", errors="replace")) as f:
            return f.read()
    except OSError:
        return ""


def newest(paths):
    """When the newest of these files or folders was changed, or None."""
    times = []
    for p in paths:
        try:
            times.append(os.stat(p).st_mtime)
        except OSError:
            pass
    return max(times, default=None)


class Manager:
    """A system without any that is known, such as one that updates itself as a whole."""
    name = ""
    cache = ()                  # folders with downloaded packages
    clean = None                # the command that empties them
    upgrade = ""                # what to type in a terminal
    updaters = (["gnome-software", "--mode=updates"], ["plasma-discover", "--mode", "update"])
    refresh = ["pkcon", "refresh", "--plain", "--noninteractive"]     # fetches the lists for everyone

    def stamp(self):
        """When the lists of updates were last fetched."""
        return None

    def check(self, refresh):
        """The command that lists the updates, or None."""
        return None

    def updates(self, text):
        """What it said: [(name, old, new, whether it is about security)]"""
        return []

    def restart_needed(self):
        return os.path.exists("/var/run/reboot-required")

    def history(self):
        """[(time, what happened, [(package, version)])], newest first."""
        return []

    def owners(self, paths):
        """{path: package}"""
        return {}

    def facts(self, names):
        """{package: (size, version, publisher, date or None)}"""
        return {}

    def goes_with(self, package):
        """All the packages that removing this one would take away. Empty when it cannot be removed. Slow."""
        return []

    def remove(self, package):
        """The command, for an administrator."""
        return None


class Apt(Manager):
    name = "apt"
    cache, clean, upgrade = ("/var/cache/apt/archives",), ["apt-get", "clean"], "sudo apt upgrade"
    updaters = (["update-manager"], ["mintupdate"], *Manager.updaters)

    def stamp(self):
        for p in ("/var/lib/apt/periodic/update-success-stamp", "/var/lib/apt/periodic/update-stamp", "/var/cache/apt/pkgcache.bin"):
            if os.path.exists(p):
                return newest([p])
        return None

    def check(self, refresh):
        return ["apt-get", "-s", "-o", "Debug::NoLocking=true", "dist-upgrade"]

    def updates(self, text):
        out = []
        for line in text.splitlines():
            m = re.match(r"Inst (\S+) (?:\[(\S+)\] )?\((\S+) (.*?)(?: \[\w+\])?\)", line)
            if m:
                out.append((m.group(1), m.group(2) or "", m.group(3), "-security" in m.group(4)))
        return out

    def history(self):
        log = "/var/log/apt/history.log"
        out = []
        for block in (_read(log + ".1.gz") + "\n\n" + _read(log)).split("\n\n"):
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
                    names.append((item[0], item[1].split(", ")[-1]))
                if names:
                    out.append((time.mktime(time.strptime(" ".join(start.groups()), "%Y-%m-%d %H:%M:%S")), said, names))
        return out[::-1]

    def owners(self, paths):
        out = {}
        for line in output(["dpkg", "-S", *paths]).splitlines():
            names, _, file = line.partition(": ")
            out[file] = names.split(",")[0].strip()
        return out

    def facts(self, names):
        out = {}
        for line in output(["dpkg-query", "-W", "-f=${binary:Package}\t${Package}\t${Installed-Size}\t${Version}\t${Maintainer}\n", *names]).splitlines():
            full, short, size, version, maker = line.split("\t")
            date = next((newest([p]) for p in (f"/var/lib/dpkg/info/{n}.list" for n in (full, short + ":amd64", short)) if os.path.exists(p)), None)
            out[full] = out[short] = (int(size or 0) * 1024, version, re.sub(r"\s*<.*", "", maker), date)
        return out

    def goes_with(self, package):
        """Package names that `apt-get -s remove` would take away."""
        return self.removal(output(["apt-get", "-s", "remove", package]))

    @staticmethod
    def removal(text):
        return re.findall(r"^(?:Remv|Purg) (\S+)", text, re.M)

    def remove(self, package):
        return ["apt-get", "remove", "-y", package]


class Pacman(Manager):
    name = "pacman"
    cache, upgrade = ("/var/cache/pacman/pkg",), "sudo pacman -Syu"
    clean = ["find", "/var/cache/pacman/pkg", "-xdev", "-type", "f", "-name", "*.pkg.tar*", "-delete"]
    refresh = None              # fetching the lists without updating is what breaks an Arch system
    DB = "/var/lib/pacman"

    @property
    def updaters(self):
        more = Manager.updaters if shutil.which("pkcon") else ()        # only then they know about pacman's packages
        return (["pamac-manager", "--updates"], ["octopi"], *more)

    def stamp(self):
        return newest(glob.glob(self.DB + "/sync/*.db") + glob.glob(f"/tmp/checkup-db-{os.getuid()}/sync/*.db"))

    def check(self, refresh):
        # The first one has lists of its own, so that it can fetch them at any time.
        return ["checkupdates", "--nocolor"] if shutil.which("checkupdates") else ["pacman", "-Qu"]

    def updates(self, text):
        found = re.findall(r"^(\S+) (\S+) -> (\S+)(.*)$", text, re.M)
        return [(name, old, new, False) for name, old, new, more in found if "[ignored]" not in more]

    def restart_needed(self):
        """The modules of the running kernel are gone after an update of it."""
        return bool(glob.glob("/usr/lib/modules/*/vmlinuz")) and not os.path.isdir("/usr/lib/modules/" + os.uname().release)

    def history(self):
        return self.log(_read("/var/log/pacman.log"))

    @staticmethod
    def log(text):
        out, now = [], None
        for line in text.splitlines():
            m = re.match(r"\[(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)\S*\] \[ALPM\] (.*)", line)
            if not m:
                continue
            what = m.group(3)
            if what == "transaction started":
                now = {}
                when = time.mktime(time.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M"))
            elif what.startswith("transaction ") and now:
                out += [(when, said, names) for said, names in now.items()]
                now = None
            elif now is not None:
                m = re.match(r"(installed|upgraded|downgraded|removed) (\S+) \((?:.* -> )?(.*)\)", what)
                if m:
                    said = {"upgraded": "Updated", "downgraded": "Updated", "installed": "Installed", "removed": "Removed"}[m.group(1)]
                    now.setdefault(said, []).append((m.group(2), m.group(3)))
        return out[::-1]

    def owners(self, paths):
        return dict(re.findall(r"^(.*) is owned by (\S+) \S+$", output(["pacman", "-Qo", *paths]), re.M))

    def facts(self, names):
        out, names = {}, set(names)
        for folder in glob.glob(glob.escape(self.DB) + "/local/*-*-*"):
            name = os.path.basename(folder).rsplit("-", 2)[0]
            if name in names:
                said = dict(re.findall(r"^%(\w+)%\n(.*)$", _read(folder + "/desc"), re.M))
                out[name] = (int(said.get("SIZE", 0)), said.get("VERSION", ""), "", int(said.get("INSTALLDATE", 0)) or None)
        return out

    def goes_with(self, package):
        return output(["pacman", "-Rc", "--print", "--print-format", "%n", package]).split()

    def remove(self, package):
        return ["pacman", "-Rc", "--noconfirm", package]


class Rpm(Manager):
    def history(self):
        """rpm keeps the day of each package that is there now; those of one go belong together."""
        return self.days(output(["rpm", "-qa", "--qf", r"%{INSTALLTIME}\t%{NAME}\t%{VERSION}\n"]))

    @staticmethod
    def days(text):
        out = []
        for when, name, version in sorted((int(w[0]), w[1], w[2]) for w in (x.split("\t") for x in text.splitlines()) if len(w) == 3 and w[0].isdigit()):
            if name == "gpg-pubkey":
                continue
            if out and when - out[-1][3] < 600:
                out[-1][2].append((name, version))
                out[-1][3] = when
            else:
                out.append([when, "Updated", [(name, version)], when])
        return [tuple(x[:3]) for x in reversed(out)]

    def owners(self, paths):
        out, wanted = {}, set(paths)
        for line in output(["rpm", "-qf", "--qf", r"%{NAME}\t[%{FILENAMES}|]\n", *paths]).splitlines():
            name, tab, files = line.partition("\t")
            if tab:
                out.update((f, name) for f in wanted.intersection(files.split("|")))
        return out

    def facts(self, names):
        out = {}
        for line in output(["rpm", "-q", "--qf", r"%{NAME}\t%{SIZE}\t%{VERSION}\t%{VENDOR}\t%{INSTALLTIME}\n", *names]).splitlines():
            w = line.split("\t")
            if len(w) == 5:
                out[w[0]] = (int(w[1]) if w[1].isdigit() else 0, w[2], "" if w[3] == "(none)" else w[3], int(w[4]) if w[4].isdigit() else None)
        return out

    def goes_with(self, package):
        """rpm names what still needs it; that is asked again with those too, until nothing is left that does."""
        if not output(["rpm", "-q", package]).startswith(package):
            return []
        gone = [package]
        for _ in range(40):
            more = [n for n in self.needed_by(errors(["rpm", "-e", "--test", *gone])) if n not in gone]
            if not more:
                return gone
            gone += more
        return []

    @staticmethod
    def needed_by(text):
        return list(dict.fromkeys(n.rsplit("-", 2)[0] for n in re.findall(r"is needed by \(installed\) (\S+)", text)))


class Dnf(Rpm):
    name = "dnf"
    cache, clean, upgrade = ("/var/cache/libdnf5", "/var/cache/dnf"), ["dnf", "clean", "all"], "sudo dnf upgrade"
    refresh = None              # the check below fetches them itself

    def stamp(self):
        home = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
        return newest([*glob.glob("/var/cache/libdnf5/*/repodata"), *glob.glob("/var/cache/dnf/*/repodata"), *glob.glob(glob.escape(home) + "/libdnf5/*/repodata")])

    def check(self, refresh):
        return ["dnf", "-q", *(["--refresh"] if refresh else []), "check-update"]

    def updates(self, text):
        out = []
        for line in text.splitlines():
            if line.startswith("Obsoleting"):
                break
            m = re.fullmatch(r"(\S+)\.(?:noarch|x86_64|i686|aarch64|ppc64le|s390x|riscv64)\s+(\S+)\s+(\S+)\s*", line)
            if m:
                out.append((m.group(1), "", m.group(2), False))
        return out

    def remove(self, package):
        return ["dnf", "remove", "-y", "--no-autoremove", package]


class Zypper(Rpm):
    name = "zypper"
    cache, clean = ("/var/cache/zypp/packages",), ["zypper", "--non-interactive", "clean"]

    @property
    def upgrade(self):
        return "sudo zypper dup" if "tumbleweed" in _read("/etc/os-release") else "sudo zypper update"

    def stamp(self):
        return newest(glob.glob("/var/cache/zypp/raw/*"))

    def check(self, refresh):
        return ["zypper", "--non-interactive", "--no-refresh", "list-updates"]

    def updates(self, text):
        rows = [[c.strip() for c in line.split("|")] for line in text.splitlines()]
        return [(r[2], r[3], r[4], False) for r in rows if len(r) == 6 and r[0] == "v"]

    def remove(self, package):
        return ["zypper", "--non-interactive", "remove", package]


def find():
    """By the list of what is installed: other tools may be there too, to build packages for other systems."""
    if os.path.exists("/run/ostree-booted"):
        return Manager()
    for kind, tool, base in ((Apt, "apt-get", "/var/lib/dpkg/status"), (Pacman, "pacman", "/var/lib/pacman/local"),
                             (Zypper, "zypper", "/etc/zypp"), (Dnf, "dnf", "/etc/dnf")):
        if shutil.which(tool) and os.path.exists(base):
            return kind()
    return Manager()


M = find()
