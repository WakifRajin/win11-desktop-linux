"""Sets the display scale in the test shell, as the Settings app would: setscale.py 2. Takes the nearest that the screen can have."""
import sys
from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
def call(method, args=None):
    return bus.call_sync("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
                         "org.gnome.Mutter.DisplayConfig", method, args, None, 0, 8000, None)
serial, monitors, logical, _ = call("GetCurrentState").unpack()
layout, x = [], 0
for spec, modes, _props in monitors:
    mode = next(m for m in modes if m[6].get("is-current"))
    scale = min(mode[5], key=lambda s: abs(s - float(sys.argv[1])))
    layout.append((x, 0, scale, 0, x == 0, [(spec[0], mode[0], {})]))
    x += mode[1]
call("ApplyMonitorsConfig", GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 1, layout, {})))
print("scale", call("GetCurrentState").unpack()[2][0][2])
