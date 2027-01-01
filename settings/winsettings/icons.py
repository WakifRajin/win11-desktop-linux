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
    "open": '<path d="M2.2 11.8V4.4A1.4 1.4 0 0 1 3.6 3H6.2L7.8 4.6H12A1.4 1.4 0 0 1 13.4 6V6.6M2.4 12.6L4.3 7.6A1.4 1.4 0 0 1 5.6 6.7H13.6A.9 .9 0 0 1 14.4 7.9L12.9 12A1.6 1.6 0 0 1 11.4 13H2.9A.6 .6 0 0 1 2.4 12.6Z"/>',
    "window_new": '<path d="M7 13.4H3.6A1.6 1.6 0 0 1 2 11.8V4.2A1.6 1.6 0 0 1 3.6 2.6H12.4A1.6 1.6 0 0 1 14 4.2V7M2 5.6H14"/><path stroke="{a}" d="M9.4 14L14 9.4M10.6 9.2H14.2V12.8"/>',
    "document": '<path d="M9.2 1.8H4.6A1.4 1.4 0 0 0 3.2 3.2V12.8A1.4 1.4 0 0 0 4.6 14.2H11.4A1.4 1.4 0 0 0 12.8 12.8V5.4ZM9.2 1.8V4.4A1 1 0 0 0 10.2 5.4H12.8"/><path stroke="{a}" d="M5.6 8.4H10.4M5.6 10.9H9"/>',
    "gear": _gear(),
    "check": '<path stroke-width="1.4" d="M3 8.4L6.4 11.8L13 4.8"/>',
    "bullet": '<circle cx="8" cy="8" r="2.4" fill="{c}" stroke="none"/>',
    "info": '<circle cx="8" cy="8" r="6"/><path d="M8 7.4V11"/><circle cx="8" cy="5.2" r=".4" fill="{c}"/>',
    "warning": '<path d="M8 2.4L14.4 13.4H1.6ZM8 6.4V9.8"/><circle cx="8" cy="11.6" r=".35" fill="{c}"/>',
    "play": '<path d="M4.6 2.9L12.8 8L4.6 13.1Z"/>',
    "clock": '<circle cx="8" cy="8" r="6"/><path d="M8 4.4V8.2L10.6 9.8"/>',
    "menu": '<path d="M2.2 4H13.8M2.2 8H13.8M2.2 12H13.8"/>',
    "home_page": '<path d="M2.4 7.2L8 2.2L13.6 7.2V12.4A1.2 1.2 0 0 1 12.4 13.6H9.8V9.6H6.2V13.6H3.6A1.2 1.2 0 0 1 2.4 12.4Z"/>',
    "person": '<circle cx="8" cy="5.2" r="2.8"/><path d="M2.6 13.8A5.4 4.6 0 0 1 13.4 13.8Z"/>',
    "end": '<circle cx="8" cy="8" r="6"/><path d="M5.8 5.8L10.2 10.2M10.2 5.8L5.8 10.2"/>',
    "ok": '<circle cx="8" cy="8" r="6"/><path d="M5.2 8.2L7.2 10.2L10.9 6"/>',
    "view": '<rect x="2.2" y="2.6" width="11.6" height="10.8" rx="1.5"/><path d="M2.2 6H13.8M6.2 6V13.4"/>',
    "speed": '<path d="M3.6 12.2A6 6 0 1 1 12.4 12.2"/><path stroke="{a}" d="M8 9L5.6 5.4"/><circle cx="8" cy="9" r=".8"/>',
    "add": '<path d="M8 2.6V13.4M2.6 8H13.4"/>',
    "rename": '<path d="M9 3.8H3.4A1.5 1.5 0 0 0 1.9 5.3V10.7A1.5 1.5 0 0 0 3.4 12.2H9M13.2 3.9A1.5 1.5 0 0 1 14.2 5.3V10.7A1.5 1.5 0 0 1 13.2 12.1M4.1 10L5.9 5.9L7.7 10M4.7 8.7H7.1"/><path stroke="{a}" d="M11.1 2V14M9.7 2H12.5M9.7 14H12.5"/>',
    "delete": '<path d="M2.4 4H13.6M6.2 4V3.2A1.3 1.3 0 0 1 7.5 1.9H8.5A1.3 1.3 0 0 1 9.8 3.2V4M3.7 4L4.5 12.7A1.5 1.5 0 0 0 6 14.1H10A1.5 1.5 0 0 0 11.5 12.7L12.3 4M6.7 6.7V11.3M9.3 6.7V11.3"/>',
    "folder": '<path d="M1.9 11.6V4.6A1.5 1.5 0 0 1 3.4 3.1H5.9L7.6 4.8H12.6A1.5 1.5 0 0 1 14.1 6.3V11.6A1.5 1.5 0 0 1 12.6 13.1H3.4A1.5 1.5 0 0 1 1.9 11.6ZM1.9 6.9H5.9L7.6 4.8"/>',
    "eye": '<path d="M1.8 8.4C4 3.6 12 3.6 14.2 8.4"/><circle cx="8" cy="9" r="2.2"/>',
    "wallpaper": '<rect x="1.8" y="2.6" width="12.4" height="8.6" rx="1.5"/><path d="M5.4 13.8H10.6M8 11.2V13.8"/><path stroke="{a}" d="M2.4 9.8L6 6.6L8.6 9L10.2 7.6L13.6 10.4"/>',
    "mail": '<rect x="1.8" y="3.2" width="12.4" height="9.6" rx="1.6"/><path d="M2 4.8L8 8.8L14 4.8"/>',
    "bluetooth": '<path d="M4.4 5L11.4 11L8 14V2L11.4 5L4.4 11"/>',
    "star": '<path d="M8 1.9L9.9 5.8L14.2 6.4L11.1 9.4L11.8 13.7L8 11.7L4.2 13.7L4.9 9.4L1.8 6.4L6.1 5.8Z"/>',
    "back": '<path stroke-width="1.2" d="M13.6 8H2.6M7.2 3.2L2.4 8L7.2 12.8"/>',
    "link": '<path d="M6.6 3.2H4.4A1.6 1.6 0 0 0 2.8 4.8V11.6A1.6 1.6 0 0 0 4.4 13.2H11.2A1.6 1.6 0 0 0 12.8 11.6V9.4M9 2.6H13.4V7M13.2 2.8L7.8 8.2"/>',
    "display": '<rect x="1.8" y="2.6" width="12.4" height="8.8" rx="1.5"/><path d="M5.4 13.9H10.6M8 11.4V13.8"/>',
    "displays": '<rect x="1.4" y="4.8" width="8.6" height="6.4" rx="1.2"/><path d="M6 2.6H13A1.4 1.4 0 0 1 14.4 4V8.2A1.4 1.4 0 0 1 13 9.6H12.4M3.6 13.4H7.8"/>',
    "sound": '<path d="M7.6 3L4.6 5.7H2.8A.9 .9 0 0 0 1.9 6.6V9.4A.9 .9 0 0 0 2.8 10.3H4.6L7.6 13ZM10 6A2.9 2.9 0 0 1 10 10M11.9 4.2A5.4 5.4 0 0 1 11.9 11.8"/>',
    "mute": '<path d="M7.6 3L4.6 5.7H2.8A.9 .9 0 0 0 1.9 6.6V9.4A.9 .9 0 0 0 2.8 10.3H4.6L7.6 13ZM10.2 6.2L13.8 9.8M13.8 6.2L10.2 9.8"/>',
    "mic": '<rect x="5.8" y="1.8" width="4.4" height="7.8" rx="2.2"/><path d="M3.4 7.6A4.6 4.6 0 0 0 12.6 7.6M8 12.2V14.2"/>',
    "bell": '<path d="M3 11.4C4 10.2 4.1 9 4.1 6.6A3.9 3.9 0 0 1 11.9 6.6C11.9 9 12 10.2 13 11.4ZM6.4 11.6A1.6 1.6 0 0 0 9.6 11.6"/>',
    "moon": '<path d="M13.4 9.6A5.7 5.7 0 1 1 6.4 2.6A4.6 4.6 0 0 0 13.4 9.6Z"/>',
    "sun": '<circle cx="8" cy="8" r="2.7"/><path d="M8 1.6V2.9M8 13.1V14.4M1.6 8H2.9M13.1 8H14.4M3.5 3.5L4.4 4.4M11.6 11.6L12.5 12.5M12.5 3.5L11.6 4.4M4.4 11.6L3.5 12.5"/>',
    "power": '<path d="M8 1.9V7.6M5 3.7A5.4 5.4 0 1 0 11 3.7"/>',
    "battery": '<rect x="1.4" y="4.8" width="11.4" height="6.4" rx="1.5"/><path d="M14.6 7V9"/><rect x="3.2" y="6.6" width="5.6" height="2.8" rx=".4" fill="{c}" stroke="none"/>',
    "leaf": '<path d="M3 13C3.4 9.6 5.4 7.6 8.6 6.8M4 10.8C2.4 6 6.4 2.8 13.4 3C13.6 9.8 9.6 13 4.9 11.4"/>',
    "drive": '<path d="M3.6 3.4H12.4L14.2 8.6V11.4A1.4 1.4 0 0 1 12.8 12.8H3.2A1.4 1.4 0 0 1 1.8 11.4V8.6ZM1.9 8.8H14.1"/><circle cx="11.6" cy="10.8" r=".5" fill="{c}"/>',
    "windows": '<rect x="1.8" y="4.8" width="8.6" height="8.4" rx="1.4"/><path d="M5 4.6V4.2A1.4 1.4 0 0 1 6.4 2.8H12.8A1.4 1.4 0 0 1 14.2 4.2V9.4A1.4 1.4 0 0 1 12.8 10.8H10.6M1.8 7.4H10.4"/>',
    "smile": '<circle cx="8" cy="8" r="6"/><path d="M5.4 9.4a3 3 0 0 0 5.2 0"/><path d="M5.9 6.3v.3M10.1 6.3v.3" stroke-width="1.6"/>',
    "clipboard": '<path d="M5.6 3H4.2a1.4 1.4 0 0 0-1.4 1.4v8.4a1.4 1.4 0 0 0 1.4 1.4h7.6a1.4 1.4 0 0 0 1.4-1.4V4.4A1.4 1.4 0 0 0 11.8 3h-1.4"/><rect x="5.6" y="1.8" width="4.8" height="2.6" rx="1"/><path d="M5.6 7.6h4.8M5.6 10.6h3.2"/>',
    "snap": '<rect x="1.8" y="2.6" width="12.4" height="10.8" rx="1.6"/><path d="M8 2.6V13.4M8 8H14.2"/>',
    "remote": '<rect x="1.8" y="2.6" width="12.4" height="8.8" rx="1.5"/><path d="M5.4 13.9H10.6M8 11.4V13.8M5.2 5.4L7 7.2L5.2 9M10.8 5L9 6.8L10.8 8.6"/>',
    "printer": '<path d="M4.4 5.4V2.4H11.6V5.4M4.4 11.4H3.2A1.4 1.4 0 0 1 1.8 10V6.8A1.4 1.4 0 0 1 3.2 5.4H12.8A1.4 1.4 0 0 1 14.2 6.8V10A1.4 1.4 0 0 1 12.8 11.4H11.6"/><rect x="4.4" y="9" width="7.2" height="4.8" rx=".8"/>',
    "mouse": '<rect x="4.2" y="1.8" width="7.6" height="12.4" rx="3.8"/><path d="M8 4.4V6.8"/>',
    "touchpad": '<rect x="1.8" y="3" width="12.4" height="10" rx="1.6"/><path d="M1.8 9.8H14.2M8 9.8V13"/>',
    "keyboard": '<rect x="1.4" y="3.8" width="13.2" height="8.4" rx="1.5"/><path d="M4 6.4H4.1M6.6 6.4H6.7M9.2 6.4H9.3M11.8 6.4H11.9M4 8.4H4.1M11.8 8.4H11.9M5.4 10.1H10.6"/>',
    "headphones": '<path d="M2.6 10V8.2A5.4 5.4 0 0 1 13.4 8.2V10"/><rect x="2" y="9" width="3" height="4.6" rx="1.2"/><rect x="11" y="9" width="3" height="4.6" rx="1.2"/>',
    "dial": '<path d="M4.6 2.2L6.4 2.6L7.2 5.4L5.8 6.8C6.5 8.3 7.7 9.5 9.2 10.2L10.6 8.8L13.4 9.6L13.8 11.4C13.8 12.8 12.8 13.8 11.4 13.8C6.4 13.4 2.6 9.6 2.2 4.6C2.2 3.2 3.2 2.2 4.6 2.2Z"/>',
    "phone": '<rect x="4.4" y="1.6" width="7.2" height="12.8" rx="1.5"/><path d="M7.2 12.4H8.8"/>',
    "gamepad": '<path d="M5 4.4H11A3.7 3.7 0 0 1 11 11.8C9.8 11.8 9.4 10.6 8 10.6S6.2 11.8 5 11.8A3.7 3.7 0 0 1 5 4.4ZM4 8.1H6.4M5.2 6.9V9.3"/><circle cx="10.8" cy="8.1" r=".6" fill="{c}"/>',
    "laptop": '<rect x="3" y="3.2" width="10" height="7" rx="1.2"/><path d="M1.4 12.6H14.6"/>',
    "play_disc": '<circle cx="8" cy="8" r="6"/><path d="M6.6 5.6L10.6 8L6.6 10.4Z"/>',
    "wifi": '<path d="M1.8 6.4A8.8 8.8 0 0 1 14.2 6.4M3.9 8.7A5.8 5.8 0 0 1 12.1 8.7M6 10.9A2.8 2.8 0 0 1 10 10.9"/><circle cx="8" cy="12.7" r=".6" fill="{c}"/>',
    "wifi3": '<path d="M3.9 8.7A5.8 5.8 0 0 1 12.1 8.7M6 10.9A2.8 2.8 0 0 1 10 10.9"/><path stroke-opacity=".3" d="M1.8 6.4A8.8 8.8 0 0 1 14.2 6.4"/><circle cx="8" cy="12.7" r=".6" fill="{c}"/>',
    "wifi2": '<path d="M6 10.9A2.8 2.8 0 0 1 10 10.9"/><path stroke-opacity=".3" d="M1.8 6.4A8.8 8.8 0 0 1 14.2 6.4M3.9 8.7A5.8 5.8 0 0 1 12.1 8.7"/><circle cx="8" cy="12.7" r=".6" fill="{c}"/>',
    "wifi1": '<path stroke-opacity=".3" d="M1.8 6.4A8.8 8.8 0 0 1 14.2 6.4M3.9 8.7A5.8 5.8 0 0 1 12.1 8.7M6 10.9A2.8 2.8 0 0 1 10 10.9"/><circle cx="8" cy="12.7" r=".6" fill="{c}"/>',
    "qr": '<rect x="2.3" y="2.3" width="4.2" height="4.2"/><rect x="9.5" y="2.3" width="4.2" height="4.2"/><rect x="2.3" y="9.5" width="4.2" height="4.2"/>'
          '<g fill="{c}" stroke="none"><rect x="3.8" y="3.8" width="1.2" height="1.2"/><rect x="11" y="3.8" width="1.2" height="1.2"/><rect x="3.8" y="11" width="1.2" height="1.2"/>'
          '<rect x="9" y="9" width="1.7" height="1.7"/><rect x="12.5" y="9" width="1.7" height="1.7"/><rect x="10.75" y="10.75" width="1.7" height="1.7"/>'
          '<rect x="9" y="12.5" width="1.7" height="1.7"/><rect x="12.5" y="12.5" width="1.7" height="1.7"/></g>',
    "cellular": '<path d="M2.6 13.2V11M5.3 13.2V9M8 13.2V7"/><path stroke="{a}" d="M10.7 13.2V4.8M13.4 13.2V2.6"/>',
    "ethernet": '<rect x="1.8" y="2.6" width="12.4" height="8.6" rx="1.4"/><path d="M5.2 11.2V8.4H10.8V11.2M8 11.4V14.2M4.6 14.2H11.4"/>',
    "vpn": '<path d="M8 1.7L13.4 3.7V7.8C13.4 11 11.2 13.2 8 14.4C4.8 13.2 2.6 11 2.6 7.8V3.7Z"/><rect x="5.6" y="7" width="4.8" height="3.8" rx=".8"/><path d="M6.6 7V6.2A1.4 1.4 0 0 1 9.4 6.2V7"/>',
    "hotspot": '<circle cx="8" cy="8" r="1.1"/><path d="M5.3 10.7A3.8 3.8 0 1 1 10.7 10.7M3.4 12.6A6.5 6.5 0 1 1 12.6 12.6"/>',
    "airplane": '<path d="M8 1.6C7.2 1.6 6.8 2.6 6.8 3.6V6L1.8 9.2V10.7L6.8 9.2V12.2L5.2 13.4V14.5L8 13.8L10.8 14.5V13.4L9.2 12.2V9.2L14.2 10.7V9.2L9.2 6V3.6C9.2 2.6 8.8 1.6 8 1.6Z"/>',
    "globe": '<circle cx="8" cy="8" r="6"/><path d="M2.2 8H13.8M8 2C5.2 5 5.2 11 8 14C10.8 11 10.8 5 8 2"/>',
    "picture": '<rect x="1.9" y="2.8" width="12.2" height="10.4" rx="1.6"/><path d="M2.4 11.8L6.2 8L9 10.8L10.6 9.2L13.6 12"/><circle cx="10.8" cy="5.9" r="1"/>',
    "palette": '<path d="M8 2A6 6 0 1 0 8.6 14C10 13.9 9.6 12.6 9.3 11.8C8.9 10.7 9.7 9.8 10.8 9.8H12.2A1.9 1.9 0 0 0 14 7.8A6 6 0 0 0 8 2Z"/><g fill="{c}" stroke="none"><circle cx="5.2" cy="6.4" r=".9"/><circle cx="8" cy="4.8" r=".9"/><circle cx="10.9" cy="6.2" r=".9"/><circle cx="4.8" cy="9.4" r=".9"/></g>',
    "transparency": '<path d="M2.5 4A1.5 1.5 0 0 1 4 2.5H9A1.5 1.5 0 0 1 10.500 4V9A1.5 1.5 0 0 1 9 10.500H4A1.5 1.5 0 0 1 2.5 9ZM10.500 5.500H12A1.5 1.5 0 0 1 13.500 7V12A1.5 1.5 0 0 1 12 13.500H7A1.5 1.5 0 0 1 5.500 12V10.500M7.200 13.300L13.300 7.200M5.800 10.700L10.700 5.800"/>',
    "brush": '<path d="M13.8 2.2C10.6 3.4 7.8 6 6.6 8.6L7.9 9.9C10.4 8.6 12.8 5.6 13.8 2.2ZM6.2 9.2A2.4 2.4 0 0 0 3.6 11.4C3.4 12.6 2.8 13.2 2 13.6C4.4 14.4 7.4 13.4 7.4 10.6"/>',
    "lock": '<rect x="3.2" y="6.8" width="9.6" height="7" rx="1.4"/><path d="M5.2 6.8V4.8A2.8 2.8 0 0 1 10.8 4.8V6.8M8 9.6V11"/>',
    "taskbar": '<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.6"/><path d="M1.8 10.2H14.2M6.4 11.7H9.6"/>',
    "apps": '<rect x="2.2" y="2.2" width="4.8" height="4.8" rx="1.1"/><rect x="2.2" y="9" width="4.8" height="4.8" rx="1.1"/><rect x="9" y="9" width="4.8" height="4.8" rx="1.1"/><path d="M11.4 1.9L14.1 4.6L11.4 7.3L8.7 4.6Z"/>',
    "defaults": '<path d="M5.4 4H13.8M5.4 8H13.8M5.4 12H9"/><path d="M1.8 4L2.6 4.8L4 3.2M1.8 8L2.6 8.8L4 7.2M10.6 12L11.8 13.2L14.2 10.6"/>',
    "startup": '<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.6"/><path d="M8 5V10.6M5.7 8.4L8 10.7L10.3 8.4"/>',
    "key": '<circle cx="10.4" cy="5.6" r="3.6"/><path d="M7.8 8.2L2.4 13.6V14H4.8V12.6H6.2V11.2H7.6L9 9"/><circle cx="11.4" cy="4.6" r=".5" fill="{c}"/>',
    "people": '<circle cx="6" cy="5.4" r="2.5"/><path d="M1.6 13A4.4 4 0 0 1 10.4 13Z"/><path d="M10.2 3.2A2.3 2.3 0 0 1 10.6 7.6M12 9.4A3.8 3.8 0 0 1 14.4 12.8H12.4"/>',
    "calendar": '<rect x="2.2" y="2.8" width="11.6" height="11" rx="1.6"/><path d="M2.2 6.2H13.8M5.2 1.8V3.6M10.8 1.8V3.6"/>',
    "language": '<path d="M1.6 13L4.8 4.6L8 13M2.7 10.2H6.9M8.4 3.6H14.6M11.5 2V3.6M13.4 3.8C12.8 6.4 11.2 8.4 8.8 9.4M9.6 5.4C10.4 7.4 12 8.8 14.2 9.4"/>',
    "text": '<path d="M1.8 12.8L5.4 3.4L9 12.8M3 9.8H7.8M10 12.8L12.2 7L14.4 12.8M10.7 11H13.7"/>',
    "cursor": '<path d="M4 2L12.8 9.2H8.6L6.4 13.4Z"/>',
    "contrast": '<circle cx="8" cy="8" r="6"/><path fill="{c}" stroke="none" d="M8 2A6 6 0 0 1 8 14Z"/>',
    "magnifier": '<circle cx="6.8" cy="6.8" r="4.6"/><path d="M10.2 10.2L14 14M4.8 6.8H8.8M6.8 4.8V8.8"/>',
    "narrator": '<rect x="1.6" y="3" width="9.4" height="8" rx="1.4"/><path d="M4 13.4H8.6M12.4 5.4A3.4 3.4 0 0 1 12.4 9.8M14 3.8A5.8 5.8 0 0 1 14 11.4"/>',
    "sparkle": '<path d="M6.8 2.4C7.2 5.6 8.4 6.8 11.6 7.2C8.4 7.6 7.2 8.8 6.8 12C6.4 8.8 5.2 7.6 2 7.2C5.2 6.8 6.4 5.6 6.8 2.4ZM12.2 10.2C12.4 11.6 12.8 12 14.2 12.2C12.8 12.4 12.4 12.8 12.2 14.2C12 12.8 11.6 12.4 10.2 12.2C11.6 12 12 11.6 12.2 10.2Z"/>',
    "access": '<circle cx="8" cy="3.2" r="1.5"/><path d="M2.8 5.6C6 7 10 7 13.2 5.6M6.4 6.6V9.4L4.8 14M9.6 6.6V9.4L11.2 14M6.6 9.8H9.4"/>',
    "shield": '<path d="M8 1.7L13.4 3.7V7.8C13.4 11 11.2 13.2 8 14.4C4.8 13.2 2.6 11 2.6 7.8V3.7Z"/>',
    "location": '<path d="M8 14.2C5 10.8 3.4 8.6 3.4 6.4A4.6 4.6 0 0 1 12.6 6.4C12.6 8.6 11 10.8 8 14.2Z"/><circle cx="8" cy="6.4" r="1.7"/>',
    "camera": '<path d="M5.4 4L6.4 2.6H9.6L10.6 4H12.6A1.6 1.6 0 0 1 14.2 5.6V11.4A1.6 1.6 0 0 1 12.6 13H3.4A1.6 1.6 0 0 1 1.8 11.4V5.6A1.6 1.6 0 0 1 3.4 4Z"/><circle cx="8" cy="8.4" r="2.5"/>',
    "history": '<path d="M2.7 5.6A5.8 5.8 0 1 1 2.2 8.4M2.4 2.6V5.8H5.6M8 5V8.4L10.4 9.8"/>',
    "update": '<path d="M13.6 7A5.7 5.7 0 0 0 3.6 4.4M3.2 1.9V4.8H6.1M2.4 9A5.7 5.7 0 0 0 12.4 11.6M12.8 14.1V11.2H9.9"/>',
    "scale": '<path d="M9.4 2.4H13.6V6.6M13.4 2.6L9 7M6.6 13.6H2.4V9.4M2.6 13.4L7 9"/>',
    "resolution": '<rect x="1.8" y="3" width="12.4" height="10" rx="1.5"/><path d="M4.2 7.4V5.4H6.2M11.8 8.6V10.6H9.8"/>',
    "rotate": '<rect x="1.8" y="6.6" width="7.4" height="7.2" rx="1.2"/><path d="M6.2 4.4A5 5 0 0 1 13.6 10M12 8.4L13.7 10.2L15.2 8.2"/>',
    "rate": '<rect x="1.8" y="3" width="12.4" height="10" rx="1.5"/><path d="M4 8H5.8L7 5.6L9 10.4L10.2 8H12"/>',
    "music": '<path d="M6 12V3.6L13 2.2V10.6"/><circle cx="4.2" cy="12" r="1.8"/><circle cx="11.2" cy="10.6" r="1.8"/>',
    "video": '<rect x="1.6" y="3.8" width="9" height="8.4" rx="1.6"/><path d="M10.6 7.2L14.4 4.8V11.2L10.6 8.8"/>',
    "download": '<path d="M8 2.2V10.4M4.6 7.2L8 10.6L11.4 7.2M2.8 13.4H13.2"/>',
    "sliders": '<path d="M2 5H8.4M12 5H14M2 11H4M7.6 11H14"/><circle cx="10.2" cy="5" r="1.7"/><circle cx="5.8" cy="11" r="1.7"/>',
    "mixer": '<path d="M3.6 2.4V7M3.6 10.6V13.6M8 2.4V4.4M8 8V13.6M12.4 2.4V8.4M12.4 12V13.6"/><circle cx="3.6" cy="8.8" r="1.7"/><circle cx="8" cy="6.2" r="1.7"/><circle cx="12.4" cy="10.2" r="1.7"/>',
    "plug": '<path d="M5.4 1.8V5M10.6 1.8V5M3.6 5H12.4V7.4A4.4 4.4 0 0 1 3.6 7.4ZM8 11.8V14.2"/>',
    "signout": '<path d="M9.4 2.6H4.4A1.6 1.6 0 0 0 2.8 4.2V11.8A1.6 1.6 0 0 0 4.4 13.4H9.4M6.6 8H14M11.2 5.2L14 8L11.2 10.8"/>',
    "question": '<circle cx="8" cy="8" r="6"/><path d="M6.2 6.4A1.8 1.8 0 1 1 8.8 8C8.2 8.3 8 8.7 8 9.4"/><circle cx="8" cy="11.3" r=".4" fill="{c}"/>',
    "chip": '<rect x="4" y="4" width="8" height="8" rx="1.2"/><rect x="6.4" y="6.4" width="3.2" height="3.2" rx=".5"/><path d="M6 2V4M10 2V4M6 12V14M10 12V14M2 6H4M2 10H4M12 6H14M12 10H14"/>',
    "tag": '<path d="M2.2 3.6A1.4 1.4 0 0 1 3.6 2.2H7.6L14 8.6L8.6 14L2.2 7.6Z"/><circle cx="5.2" cy="5.2" r=".8"/>',
    "lid": '<path d="M3 8.6L4.6 2.8H13.4L12 8.6M1.6 12.8H12.2A1.4 1.4 0 0 0 13.6 11.4V8.6H3A1.4 1.4 0 0 0 1.6 10Z"/>',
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


def _cog(r_out, r_in, teeth=8):
    """Outline of a toothed wheel around 24,24 with softened teeth."""
    pts = []
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        for da, r in ((-.29, r_in), (-.19, r_out), (.19, r_out), (.29, r_in)):
            pts.append(f"{24 + r * math.sin(a + da):.2f} {24 - r * math.cos(a + da):.2f}")
    return "M" + " L".join(pts) + "Z"


APP_ICON = _svg(
    '<defs>' + _grad("o", (0, "#8FA3B8"), (1, "#4B5F76")) + _grad("i", (0, "#46B9F5"), (1, "#0B63B5")) + '</defs>'
    f'<path d="{_cog(20.2, 16)}" fill="url(#o)" stroke="url(#o)" stroke-width="3.4" stroke-linejoin="round"/>'
    '<circle cx="24" cy="24" r="12.6" fill="#E9F0F6"/><circle cx="24" cy="24" r="9.6" fill="url(#i)"/><circle cx="24" cy="24" r="4" fill="#FFFFFF"/>', 48)

ART = {
    "app_icon": APP_ICON,
    "home": _svg('<defs>' + _grad("r", (0, "#F0603A"), (1, "#C93A1B")) + _grad("w", (0, "#FFE3C2"), (1, "#F6B26B")) + '</defs>'
                 '<path d="M8 22V38A4 4 0 0 0 12 42H36A4 4 0 0 0 40 38V22L24 9Z" fill="url(#w)"/><rect x="19" y="27" width="10" height="15" rx="1.5" fill="#8A4B2A"/>'
                 '<path d="M5 24.5L24 8L43 24.5" fill="none" stroke="url(#r)" stroke-width="5.4" stroke-linecap="round" stroke-linejoin="round"/>', 48),
    "system": _svg('<defs>' + _grad("a", (0, "#3FB3F7"), (1, "#0A66C2")) + '</defs><rect x="5" y="8" width="38" height="25" rx="4" fill="#5B6B7D"/>'
                   '<rect x="8" y="11" width="32" height="19" rx="1.6" fill="url(#a)"/><path d="M2.5 35.5H45.5L43.6 38.8A3 3 0 0 1 41 40.2H7A3 3 0 0 1 4.4 38.8Z" fill="#8796A7"/>', 48),
    "bluetooth": _svg('<defs>' + _grad("a", (0, "#2A8CF0"), (1, "#0B55C4")) + '</defs><rect x="11" y="4" width="26" height="40" rx="13" fill="url(#a)"/>'
                      '<path d="M17.4 17.6L30 30.2L24 36V12L30 17.8L17.4 30.4" fill="none" stroke="#FFF" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>', 48),
    "network": _svg('<defs>' + _grad("a", (0, "#5BD5F2"), (1, "#0E86C8")) + '</defs><path d="M24 41L3.8 18.6A30 30 0 0 1 44.2 18.6Z" fill="#8FA3B8" fill-opacity=".45"/>'
                    '<path d="M24 41L11 26.6A19 19 0 0 1 37 26.6Z" fill="url(#a)"/><path d="M24 41L3.8 18.6A30 30 0 0 1 44.2 18.6L40.6 22.6A25 25 0 0 0 7.4 22.6Z" fill="url(#a)"/>', 48),
    "personalization": _svg('<defs>' + _grad("h", (0, "#F6B73C"), (1, "#D9801A")) + _grad("b", (0, "#4CC2FF"), (1, "#1368C4")) + '</defs>'
                            '<path d="M42.6 5.4A4.4 4.4 0 0 0 36.4 5.4L19.6 22.6L25.4 28.4L42.6 11.6A4.4 4.4 0 0 0 42.6 5.4Z" fill="url(#h)"/>'
                            '<path d="M18.6 24.4A9.6 9.6 0 0 0 9 34C9 38.4 7 41 4.4 42.6C13.6 45.4 25.6 41.8 24.8 30.4Z" fill="url(#b)"/>', 48),
    "apps": _svg('<defs>' + _grad("a", (0, "#8C9DB0"), (1, "#5C6E83")) + _grad("b", (0, "#4CC2FF"), (1, "#1172CE")) + '</defs>'
                 '<rect x="6" y="6" width="16" height="16" rx="3.4" fill="url(#a)"/><rect x="6" y="26" width="16" height="16" rx="3.4" fill="url(#a)"/>'
                 '<rect x="26" y="26" width="16" height="16" rx="3.4" fill="url(#a)"/><rect x="27.2" y="5.2" width="14" height="14" rx="2.6" fill="url(#b)" transform="rotate(45 34.2 13)"/>', 48),
    "accounts": _svg('<defs>' + _grad("a", (0, "#4FD1A5"), (1, "#138A64")) + '</defs><circle cx="24" cy="15" r="9.6" fill="url(#a)"/>'
                     '<path d="M8 38.6C8 32 13 28 24 28S40 32 40 38.6A4.4 4.4 0 0 1 35.6 43H12.4A4.4 4.4 0 0 1 8 38.6Z" fill="url(#a)"/>', 48),
    "time": _svg('<defs>' + _grad("a", (0, "#4FB6F5"), (1, "#0F62B8")) + '</defs><circle cx="22" cy="22" r="17.6" fill="url(#a)"/>'
                 '<path d="M22 11.6V22.6L29.4 27" fill="none" stroke="#FFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
                 '<rect x="27" y="28" width="17.6" height="15.6" rx="3.4" fill="#F4F7FA" stroke="#6B7E93" stroke-width="1.4"/>'
                 '<path d="M31.4 40L35.8 31.6L40.2 40M33 37.2H38.6" fill="none" stroke="#33475C" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>', 48),
    "accessibility": _svg('<defs>' + _grad("a", (0, "#46A6F2"), (1, "#0D5DB5")) + '</defs><circle cx="24" cy="8.6" r="5" fill="url(#a)"/>'
                          '<path d="M8.6 16.8C18.6 21 29.4 21 39.4 16.8M19 20.4V28.4L14.6 42M29 20.4V28.4L33.4 42M19.4 28.6H28.6V22H19.4Z" fill="url(#a)" stroke="url(#a)" stroke-width="5.2" stroke-linecap="round" stroke-linejoin="round"/>', 48),
    "privacy": _svg('<defs>' + _grad("a", (0, "#A9B6C4"), (1, "#5E7186")) + _grad("b", (0, "#C6D0DA"), (1, "#7D8FA3")) + '</defs>'
                    '<path d="M24 4L41 10.4V23C41 33 34 40 24 44C14 40 7 33 7 23V10.4Z" fill="url(#a)"/><path d="M24 4L41 10.4V23C41 33 34 40 24 44Z" fill="url(#b)" fill-opacity=".75"/>', 48),
    "update": _svg('<defs>' + _grad("a", (0, "#46B9F5"), (1, "#0B63B5")) + '</defs><circle cx="24" cy="24" r="19.4" fill="url(#a)"/>'
                   '<path d="M33.6 21.4A10.2 10.2 0 0 0 15.6 17.6M15 12.6V18.2H20.6M14.4 26.6A10.2 10.2 0 0 0 32.4 30.4M33 35.4V29.8H27.4" fill="none" stroke="#FFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>', 48),
    "exe": _svg('<defs>' + _grad("w", (0, "#FFFFFF"), (1, "#E6EAEF")) + '</defs><rect x="4.5" y="8" width="39" height="32" rx="3" fill="url(#w)" stroke="#A8AFB8"/><path d="M4.5 11A3 3 0 0 1 7.5 8H40.5A3 3 0 0 1 43.5 11V15.4H4.5Z" fill="#2B88D9"/><g fill="#FFF"><circle cx="33" cy="11.7" r="1.1"/><circle cx="36.6" cy="11.7" r="1.1"/><circle cx="40.2" cy="11.7" r="1.1"/></g><rect x="9" y="20" width="12" height="14" rx="1.5" fill="#9CCBF1"/><path d="M25 22H39M25 27H39M25 32H34" stroke="#A8AFB8" stroke-width="1.8" stroke-linecap="round"/>', 48),
    "user": _svg('<defs>' + _grad("u", (0, "#8FA3B8"), (1, "#5C6E83")) + '</defs><circle cx="24" cy="24" r="24" fill="url(#u)"/><circle cx="24" cy="18.6" r="8" fill="#FFF"/><path d="M9.4 40C10.6 32.6 16 29.6 24 29.6S37.4 32.6 38.6 40A24 24 0 0 1 9.4 40Z" fill="#FFF"/>', 48),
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
