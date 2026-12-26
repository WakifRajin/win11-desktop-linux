"""Persistent preferences."""
import json
import os

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "win11-task-manager")
CONFIG = os.path.join(CONFIG_DIR, "settings.json")

DEFAULTS = {
    "theme": "system", "start": "processes", "speed": "normal", "topmost": False,
    "nav_open": False, "geometry": None, "maximized": False,
    "by_type": True, "closed": [], "columns": {}, "sort": {}, "details_columns": None,
    "cores": False, "perf_item": "cpu", "startup_all": False, "runs": [],
}
SPEEDS = {"high": 500, "normal": 1000, "low": 4000, "paused": 0}


class Settings(QObject):
    changed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._d = dict(DEFAULTS)
        self._timer = None

    def load(self):
        try:
            with open(CONFIG, encoding="utf-8") as f:
                data = json.load(f)
            # A value of the wrong kind in a damaged file is ignored.
            self._d.update({k: v for k, v in data.items() if k in DEFAULTS and (DEFAULTS[k] is None or isinstance(v, type(DEFAULTS[k])))})
        except (OSError, ValueError, AttributeError):
            pass

    def __getitem__(self, key):
        return self._d[key]

    def __setitem__(self, key, value):
        self._d[key] = value
        self.save_later()
        self.changed.emit(key)

    def put_quiet(self, key, value):
        self._d[key] = value
        self.save_later()

    def save_later(self):
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self.save)
        self._timer.start(400)

    def save(self):
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            tmp = CONFIG + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._d, f, indent=1)
            os.replace(tmp, CONFIG)
        except OSError:
            pass


S = Settings()
