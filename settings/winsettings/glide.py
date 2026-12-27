"""How scrolling moves, as on Windows: a notch of the wheel glides to its place, a list follows two fingers on
the touchpad, further the faster they are, and rolls on when they let go of it moving."""
import math
import time

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer
from PyQt5.QtWidgets import QApplication

from .frames import Beat

NOTCH = 100             # pixels for a notch of the wheel
EASE = .035             # seconds in which a wheel's glide covers two thirds of the way left
ROLL = .2               # and in which rolling on loses two thirds of its speed
LET_GO = 24             # ms without a movement after which the fingers must be gone; nobody tells us
SLOWEST, FASTEST = 350, 7000        # pixels per second: below it stops with the fingers


def by_finger(e):
    """Is this wheel event from a touchpad? Only Wayland tells."""
    return e.source() != Qt.MouseEventNotSynthesized


def finger_moves(e):
    """How far the fingers went, (x, y), with the fractions of a pixel that pixelDelta() leaves out."""
    return e.angleDelta().x() / 12, e.angleDelta().y() / 12


class Glide(QObject):
    """Moves the bars of one scroll area."""

    def __init__(self, area):
        super().__init__(area)
        self.area, self.bar, self.pos, self.goal, self.speed = area, None, 0., None, 0.
        self.moves, self.sideways, self.last = [], False, 0.
        self.tick = Beat(self.area.viewport(), self._step)
        self.gone = QTimer(self, singleShot=True, timerType=Qt.PreciseTimer, interval=LET_GO, timeout=self._let_go)

    def scroll(self, e):
        area = self.area
        v, h = area.verticalScrollBar(), area.horizontalScrollBar()
        only_h = bool(e.modifiers() & Qt.ShiftModifier) or (v.maximum() == 0 and h.maximum() > 0)
        if by_finger(e):
            self._finger(e, v, h, only_h)
        elif not e.pixelDelta().isNull():
            d = e.pixelDelta()
            self.stop()
            self._take(h if only_h else v)
            self._move((d.x() or d.y()) if only_h else d.y())
        else:
            x, y = e.angleDelta().x(), e.angleDelta().y()
            # Sideways, under X11 also with two fingers, is never up or down; but Qt turns the wheel with Alt held.
            aside = not y and not e.modifiers() & Qt.AltModifier
            if x or y:
                self._wheel(h if only_h or aside else v, (y or x) / 120 * NOTCH)
        e.accept()

    def stop(self):
        self.gone.stop()
        self.moves = []
        self.goal = None
        if self.tick.isActive():
            self.tick.stop()
            QApplication.instance().removeEventFilter(self)

    # -- the wheel
    def _wheel(self, bar, step):
        goal = self.goal if self.goal is not None and self.bar is bar else None
        if goal is not None and (goal - self.pos) * step > 0:
            goal = None         # turned around: from here, not from where it was going
        if goal is None:
            self.stop()
            self._take(bar)
            goal = self.pos
        self.goal = max(bar.minimum(), min(bar.maximum(), goal - step))
        self._start()

    # -- the touchpad
    def _finger(self, e, v, h, only_h):
        x, y = finger_moves(e)
        now = time.monotonic()
        new = now - self.last > .15
        self.last = now
        # A swipe down is never quite straight, and stays one until it is clearly something else.
        if new:
            self.sideways = abs(x) > abs(y)
        elif abs(x) > 2 * abs(y) or abs(y) > 2 * abs(x):
            self.sideways = abs(x) > abs(y)
        d = (x if abs(x) > abs(y) else y) if only_h else x if self.sideways else y
        bar = h if only_h or self.sideways else v
        moves = [] if new or bar is not self.bar else self.moves
        self.stop()
        self._take(bar)
        at = e.timestamp() / 1000 or now
        if moves and not 0 <= at - moves[-1][0] < .5:
            moves = []
        self.moves = [m for m in moves if at - m[0] < .06]
        pace = abs(d) / max(.004, at - moves[-1][0]) if moves else 0
        d *= 1.5 + min(1., pace / 1500)
        self.moves.append((at, d))
        self._move(d)
        self.gone.start()

    def _let_go(self):
        moves, self.moves = self.moves, []
        if len(moves) < 3 or moves[-1][0] <= moves[0][0]:
            return
        speed = -sum(d for _, d in moves[1:]) / (moves[-1][0] - moves[0][0])
        late = -sum(d for _, d in moves[-2:]) / max(.004, moves[-1][0] - moves[-3][0])
        if speed * late <= 0:
            return
        speed = math.copysign(min(abs(speed), abs(late) * 1.3, FASTEST), speed)     # slowing down counts
        if abs(speed) > SLOWEST:
            self.speed, self.goal = speed, None
            self._start()

    # -- moving
    def _take(self, bar):
        """The keys, a click on the bar or new contents may have moved it meanwhile."""
        if bar is not self.bar or bar.value() != round(self.pos):
            self.bar, self.pos = bar, float(bar.value())

    def _move(self, d):
        self.pos = max(self.bar.minimum(), min(self.bar.maximum(), self.pos - d))
        self.bar.setValue(round(self.pos))

    def _start(self):
        if self.tick.isActive():
            return
        self.tick.start()
        QApplication.instance().installEventFilter(self)

    def _step(self, dt):
        if self.bar.value() != round(self.pos) or not self.area.isVisible():
            self.stop()
            return
        if self.goal is not None:
            left = self.goal - self.pos
            if abs(left) < .5:
                self._move(-left)
                self.stop()
            else:
                self._move(-left * (1 - math.exp(-dt / EASE)))
            return
        k = math.exp(-dt / ROLL)
        self._move(-self.speed * ROLL * (1 - k))
        self.speed *= k
        if abs(self.speed) < 60 or self.pos in (self.bar.minimum(), self.bar.maximum()):
            self.stop()

    def eventFilter(self, _, e):
        if e.type() == QEvent.MouseButtonPress and self.goal is None:       # a tap holds a rolling list
            self.stop()
        return False
