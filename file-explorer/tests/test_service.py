"""Who answers "Show in folder", on a private bus: dbus-run-session -- python3 test_service.py"""
import os
import subprocess
import sys
import tempfile
import time

if os.environ.get("DBUS_SESSION_BUS_ADDRESS", "").startswith("unix:path=/run/user/"):
    sys.exit("Not on the real session, it would take over \"Show in folder\": dbus-run-session -- python3 " + sys.argv[0])

HOME = tempfile.mkdtemp()
os.environ.update(HOME=HOME, XDG_DATA_HOME=HOME + "/data", XDG_CONFIG_HOME=HOME + "/config")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from explorer import defaults, service  # noqa: E402

OTHER = """
from gi.repository import Gio, GLib
Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.FileManager1", Gio.BusNameOwnerFlags.NONE, None, None, None)
GLib.MainLoop().run()"""


def until(fn, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.1)
    return False


def ours():
    return subprocess.Popen([service.LAUNCHER, "--service"])


os.makedirs(os.path.dirname(defaults.service_path()))
with open(defaults.service_path(), "w") as f:
    f.write(f"[D-BUS Service]\nName={service.NAME}\nExec=/x/win11-file-explorer --service\n")
other = subprocess.Popen([sys.executable, "-c", OTHER])
time.sleep(1)
first = ours()
time.sleep(1)
assert first.poll() is None and not defaults.service_running(), "waits while another file manager has the name"
other.kill()
assert until(defaults.service_running), "takes over when that one is gone"
second = ours()
assert until(lambda: second.poll() is not None), "a second one is not needed"
other = subprocess.Popen([sys.executable, "-c", OTHER])
time.sleep(1)
assert defaults.service_running(), "nobody takes the name away"
other.kill()
first.kill()
other = subprocess.Popen([sys.executable, "-c", OTHER])
time.sleep(1)
third = ours()
time.sleep(1)
os.remove(defaults.service_path())
other.kill()
assert until(lambda: third.poll() is not None), "switched off while waiting: it goes"
print("OK")
