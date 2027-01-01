"""All artwork: monochrome command glyphs and the coloured icons, drawn as SVG."""
import math
import os
import time
from functools import lru_cache

from PyQt5.QtCore import QByteArray, QRectF, Qt
from PyQt5.QtGui import QIcon, QImage, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer

from .theme import T


def _gear():
    pts, teeth = [], 8
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        for da, r in ((-.26, 4.7), (-.17, 6.2), (.17, 6.2), (.26, 4.7)):
            pts.append(f"{8 + r * math.sin(a + da):.2f} {8 - r * math.cos(a + da):.2f}")
    return f'<path d="M{" L".join(pts)}Z"/><circle cx="8" cy="8" r="2.1"/>'


# 16x16 outlines. {a} is the accent colour used for the second tone, {c} the text colour.
G = {
    "refresh": '<path d="M13.2 8A5.2 5.2 0 1 1 11.5 4.1M11.9 1.6V4.5H9"/>',
    "chev_right": '<path stroke-width="1.5" d="M5.8 3L10.8 8L5.8 13"/>',
    "chev_left": '<path stroke-width="1.5" d="M10.2 3L5.2 8L10.2 13"/>',
    "chev_down": '<path stroke-width="1.5" d="M3 5.8L8 10.8L13 5.8"/>',
    "chev_up": '<path stroke-width="1.5" d="M3 10.2L8 5.2L13 10.2"/>',
    "search": '<circle cx="6.8" cy="6.8" r="4.4"/><path d="M10.1 10.1L13.8 13.8"/>',
    "close": '<path d="M3.6 3.6L12.4 12.4M12.4 3.6L3.6 12.4"/>',
    "win_min": '<path d="M3 8H13"/>',
    "win_max": '<rect x="3.2" y="3.2" width="9.6" height="9.6" rx="1.4"/>',
    "win_restore": '<rect x="3" y="5" width="8" height="8" rx="1.3"/><path d="M5.3 3.6A1.7 1.7 0 0 1 6.7 3H11A2 2 0 0 1 13 5V9.3A1.7 1.7 0 0 1 12.4 10.7"/>',
    "cut": '<path d="M5.6 10.5L11.2 2M10.4 10.5L4.8 2"/><circle stroke="{a}" cx="4.6" cy="12" r="1.9"/><circle stroke="{a}" cx="11.4" cy="12" r="1.9"/>',
    "copy": '<rect x="5.5" y="1.8" width="7.8" height="9.8" rx="1.4"/><path stroke="{a}" d="M3.4 4.2A1.4 1.4 0 0 0 2.7 5.4V11.9A2.3 2.3 0 0 0 5 14.2H9.6A1.4 1.4 0 0 0 10.8 13.5"/>',
    "paste": '<path d="M5.3 3H4.1A1.3 1.3 0 0 0 2.8 4.3V12.9A1.3 1.3 0 0 0 4.1 14.2H6.2M10.3 3H11.3A1.3 1.3 0 0 1 12.6 4.3V5"/><rect x="5.3" y="1.8" width="5" height="2.4" rx="1"/><rect stroke="{a}" x="7.7" y="6.4" width="5.9" height="7.8" rx="1.2"/>',
    "more": '<g fill="{c}" stroke="none"><circle cx="3.2" cy="8" r="1.1"/><circle cx="8" cy="8" r="1.1"/><circle cx="12.8" cy="8" r="1.1"/></g>',
    "undo": '<path d="M2.8 5.6H9.6A3.8 3.8 0 0 1 9.6 13.2H5.5M5.8 2.4L2.6 5.6L5.8 8.8"/>',
    "select_all": '<rect x="2.2" y="2.2" width="11.6" height="11.6" rx="1.6"/><path stroke="{a}" d="M5 8.2L7.2 10.4L11.2 5.8"/>',
    "wrench": '<path d="M10.9 2.1A3.7 3.7 0 0 0 6.4 6.8L2.5 10.7A1.9 1.9 0 0 0 5.2 13.4L9.1 9.5A3.7 3.7 0 0 0 13.8 5L11.5 7.2L9.3 6.6L8.7 4.4Z"/>',
    "open": '<path d="M2.2 11.8V4.4A1.4 1.4 0 0 1 3.6 3H6.2L7.8 4.6H12A1.4 1.4 0 0 1 13.4 6V6.6M2.4 12.6L4.3 7.6A1.4 1.4 0 0 1 5.6 6.7H13.6A.9 .9 0 0 1 14.4 7.9L12.9 12A1.6 1.6 0 0 1 11.4 13H2.9A.6 .6 0 0 1 2.4 12.6Z"/>',
    "window_new": '<path d="M7 13.4H3.6A1.6 1.6 0 0 1 2 11.8V4.2A1.6 1.6 0 0 1 3.6 2.6H12.4A1.6 1.6 0 0 1 14 4.2V7M2 5.6H14"/><path stroke="{a}" d="M9.4 14L14 9.4M10.6 9.2H14.2V12.8"/>',
    "document": '<path d="M9.2 1.8H4.6A1.4 1.4 0 0 0 3.2 3.2V12.8A1.4 1.4 0 0 0 4.6 14.2H11.4A1.4 1.4 0 0 0 12.8 12.8V5.4ZM9.2 1.8V4.4A1 1 0 0 0 10.2 5.4H12.8"/><path stroke="{a}" d="M5.6 8.4H10.4M5.6 10.9H9"/>',
    "terminal": '<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.7"/><path d="M4.4 6L6.6 8L4.4 10"/><path stroke="{a}" d="M8 10.3H11.2"/>',
    "check": '<path stroke-width="1.4" d="M3 8.4L6.4 11.8L13 4.8"/>',
    "bullet": '<circle cx="8" cy="8" r="2.4" fill="{c}" stroke="none"/>',
    "info": '<circle cx="8" cy="8" r="6"/><path d="M8 7.4V11"/><circle cx="8" cy="5.2" r=".4" fill="{c}"/>',
    "warning": '<path d="M8 2.4L14.4 13.4H1.6ZM8 6.4V9.8"/><circle cx="8" cy="11.6" r=".35" fill="{c}"/>',
    "pause": '<path d="M5.4 3.4V12.6M10.6 3.4V12.6"/>',
    "play": '<path d="M4.6 2.9L12.8 8L4.6 13.1Z"/>',
    "clock": '<circle cx="8" cy="8" r="6"/><path d="M8 4.4V8.2L10.6 9.8"/>',
    "theme": '<circle cx="8" cy="8" r="6"/><path fill="{c}" stroke="none" d="M8 2A6 6 0 0 1 8 14Z"/>',
    "gear": _gear(),
    "menu": '<path d="M2.2 4H13.8M2.2 8H13.8M2.2 12H13.8"/>',
    "processes": '<rect x="2.2" y="2.2" width="4.8" height="4.8" rx="1.1"/><rect x="2.2" y="9" width="4.8" height="4.8" rx="1.1"/><rect x="9" y="9" width="4.8" height="4.8" rx="1.1"/><path stroke="{a}" d="M11.4 1.9L14.1 4.6L11.4 7.3L8.7 4.6Z"/>',
    "performance": '<path d="M1.8 8.4H4.4L6.2 3.4L9.4 12.6L11.2 8.4H14.2"/>',
    "history": '<path d="M2.7 5.6A5.8 5.8 0 1 1 2.2 8.4M2.4 2.6V5.8H5.6"/><path d="M8 5V8.4L10.4 9.8"/>',
    "startup": '<path d="M3.6 12.2A6 6 0 1 1 12.4 12.2"/><path d="M8 8.6L10.8 5.2"/><circle cx="8" cy="8.8" r="1"/>',
    "users": '<circle cx="6" cy="5.4" r="2.5"/><path d="M1.6 13A4.4 4 0 0 1 10.4 13Z"/><path d="M10.2 3.2A2.3 2.3 0 0 1 10.6 7.6M12 9.4A3.8 3.8 0 0 1 14.4 12.8H12.4"/>',
    "details": '<path d="M5.4 3.6H13.8M5.4 8H13.8M5.4 12.4H13.8M2.2 3.6H3M2.2 8H3M2.2 12.4H3"/>',
    "services": '<path d="M6.3 4.4V3.3A1.7 1.7 0 0 1 9.7 3.3V4.4H11.8A1 1 0 0 1 12.8 5.4V7.4H11.8A1.7 1.7 0 0 0 11.8 10.8H12.8V12.8A1 1 0 0 1 11.8 13.8H4.2A1 1 0 0 1 3.2 12.8V5.4A1 1 0 0 1 4.2 4.4Z"/>',
    "end": '<circle cx="8" cy="8" r="6"/><path d="M5.8 5.8L10.2 10.2M10.2 5.8L5.8 10.2"/>',
    "ban": '<circle cx="8" cy="8" r="6"/><path d="M3.8 3.8L12.2 12.2"/>',
    "ok": '<circle cx="8" cy="8" r="6"/><path d="M5.2 8.2L7.2 10.2L10.9 6"/>',
    "stop": '<rect x="3.6" y="3.6" width="8.8" height="8.8" rx="1.4"/>',
    "view": '<rect x="2.2" y="2.6" width="11.6" height="10.8" rx="1.5"/><path d="M2.2 6H13.8M6.2 6V13.4"/>',
    "tree": '<rect x="2" y="2" width="4.6" height="3.4" rx=".8"/><rect x="9.2" y="6.2" width="4.6" height="3.4" rx=".8"/><rect x="9.2" y="11" width="4.6" height="3.4" rx=".8"/><path d="M4.2 5.4V12.7H9.2M4.2 7.9H9.2"/>',
    "priority": '<path d="M3 13V9.4M6.4 13V7M9.8 13V4.6M13.2 13V2.4"/>',
    "topmost": '<rect x="2.2" y="6.4" width="9.4" height="7.2" rx="1.3"/><path stroke="{a}" d="M6 3.4A1.3 1.3 0 0 1 7.3 2.2H12.5A1.4 1.4 0 0 1 13.9 3.6V8A1.3 1.3 0 0 1 13 9.2"/>',
    "speed": '<path d="M3.6 12.2A6 6 0 1 1 12.4 12.2"/><path stroke="{a}" d="M8 9L5.6 5.4"/><circle cx="8" cy="9" r=".8"/>',
    "home_page": '<path d="M2.4 7.2L8 2.2L13.6 7.2V12.4A1.2 1.2 0 0 1 12.4 13.6H9.8V9.6H6.2V13.6H3.6A1.2 1.2 0 0 1 2.4 12.4Z"/>',
    "person": '<circle cx="8" cy="5.2" r="2.8"/><path d="M2.6 13.8A5.4 4.6 0 0 1 13.4 13.8Z"/>',
}


def _svg(body, box=16, extra=""):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {box} {box}" {extra}>{body}</svg>'


def _render(svg, size, dpr):
    px = max(1, round(size * dpr))
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


@lru_cache(maxsize=2048)
def _glyph(name, size, dpr, colour, accent):
    body = G[name].replace("{a}", accent).replace("{c}", colour)
    return _render(_svg(body, 16, f'fill="none" stroke="{colour}" stroke-width="1.05" '
                                  'stroke-linecap="round" stroke-linejoin="round"'), size, dpr)


def glyph(name, size=16, colour=None, dpr=2.0, mono=False):
    colour = colour or T.text
    main = colour.name()
    accent = main if mono or colour == T.disabled else T.accent.name()
    return _glyph(name, size, dpr, main, accent)


# ---------------------------------------------------------------- coloured art
def _grad(gid, *stops, x2=0, y2=1):
    s = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return f'<linearGradient id="{gid}" x1="0" y1="0" x2="{x2}" y2="{y2}">{s}</linearGradient>'


APP_ICON = _svg(
    '<defs>' + _grad("a", (0, "#2C7FB8"), (1, "#0B4F86")) + _grad("s", (0, "#EAF7FF"), (1, "#BFE3F7")) + '</defs>'
    '<rect x="3.5" y="5.5" width="41" height="37" rx="6" fill="url(#a)"/><rect x="7.5" y="9.5" width="33" height="29" rx="2.6" fill="url(#s)"/>'
    '<path d="M7.5 28.6L14 25.6L18.6 29.4L24.6 15.6L30 31.6L34 22.8L40.5 25V36A2.6 2.6 0 0 1 37.9 38.6H10.1A2.6 2.6 0 0 1 7.5 36Z" fill="#35B8C8" fill-opacity=".45"/>'
    '<path d="M7.5 28.6L14 25.6L18.6 29.4L24.6 15.6L30 31.6L34 22.8L40.5 25" fill="none" stroke="#0C7489" stroke-width="2.4" stroke-linejoin="round"/>', 48)

ART = {
    "app_icon": APP_ICON,
    "exe": _svg('<defs>' + _grad("w", (0, "#FFFFFF"), (1, "#E6EAEF")) + '</defs><rect x="4.5" y="8" width="39" height="32" rx="3" fill="url(#w)" stroke="#A8AFB8"/><path d="M4.5 11A3 3 0 0 1 7.5 8H40.5A3 3 0 0 1 43.5 11V15.4H4.5Z" fill="#2B88D9"/><g fill="#FFF"><circle cx="33" cy="11.7" r="1.1"/><circle cx="36.6" cy="11.7" r="1.1"/><circle cx="40.2" cy="11.7" r="1.1"/></g><rect x="9" y="20" width="12" height="14" rx="1.5" fill="#9CCBF1"/><path d="M25 22H39M25 27H39M25 32H34" stroke="#A8AFB8" stroke-width="1.8" stroke-linecap="round"/>', 48),
    "app": _svg('<defs>' + _grad("w", (0, "#6CB8F5"), (1, "#2577CC")) + '</defs><rect x="6" y="6" width="36" height="36" rx="8" fill="url(#w)"/><path d="M16 24H32M24 16V32" stroke="#FFF" stroke-width="3.4" stroke-linecap="round"/>', 48),
    "gear": _svg('<circle cx="24" cy="24" r="12.4" fill="none" stroke="#7C8794" stroke-width="7"/><g stroke="#7C8794" stroke-width="7" stroke-linecap="round"><path d="M24 5.6V9M24 39V42.4M5.6 24H9M39 24H42.4M11 11L13.4 13.4M34.6 34.6L37 37M37 11L34.6 13.4M13.4 34.6L11 37"/></g>', 48),
    "kernel": _svg('<rect x="11" y="11" width="26" height="26" rx="4" fill="#5D6B7A"/><rect x="17" y="17" width="14" height="14" rx="2" fill="#A9C4DC"/><g stroke="#5D6B7A" stroke-width="3" stroke-linecap="round"><path d="M17 5V11M24 5V11M31 5V11M17 37V43M24 37V43M31 37V43M5 17H11M5 24H11M5 31H11M37 17H43M37 24H43M37 31H43"/></g>', 48),
    "user": _svg('<circle cx="24" cy="24" r="20" fill="#5B8FC7"/><circle cx="24" cy="19" r="7" fill="#FFF"/><path d="M11 37A13.4 11 0 0 1 37 37A20 20 0 0 1 11 37Z" fill="#FFF"/>', 48),
}


@lru_cache(maxsize=4096)
def _art(name, size, dpr):
    svg = ART.get(name, ART["exe"])
    return _render(svg, size, dpr)


def art(name, size=16, dpr=2.0):
    return _art(name, size, dpr)


_missing = {}           # name of an icon that was not there -> when that was last looked at


def theme_icon(name, size, dpr):
    """An icon from the desktop's icon theme or an absolute path; None when missing."""
    pm = _theme_icon(name, size, dpr)
    if pm is None and time.monotonic() - _missing.get(name, -9) > 1:
        _missing[name] = time.monotonic()
        if came_later(name):
            pm = _theme_icon(name, size, dpr)
            if pm is None:              # it is there, but it is no picture, or not all of it yet
                _missing[name] = time.monotonic() + 30
    return pm


def came_later(name):
    """Qt looks at the folders with icons once. This looks for the icon of an app that was installed since, and makes Qt look again."""
    if _missing.get(name, 0) > time.monotonic():
        return False
    paths = QIcon.themeSearchPaths()        # without the folders that were not there when the app started
    data = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    paths += [p for d in data if d.startswith("/") and (p := d.rstrip("/") + "/icons") not in paths and os.path.isdir(p)]
    if name.startswith("/"):
        there = os.path.isfile(name)
    else:
        there = any(os.path.isfile(f"{base}/hicolor/{size}/apps/{name}.{kind}") for base in paths
                    for size in _names(base + "/hicolor") for kind in ("png", "svg"))
    if there:
        _missing.pop(name, None)
        QIcon.setThemeSearchPaths(paths)
        _theme_icon.cache_clear()
    return there


def _names(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


@lru_cache(maxsize=512)
def _theme_icon(name, size, dpr):
    icon = QIcon(name) if name.startswith("/") else QIcon.fromTheme(name)
    if icon.isNull():
        return None
    pm = icon.pixmap(round(size * dpr), round(size * dpr))
    if pm.isNull():
        return None
    pm = pm.scaled(round(size * dpr), round(size * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm.setDevicePixelRatio(dpr)
    return pm


def app_icon():
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(art("app_icon", s, 1.0))
    return icon
