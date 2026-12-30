"""The pointing and drawing devices the kernel knows about. No Qt in here.

The names alone say little, so what each device can do is read from its capability bits.
"""
import re
import struct

from . import machine

SOURCE = "/proc/bus/input/devices"
WORD = struct.calcsize("l") * 8
# linux/input-event-codes.h
BTN_TOOL_PEN, BTN_TOOL_FINGER, BTN_TOUCH, BTN_STYLUS = 0x140, 0x145, 0x14a, 0x14b
PROP_DIRECT, PROP_BUTTONPAD, PROP_POINTING_STICK = 1, 2, 5


def _bits(text):
    out = 0
    for word in text.split():
        out = out << WORD | int(word, 16)
    return out


class Device:
    def __init__(self, block):
        def find(pattern):
            m = re.search(pattern, block, re.M)
            return m.group(1) if m else ""
        self.name = find(r'^N: Name="(.*)"')
        self.vendor, self.product = find(r"Vendor=(\w+)"), find(r"Product=(\w+)")
        self.handlers = find(r"^H: Handlers=(.*)").split()
        self.prop, self.keys, self.rel = (_bits(find(rf"^B: {k}=(.*)")) for k in ("PROP", "KEY", "REL"))

    def key(self, code):
        return bool(self.keys >> code & 1)

    def has_prop(self, n):
        return bool(self.prop >> n & 1)

    def named(self, pattern):
        return bool(re.search(pattern, self.name, re.I))

    touchpad = property(lambda s: s.named("touchpad|trackpad") or (s.key(BTN_TOOL_FINGER) and not s.has_prop(PROP_DIRECT) and not s.key(BTN_TOOL_PEN)))
    pointing_stick = property(lambda s: s.has_prop(PROP_POINTING_STICK) or s.named("trackpoint|pointing ?stick|dualpoint stick"))
    trackball = property(lambda s: s.named("trackball|trackman|expert mouse|mx ergo|\\bm570\\b"))
    pad = property(lambda s: s.named(r" pad$"))
    pen = property(lambda s: not s.touchpad and not s.pad and not s.named("tablet mode") and
                   (s.key(BTN_TOOL_PEN) or s.key(BTN_STYLUS) or (not s.named("touchscreen") and s.named(r"wacom|huion|xp-?pen|ugee|gaomon|\btablet\b|\bpen\b"))))
    touchscreen = property(lambda s: not s.pen and not s.pad and not s.touchpad and (s.named("touch ?screen") or (s.has_prop(PROP_DIRECT) and s.key(BTN_TOUCH))))


def devices(text=None):
    text = machine.read(SOURCE) if text is None else text
    return [d for d in map(Device, text.split("\n\n")) if d.name]


class Tablet:
    """A drawing tablet, or the pen of a screen; its pen, pad and finger parts are one thing to the system."""

    def __init__(self, name, vendor, product):
        self.name, self.vendor, self.product = name, vendor, product
        self.buttons, self.screen = 0, False


def pad_buttons(d):
    """How many buttons a pad has, counted as libinput does: every key that is not one of the pen's or the finger's."""
    return sum(1 for code in range(0x100, 0x160) if d.key(code) and not 0x140 <= code <= 0x14f)


def tablets(found=None):
    found = devices() if found is None else found
    out = {}
    for d in found:
        if d.pen and not d.touchscreen:
            t = out.get((d.vendor, d.product))
            if not t:
                t = out[d.vendor, d.product] = Tablet(re.sub(r" (Pen|Pad|Finger|Stylus)$", "", d.name), d.vendor, d.product)
            t.screen = t.screen or d.has_prop(PROP_DIRECT)
    for d in found:
        t = out.get((d.vendor, d.product))
        if t and d.pad:
            t.buttons = pad_buttons(d)
    return list(out.values())


def touchscreens(found=None):
    found = devices() if found is None else found
    pens = {(t.vendor, t.product) for t in tablets(found) if not t.screen}       # the finger part of a drawing tablet is no screen
    out = {}
    for d in found:
        if d.touchscreen and (d.vendor, d.product) not in pens:
            out.setdefault((d.vendor, d.product), (d.name, d.vendor, d.product))
    return list(out.values())


def touchpads(found=None):
    return [d for d in (devices() if found is None else found) if d.touchpad]
