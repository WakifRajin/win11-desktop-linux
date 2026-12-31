"""Changing how the desktop looks: background, light or dark, accent colour, themes, icons and pointers."""
import configparser
import json
import os
import re
import struct

from gi.repository import Gio, GLib

from . import prefs
from .system import BACKGROUND, INTERFACE, G, taskbar, taskbar_on

FITS = [("zoom", "Fill"), ("scaled", "Fit"), ("stretched", "Stretch"), ("wallpaper", "Tile"), ("centered", "Center"), ("spanned", "Span")]
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".svg", ".bmp", ".gif", ".avif", ".heic", ".jxl")
# Windows' own palette for solid backgrounds.
SOLID = ["#FF8C00", "#E81123", "#D13438", "#C30052", "#BF0077", "#9A0089", "#881798", "#744DA9", "#4C4A48", "#10893E", "#107C10", "#018574", "#2D7D9A", "#0063B1", "#6B69D6",
         "#8E8CD8", "#8764B8", "#038387", "#486860", "#525E54", "#7E735F", "#4A5459", "#515C6B", "#000000"]
YARU = [("", "Orange", "#E95420"), ("bark", "Bark", "#787859"), ("sage", "Sage", "#657B69"), ("olive", "Olive", "#4B8501"), ("viridian", "Viridian", "#03875B"),
        ("prussiangreen", "Prussian green", "#308280"), ("blue", "Blue", "#0073E5"), ("purple", "Purple", "#7764D8"), ("magenta", "Magenta", "#B34CB3"), ("red", "Red", "#DA3450")]
GNOME = [("blue", "Blue", "#3584E4"), ("teal", "Teal", "#2190A4"), ("green", "Green", "#3A944A"), ("yellow", "Yellow", "#C88800"), ("orange", "Orange", "#ED5B00"),
         ("red", "Red", "#E62D42"), ("pink", "Pink", "#D56199"), ("purple", "Purple", "#9141AC"), ("slate", "Slate", "#6F8396")]
# The palette of Windows for the accent colour, in its order.
WINDOWS = """FFB900 FF8C00 F7630C CA5010 DA3B01 EF6950 D13438 FF4343 E74856 E81123 EA005E C30052 E3008C BF0077 C239B3 9A0089 0078D4 0063B1 8E8CD8 6B69D6 8764B8 744DA9 B146C2 881798
0099BC 2D7D9A 00B7C3 038387 00B294 018574 00CC6A 10893E 7A7574 5D5A58 68768A 515C6B 567C73 486860 498205 107C10 767676 4C4A48 69797E 4A5459 647C64 525E54 847545 7E735F""".split()
NEAREST = {"blue": "blue", "teal": "prussiangreen", "green": "viridian", "yellow": "", "orange": "", "red": "red", "pink": "magenta", "purple": "purple", "slate": "sage"}


def uri_of(path):
    return Gio.File.new_for_path(path).get_uri()


def set_picture(path):
    s = G(BACKGROUND)
    for key in ("picture-uri", "picture-uri-dark"):
        s.set(key, uri_of(path))
    if s.get("picture-options") == "none":
        s.set("picture-options", "zoom")
    old = [p for p in prefs.load().get("pictures", []) if p != path]
    prefs.save(pictures=([path] + old)[:12])


def set_solid(colour):
    s = G(BACKGROUND)
    s.set("primary-color", colour)
    s.set("color-shading-type", "solid")
    s.set("picture-options", "none")


def recent(count, now=""):
    """Pictures used before, filled up with those that came with the system."""
    out = [now] if now else []
    out += prefs.load().get("pictures", [])
    for base in (GLib.get_user_data_dir() + "/backgrounds", "/usr/share/backgrounds"):
        for root, dirs, files in os.walk(base):
            dirs.sort()
            out += [os.path.join(root, f) for f in sorted(files) if f.lower().endswith(PICTURES)]
            if len(out) > 40:
                break
    seen, good = set(), []
    for p in out:
        if isinstance(p, str) and p not in seen and os.path.isfile(p):
            seen.add(p)
            good.append(p)
    return good[:count]


def _have(kind, name):
    dirs = [os.path.join(d, kind) for d in [GLib.get_user_data_dir()] + list(GLib.get_system_data_dirs())]
    return any(os.path.isdir(os.path.join(d, name)) for d in dirs)


def yaru():
    """(accent, dark) when Ubuntu's own theme is in use, else None."""
    name = G(INTERFACE).get("gtk-theme", "")
    if not name.startswith("Yaru"):
        return None
    parts = name.split("-")[1:]
    return next((p for p in parts if p != "dark"), ""), "dark" in parts


def dark():
    return G(INTERFACE).get("color-scheme") == "prefer-dark"


def _yaru_theme(accent, is_dark):
    s = G(INTERFACE)
    name = "Yaru" + (f"-{accent}" if accent else "")
    full = name + ("-dark" if is_dark else "")
    if _have("themes", full):
        s.set("gtk-theme", full)
    if _have("icons", name) and s.get("icon-theme", "").startswith("Yaru"):
        s.set("icon-theme", full if _have("icons", full) else name)


def set_dark(on):
    s = G(INTERFACE)
    s.set("color-scheme", "prefer-dark" if on else "default")
    now, theme = yaru(), s.get("gtk-theme", "")
    if now:
        _yaru_theme(now[0], on)
    elif on and theme and not theme.endswith("-dark") and _have("themes", theme + "-dark"):
        s.set("gtk-theme", theme + "-dark")
    elif not on and theme.endswith("-dark") and _have("themes", theme[:-5]):
        s.set("gtk-theme", theme[:-5])


def accents():
    """[(id, name, colour)], and the present one."""
    s, now = G(INTERFACE), yaru()
    if s.has("accent-color"):
        return GNOME, s.get("accent-color")
    if now:
        return [a for a in YARU if _have("themes", "Yaru" + (f"-{a[0]}" if a[0] else ""))], now[0]
    return [], None


def set_accent(name):
    s = G(INTERFACE)
    if s.has("accent-color"):
        s.set("accent-color", name)
        if yaru():
            _yaru_theme(NEAREST.get(name, ""), dark())
    else:
        _yaru_theme(name, dark())


def everywhere():
    """Whether the taskbar and our apps go along with an accent colour of Windows' palette (accent.js of the taskbar)."""
    t = taskbar()
    return t.has("accent-everywhere") and taskbar_on() and t.get("accent-everywhere")


def set_windows_accent(colour):
    """One of Windows' palette or any other. The other apps of the desktop get the nearest they know."""
    taskbar().set("accent-auto", False)
    taskbar().set("accent-color", colour.lower())
    recent = [c for c in prefs.load().get("accents", []) if c != colour.lower()]
    prefs.save(accents=[colour.lower()] + recent[:5])
    others(colour)


def others(colour):
    names = accents()[0]
    if names:
        set_accent(min(names, key=lambda a: _apart(a[2], colour))[0])


def _apart(a, b):
    """How different two colours look; the hue counts most."""
    import colorsys
    (h1, l1, s1), (h2, l2, s2) = (colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))) for c in (a, b))
    hue = min(abs(h1 - h2), 1 - abs(h1 - h2)) * 2 * min(1, 2 * min(s1, s2))
    return 3 * hue + abs(s1 - s2) + .5 * abs(l1 - l2)


# ------------------------------------------------------------------------------ themes
# A theme is {name, picture or colour, fit, dark, accent, icons, cursor}; all but the name may be absent.
def nice_name(path):
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"[_-]+", " ", re.split(r"[_ -]by[_ -]", name)[0])
    name = re.sub(r"\b(\d{3,}x\d{3,}|wallpaper|d$)\b", " ", name, flags=re.I)
    name = " ".join(name.split())
    name = re.sub(r"(?i)^warty final ", "", name)
    return name[:1].upper() + name[1:] if name else "Picture"


def system_pictures():
    """Wallpapers that are installed, the system's own first, without grey and dimmed variants of others."""
    out = []
    bg = G(BACKGROUND)
    if bg:
        first = Gio.File.new_for_uri(bg.s.get_default_value("picture-uri").unpack()).get_path()
        if first and os.path.isfile(first) and not first.endswith(".xml"):
            out.append(first)
    for base in [GLib.get_user_data_dir()] + list(GLib.get_system_data_dirs()):
        for root, dirs, files in os.walk(os.path.join(base, "backgrounds")):
            dirs.sort()
            out += [os.path.join(root, f) for f in sorted(files)
                    if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and not re.search("grey|gray|dimmed", f, re.I)]
    return list(dict.fromkeys(out))


def look_of(path):
    """(dark, hue 0..360 or None) of a picture. Slow enough for a thread."""
    from PyQt5.QtCore import QSize, Qt
    from PyQt5.QtGui import QImageReader
    reader = QImageReader(path)
    reader.setScaledSize(QSize(48, 30))
    img = reader.read()
    if img.isNull():
        return None
    light, hues = 0.0, [0.0] * 24
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            light += c.lightnessF()
            if c.hsvHue() >= 0:
                hues[c.hsvHue() // 15 % 24] += c.hsvSaturationF() * c.valueF()
    total = img.width() * img.height()
    best = max(range(24), key=hues.__getitem__)
    name = os.path.basename(path).lower()
    is_dark = True if re.search(r"dark|night", name) else False if "light" in name and "lights" not in name and "bulb" not in name else light / total < .48
    return is_dark, (best * 15 + 7) if hues[best] > total * .03 else None


def _closest(hue, colours):
    from PyQt5.QtGui import QColor
    if hue is None or not colours:
        return colours[0][0] if colours else None
    live = [(k, QColor(c)) for k, _, c in colours if QColor(c).hsvSaturationF() > .4] or [(k, QColor(c)) for k, _, c in colours]
    return min(live, key=lambda x: min(abs(x[1].hsvHue() - hue), 360 - abs(x[1].hsvHue() - hue)))[0]


def ready_themes(colours, most=12):
    """Themes made from the installed wallpapers; colours: the accents to choose among. For a thread."""
    out, seen = [], set()
    for path in system_pictures():
        found = look_of(path)
        if not found:
            continue
        is_dark, hue = found
        name = nice_name(path)
        if name in seen:
            name += " (dark)" if is_dark else " (light)"
        if name in seen:
            continue
        seen.add(name)
        out.append(dict(name=name, picture=path, dark=is_dark, accent=_closest(hue, colours)))
        if len(out) >= most:
            break
    return out


def _themes_file():
    return os.path.join(os.path.dirname(prefs.FILE), "themes.json")


def saved_themes():
    try:
        with open(_themes_file(), encoding="utf-8") as f:
            return [t for t in json.load(f) if isinstance(t, dict) and isinstance(t.get("name"), str)]
    except (OSError, ValueError, TypeError):
        return []


def _write_themes(themes):
    path = _themes_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(themes, f, indent=1)
    os.replace(path + ".tmp", path)


def current_theme(name=""):
    bg, ui = G(BACKGROUND), G(INTERFACE)
    theme = dict(name=name, dark=dark(), accent=accents()[1], icons=ui.get("icon-theme"), cursor=ui.get("cursor-theme"))
    if bg.get("picture-options") == "none" or not bg.get("picture-uri"):
        theme["colour"] = bg.get("primary-color", "#000000")
    else:
        uri = bg.get("picture-uri-dark") if dark() and bg.get("picture-uri-dark") else bg.get("picture-uri")
        theme.update(picture=Gio.File.new_for_uri(uri).get_path() or "", fit=bg.get("picture-options"))
    return theme


def save_theme(name):
    _write_themes([t for t in saved_themes() if t["name"] != name] + [current_theme(name)])


def delete_theme(name):
    _write_themes([t for t in saved_themes() if t["name"] != name])


def apply_theme(theme):
    bg, ui = G(BACKGROUND), G(INTERFACE)
    set_dark(bool(theme.get("dark")))
    if theme.get("colour"):
        set_solid(theme["colour"])
    elif os.path.isfile(theme.get("picture", "")):
        set_picture(theme["picture"])
        if theme.get("fit") and theme["fit"] != "none":
            bg.set("picture-options", theme["fit"])
    if any(a[0] == theme.get("accent") for a in accents()[0]):
        set_accent(theme["accent"])
    if theme.get("icons") in icon_themes():
        ui.set("icon-theme", theme["icons"])
    if theme.get("cursor") in cursor_themes():
        ui.set("cursor-theme", theme["cursor"])


def is_current(theme, now=None):
    """Whether the desktop looks like this theme."""
    now = now or current_theme()
    same = ("colour",) if theme.get("colour") else ("picture",)
    if any(theme.get(k) != now.get(k) for k in same + ("dark",)):
        return False
    return all(theme.get(k) is None or theme[k] == now.get(k) for k in ("accent", "icons", "cursor"))


# ------------------------------------------------------------------- icons and pointers
def _icon_roots():
    return [os.path.join(GLib.get_home_dir(), ".icons")] + [os.path.join(d, "icons") for d in [GLib.get_user_data_dir()] + list(GLib.get_system_data_dirs())]


def _index(folder):
    c = configparser.RawConfigParser(strict=False)
    try:
        c.read(os.path.join(folder, "index.theme"), encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError, OSError):
        pass
    return c


def _themes(cursors):
    out = {}
    for root in _icon_roots():
        try:
            names = sorted(os.listdir(root), key=str.casefold)
        except OSError:
            continue
        for key in names:
            folder = os.path.join(root, key)
            if key in out or key in ("default", "hicolor", "locolor"):
                continue
            if cursors and not os.path.isdir(os.path.join(folder, "cursors")):
                continue
            c = _index(folder)
            if not cursors and (not c.get("Icon Theme", "Directories", fallback="") or c.get("Icon Theme", "Hidden", fallback="false") == "true"):
                continue
            out[key] = (c.get("Icon Theme", "Name", fallback=key) or key, folder)
    return dict(sorted(out.items(), key=lambda x: x[1][0].casefold()))


def icon_themes():
    """{id: (name, folder)} of the installed icon themes."""
    return _themes(False)


def cursor_themes():
    return _themes(True)


def icon_files(key, names, themes, size=48):
    """The file of each named icon in this theme or one it builds on; None when missing."""
    found, todo, seen = {}, [key], set()
    while todo and len(found) < len(names):
        key = todo.pop(0)
        if key in seen:
            continue
        seen.add(key)
        folders = [os.path.join(root, key) for root in _icon_roots() if os.path.isdir(os.path.join(root, key))]
        if not folders:
            continue
        c = _index(folders[0])
        subs = [s for s in c.get("Icon Theme", "Directories", fallback="").split(",") if s]

        def rank(sub):
            n = c.getint(sub, "Size", fallback=0) if c.get(sub, "Size", fallback="0").isdigit() else 0
            return (c.get(sub, "Scale", fallback="1") != "1", "symbolic" in sub, n < size, abs(n - size))
        for sub in sorted(subs, key=rank):
            for name in names:
                if name in found:
                    continue
                for folder in folders:
                    path = next((p for ext in (".svg", ".png") if os.path.isfile(p := os.path.join(folder, sub, name + ext))), None)
                    if path:
                        found[name] = path
                        break
        todo += [x.strip() for x in c.get("Icon Theme", "Inherits", fallback="").split(",") if x.strip()]
    return [found.get(n) for n in names]


def cursor_image(folder, names=("left_ptr", "default"), size=32):
    """(width, height, ARGB bytes) of one pointer of a theme, from its Xcursor file, or None."""
    for name in names:
        try:
            with open(os.path.join(folder, "cursors", name), "rb") as f:
                data = f.read(8 << 20)
            magic, header, _, count = struct.unpack_from("<4sIII", data, 0)
            if magic != b"Xcur":
                continue
            images = [struct.unpack_from("<III", data, header + 12 * i) for i in range(min(count, 512))]
            images = [(abs(sub - size), pos) for kind, sub, pos in images if kind == 0xFFFD0002]
            pos = min(images)[1]
            w, h = struct.unpack_from("<II", data, pos + 16)
            pixels = data[pos + 36:pos + 36 + w * h * 4]
            if 0 < w <= 512 and 0 < h <= 512 and len(pixels) == w * h * 4:
                return w, h, pixels
        except (OSError, struct.error, ValueError):
            pass
    return None
