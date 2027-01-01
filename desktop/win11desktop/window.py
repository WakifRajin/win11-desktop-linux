"""The window with a switch for each part."""
import os
import subprocess
import sys
import traceback

from PyQt5.QtCore import QCoreApplication, QEvent, QPointF, QRect, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import QApplication, QGridLayout, QWidget

from . import leftovers, parts, update
from .controls import Card, FluentDialog, FluentWindow, FollowScale, LinkButton, Switch, T, app_stylesheet, rounded, screens, wayland
from .updatewindow import UpdateWindow

LOCAL_ICONS = {"win11-desktop": "desktop/icon.svg", "win11-file-explorer": "file-explorer/icon.svg",
               "win11-task-manager": "task-manager/icon.svg", "win11-settings": "settings/icon.svg"}


def picture(name):
    path = parts.ROOT / LOCAL_ICONS[name]
    return QIcon(str(path)) if path.exists() else QIcon(f"/usr/share/icons/hicolor/scalable/apps/{name}.svg")


class PartCard(Card):
    def __init__(self, part, control):
        super().__init__("app", part.title, part.text, control)
        self.layout().setContentsMargins(60, 8, 16, 8)
        self.part, self.picture = part, picture(part.icon)

    def paintEvent(self, _):
        p = QPainter(self)
        rounded(p, self.rect(), 6, T.control, T.stroke)
        self.picture.paint(p, 16, (self.height() - 28) // 2, 28, 28)


class Computer(QWidget):
    """What this computer has, and whether it is supported."""
    LINE = 24

    def __init__(self):
        super().__init__()
        self.rows = parts.computer()
        # All as it should be: a card like the others says it.
        self.fine = all(good for _, _, good, _ in self.rows)
        if self.fine:
            self.setToolTip(parts.supports())
        else:
            self.setFixedHeight(len(self.rows) * self.LINE + 20)
        self.setAccessibleName("This computer: " + "; ".join(f"{name}: {what}, {more}" for name, what, _, more in self.rows))
        T.changed.connect(self.update)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rounded(p, self.rect(), 6, T.control, T.stroke)
        if self.fine:
            self.paint_card(p)
            return
        p.setFont(T.font(12))
        fm, y = p.fontMetrics(), 10
        for name, what, good, more in self.rows:
            p.setPen(T.text2)
            p.drawText(QRect(16, y, 70, self.LINE), Qt.AlignVCenter, name)
            wide = fm.horizontalAdvance(more)
            left = self.width() - 16 - wide
            p.drawText(QRect(left, y, wide + 2, self.LINE), Qt.AlignVCenter, more)
            p.setPen(T.text)
            p.drawText(QRect(90, y, left - 122, self.LINE), Qt.AlignVCenter, fm.elidedText(what, Qt.ElideRight, left - 122))
            # A tick or an exclamation mark, so that it is not only the colour that tells.
            p.setPen(QPen(QColor(T.success if good else T.danger), 1.6, cap=Qt.RoundCap, join=Qt.RoundJoin))
            x, m = left - 20, y + self.LINE / 2
            if good:
                p.drawPolyline(QPolygonF([QPointF(x, m), QPointF(x + 3.5, m + 3.5), QPointF(x + 10, m - 4)]))
            else:
                p.drawLine(QPointF(x + 5, m - 5), QPointF(x + 5, m + 1))
                p.drawPoint(QPointF(x + 5, m + 5))
            y += self.LINE


    def paint_card(self, p):
        """As the cards of the parts, with a tick for the icon."""
        what, room, middle = ", ".join(what for _, what, _, _ in self.rows), self.width() - 76, self.height() // 2
        p.setPen(QPen(QColor(T.success), 2.2, cap=Qt.RoundCap, join=Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(22, middle), QPointF(27.5, middle + 5.5), QPointF(38, middle - 6)]))
        p.setFont(T.font(13))
        p.setPen(T.text)
        p.drawText(QRect(60, middle - 21, room, 20), Qt.AlignVCenter, "This computer is supported")
        p.setFont(T.font(12))
        p.setPen(T.text2)
        p.drawText(QRect(60, middle + 1, room, 20), Qt.AlignVCenter, p.fontMetrics().elidedText(what, Qt.ElideRight, room))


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
    WIDE = 880

    def __init__(self):
        # Side by side, so that it is not too high; one below the other only where the display is too narrow for that.
        self.columns = 2 if screens.room().width() >= self.WIDE + 40 else 1
        super().__init__("Windows 11 Desktop", icon=picture("win11-desktop").pixmap(16, 16), width=self.WIDE if self.columns == 2 else 560)
        self.setWindowIcon(picture("win11-desktop"))
        self.work = None
        self.text("Make this desktop look and work like Windows 11", 18)
        self.text(f"Version {update.version()}. Switch each part on or off at any time; off brings back what you had before.", 12, colour="text2")
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(8 if self.columns == 2 else 4)
        self.body.addLayout(self.grid)
        self.cards = []
        row = 0
        for extra, title in ((False, "Main parts"), (True, "Extras, if you want them")):
            column = int(extra) if self.columns == 2 else 0
            row = 0 if self.columns == 2 else row
            heading = self.text(title, 12, colour="text2")
            self.body.removeWidget(heading)
            self.grid.addWidget(heading, row, column)
            for part in (p for p in parts.PARTS if bool(p.extra) == extra):
                row += 1
                switch = Switch(False)
                switch.clicked.connect(lambda on, p=part: self.start([(p, on)]))
                card = PartCard(part, switch)
                card.switch = switch
                self.cards.append(card)
                self.grid.addWidget(card, row, column)
            row += 1
        self.computer = Computer()
        if self.computer.fine:
            self.grid.addWidget(self.computer, row, column)
        else:
            self.body.addWidget(self.computer)
            self.text(parts.supports(), 12, colour="text2")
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
            login = login or c.part.needs_login
            off = off or not (on or why or c.part.extra)
        note = trouble or ("Log out and in again to start what is new. Save your work first." if login else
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
        self.fit()
        QTimer.singleShot(0, self.fit)

    def fit(self):
        """As high as its contents. adjustSize() would stop at two thirds of the display and squeeze them."""
        wide = (self.width() - 2 * self.SHADOW - 48 - 16 * (self.columns - 1)) // self.columns
        for c in self.cards:
            c.setFixedWidth(wide)
        high = max([60 if self.columns == 2 else 46] + [c.layout().totalHeightForWidth(wide) for c in self.cards])
        for c in self.cards + [self.computer] * self.computer.fine:
            c.setFixedHeight(high)
        self.layout().invalidate()
        self.resize(self.width(), self.layout().totalHeightForWidth(self.width()))

    def changeEvent(self, e):
        super().changeEvent(e)
        # The command may have been used meanwhile.
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and self.isEnabled() and self.isVisible():
            self.sync()

    def turn_all_on(self):
        # The taskbar comes last: it shows what the others have pinned.
        self.start([(c.part, True) for c in reversed(self.cards) if not c.part.extra and not c.part.missing() and not c.part.is_on()])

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
    app = QApplication(args + wayland.platform())
    wayland.start(app, FluentWindow)
    app.setApplicationName("Windows 11 Desktop")
    app.setDesktopFileName("win11-desktop")
    app.setStyle("Fusion")
    T.changed.connect(lambda: app.setStyleSheet(app_stylesheet()))
    T.start("system")
    app.setFont(T.font())
    app.scale = FollowScale(app)
    # Without this an error in one action would close the whole program.
    sys.excepthook = lambda *exc: traceback.print_exception(*exc)
    window = make()
    window.open()
    code = app.exec_()
    from .updatewindow import LEFT
    for job in LEFT:
        if not job.wait(1500):      # a request that hangs; Qt would call its end a crash
            sys.stdout.flush()
            os._exit(code)
    return code


def switches():
    return show(Window)


def updating(now):
    return show(lambda: UpdateWindow(picture("win11-desktop"), now=now))
