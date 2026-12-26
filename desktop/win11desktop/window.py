"""The window with a switch for each part."""
import os
import subprocess

from PyQt5.QtCore import QCoreApplication, QEvent, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QPainter
from PyQt5.QtWidgets import QApplication

from . import leftovers, parts, update
from .controls import T, Card, FluentDialog, LinkButton, Switch, app_stylesheet, rounded
from .updatewindow import UpdateWindow

LOCAL_ICONS = {"win11-desktop": "desktop/icon.svg", "win11-file-explorer": "file-explorer/icon.svg",
               "win11-task-manager": "task-manager/icon.svg"}


def picture(name):
    path = parts.ROOT / LOCAL_ICONS[name]
    return QIcon(str(path)) if path.exists() else QIcon(f"/usr/share/icons/hicolor/scalable/apps/{name}.svg")


class PartCard(Card):
    def __init__(self, part, control):
        super().__init__("app", part.title, part.text, control)
        self.layout().setContentsMargins(60, 12, 16, 12)
        self.part, self.picture = part, picture(part.icon)

    def fit(self):
        """A text of two lines needs a taller card, which the layout of the window does not find out."""
        self.setMinimumHeight(max(62, self.layout().totalHeightForWidth(self.width())))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def paintEvent(self, _):
        p = QPainter(self)
        rounded(p, self.rect(), 6, T.control, T.stroke)
        self.picture.paint(p, 16, (self.height() - 28) // 2, 28, 28)


class Work(QThread):
    """Switching takes a few seconds, and the window stays alive meanwhile."""
    done = pyqtSignal(bool, str)

    def __init__(self, jobs, parent):
        super().__init__(parent)
        self.jobs = jobs

    def run(self):
        good, said = True, []
        for part, on in self.jobs:
            try:
                fine, text = parts.switch(part, on)
            except Exception as e:      # shown to the user; the window must not stay locked
                fine, text = False, f"{part.title}: {e}"
            good = good and fine
            if not fine:
                said.append(text)
        self.done.emit(good, "\n".join(said))


class Window(FluentDialog):
    def __init__(self):
        super().__init__("Windows 11 Desktop", icon=picture("win11-desktop").pixmap(16, 16), width=560)
        self.setWindowIcon(picture("win11-desktop"))
        self.work = None
        self.text("Make this desktop look and work like Windows 11", 18)
        self.text("You can switch each part on or off at any time. Off brings back what you had before.", 12, colour="text2")
        self.cards = []
        for part in parts.PARTS:
            switch = Switch(False)
            switch.clicked.connect(lambda on, p=part: self.start([(p, on)]))
            card = PartCard(part, switch)
            card.switch = switch
            self.cards.append(card)
            self.body.addWidget(card)
        self.note = self.text("", 12)
        self.all = self.button("Turn everything on", accent=True, fn=self.turn_all_on)
        self.logout = self.button("Log out", accent=True, fn=self.log_out)
        self.shut = self.button("Close")
        settings = parts.command("win11-settings", "settings/settings")
        if os.path.isfile(settings):
            link = LinkButton("Open Settings")
            link.clicked.connect(lambda: subprocess.Popen([settings], start_new_session=True))
            self.buttons.insertWidget(0, link)
        self.news = LinkButton("")
        self.news.clicked.connect(lambda: UpdateWindow(picture("win11-desktop"), self).open())
        self.buttons.insertWidget(1 if os.path.isfile(settings) else 0, self.news)
        self.buttons.insertSpacing(1, 8)
        self.sync()

    def sync(self, trouble=""):
        login, off = False, False
        for c in self.cards:
            why, on = c.part.missing(), c.part.is_on()
            c.b.setText(why + "." if why else c.part.text)
            c.switch.setChecked(on)
            c.switch.setEnabled(on or not why)
            c.switch.setVisible(on or not why)
            c.fit()
            login = login or c.part.needs_login
            off = off or not (on or why)
        note = trouble or ("Log out and in again to start the taskbar. Save your work first." if login else
                           "Everything is on. You find this window under “Windows 11 Desktop” in your apps." if not off else "")
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.note.setStyleSheet(f"color: {T.css('danger' if trouble else 'text2')}")
        new = update.offered()
        self.news.setText(f"Update to {new['version']}" if new else "Check for updates")
        self.news.setToolTip(f"You have version {update.version()}")
        self.news.updateGeometry()
        self.all.setVisible(off)
        self.logout.setVisible(login)
        self.logout.accent = not off
        self.setEnabled(True)
        QTimer.singleShot(0, self.adjustSize)

    def changeEvent(self, e):
        super().changeEvent(e)
        # The command may have been used meanwhile.
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and self.isEnabled() and self.isVisible():
            self.sync()

    def turn_all_on(self):
        # The taskbar comes last: it shows what the others have pinned.
        self.start([(c.part, True) for c in reversed(self.cards) if not c.part.missing() and not c.part.is_on()])

    def start(self, jobs):
        self.setEnabled(False)
        self.note.setText("One moment…")
        self.note.show()
        self.work = Work(jobs, self)
        self.work.done.connect(lambda good, text: self.sync("" if good else text or "That did not work."))
        self.work.start()

    def log_out(self):
        # GNOME asks before it ends anything.
        subprocess.Popen(["gnome-session-quit", "--logout"], start_new_session=True)

    def closeEvent(self, e):
        if self.work and self.work.isRunning():
            e.ignore()
            return
        leftovers.save(asked=True)
        super().closeEvent(e)

    def finish(self, value):
        if not (self.work and self.work.isRunning()):
            super().finish(value)


def show(make):
    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    args = ["win11-desktop"]
    if os.environ.get("DISPLAY") and not os.environ.get("QT_QPA_PLATFORM"):
        args += ["-platform", "xcb"]        # window shadows need X11 or XWayland
    app = QApplication(args)
    app.setApplicationName("Windows 11 Desktop")
    app.setDesktopFileName("win11-desktop")
    app.setStyle("Fusion")
    T.changed.connect(lambda: app.setStyleSheet(app_stylesheet()))
    T.start("system")
    app.setFont(T.font())
    window = make()
    window.open()
    return app.exec_()


def switches():
    return show(Window)


def updating(now):
    return show(lambda: UpdateWindow(picture("win11-desktop"), now=now))
