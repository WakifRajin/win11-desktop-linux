"""Swipes with three and four fingers. GNOME cannot change them, so a small extension of the desktop does what is chosen here."""
import json
import os

from gi.repository import GLib

from . import system
from .system import G

UUID = "win11-gestures@azwad.local"
SHELL = "org.gnome.shell"
NAMES = {"up": "Swipe up", "down": "Swipe down", "left": "Swipe left", "right": "Swipe right"}
WAYS = tuple(NAMES)


def _ways(*actions):
    return dict(zip(WAYS, actions))


GNOME = _ways("taskview", "nothing", "desktop-right", "desktop-left")
NOTHING = _ways(*["nothing"] * 4)
PRESETS = [("nothing", "Nothing", NOTHING),
           ("system", "Switch desktops and show windows", GNOME),
           ("apps", "Switch apps and show desktop", _ways("taskview", "desktop", "apps", "apps")),
           ("desktops", "Switch desktops and show desktop", _ways("taskview", "desktop", "desktop-right", "desktop-left")),
           ("sound", "Change audio and volume", _ways("volume-up", "volume-down", "previous", "next"))]
ACTIONS = [("nothing", "Nothing"), ("taskview", "Task view"), ("desktop", "Show desktop"), ("apps", "Switch apps"), ("desktop-left", "Desktop to the left"),
           ("desktop-right", "Desktop to the right"), ("maximize", "Maximize a window"), ("minimize", "Minimize a window"), ("snap-left", "Snap window to the left"),
           ("snap-right", "Snap window to the right"), ("back", "Go back"), ("forward", "Go forward"), ("volume-up", "Volume up"), ("volume-down", "Volume down"),
           ("mute", "Mute"), ("play", "Play or pause"), ("next", "Next track"), ("previous", "Previous track"), ("screenshot", "Take a screenshot")]
USUAL = {3: GNOME, 4: NOTHING}


def path():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "win11-settings", "gestures.json")


def load():
    """{3: {way: action}, 4: ...}; what the file does not say, or says wrongly, is as usual."""
    try:
        with open(path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    known = {a for a, _ in ACTIONS}
    out = {}
    for n, usual in USUAL.items():
        own = data.get(str(n)) if isinstance(data, dict) else None
        out[n] = {**usual, **{k: v for k, v in (own if isinstance(own, dict) else {}).items() if k in WAYS and v in known}}
    return out


def preset_of(ways):
    return next((k for k, _, w in PRESETS if w == ways), "custom")


def save(ways):
    """Writes the choice, and switches the extension on only while something differs from GNOME."""
    os.makedirs(os.path.dirname(path()), exist_ok=True)
    with open(path() + ".tmp", "w", encoding="utf-8") as f:
        json.dump({str(n): w for n, w in ways.items()}, f, indent=1)
    os.replace(path() + ".tmp", path())
    use(ways != USUAL)


def use(on):
    s = G(SHELL)
    now = list(s.get("enabled-extensions", []))
    if on:
        _install()
        off = list(s.get("disabled-extensions", []))
        if UUID in off:
            s.set("disabled-extensions", [x for x in off if x != UUID])
    if on != (UUID in now):
        s.set("enabled-extensions", now + [UUID] if on else [x for x in now if x != UUID])


def _install():
    """A link, so that it is updated together with Settings."""
    here = os.path.join(os.path.dirname(os.path.realpath(__file__)), "shell", UUID)
    folder = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "gnome-shell", "extensions")
    link = os.path.join(folder, UUID)
    if os.path.realpath(link) == here:
        return
    os.makedirs(folder, exist_ok=True)
    if os.path.islink(link):
        os.unlink(link)
    os.symlink(here, link)


def running(done):
    """done(True) if the desktop has loaded it. It only looks for new ones when you sign in."""
    def got(v, e):
        done(bool(v and v[0].get("state") == 1))
    system.call(system.SESSION, "org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions", "org.gnome.Shell.Extensions", "GetExtensionInfo", GLib.Variant("(s)", (UUID,)), got)
