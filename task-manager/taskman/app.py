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

from . import __version__, wayland
from .apps import DATA_DIRS
from .screens import FollowScale
from .settings import S
from .theme import T
from .widgets import FluentWindow, app_stylesheet

PAGES = ("processes", "performance", "history", "startup", "users", "details", "services", "settings")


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
    app.setApplicationName("Task Manager")
    app.setDesktopFileName("win11-task-manager")
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    S.load()
    T.changed.connect(lambda: app.setStyleSheet(app_stylesheet()))
    T.start(S["theme"])
    app.setFont(T.font())
    app.scale = FollowScale(app)
    paths = QIcon.themeSearchPaths()
    QIcon.setThemeSearchPaths(paths + [p for d in DATA_DIRS if os.path.isdir(p := d + "/icons") and p not in paths])
    if T.icon_theme():
        QIcon.setThemeName(T.icon_theme())      # for the icons of other programs
    QIcon.setFallbackThemeName("hicolor")
    app.watcher = InputWatcher()
    app.installEventFilter(app.watcher)
    return app


def server_name():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", f"win11-task-manager-{os.getuid()}")


def hand_over(page):
    """True when Task Manager is already open and has been brought to the front."""
    s = QLocalSocket()
    s.connectToServer(server_name())
    if not s.waitForConnected(300):
        return False
    s.write((page or "-").encode())
    s.waitForBytesWritten(300)
    s.disconnectFromServer()
    return True


def listen(window):
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.UserAccessOption)

    def visitor():
        c = server.nextPendingConnection()

        def said():
            page = bytes(c.readAll()).decode("ascii", "replace")
            window.bring_up()
            if page in PAGES:
                window.go(page)
        c.readyRead.connect(said)
        c.disconnected.connect(c.deleteLater)
    server.newConnection.connect(visitor)
    if not server.listen(server_name()):
        QLocalServer.removeServer(server_name())        # left over from a crash
        server.listen(server_name())
    return server


def main():
    from gi.repository import GLib
    parser = argparse.ArgumentParser(prog="win11-task-manager", description="A Windows 11 style task manager for Linux.")
    parser.add_argument("page", nargs="?", choices=PAGES, help="page to open")
    parser.add_argument("--version", action="version", version=f"Task Manager {__version__}")
    opts = parser.parse_args()
    app = create_app(sys.argv)
    if hand_over(opts.page):
        return 0
    # Without this an error in one action would close the whole program.
    sys.excepthook = lambda *exc: traceback.print_exception(*exc)
    from .window import TaskManager
    w = TaskManager(opts.page)
    w.server = listen(w)
    w.show()
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: w.close() or True)
    return app.exec_()
