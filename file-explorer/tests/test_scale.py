"""The desktop icons cover the display after its scale changed, however the two messages about it arrive.
Needs an X screen of its own that can change its size, such as a rooted Xwayland: DISPLAY=:N python3 test_scale.py --private-screen"""
import os
import struct
import subprocess
import sys
import tempfile

if "--private-screen" not in sys.argv:
    print("skipped: run on a private X screen with --private-screen")
    sys.exit(0)
HOME = tempfile.mkdtemp(prefix="explorer-scale-", dir=os.environ.get("EXPLORER_TEST_DIR"))
os.environ.update(HOME=HOME, XDG_DATA_HOME=HOME + "/.data", XDG_CONFIG_HOME=HOME + "/.config", XDG_CACHE_HOME=HOME + "/.cache", QT_QPA_PLATFORM="xcb")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from Xlib import X, display  # noqa: E402
from Xlib.protocol import event  # noqa: E402

d = display.Display()
root = d.screen().root
owner, atom, serial = root.create_window(0, 0, 1, 1, 0, X.CopyFromParent), d.intern_atom, [0]


def dpi(value):
    """What gsd-xsettings does."""
    serial[0] += 1
    name = b"Xft/DPI"
    data = struct.pack("<BxxxII", 0, serial[0], 1) + struct.pack("<BxH", 0, len(name)) + name + b"\0" + struct.pack("<Ii", serial[0], value * 1024)
    owner.change_property(atom("_XSETTINGS_SETTINGS"), atom("_XSETTINGS_SETTINGS"), 8, data)
    d.sync()


dpi(96)
owner.set_selection_owner(atom("_XSETTINGS_S0"), X.CurrentTime)
root.send_event(event.ClientMessage(window=root, client_type=atom("MANAGER"), data=(32, [0, atom("_XSETTINGS_S0"), owner.id, 0, 0])), event_mask=X.StructureNotifyMask)
d.sync()


def mode(size):
    out = subprocess.run(["xrandr"], check=True, capture_output=True, text=True).stdout
    subprocess.run(["xrandr", "--output", next(l.split()[0] for l in out.splitlines() if " connected" in l), "--mode", size], check=True)


SMALL, LARGE = sys.argv[sys.argv.index("--private-screen") + 1:][:2] or ("1920x1080", "3840x2160")
mode(SMALL)
from PyQt5.QtCore import QEventLoop, QTimer  # noqa: E402
from explorer.app import create_app  # noqa: E402
from explorer.desktop import Desk, S  # noqa: E402


def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec_()


app = create_app(["x"])
app.setQuitOnLastWindowClosed(False)
S.share()
desk = Desk()
desk.appear()
spin(600)


def real():
    g = d.create_resource_object("window", int(desk.panes[0].winId())).get_geometry()
    return f"{g.width}x{g.height}"


assert real() == SMALL, real()
bad = 0
for first, delays in (("dpi", (0, 20, 40, 60, 80, 100, 120, 140, 160, 180, 200, 230, 400)), ("size", (0, 60, 120, 180, 400))):
    for delay in delays:
        for size, value in ((LARGE, 192), (SMALL, 96)):
            steps = [lambda: dpi(value), lambda: mode(size)]
            for step in steps if first == "dpi" else steps[::-1]:
                step()
                spin(delay)
            spin(650)
            ok = real() == size and abs(desk.panes[0].width() * value / 96 - int(size.split("x")[0])) < 2
            bad += not ok
            if not ok:
                print("FAIL", first, "first,", delay, "ms:", real(), "instead of", size, desk.panes[0].size())
print("OK" if not bad else f"{bad} wrong", flush=True)
os._exit(bool(bad))
