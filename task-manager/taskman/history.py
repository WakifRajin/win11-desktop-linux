"""Resource use per app over time, for the App history page.

Counted while Task Manager runs. For a program that was already running, its processor time and disk use since it
started are known to Linux and are added once. Programs that came and went while Task Manager was closed are missed,
and so is network traffic from before Task Manager opened.
"""
import json
import os
import time

from .procfs import ME, TICK, boot_id

DIR = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "win11-task-manager")
FIELDS = ("cpu", "read", "write", "down", "up")


class History:
    SAVE_EVERY = 60

    def __init__(self, path=None):
        self.path = path or os.path.join(DIR, "history.json")
        self.boot = boot_id()
        self.saved = time.monotonic()
        self.clear()
        self._load()

    def clear(self):
        """Forget everything. What runs now counts from now."""
        self.since = time.time()
        self.apps = {}              # name -> {"icon":, "cpu": seconds, "read": bytes, ...}
        self.seen = {k: self.seen[k] for k in self.seen} if hasattr(self, "seen") else {}

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            apps = {str(k): {"icon": str(v.get("icon", "")), **{x: float(v.get(x, 0)) for x in FIELDS}} for k, v in d["apps"].items()}
            self.since, self.apps = float(d["since"]), apps
            if d.get("boot") == self.boot:      # process numbers mean nothing after a restart
                self.seen = {k: tuple(v) for k, v in d["seen"].items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def add(self, procs, traffic):
        """traffic: {pid: (sent, received)} since the last call."""
        seen = {}
        for p in procs.values():
            if p.uid != ME or p.app is None or p.kernel or p.state == "Z":
                continue
            key = f"{p.pid}:{p.start}"
            old = self.seen.get(key, (0, 0, 0))
            now = (p.ticks, old[1] if p.read_total is None else p.read_total, old[2] if p.write_total is None else p.write_total)
            seen[key] = now
            net = traffic.get(p.pid)
            if now == old and not net:
                continue
            a = self.apps.get(p.app.name)
            if a is None:
                a = self.apps[p.app.name] = {"icon": p.app.icon, **dict.fromkeys(FIELDS, 0.0)}
            a["icon"] = a["icon"] or p.app.icon
            a["cpu"] += max(0, now[0] - old[0]) / TICK
            a["read"] += max(0, now[1] - old[1] - p.child_read)        # children that ended were counted while they ran
            a["write"] += max(0, now[2] - old[2] - p.child_write)
            if net:
                a["up"] += net[0]
                a["down"] += net[1]
        self.seen = seen
        if time.monotonic() - self.saved > self.SAVE_EVERY:
            self.save()

    def save(self):
        self.saved = time.monotonic()
        try:
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"since": self.since, "boot": self.boot, "apps": self.apps, "seen": self.seen}, f)
            os.replace(tmp, self.path)
        except OSError:
            pass
