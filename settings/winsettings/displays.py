"""Screens, as the window manager reports them, and the arrangements that can be asked for. No Qt in here.

Positions are counted in the units of the window manager's layout: real pixels, or pixels divided by the scale.
"""
import math
import os
import re

from gi.repository import Gio

from . import wayland

NAME, PATH, IFACE = "org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig"
APPLY = "(uua(iiduba(ssa{sv}))a{sv})"
CHECK, TEMPORARY, PERSISTENT = 0, 1, 2
LOGICAL, PHYSICAL, UI_LOGICAL = 1, 2, 3         # the last one is Ubuntu's fractional scaling on X11
SDR, HDR, NATIVE = 0, 1, 2   # colour modes: the normal one, BT.2100, and all the colours the screen has
RANGES = {1: "Automatic", 2: "Full", 3: "Limited"}
TURNS = {0: "Landscape", 1: "Portrait", 2: "Landscape (flipped)", 3: "Portrait (flipped)"}


class Mode:
    def __init__(self, raw):
        self.id, self.w, self.h, self.rate, self.best_scale, self.scales, p = raw
        self.current, self.preferred = p.get("is-current", False), p.get("is-preferred", False)
        self.interlaced = p.get("is-interlaced", False)
        self.variable = p.get("refresh-rate-mode") == "variable"       # the rate then follows what is shown, up to this one


class Monitor:
    """A screen and how it is, or should be, used."""

    def __init__(self, raw):
        (self.connector, self.vendor, self.product, self.serial), modes, p = raw
        self.modes = [Mode(m) for m in modes]
        self.builtin = p.get("is-builtin", False)
        self.name = p.get("display-name") or self.connector
        # What the desktop can set for this screen; None where it does not report it. All of it is sent back with every change.
        self.underscan = p.get("is-underscanning")
        self.color_mode, self.color_modes = p.get("color-mode"), list(p.get("supported-color-modes", []))
        self.rgb_range = p.get("rgb-range")
        self.leased = p.get("is-for-lease", False)
        self.privacy = p.get("privacy-screen-state")        # (on, locked by a switch on the computer)
        self.slowest = p.get("min-refresh-rate", 0)         # of a variable rate
        self.mm = (p.get("width-mm", 0), p.get("height-mm", 0))
        now = next((m for m in self.modes if m.current), None)
        self.best = next((m for m in self.modes if m.preferred), self.modes[0] if self.modes else None)
        self.mode = now or self.best
        self.on, self.x, self.y, self.scale, self.turn, self.primary, self.group = False, 0, 0, 1.0, 0, False, None

    def resolutions(self):
        """Every size once, largest first, without interlaced ones."""
        sizes = {(m.w, m.h) for m in self.modes if not m.interlaced} or {(m.w, m.h) for m in self.modes}
        return sorted(sizes, key=lambda s: (s[0] * s[1], s[0]), reverse=True)

    def rates(self):
        """The modes of the current size, one for each rate, fastest first; variable ones only while that is on."""
        out = {}
        for m in sorted(self.modes, key=lambda m: m.interlaced):
            if (m.w, m.h) == (self.mode.w, self.mode.h) and m.variable == self.mode.variable:
                out.setdefault(round(m.rate, 2), m)
        return [out[r] for r in sorted(out, reverse=True)]

    def use_size(self, w, h):
        """The fastest mode not above the present rate, else the nearest."""
        have = [m for m in self.modes if (m.w, m.h) == (w, h)]
        have.sort(key=lambda m: (m.variable != self.mode.variable, m.interlaced, abs(m.rate - self.mode.rate)))
        self.use_mode(have[0])

    def use_mode(self, mode):
        self.mode = mode
        if mode.scales and not any(abs(s - self.scale) < .01 for s in mode.scales):
            self.scale = min(mode.scales, key=lambda s: abs(s - self.scale))

    # -- variable refresh rate and HDR
    def can_vary(self):
        return any(m.variable for m in self.modes if (m.w, m.h) == (self.mode.w, self.mode.h))

    def partner(self, variable):
        """The mode of this size that is, or is not, variable, with the rate nearest to the present one."""
        have = [m for m in self.modes if (m.w, m.h) == (self.mode.w, self.mode.h) and m.variable == variable]
        return min(have, key=lambda m: (m.interlaced, abs(m.rate - self.mode.rate)), default=None)

    @property
    def can_hdr(self):
        return HDR in self.color_modes


class State:
    def __init__(self, raw):
        self.serial, monitors, logical, p = raw
        self.monitors = sorted((Monitor(m) for m in monitors), key=lambda m: not m.builtin)      # numbered in this order: a laptop's own screen is 1
        self.layout = p.get("layout-mode", PHYSICAL)
        self.renderer = p.get("renderer", "")
        self.can_layout = p.get("supports-changing-layout-mode", False)
        self.one_scale = p.get("global-scale-required", False)
        self.x11 = p.get("x11-fractional-scaling", False)
        for n, (x, y, scale, turn, primary, members, _) in enumerate(logical):
            for ident in members:
                m = self.by_connector(ident[0])
                if m:
                    m.on, m.x, m.y, m.scale, m.turn, m.primary, m.group = True, x, y, scale, turn, primary, n
        mains = [m for m in self.monitors if m.primary]
        if len({m.group for m in mains}) > 1:
            true = self.by_connector(wayland.main_of([m.connector for m in mains]))
            for m in mains:
                m.primary = m.group == true.group

    def by_connector(self, c):
        return next((m for m in self.monitors if m.connector == c), None)

    @property
    def used(self):
        return [m for m in self.monitors if m.on]

    def groups(self):
        """The used screens; those showing the same picture together."""
        out = {}
        for m in self.used:
            out.setdefault(m.group, []).append(m)
        return list(out.values())

    @property
    def mirrored(self):
        return any(len(g) > 1 for g in self.groups())

    def kind(self):
        """extend, duplicate, or only:<connector>"""
        if self.mirrored:
            return "duplicate"
        if len(self.used) == 1 and len(self.monitors) > 1:
            return "only:" + self.used[0].connector
        return "extend"

    # -- places
    def size(self, m):
        w, h = m.mode.w, m.mode.h
        if m.turn % 2:
            w, h = h, w
        if self.layout == PHYSICAL:
            return w, h
        k = 1 / m.scale
        if self.layout == UI_LOGICAL:
            k *= math.ceil(max(x.scale for x in self.used) - .01)
        return round(w * k), round(h * k)

    def rects(self):
        out = []
        for g in self.groups():
            w, h = self.size(g[0])
            out.append((g, g[0].x, g[0].y, w, h))
        return out

    def tidy(self, moved=None):
        """Makes all screens touch without overlapping and start at 0,0. moved: the group the user has just dropped."""
        groups = self.groups()
        if not groups:
            return
        groups.sort(key=lambda g: (g is moved or g[0] in (moved or ()), not g[0].primary, g[0].x + g[0].y))
        done = []
        for g in groups:
            w, h = self.size(g[0])
            x, y = g[0].x, g[0].y
            if done:
                x, y = self._snap(x, y, w, h, done)
            done.append((x, y, w, h))
            for m in g:
                m.x, m.y = x, y
        left, top = min(d[0] for d in done), min(d[1] for d in done)
        for m in self.used:
            m.x, m.y = m.x - left, m.y - top

    def _resize(self, change):
        """Does something that changes how large screens are; each stays on the side of the others where it was."""
        old = {id(g[0]): r for g, *r in self.rects()}
        change()
        groups = sorted(self.groups(), key=lambda g: not g[0].primary)
        done, left = groups[:1], groups[1:]
        while left:
            pair = next(((g, d) for d in done for g in left if self._side(old[id(g[0])], old[id(d[0])])), (left[0], done[0]))
            g, d = pair
            left.remove(g)
            done.append(g)
            a, b = old[id(g[0])], old[id(d[0])]
            side, (w, h), (dw, dh) = self._side(a, b), self.size(g[0]), self.size(d[0])
            x, y = d[0].x + self._along(a[0], a[2], b[0], b[2], w, dw), d[0].y + self._along(a[1], a[3], b[1], b[3], h, dh)
            x = {"left": d[0].x - w, "right": d[0].x + dw}.get(side, x)
            y = {"above": d[0].y - h, "below": d[0].y + dh}.get(side, y)
            for m in g:
                m.x, m.y = x, y
        self.tidy()

    @staticmethod
    def _side(a, b):
        """On which side of b the screen a is, when they touch."""
        (ax, ay, aw, ah), (bx, by, bw, bh) = a, b
        if ay < by + bh and by < ay + ah:
            return "left" if ax + aw == bx else "right" if bx + bw == ax else None
        if ax < bx + bw and bx < ax + aw:
            return "above" if ay + ah == by else "below" if by + bh == ay else None
        return None

    @staticmethod
    def _along(a, size, b, other, new, new_other):
        """How far along the edge: edges that were lined up stay so."""
        if a == b:
            return 0
        if a + size == b + other:
            return new_other - new
        return round((a - b) * (new_other / other if a > b else new / size))

    @staticmethod
    def _snap(x, y, w, h, others):
        """The nearest free place that shares an edge with another screen."""
        def clash(a, b):
            return any(a < ox + ow and ox < a + w and b < oy + oh and oy < b + h for ox, oy, ow, oh in others)
        spots = []
        for ox, oy, ow, oh in others:
            for b in {max(oy - h + 1, min(oy + oh - 1, y)), oy, oy + oh - h}:
                spots += [(ox + ow, b), (ox - w, b)]
            for a in {max(ox - w + 1, min(ox + ow - 1, x)), ox, ox + ow - w}:
                spots += [(a, oy + oh), (a, oy - h)]
        near = min(w, h) * .06      # edges that almost line up are lined up

        def cost(s):
            d = math.hypot(s[0] - x, s[1] - y)
            lined = any(s[1] in (oy, oy + oh - h) or s[0] in (ox, ox + ow - w) for ox, oy, ow, oh in others)
            return d - (near if lined else 0)
        free = [s for s in spots if not clash(*s)]
        return min(free, key=cost) if free else (max(o[0] + o[2] for o in others), 0)

    # -- what the user chooses
    def set_kind(self, kind):
        if kind == "duplicate":
            common = set.intersection(*(set(m.resolutions()) for m in self.monitors))
            if not common:
                raise ValueError("These displays have no resolution in common.")
            w, h = max(common, key=lambda s: s[0] * s[1])
            first = next((m for m in self.monitors if m.primary), self.monitors[0])
            for m in self.monitors:
                m.on, m.group, m.x, m.y, m.turn = True, 0, 0, 0, 0
                m.use_size(w, h)
                m.primary = m is first
            scales = set.intersection(*({round(s, 2) for s in m.mode.scales} for m in self.monitors)) or {1.0}
            pick = min(scales, key=lambda s: abs(s - first.scale))
            for m in self.monitors:
                m.scale = min(m.mode.scales or [1.0], key=lambda s: abs(s - pick))
        elif kind == "extend":
            was = self.kind()
            x = max((r[1] + r[3] for r in self.rects()), default=0)
            for n, m in enumerate(self.monitors):
                if not m.on or was == "duplicate":
                    m.mode = m.best
                    m.scale = m.mode.best_scale
                    m.on, m.y = True, 0
                    m.x = x + n
                    x += self.size(m)[0]
                m.group = n
            self._one_primary()
            self._one_scale()
        else:
            only = self.by_connector(kind.split(":", 1)[1])
            for m in self.monitors:
                if m is only and not m.on:
                    m.mode, m.scale = m.best, m.best.best_scale
                m.on = m.primary = m is only
                m.group = 0 if m.on else None
            only.x = only.y = 0
        self.tidy()

    def _one_primary(self):
        used = self.used
        if used and sum(m.primary for m in used) != 1:
            for m in used:
                m.primary = m is used[0]

    def make_primary(self, monitor):
        for m in self.monitors:
            m.primary = m.on and m.group == monitor.group
        self.tidy()

    def set_scale(self, monitor, scale):
        def change():
            for m in self.used if self.one_scale else [x for x in self.used if x.group == monitor.group]:
                m.scale = min(m.mode.scales or [1.0], key=lambda s: abs(s - scale))
        self._resize(change)

    def _one_scale(self):
        if self.one_scale and self.used:
            first = next((m for m in self.used if m.primary), self.used[0])
            for m in self.used:
                m.scale = min(m.mode.scales or [1.0], key=lambda s: abs(s - first.scale))

    def set_turn(self, monitor, turn):
        def change():
            for m in self.used:
                if m.group == monitor.group:
                    m.turn = turn
        self._resize(change)

    def set_size(self, monitor, w, h):
        def change():
            for m in self.used:
                if m.group == monitor.group:
                    m.use_size(w, h)
            self._one_scale()
        self._resize(change)

    def set_mode(self, monitor, mode):
        self._resize(lambda: monitor.use_mode(mode))

    def set_variable(self, monitor, on):
        for m in self.used:
            if m.group == monitor.group and m.partner(on):
                m.use_mode(m.partner(on))

    def set_hdr(self, monitor, on):
        self.set_colors(monitor, HDR if on else SDR)

    def set_colors(self, monitor, mode):
        monitor.color_mode = mode

    def set_range(self, monitor, value):
        monitor.rgb_range = value

    def set_underscan(self, monitor, on):
        monitor.underscan = on

    def zoomed(self, borrowed):
        """The first screen that would show only an enlarged part of its picture.

        On X11 a scale is made by shrinking or stretching the picture of a screen. That does not happen for a
        screen on the second graphics chip of a laptop, so such a screen only works with a picture of its own size."""
        if not self.x11 or not self.used:
            return None
        drawn = math.ceil(max(m.scale for m in self.used) - .01) if self.layout == UI_LOGICAL else 1
        return next((m for m in self.used if m.connector in borrowed and abs(m.scale - drawn) > .01), None)

    # -- asking for it
    def request(self, method):
        from gi.repository import GLib

        def kept(m):
            """What is left out here goes back to its default, so everything that was reported is repeated."""
            out = {}
            if m.underscan is not None:
                out["underscanning"] = GLib.Variant("b", bool(m.underscan))
            if m.color_mode is not None:
                out["color-mode"] = GLib.Variant("u", m.color_mode)
            if m.rgb_range is not None:
                out["rgb-range"] = GLib.Variant("u", m.rgb_range)
            return out
        logical = [(g[0].x, g[0].y, g[0].scale, g[0].turn, any(m.primary for m in g), [(m.connector, m.mode.id, kept(m)) for m in g]) for g in self.groups()]
        extra = {"layout-mode": GLib.Variant("u", self.layout)} if self.can_layout else {}
        leased = [(m.connector, m.vendor, m.product, m.serial) for m in self.monitors if m.leased]
        if leased:
            extra["monitors-for-lease"] = GLib.Variant("a(ssss)", leased)
        return GLib.Variant(APPLY, (self.serial, method, logical, extra))


def borrowed(text):
    """The screens on another graphics chip than the one that draws the desktop, from "xrandr --verbose"."""
    parts = re.split(r"^(\S+) (?:dis)?connected.*$", text or "", flags=re.M)
    return {name for name, about in zip(parts[1::2], parts[2::2]) if "PRIME Synchronization" in about}


def sizes(text):
    """{connector: (width, height) in millimetres} from "xrandr --verbose"."""
    found = re.findall(r"^(\S+) connected\b[^\n]*?(\d+)mm x (\d+)mm", text or "", flags=re.M)
    return {name: (int(w), int(h)) for name, w, h in found if int(w) and int(h)}


def inches(mm):
    """The diagonal, or "" when the screen does not say how large it is. Some give their shape (16 x 9) instead of a size."""
    w, h = mm
    return f"{math.hypot(w, h) / 25.4:.1f}″" if w > 50 and h > 50 else ""


def connection(connector):
    for start, name in (("eDP", "Internal"), ("LVDS", "Internal"), ("DSI", "Internal"), ("HDMI", "HDMI"), ("DisplayPort", "DisplayPort"), ("DP", "DisplayPort"),
                        ("DVI", "DVI"), ("VGA", "VGA"), ("Virtual", "Virtual")):
        if connector.startswith(start):
            return name
    return ""


def fraction_feature(x11):
    """The name under which this desktop's window manager keeps fractional scaling as something to be switched on, or ""."""
    source = Gio.SettingsSchemaSource.get_default()
    schema = source and source.lookup("org.gnome.mutter", True)
    if not schema or not schema.has_key("experimental-features"):
        return ""
    name = "x11-randr-fractional-scaling" if x11 else "scale-monitor-framebuffer"
    return name if name in (schema.get_key("experimental-features").get_description() or "") else ""


def on_x11(state):
    return state.renderer == "xrandr" or os.environ.get("XDG_SESSION_TYPE") == "x11"


def percent(scale):
    return f"{round(scale * 100 / 5) * 5}%"


def scale_choices(mode):
    out = {}
    for s in mode.scales or [1.0]:
        out.setdefault(round(s * 100 / 5) * 5, s)
    return [(s, f"{n}%" + (" (Recommended)" if abs(s - mode.best_scale) < .01 else "")) for n, s in sorted(out.items())]
