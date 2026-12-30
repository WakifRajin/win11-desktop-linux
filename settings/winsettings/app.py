"""Application start-up."""
import argparse
import os
import signal
import sys
import traceback

from PyQt5.QtCore import QCoreApplication, QEvent, QObject, Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import QApplication

from . import __version__, catalog, finding, wayland
from .screens import FollowScale
from .theme import T
from .widgets import FluentWindow, app_stylesheet


class InputWatcher(QObject):
    """Focus rectangles appear only while the keyboard is being used, as on Windows."""

    def eventFilter(self, _, e):
        t = e.type()
        if t == QEvent.KeyPress and e.key() not in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            QApplication.instance().setProperty("kbd", True)
        elif t == QEvent.MouseButtonPress:
            QApplication.instance().setProperty("kbd", False)
        return False


def create_app(argv):
    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    args = [argv[0]]
    app = QApplication(args + wayland.platform())
    wayland.start(app, FluentWindow)
    app.setApplicationName("win11-settings")     # also the class of the window
    app.setDesktopFileName("win11-settings")
    app.setStyle("Fusion")
    T.changed.connect(lambda: app.setStyleSheet(app_stylesheet()))
    T.start("system")
    app.setFont(T.font())
    app.scale = FollowScale(app)
    paths = QIcon.themeSearchPaths()
    dirs = [os.path.expanduser("~/.local/share")] + (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    QIcon.setThemeSearchPaths(paths + [p for d in dirs if os.path.isdir(p := d + "/icons") and p not in paths])
    if T.icon_theme():
        QIcon.setThemeName(T.icon_theme())      # for the icons of other programs
    QIcon.setFallbackThemeName("hicolor")
    app.watcher = InputWatcher()
    app.installEventFilter(app.watcher)
    return app


def server_name():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", f"win11-settings-{os.getuid()}")


def hand_over(page, row=""):
    """True when Settings is already open and has been brought to the front."""
    s = QLocalSocket()
    s.connectToServer(server_name())
    if not s.waitForConnected(300):
        return False
    s.write((f"{page}#{row}" if page and row else page or "-").encode())
    s.waitForBytesWritten(300)
    s.disconnectFromServer()
    return True


def listen(window):
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.UserAccessOption)

    def visitor():
        c = server.nextPendingConnection()

        def said():
            page, row = finding.split(bytes(c.readAll()).decode("ascii", "replace"))
            window.bring_up()
            if page:
                window.go(page, focus=row)
        c.readyRead.connect(said)
        c.disconnected.connect(c.deleteLater)
    server.newConnection.connect(visitor)
    if not server.listen(server_name()):
        QLocalServer.removeServer(server_name())        # left over from a crash
        server.listen(server_name())
    return server


def main():
    from gi.repository import GLib
    parser = argparse.ArgumentParser(prog="win11-settings", description="Windows 11 style settings for Linux.",
                                     epilog="Pages: " + ", ".join(catalog.PAGES))
    parser.add_argument("page", nargs="?", help="page to open, also as ms-settings:PAGE, or PAGE#ROW to point at a setting on it")
    parser.add_argument("--version", action="version", version=f"Settings {__version__}")
    opts = parser.parse_args()
    page, row = finding.split(opts.page)
    if opts.page and not page:
        print(f"win11-settings: there is no page “{opts.page}”; opening Home.", file=sys.stderr)
    app = create_app(sys.argv)
    if hand_over(page, row):
        return 0
    # Without this an error in one action would close the whole program.
    sys.excepthook = lambda *exc: traceback.print_exception(*exc)
    from .window import SettingsWindow
    w = SettingsWindow(page or "home")
    w.server = listen(w)
    w.show()
    if row:
        w.go(page, focus=row)
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: w.close() or True)
    return app.exec_()
