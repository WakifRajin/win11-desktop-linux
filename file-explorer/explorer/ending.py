"""How the program ends."""
import os
import sys


def leave(code):
    """Ends the program at once when it had windows.

    PyQt would delete what is left of them one by one in any order, and now and then it touched one that had
    gone with another: a crash at closing. The system takes everything back anyway.
    """
    widgets = sys.modules.get("PyQt5.QtWidgets")
    app = widgets and widgets.QApplication.instance()
    if not app:
        sys.exit(code)
    from PyQt5 import sip
    from PyQt5.QtCore import QThreadPool
    from gi.repository import Gio
    QThreadPool.globalInstance().waitForDone(20000)     # something the user asked for just before closing
    Gio.Settings.sync()
    if app.platformName() == "xcb" and app.clipboard().ownsClipboard():
        sip.delete(app)         # hands what was copied to the desktop's clipboard manager, if there is one
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code or 0)
