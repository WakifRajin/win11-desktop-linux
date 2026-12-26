"""Application start-up."""
import argparse
import os
import signal
import sys

from PyQt5.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer
from PyQt5.QtGui import QIcon
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import QApplication

from . import __version__, catalog
from .theme import T
from .widgets import app_stylesheet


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
    if os.environ.get("DISPLAY") and not os.environ.get("QT_QPA_PLATFORM"):
        args += ["-platform", "xcb"]        # window shadows and snapping need X11 or XWayland
    app = QApplication(args)
    app.setApplicationName("win11-settings")     # also the class of the window
    app.setDesktopFileName("win11-settings")
    app.setStyle("Fusion")
    T.changed.connect(lambda: app.setStyleSheet(app_stylesheet()))
    T.start("system")
    app.setFont(T.font())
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


def hand_over(page):
    """True when Settings is already open and has been brought to the front."""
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
            page = catalog.resolve(bytes(c.readAll()).decode("ascii", "replace"))
            window.bring_up()
            if page:
                window.go(page)
        c.readyRead.connect(said)
        c.disconnected.connect(c.deleteLater)
    server.newConnection.connect(visitor)
    if not server.listen(server_name()):
        QLocalServer.removeServer(server_name())        # left over from a crash
        server.listen(server_name())
    return server


def main():
    parser = argparse.ArgumentParser(prog="win11-settings", description="Windows 11 style settings for Linux.",
                                     epilog="Pages: " + ", ".join(catalog.PAGES))
    parser.add_argument("page", nargs="?", help="page to open, also as ms-settings:PAGE")
    parser.add_argument("--version", action="version", version=f"Settings {__version__}")
    opts = parser.parse_args()
    page = catalog.resolve(opts.page) if opts.page else None
    if opts.page and not page:
        print(f"win11-settings: there is no page “{opts.page}”; opening Home.", file=sys.stderr)
    app = create_app(sys.argv)
    if hand_over(page):
        return 0
    from .window import SettingsWindow
    w = SettingsWindow(page or "home")
    w.server = listen(w)
    w.show()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: w.close())
    tick = QTimer()
    tick.start(1000)
    tick.timeout.connect(lambda: None)      # lets Python notice signals
    return app.exec_()
