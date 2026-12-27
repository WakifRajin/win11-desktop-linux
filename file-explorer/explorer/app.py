"""Application start-up."""
import argparse
import os
import signal
import sys
import traceback
from urllib.parse import unquote, urlparse

from PyQt5.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication

from . import __version__, fs, wayland
from .settings import S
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


def create_app(argv, native=True, name="win11-file-explorer"):
    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    args = [argv[0]]
    app = QApplication(args + wayland.platform(native))
    app.setApplicationName("File Explorer")
    app.setDesktopFileName(name)
    app.setStyle("Fusion")
    fs.init_known()
    S.load()
    if S["pins"] is None:
        S.put_quiet("pins", list(fs.KNOWN_ORDER))
    fs.Drives.start()
    T.changed.connect(lambda: app.setStyleSheet(app_stylesheet()))
    T.start(S["theme"])
    app.setFont(T.font())
    if T.icon_theme():
        QIcon.setThemeName(T.icon_theme())      # for the icons of other programs
    QIcon.setFallbackThemeName("hicolor")
    from .jobs import Clip
    from .screens import FollowScale
    from .widgets import FluentWindow
    wayland.start(app, FluentWindow)
    Clip.start()
    app.watcher = InputWatcher()
    app.scale = FollowScale(app)
    app.installEventFilter(app.watcher)
    return app


def to_location(text):
    """Command-line argument -> (location, path to select)."""
    if text in fs.VIRTUAL:
        return text, None
    if text.startswith("trash:"):
        return "trash:", None
    url = urlparse(text)
    path = unquote(url.path) if url.scheme == "file" else text
    path = os.path.abspath(os.path.expanduser(path))
    if os.path.isdir(path):
        return path, None
    return (os.path.dirname(path), path) if os.path.lexists(path) else (None, None)


def to_items(texts):
    """Files and folders to point out -> (the folders that hold them, their paths)."""
    folders, items = [], []
    for text in texts:
        loc, sel = to_location(text)
        if loc and not sel and fs.is_path(loc) and loc != "/":
            loc, sel = os.path.dirname(loc), loc        # a folder is shown in its parent, not opened
        if loc and loc not in folders:
            folders.append(loc)
        if sel:
            items.append(sel)
    return folders, items


def when_active(window, then, tries=20):
    """Run then once the window has focus; a dialog opened any earlier would lose the focus to it."""
    if window.isActiveWindow() or not tries:
        then()
    else:
        QTimer.singleShot(50, lambda: when_active(window, then, tries - 1))


def main():
    parser = argparse.ArgumentParser(prog="file-explorer", description="A Windows 11 style file explorer for Linux.")
    parser.add_argument("locations", nargs="*", help="folders to open in tabs, or a file to show in its folder")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--select", action="store_true", help="show the given files and folders selected in the folder they are in")
    how.add_argument("--properties", action="store_true", help="the same, and open their Properties")
    how.add_argument("--make-default", action="store_true", help='open folders with File Explorer, and "Show in folder" in other apps')
    how.add_argument("--undo-default", action="store_true", help="go back to your desktop's own file manager")
    how.add_argument("--pick", action="store_true", help=argparse.SUPPRESS)         # the Open and Save windows of other programs, see picker.py
    how.add_argument("--desktop", action="store_true", help="show the icons on the desktop")
    how.add_argument("--desktop-on", action="store_true", help="use File Explorer for the desktop icons, now and at every login")
    how.add_argument("--desktop-off", action="store_true", help="go back to your desktop's own icons")
    how.add_argument("--desktop-status", action="store_true", help="tell whether File Explorer shows the desktop icons")
    how.add_argument("--desktop-icon-settings", action="store_true", help="choose which system icons are on the desktop")
    how.add_argument("--desktop-restart", action="store_true", help=argparse.SUPPRESS)      # after an update
    how.add_argument("--desktop-native", action="store_true", help=argparse.SUPPRESS)       # started by the taskbar extension
    parser.add_argument("--version", action="version", version=f"File Explorer {__version__}")
    opts = parser.parse_args()
    if opts.make_default or opts.undo_default:
        from . import defaults
        return defaults.make_default() if opts.make_default else defaults.undo_default()
    if opts.desktop_on or opts.desktop_off or opts.desktop_status:
        from . import desktopmode
        return desktopmode.turn_on() if opts.desktop_on else desktopmode.turn_off() if opts.desktop_off else desktopmode.status()
    if opts.desktop_icon_settings:
        from . import desktopmode
        return desktopmode.icon_settings()
    if opts.desktop_restart:
        from . import desktopmode
        return desktopmode.restart()
    if opts.desktop or opts.desktop_native:
        from .desktop import main as desktop
        return desktop(opts.desktop_native)
    from gi.repository import GLib
    app = create_app(["win11-file-picker"], name="win11-file-picker") if opts.pick else create_app(sys.argv)
    # Without this an error in one action would close every window, and stop what they are copying.
    sys.excepthook = lambda *exc: traceback.print_exception(*exc)
    S.share()
    if opts.pick:
        from .picker import main as pick
        return pick(app)
    from .window import open_window
    if opts.select or opts.properties:
        folders, items = to_items(opts.locations)
    else:
        good = [(loc, sel) for loc, sel in map(to_location, opts.locations) if loc]
        folders, items = [loc for loc, _ in good], [sel for _, sel in good if sel]
    w = open_window(folders, items)
    if opts.properties:
        entries = [e for e in map(fs.make_entry, items) if e]
        if entries:
            when_active(w, lambda: w.properties(entries))
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: app.quit() or True)
    code = app.exec_()
    S.save()
    from .dialogs import Measure
    for t in list(Measure.running):
        t.stop = True
        t.wait(1000)
    return code
