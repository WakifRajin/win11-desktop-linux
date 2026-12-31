"""The window that finds, describes and installs a new version."""
# SPDX-License-Identifier: GPL-3.0-or-later
import re
import subprocess
import threading

from PyQt5.QtCore import QRectF, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QFont, QPainter, QPalette, QTextCursor
from PyQt5.QtWidgets import QApplication, QTextBrowser, QWidget

from . import update
from .controls import T, FluentDialog, FluentScrollBar, LinkButton, rounded


class Progress(QWidget):
    """A line; value is 0..1, or None while there is nothing to measure."""

    def __init__(self):
        super().__init__()
        self.value, self.phase = None, 0
        self.setFixedHeight(4)
        self.timer = QTimer(self, interval=16, timeout=self._step)

    def set(self, value):
        self.value = value
        if value is None and self.isVisible():
            self.timer.start()
        elif value is not None:
            self.timer.stop()
        self.update()

    def showEvent(self, _):
        self.set(self.value)

    def hideEvent(self, _):
        self.timer.stop()

    def _step(self):
        self.phase = (self.phase + .012) % 1.4
        self.update()

    def paintEvent(self, _):
        p, w, h = QPainter(self), self.width(), self.height()
        rounded(p, QRectF(0, 0, w, h), h / 2, T.bar_track)
        if self.value is None:
            p.setClipRect(self.rect())
            rounded(p, QRectF((self.phase - .4) * w, 0, .4 * w, h), h / 2, T.accent)
        elif self.value > 0:
            rounded(p, QRectF(0, 0, max(h, w * min(1, self.value)), h), h / 2, T.accent)


class Notes(QTextBrowser):
    """What is new. Text from the internet: it is shown as text, loads nothing, and opens only web links."""

    def __init__(self, text):
        super().__init__()
        self.setOpenLinks(False)
        self.anchorClicked.connect(lambda url: url.scheme() == "https" and QDesktopServices.openUrl(url))
        self.setFrameShape(self.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBar(FluentScrollBar(Qt.Vertical, self))
        self.setFont(T.font(12))
        self.document().setDocumentMargin(12)
        self.setStyleSheet(f"QTextBrowser {{ background: {T.css('control')}; color: {T.css('text')}; border: 1px solid {T.css('stroke')}; border-radius: 6px }}")
        self.document().setIndentWidth(16)
        colours = self.palette()
        colours.setColor(QPalette.Link, T.accent)
        QApplication.setPalette(colours, "QTextBrowser")        # where Markdown takes it from
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>]*>", "", text)     # pictures and HTML
        # Headings would be larger than the window's own.
        self.setMarkdown(re.sub(r"^#+ +(.*?)[ #]*$", r"**\1**", text, flags=re.M))
        self._space()
        self.document().setTextWidth(428)
        self.setFixedHeight(min(190, round(self.document().size().height()) + 4))

    def _space(self):
        block, first = self.document().begin(), True
        while block.isValid():
            how = block.blockFormat()
            how.setTopMargin(0 if first else 3 if block.textList() else 10)
            how.setBottomMargin(0)
            QTextCursor(block).setBlockFormat(how)
            block, first = block.next(), False
        self.moveCursor(QTextCursor.Start)

    def loadResource(self, _kind, _url):
        return None


class Job(QThread):
    done = pyqtSignal(object, str)          # the result, and what went wrong
    part = pyqtSignal(float)
    ready = pyqtSignal()

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn, self.stop, self.good = fn, threading.Event(), False

    def run(self):
        try:
            result, said = self.fn(self), ""
            self.good = True
        except update.Trouble as e:
            result, said = None, str(e)
        except Exception as e:      # shown to the user; the window must not stay locked
            result, said = None, f"{type(e).__name__}: {e}"
        self.done.emit(result, said)


class UpdateWindow(FluentDialog):
    def __init__(self, picture, parent=None, now=False):
        super().__init__("Windows 11 Desktop update", parent, picture.pixmap(16, 16), 480)
        self.setWindowIcon(picture)
        self.job, self.new, self.locked, self.now = None, None, False, now
        self.title = self.text("", 18, QFont.DemiBold)
        self.line = self.text("", 12, colour="text2")
        self.bar = Progress()
        self.body.addWidget(self.bar)
        self.notes = None
        self.page = LinkButton("See it on GitHub")
        self.page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(update.RELEASES + "/latest")))
        self.buttons.insertWidget(0, self.page)
        self.go = self.button("Update now", accent=True, fn=self.install)
        self.logout = self.button("Log out now", accent=True, fn=self.log_out)
        self.again = self.button("Try again", accent=True, fn=self.look)
        self.shut = self.button("Close", fn=self.leave)
        self.look()

    def say(self, title, line="", *shown, bar=False, shut="Close"):
        self.title.setText(title)
        self.line.setText(line)
        self.line.setVisible(bool(line))
        self.bar.setVisible(bar)
        for w in (self.page, self.go, self.logout, self.again):
            w.setVisible(w in shown)
        if self.notes:
            self.notes.setVisible(self.go in shown)
        self.shut.setText(shut)
        self.shut.setVisible(bool(shut))
        self.shut.updateGeometry()
        QTimer.singleShot(0, self.adjustSize)

    def work(self, fn, then):
        self.job = Job(fn, self)
        self.job.done.connect(then)
        self.job.part.connect(self.bar.set)
        self.job.ready.connect(self.no_way_back)
        self.job.start()

    # -- looking
    def look(self):
        self.bar.set(None)
        self.say("Checking for updates…", bar=True, shut="Cancel")
        self.work(lambda job: update.look(), self.found)

    def found(self, new, trouble):
        if not self.job.good:
            self.say("Could not check for updates", trouble, self.again, self.page)
            return
        self.new = new
        if not new:
            self.say("You're up to date", f"Windows 11 Desktop {update.version()} is the newest version.")
            return
        news = re.split(r"^#+ *Install", new.get("notes", ""), flags=re.M)[0].strip()      # what follows is done here
        if not self.notes and news:
            self.notes = Notes(news)
            self.body.addWidget(self.notes)
        self.offer()
        if self.now:
            self.now = False
            self.install()

    def offer(self):
        size = update.file_of(self.new).get("size", 0)
        fetched = self.new["version"] == update.version()      # a git copy whose installation failed
        what = ("Its files are here, but its installation did not finish." if fetched else f"You have version {update.version()}.") + (f" The download is {max(1, round(size / 1024))} KB." if size else "")
        if update.kind() == "copy":
            self.say(f"Version {self.new['version']} is available", what + " This copy cannot update itself; get the new one from GitHub.", self.page)
        else:
            self.say(f"Version {self.new['version']} is available", what, self.go, self.page, shut="Later")
            self.go.setFocus()

    # -- installing
    def install(self):
        new, package = self.new, update.kind() in ("package", "bundle")
        self.bar.set(0 if package else None)
        self.say(f"Downloading version {new['version']}…" if package else f"Installing version {new['version']}…", "", bar=True, shut="Cancel")
        self.work(lambda job: update.install(new, job.part.emit, job.stop.is_set, job.ready.emit), self.installed)

    def no_way_back(self):
        self.locked = True
        self.bar.set(None)
        self.say(f"Installing version {self.new['version']}…", "Enter your password when you are asked for it." if update.kind() == "package" else "",
                 bar=True, shut="")

    def installed(self, _, trouble):
        self.locked = False
        if self.job.good:
            self.say(f"Version {update.version()} is installed", "Log out and in again to start the new taskbar. Save your work first. Programs that are open "
                     "use the new version once you open them again.", self.logout, shut="Later")
            self.logout.setFocus()
        elif trouble:
            self.say("The update was not installed", trouble, self.go, self.page)
            self.go.setText("Try again")
            self.go.updateGeometry()
            self.notes and self.notes.hide()
        else:
            self.offer()        # stopped by the user

    def log_out(self):
        # GNOME asks before it ends anything.
        subprocess.Popen(["gnome-session-quit", "--logout"], start_new_session=True)
        self.finish(None)

    # -- leaving
    def leave(self):
        if self.job and self.job.isRunning() and self.new and not self.locked:
            self.job.stop.set()         # the download; its end brings the offer back
        else:
            self.finish(None)

    def finish(self, value):
        if not self.locked:
            super().finish(value)

    def closeEvent(self, e):
        if self.locked:
            e.ignore()
            return
        if self.job:
            self.job.stop.set()
            if self.job.isRunning():
                # A request that hangs must not keep the window: the thread ends with the program.
                self.job.done.disconnect()
                self.job.setParent(None)
                LEFT.append(self.job)
        super().closeEvent(e)


LEFT = []           # threads that are still finishing
