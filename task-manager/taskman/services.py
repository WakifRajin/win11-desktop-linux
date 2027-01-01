"""systemd services of the system and of the user, over D-Bus. No Qt in here. Calls block; use them off the main thread."""
import json
import os
import re
import shlex
import subprocess

from gi.repository import Gio, GLib

NAME, PATH = "org.freedesktop.systemd1", "/org/freedesktop/systemd1"
MANAGER, SERVICE, PROPS = NAME + ".Manager", NAME + ".Service", "org.freedesktop.DBus.Properties"
RUNNING = ("active", "activating", "reloading", "deactivating")
# Stopping one of these ends the session, the network or the system's own housekeeping.
CRITICAL = ("dbus", "dbus-broker", "gdm", "gdm3", "sddm", "lightdm", "display-manager", "NetworkManager", "polkit", "wpa_supplicant", "udisks2", "accounts-daemon",
            "org.gnome.Shell@x11", "org.gnome.Shell@wayland", "pipewire", "pipewire-pulse", "wireplumber", "gnome-session-manager@ubuntu", "snapd", "ssh", "docker", "containerd")
STARTUP = {"enabled": "Automatic", "enabled-runtime": "Automatic", "disabled": "Manual", "static": "When needed", "indirect": "When needed", "generated": "Generated",
           "transient": "Temporary", "alias": "Alias", "masked": "Blocked", "masked-runtime": "Blocked", "linked": "Linked", "bad": "Broken"}


def unescape(name):
    return re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), name)


def description_in(path):
    """Description= of a unit file, for units that systemd has not loaded."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("Description="):
                    return line[12:].strip()
    except OSError:
        pass
    return ""


class ServiceError(Exception):
    has_log = False         # its log tells more


class Service:
    __slots__ = ("name", "scope", "description", "active", "sub", "pid", "startup", "path", "loaded")

    @property
    def key(self):
        return (self.scope, self.name)

    @property
    def title(self):
        """The name without the ending, and with - where systemd writes \\x2d."""
        return unescape(self.name.removesuffix(".service"))

    @property
    def running(self):
        return self.active in ("active", "activating", "reloading")

    @property
    def status(self):
        if self.active == "active":
            return "Running" if self.sub == "running" else "Finished" if self.sub == "exited" else "Active"
        return {"activating": "Starting", "deactivating": "Stopping", "reloading": "Reloading", "failed": "Failed"}.get(self.active, "Stopped")

    @property
    def critical(self):
        base = self.name.removesuffix(".service")
        return base in CRITICAL or base.startswith(("systemd-", "user@", "org.gnome.Shell", "gnome-session"))


class Manager:
    def __init__(self, scope):
        self.scope = scope          # "System" or "User"
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM if scope == "System" else Gio.BusType.SESSION, None)
        self.files, self.texts = {}, {}

    def call(self, method, args=None, path=PATH, interface=MANAGER, ask=False, timeout=10000):
        flags = Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION if ask else Gio.DBusCallFlags.NONE
        try:
            return self.bus.call_sync(NAME, path, interface, method, args, None, flags, timeout, None).unpack()
        except GLib.Error as e:
            raise ServiceError(friendly(e)) from None

    def list(self, files=True):
        """All services. files: also look again at what is installed, which takes longer."""
        if files or not self.files:
            found = self.call("ListUnitFilesByPatterns", GLib.Variant("(asas)", ([], ["*.service"])))[0]
            self.files = {p.rpartition("/")[2]: state for p, state in found}
            self.texts = {p.rpartition("/")[2]: description_in(p) for p, state in found if state not in ("alias", "masked")}
        out = {}
        for name, text, loaded, active, sub, _, path, *_ in self.call("ListUnitsByPatterns", GLib.Variant("(asas)", ([], ["*.service"])))[0]:
            if loaded == "not-found":
                continue
            s = out[name] = Service()
            s.name, s.scope, s.description, s.loaded, s.active, s.sub, s.path = name, self.scope, text, loaded, active, sub, path
            template = name.partition("@")[0] + "@.service" if "@" in name else ""
            s.startup = STARTUP.get(self.files.get(name) or self.files.get(template) or "", "")
            s.pid = self.pid(path) if active in RUNNING else 0
        for name, state in self.files.items():
            if name not in out and state != "alias" and not name.endswith("@.service"):
                s = out[name] = Service()
                s.name, s.scope, s.description, s.loaded, s.active, s.sub, s.path, s.pid = name, self.scope, self.texts.get(name, ""), "", "inactive", "dead", "", 0
                s.startup = STARTUP.get(state, state)
        return list(out.values())

    def pid(self, path):
        try:
            return self.call("Get", GLib.Variant("(ss)", (SERVICE, "MainPID")), path, PROPS)[0]
        except ServiceError:
            return 0

    def act(self, verb, name):
        """verb: Start, Stop or Restart. Waits for systemd to finish. The system asks for a password when it wants one."""
        loop_end = GLib.get_monotonic_time() + 90_000_000
        job = self.call(verb + "Unit", GLib.Variant("(ss)", (name, "replace")), ask=True, timeout=120000)[0]
        while GLib.get_monotonic_time() < loop_end:
            try:
                self.bus.call_sync(NAME, job, PROPS, "Get", GLib.Variant("(ss)", (NAME + ".Job", "State")), None, 0, 5000, None)
            except GLib.Error:
                break               # the job is gone, so it is done
            GLib.usleep(100_000)
        unit = self.call("LoadUnit", GLib.Variant("(s)", (name,)))[0]
        state = self.call("Get", GLib.Variant("(ss)", (NAME + ".Unit", "ActiveState")), unit, PROPS)[0]
        if verb != "Stop" and state == "failed":
            e = ServiceError("The service ended with an error. Its log may tell why.")
            e.has_log = True
            raise e
        return state

    def details(self, name):
        """What Properties shows: a dict with everything that is known."""
        path = self.call("LoadUnit", GLib.Variant("(s)", (name,)))[0]
        unit = self.call("GetAll", GLib.Variant("(s)", (NAME + ".Unit",)), path, PROPS)[0]
        service = self.call("GetAll", GLib.Variant("(s)", (SERVICE,)), path, PROPS)[0]

        def number(key):
            v = service.get(key)
            return v if v is not None and v < 1 << 63 else None       # the largest number stands for "not measured"
        s = Service()
        s.name, s.scope, s.active, s.sub = name, self.scope, unit.get("ActiveState", ""), unit.get("SubState", "")
        command = next(iter(service.get("ExecStart") or []), None)
        return {"description": unit.get("Description", ""), "status": s.status, "running": s.running, "file": unit.get("FragmentPath", ""),
                "startup": STARTUP.get(unit.get("UnitFileState", ""), ""), "command": shlex.join(command[1] or [command[0]]) if command else "",
                "since": (unit.get("ActiveEnterTimestamp" if s.running else "InactiveEnterTimestamp") or 0) / 1e6,
                "pid": service.get("MainPID", 0) if s.running else 0, "account": service.get("User") or ("System" if self.scope == "System" else "You"),
                "memory": number("MemoryCurrent") if s.running else None, "result": service.get("Result", "success"), "code": service.get("ExecMainStatus", 0)}


def friendly(e):
    name, text = Gio.dbus_error_get_remote_error(e) or "", e.message.partition(": ")[2] or e.message
    text = text.partition("GDBus.Error:")[2].partition(": ")[2] or text
    if "InteractiveAuthorizationRequired" in name or "AccessDenied" in name or "NotAuthorized" in name:
        return "Access is denied. An administrator has to allow this."
    if "Masked" in name:
        return "This service is blocked (masked), so it cannot be started."
    return text


LINES = 200
COLOURS = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def log_entries(text):
    """Lines of `journalctl -o json` -> [(seconds, priority, message)]"""
    out = []
    for line in text.splitlines():
        try:
            d = json.loads(line)
            when, level, said = int(d["__REALTIME_TIMESTAMP"]) / 1e6, int(d.get("PRIORITY") or 6), d.get("MESSAGE")
        except (ValueError, KeyError, TypeError):
            continue
        if isinstance(said, list):          # not plain text
            said = bytes(x for x in said if isinstance(x, int) and 0 <= x < 256).decode("utf-8", "replace") if all(isinstance(x, int) for x in said) else " ".join(map(str, said))
        said = COLOURS.sub("", "(a very long message)" if said is None else str(said))
        out.append((when, level, "".join(c if c.isprintable() or c in "\n\t" else " " for c in said).strip()[:4000]))
    return out


def log(scope, name, run=subprocess.run):
    """-> ([(seconds, priority, message)], why there is nothing or not everything)"""
    words = ["journalctl", "--unit" if scope == "System" else "--user-unit", name, "-n", str(LINES), "-o", "json", "--no-pager", "--output-fields=MESSAGE,PRIORITY"]
    try:
        r = run(words, capture_output=True, text=True, errors="replace", timeout=20, env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        return [], "This system keeps no log of its services."
    except (OSError, subprocess.SubprocessError):
        return [], "The log could not be read."
    found = log_entries(r.stdout)
    if found:
        return found, ""
    if "not seeing messages" in r.stderr or "insufficient permissions" in r.stderr:
        return [], "Only administrators can read this log."
    return [], "The log could not be read." if r.returncode and r.stderr.strip() and "No entries" not in r.stderr else "This service has written nothing to its log."


_managers = {}


def manager(scope):
    if scope not in _managers:
        try:
            _managers[scope] = Manager(scope)
        except GLib.Error as e:
            raise ServiceError(friendly(e)) from None
    return _managers[scope]


def all_services(files=True):
    """-> ([Service], [problems])"""
    out, problems = [], []
    for scope in ("System", "User"):
        try:
            out += manager(scope).list(files)
        except ServiceError as e:
            problems.append(f"{scope} services: {e}")
    return out, problems
