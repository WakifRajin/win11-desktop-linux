"""Arranges the displays of the test shell, as the Settings app would.
setlayout.py X,Y,SCALE[,main] ...     one for each display, in the order the shell lists them; "off" leaves one out"""
import sys
from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def call(method, args=None):
    return bus.call_sync("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
                         "org.gnome.Mutter.DisplayConfig", method, args, None, 0, 8000, None)


serial, monitors, _, _ = call("GetCurrentState").unpack()
layout = []
for (spec, modes, _props), want in zip(sorted(monitors), sys.argv[1:]):
    if want == "off":
        continue
    x, y, scale, *main = want.split(",")
    mode = next((m for m in modes if m[6].get("is-current")), None) or next((m for m in modes if m[6].get("is-preferred")), modes[0])
    layout.append((int(x), int(y), float(scale), 0, bool(main), [(spec[0], mode[0], {})]))
call("ApplyMonitorsConfig", GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 1, layout, {})))
print([m[:5] for m in call("GetCurrentState").unpack()[2]])
