"""What UPower says about batteries: the devices, and words for their values."""
from PyQt5.QtCore import QObject

from . import system

UPOWER = "org.freedesktop.UPower"
ROOT = "/org/freedesktop/UPower"
DEVICE = UPOWER + ".Device"
STATES = {1: "Charging", 2: "On battery", 3: "Empty", 4: "Fully charged", 5: "Plugged in, not charging", 6: "On battery"}
TECHNOLOGY = {1: "Lithium ion", 2: "Lithium polymer", 3: "Lithium iron phosphate", 4: "Lead acid", 5: "Nickel cadmium", 6: "Nickel metal hydride"}
KINDS = {5: ("mouse", "Mouse"), 6: ("keyboard", "Keyboard"), 8: ("phone", "Phone"), 10: ("laptop", "Tablet"), 12: ("gamepad", "Game controller"), 13: ("pen", "Pen"),
         14: ("touchpad", "Touchpad"), 17: ("headphones", "Headset"), 18: ("speaker", "Speaker"), 19: ("headphones", "Headphones"), 3: ("plug", "Uninterruptible power supply")}
LEVELS = {3: "Low", 4: "Critically low", 6: "Normal", 7: "High", 8: "Full"}


def span_text(seconds):
    h, m = int(seconds) // 3600, int(seconds) % 3600 // 60
    return (f"{h} hr " if h else "") + f"{m} min"


def state_text(p):
    state = p.get("State", 0)
    # Batteries stop short of 100% to last longer, and call themselves full there.
    if state == 4 and p.get("Percentage", 100) < 95:
        return STATES[5]
    return STATES.get(state, "Battery")


def is_battery(p):
    """A battery of this PC itself, not of a mouse."""
    return p.get("Type") == 2 and bool(p.get("PowerSupply")) and p.get("IsPresent", True)


def is_peripheral(p):
    return not p.get("PowerSupply") and p.get("Type", 0) not in (0, 1) and p.get("IsPresent", True) and (p.get("Percentage", 0) > 0 or p.get("BatteryLevel", 0) > 1)


def charge_text(p):
    """Some devices only know roughly how full they are."""
    if p.get("BatteryLevel", 1) > 1 and p["BatteryLevel"] in LEVELS:
        return LEVELS[p["BatteryLevel"]]
    return f"{p.get('Percentage', 0):.0f}%"


class Devices(QObject):
    """All devices UPower lists, each with its properties. changed() after every look."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.found, self.changed = {}, []

    def read(self):
        def listed(value, error):
            paths = list(value[0]) if value else []
            got, left = {}, [len(paths)]
            if not paths:
                self._set(got)

            def one(path, props):
                if props:
                    got[path] = props
                left[0] -= 1
                if not left[0]:
                    self._set({p: got[p] for p in paths if p in got})
            for path in paths:
                system.get_all(system.SYSTEM, UPOWER, path, DEVICE, lambda v, e, path=path: one(path, v))
        system.call(system.SYSTEM, UPOWER, ROOT, UPOWER, "EnumerateDevices", None, listed)

    def _set(self, found):
        self.found = found
        for fn in self.changed:
            try:
                fn()
            except RuntimeError:
                pass

    def batteries(self):
        return {p: v for p, v in self.found.items() if is_battery(v)}
