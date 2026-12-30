"""The graphics cards, and which of them an app is started on. No Qt in here.

GNOME starts an app on the other card when its desktop entry has PrefersNonDefaultGPU=true (or the older
X-KDE-RunOnDiscreteGpu). A system entry is never changed; a copy in the user's own folder overrides it.
"""
import os
import re

from . import system
from .packages import parse_entry
from .startup import with_keys

KEY, OLD = "PrefersNonDefaultGPU", "X-KDE-RunOnDiscreteGpu"
DRM = "/sys/class/drm"
VENDORS = {"0x8086": "intel", "0x10de": "nvidia", "0x1002": "amd"}


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


# --------------------------------------------------------------------------- the cards
def cards(base=None):
    """[{slot, vendor, driver, boot}] of the cards the kernel knows."""
    out, base = [], base or DRM
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for n in names:
        if not re.fullmatch(r"card\d+", n):
            continue
        device = os.path.join(base, n, "device")
        driver = os.path.join(device, "driver")
        out.append({"slot": os.path.basename(os.path.realpath(device)), "vendor": VENDORS.get(read(device + "/vendor"), ""),
                    "driver": os.path.basename(os.path.realpath(driver)) if os.path.exists(driver) else "", "boot": read(device + "/boot_vga") == "1"})
    return out


def vendor_of(name):
    low = name.casefold()
    return next((v for v, words in (("nvidia", ("nvidia",)), ("intel", ("intel",)), ("amd", ("amd", "advanced micro", "radeon", "ati "))) if any(w in low for w in words)), "")


def nice(name):
    """'NVIDIA Corporation GA106M [GeForce RTX 3060]' -> 'NVIDIA GeForce RTX 3060'."""
    m = re.match(r"(Advanced Micro Devices, Inc\.?(?: \[AMD/ATI\])?|.*?(?:Corporation|Inc\.))\s+(.*)$", name)
    if not m:
        return name
    maker = "AMD" if m.group(1).startswith("Advanced") else re.sub(r" (Corporation|Inc\.)$", "", m.group(1))
    model = re.search(r"\[(.*?)\]", m.group(2))
    return f"{maker} {model.group(1) if model else m.group(2)}"


def from_switcheroo(values):
    """[{name, default, discrete, slot, vendor}] from the properties of net.hadess.SwitcherooControl."""
    out = []
    for g in values.get("GPUs", []):
        env = list(g.get("Environment", []))
        pairs = dict(zip(env[::2], env[1::2]))
        m = re.fullmatch(r"pci-([0-9a-f]{4})_([0-9a-f]{2})_([0-9a-f]{2})_([0-9a-f])", pairs.get("DRI_PRIME", ""))
        name = str(g.get("Name", "Graphics card"))
        out.append({"name": nice(name), "vendor": vendor_of(name), "default": bool(g.get("Default")), "discrete": g.get("Discrete"),
                    "slot": f"{m[1]}:{m[2]}:{m[3]}.{m[4]}" if m else ""})
    return out


def match(gpu, found):
    """The kernel's card for a GPU: by its slot, else the only one of that maker."""
    same = [c for c in found if gpu.get("slot") and c["slot"] == gpu["slot"]] or [c for c in found if gpu["vendor"] and c["vendor"] == gpu["vendor"]]
    return same[0] if len(same) == 1 else None


def other_is_faster(gpus):
    """Whether the card that is not the default is the stronger one (it is not on a desktop whose main card is the big one)."""
    def discrete(g):
        return g["discrete"] if g.get("discrete") is not None else g["vendor"] == "nvidia" or (g["vendor"] == "amd" and not g["default"])
    default = next((g for g in gpus if g["default"]), None)
    other = next((g for g in gpus if not g["default"]), None)
    return not (default and other and discrete(default) and not discrete(other))


# --------------------------------------------------------------------------- the apps
def user_dir():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "applications")


def system_dirs():
    return [os.path.join(d, "applications") for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]


def _files(base):
    """{desktop id: path}; a subfolder becomes a part of the id."""
    out = {}
    for folder, _, names in os.walk(base):
        for n in names:
            if n.endswith(".desktop"):
                path = os.path.join(folder, n)
                out[os.path.relpath(path, base).replace("/", "-")] = path
    return out


def wants_other(entry):
    """True, False, or None when the entry says nothing."""
    for key in (KEY, OLD):
        if key in entry:
            return entry[key].lower() == "true"
    return None


class App:
    __slots__ = ("id", "name", "icon", "own", "system", "maker", "other", "said")


def apps():
    """Every app of the Start menu with its choice. Slow; call it in the background."""
    own, ship = _files(user_dir()), {}
    for d in system_dirs():
        for ident, path in _files(d).items():
            ship.setdefault(ident, path)
    out = []
    for ident in set(own) | set(ship):
        try:
            e = parse_entry(own.get(ident) or ship[ident])
            original = parse_entry(ship[ident]) if ident in own and ident in ship else e if ident in ship else {}
        except OSError:
            continue
        if e.get("Type") != "Application" or "true" in (e.get("NoDisplay", "").lower(), e.get("Hidden", "").lower()):
            continue
        a = App()
        a.id, a.name, a.icon = ident, e.get("Name", ident[:-8]), e.get("Icon", "")
        a.own, a.system = own.get(ident), ship.get(ident)
        a.maker, a.other, a.said = bool(wants_other(original)), bool(wants_other(e)), wants_other(e) is not None or wants_other(original) is not None
        out.append(a)
    return sorted(out, key=lambda a: a.name.casefold())


def _text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def _without(text):
    return [x.rstrip() for x in with_keys(text, {KEY: None, OLD: None}).splitlines() if x.strip()]


def choose(app, other):
    """Starts the app on the other card, or not. Raises OSError or ValueError."""
    if system.DRY:
        system.log.append(["gpu-choice", app.id, other])
        return
    own = os.path.join(user_dir(), app.id)
    text = _text(own if os.path.exists(own) else app.system)
    if app.system:
        original = _text(app.system)
        entry = parse_entry(app.system)
        if other == bool(wants_other(entry)):       # as its maker had it
            text = with_keys(text, {KEY: entry.get(KEY), OLD: entry.get(OLD)})
            if _without(text) == _without(original):
                if os.path.exists(own):
                    os.remove(own)
                return
        else:
            text = with_keys(text, {KEY: "true"} if other else {KEY: "false", OLD: None})
    else:
        text = with_keys(text, {KEY: "true" if other else None, OLD: None})
    os.makedirs(user_dir(), exist_ok=True)
    with open(own + ".tmp", "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)
    os.chmod(own + ".tmp", os.stat(own if os.path.exists(own) else app.system).st_mode & 0o777 | 0o600)
    os.replace(own + ".tmp", own)
