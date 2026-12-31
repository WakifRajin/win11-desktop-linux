"""What Settings remembers about itself."""
import json
import os

FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "win11-settings", "settings.json")
KINDS = {"size": list, "maximized": bool, "pictures": list, "colours": list, "accents": list}


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if isinstance(v, KINDS.get(k, ()))}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def save(**changes):
    data = {**load(), **changes}
    try:
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        with open(FILE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(FILE + ".tmp", FILE)
    except OSError:
        pass
