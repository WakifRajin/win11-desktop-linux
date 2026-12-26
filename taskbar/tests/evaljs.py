"""Runs JavaScript in the isolated test shell and prints the result as JSON."""
import json
import os
import sys
from gi.repository import Gio, GLib

code = sys.argv[1]
if code.endswith(".js"):
    code = open(code).read()
if "await " in code or "return " in code:
    code = "(async () => {%s})()" % code
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
ok, value = bus.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval",
                          GLib.Variant("(s)", (code,)), None, 0, int(os.environ.get("EVAL_TIMEOUT", 60)) * 1000).unpack()
try:
    parsed = json.loads(value)
except ValueError:
    parsed = value
if isinstance(parsed, dict):
    for key, item in parsed.items():
        print(f"{key:52} {item}")
else:
    print(value)
sys.exit(0 if ok else 1)
