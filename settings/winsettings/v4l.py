"""Cameras through Video4Linux: what they are and their picture controls. No Qt, and no picture is ever taken."""
import fcntl
import os
import re
import struct

from . import system

SYS = "/sys/class/video4linux"
DEV = "/dev"
OPEN, CLOSE, IOCTL = os.open, os.close, fcntl.ioctl         # tests: a made-up camera


def _code(way, nr, size):
    return (way << 30) | (size << 16) | (ord("V") << 8) | nr


QUERYCAP = _code(2, 0, 104)
ENUM_FMT = _code(3, 2, 64)
ENUM_FRAMESIZES = _code(3, 74, 44)
G_CTRL, S_CTRL = _code(3, 27, 8), _code(3, 28, 8)
QUERYCTRL, QUERYMENU = _code(3, 36, 68), _code(3, 37, 44)
CAPTURE, CAPTURE_MPLANE = 0x1, 0x1000
NEXT = 0x80000000
INTEGER, BOOLEAN, MENU, INTEGER_MENU = 1, 2, 3, 9
DISABLED, GRABBED, READ_ONLY, INACTIVE = 0x1, 0x2, 0x4, 0x10

# id: (title, further explanation), in the order shown
CONTROLS = {
    0x00980900: ("Brightness", ""), 0x00980901: ("Contrast", ""), 0x00980902: ("Saturation", ""), 0x0098091b: ("Sharpness", ""),
    0x009a0901: ("Exposure", "Automatic or set by hand"), 0x009a0902: ("Exposure time", "Set by hand"), 0x00980913: ("Gain", ""),
    0x0098091c: ("Backlight compensation", "For a bright light behind you"),
    0x0098090c: ("Automatic white balance", ""), 0x0098091a: ("White balance", "Color temperature"),
    0x00980918: ("Power line frequency", "Stops flicker from lamps"),
}
PRIVACY = 0x009a0910


def _str(raw):
    return raw.split(b"\0")[0].decode("utf-8", "replace")


def _ask(fd, code, data):
    buf = bytearray(data)
    IOCTL(fd, code, buf, True)
    return bytes(buf)


def names():
    """The video nodes there are; cheap enough to ask every few seconds."""
    try:
        return sorted((n for n in os.listdir(SYS) if re.fullmatch(r"video\d+", n)), key=lambda n: int(n[5:]))
    except OSError:
        return []


def _attr(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def connection(device):
    """'Built in' or 'USB', from where the node hangs in /sys."""
    if not re.search(r"/usb\d", device):
        return "Built in"
    folder = device if os.path.exists(device + "/idVendor") else os.path.dirname(device)
    return "Built in (USB)" if _attr(folder + "/removable") == "fixed" else "USB"


def size(fd, kind):
    """The largest picture, (width, height), or None."""
    best = None
    for index in range(64):
        try:
            fmt = _ask(fd, ENUM_FMT, struct.pack("II", index, kind) + bytes(56))
        except OSError:
            break
        pixel = struct.unpack_from("I", fmt, 44)[0]
        for n in range(256):
            try:
                got = _ask(fd, ENUM_FRAMESIZES, struct.pack("II", n, pixel) + bytes(36))
            except OSError:
                break
            shape, a, b, c, d, e = struct.unpack_from("6I", got, 8)
            w, h = (a, b) if shape == 1 else (b, e)         # discrete, or the maxima of a range
            if best is None or w * h > best[0] * best[1]:
                best = (w, h)
            if shape != 1:
                break
    return best


def controls(fd):
    """[{id, kind, min, max, step, default, flags, value, menu}] of the controls shown here."""
    out, ident = {}, 0
    for _ in range(512):
        try:
            got = _ask(fd, QUERYCTRL, struct.pack("I", ident | NEXT) + bytes(64))
        except OSError:
            break
        ident, kind, name, low, high, step, default, flags = struct.unpack_from("II32siiiiI", got)
        if (ident not in CONTROLS and ident != PRIVACY) or flags & DISABLED:
            continue
        c = {"id": ident, "kind": kind, "min": low, "max": high, "step": max(1, step), "default": default, "flags": flags, "value": default, "menu": []}
        try:
            c["value"] = struct.unpack_from("i", _ask(fd, G_CTRL, struct.pack("Ii", ident, 0)), 4)[0]
        except OSError:
            continue
        if kind in (MENU, INTEGER_MENU):
            for i in range(low, min(high, low + 64) + 1):
                try:
                    item = _ask(fd, QUERYMENU, struct.pack("II", ident, i) + bytes(36))
                except OSError:
                    continue        # a menu may have holes
                c["menu"].append((i, _str(item[8:40]) if kind == MENU else str(struct.unpack_from("q", item, 8)[0])))
        out[ident] = c
    return [out[i] for i in (*CONTROLS, PRIVACY) if i in out]


def look(node):
    """Everything about one node, or None when it is not a camera. Raises OSError when it cannot be opened."""
    fd = OPEN(os.path.join(DEV, node), os.O_RDWR | os.O_NONBLOCK)
    try:
        cap = _ask(fd, QUERYCAP, bytes(104))
        caps, device_caps = struct.unpack_from("II", cap, 84)
        have = device_caps if caps & 0x80000000 else caps
        kind = 1 if have & CAPTURE else 9 if have & CAPTURE_MPLANE else 0
        if not kind or have & 0x8000:          # no video capture, or a converter (memory to memory)
            return None
        return {"node": node, "driver": _str(cap[:16]), "name": _str(cap[16:48]), "size": size(fd, kind), "controls": controls(fd)}
    finally:
        CLOSE(fd)


def cameras():
    """One entry for each camera. Slow; call it in the background."""
    out = {}
    for node in names():
        device = os.path.realpath(os.path.join(SYS, node, "device"))
        if device in out and "error" not in out[device]:
            continue
        try:
            found = look(node)
        except OSError as e:
            found = {"node": node, "driver": "", "name": _attr(os.path.join(SYS, node, "name")) or node, "size": None, "controls": [], "error": e.strerror or str(e)}
        if found:
            first, _, again = found["name"].partition(": ")
            if first.startswith(again):         # UVC names are often doubled and cut off
                found["name"] = first
            found["connection"] = connection(device)
            out[device] = found
    return list(out.values())


def put(node, values):
    """Sets [(control id, value)] in this order; the first refusal is raised after the rest was tried."""
    if system.DRY:
        system.log.extend(["v4l-set", node, i, v] for i, v in values)
        return
    fd, failed = OPEN(os.path.join(DEV, node), os.O_RDWR | os.O_NONBLOCK), None
    try:
        for ident, value in values:
            try:
                _ask(fd, S_CTRL, struct.pack("Ii", ident, value))
            except OSError as e:
                failed = failed or e
    finally:
        CLOSE(fd)
    if failed:
        raise system.Failed(failed.strerror or str(failed))


def reset(node):
    """Back to what the camera came with. The automatic ones first: a value set by hand is refused while they are on."""
    found = look(node)
    if not found:
        return
    usable = [c for c in found["controls"] if c["id"] != PRIVACY and not c["flags"] & (READ_ONLY | GRABBED)]
    put(node, [(c["id"], c["default"]) for c in usable if c["kind"] in (MENU, BOOLEAN)])
    found = found if system.DRY else look(node)
    put(node, [(c["id"], c["default"]) for c in found["controls"] if c["kind"] == INTEGER and not c["flags"] & (READ_ONLY | GRABBED | INACTIVE) and c["id"] != PRIVACY])
