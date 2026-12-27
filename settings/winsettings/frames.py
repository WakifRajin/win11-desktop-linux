"""Animations at the pace of the display they are on, whatever its refresh rate is.

Qt's own ones tick every 16 ms, which stutters on everything but 60 Hz. On Wayland the display itself says when it is ready
for the next picture. X11 does not tell, so there it goes by the refresh rate of the display the window is on."""
import time

from PyQt5.QtCore import QEasingCurve, QEvent, QObject, Qt, QTimer, pyqtSignal

from . import wayland

LATE = 60           # ms without a word from the display, because the window is covered: go on without it
LONGEST = .05       # seconds: after a hitch it goes on from where it was, and does not jump


def period(widget):
    """Seconds between two pictures on the display that shows this widget."""
    window = widget.window().windowHandle()
    rate = window.screen().refreshRate() if window and window.screen() else 60
    return 1 / (rate if 20 <= rate <= 1000 else 60)


class Beat(QObject):
    """Calls step(seconds since the last time) before every picture, from start() to stop()."""

    def __init__(self, widget, step):
        super().__init__(widget)
        self.widget, self.step, self.on, self.window = widget, step, False, None
        self.then = self.due = 0.
        self.timer = QTimer(self, singleShot=True, timerType=Qt.PreciseTimer, timeout=self._beat)

    def isActive(self):
        return self.on

    def start(self):
        if not self.on:
            self.on = True
            self.due = time.monotonic()
            self.then = self.due - period(self.widget)
            self._next()

    def stop(self):
        self.on = False
        self.timer.stop()
        self._watch(None)

    def _watch(self, window):
        if window is not self.window:
            if self.window is not None:
                try:
                    self.window.removeEventFilter(self)
                except RuntimeError:
                    pass            # gone with its widget
            self.window = window
            if window is not None:
                window.installEventFilter(self)

    def _next(self):
        window = self.widget.window().windowHandle()
        if window is not None and wayland.native() and window.isExposed():
            self._watch(window)
            window.requestUpdate()
            self.timer.start(LATE)
            return
        self._watch(None)
        # From one due time to the next, as a timer only knows whole milliseconds.
        now, one = time.monotonic(), period(self.widget)
        self.due += one
        if self.due < now:
            self.due = now + one
        self.timer.start(max(1, round((self.due - now) * 1000)))

    def _beat(self):
        now = time.monotonic()
        passed, self.then = min(LONGEST, now - self.then), now
        self.step(passed)
        if self.on:
            self._next()

    def eventFilter(self, _, e):
        if e.type() == QEvent.UpdateRequest and self.on and time.monotonic() - self.then > .001:
            self._beat()
        return False


class Move(QObject):
    """Takes a property of a widget from one value to another; used as Qt's QPropertyAnimation is."""
    finished = pyqtSignal()

    def __init__(self, widget, name, parent=None):
        super().__init__(parent or widget)
        self.widget, self.name = widget, name
        self.length, self.curve, self.first, self.last, self.at = .25, QEasingCurve(QEasingCurve.Linear), 0., 1., 0.
        self.beat = Beat(widget, self._step)

    def setDuration(self, ms):
        self.length = ms / 1000

    def setEasingCurve(self, curve):
        self.curve = QEasingCurve(curve)

    def setStartValue(self, v):
        self.first = v

    def setEndValue(self, v):
        self.last = v

    def running(self):
        return self.beat.on

    def start(self):
        self.beat.stop()
        self.at = 0.
        self.widget.setProperty(self.name, self.first)
        self.beat.start()

    def stop(self):
        self.beat.stop()

    def _step(self, passed):
        self.at = min(self.length, self.at + passed)
        over = self.at >= self.length
        self.widget.setProperty(self.name, self.last if over else self.first + (self.last - self.first) * self.curve.valueForProgress(self.at / self.length))
        if over:
            self.beat.stop()
            self.finished.emit()
