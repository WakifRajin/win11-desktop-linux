"""The battery level over time, from what UPower has recorded: (seconds since 1970, value, state)."""
import time

from PyQt5.QtCore import QDateTime, QLocale, QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QWidget

from .theme import T
from .tip import Tip

CHARGING, DISCHARGING = 1, 2
STATE_NAMES = {1: "charging", 2: "on battery", 4: "fully charged", 5: "plugged in", 6: "on battery"}


def runs(history):
    """The records in order of time, cut where nothing is known."""
    out, now = [], []
    for when, value, state in sorted(history):
        if state == 0 or value <= 0:
            if now:
                out.append(now)
            now = []
        else:
            now.append((when, value, state))
    return out + [now] if now else out


def totals(charge):
    """(seconds on battery, percent used on battery, seconds charging)."""
    used_time = used = charging = 0
    for run in runs(charge):
        for (t0, v0, _), (t1, v1, state) in zip(run, run[1:]):
            if state == DISCHARGING:
                used_time += t1 - t0
                used += max(0, v0 - v1)
            elif state == CHARGING:
                charging += t1 - t0
    return used_time, used, charging


def duration(seconds):
    h, m = int(seconds) // 3600, int(seconds) % 3600 // 60
    return (f"{h} hr " if h else "") + f"{m} min"


def summary(charge, rate):
    on, used, charging = totals(charge)
    draw = [v for _, v, state in rate if state == DISCHARGING and v > 0]
    out = []
    if on:
        out.append(f"On battery: {duration(on)}, using {used:.0f}% of the charge")
    if charging:
        out.append(f"Charging: {duration(charging)}")
    if draw:
        out.append(f"Average draw on battery: {sum(draw) / len(draw):.1f} W")
    return "  ·  ".join(out) if out else "Nothing has been recorded on battery in this time."


class BatteryGraph(QWidget):
    LEFT, BOTTOM, TOP = 38, 20, 8

    def __init__(self, unit="%", name="Battery level over time"):
        """unit "%" runs to 100; any other fits its top to what is shown."""
        super().__init__()
        self.unit, self.top = unit, 100
        self.runs, self.span, self.end = [], 86400, time.time()
        self.setFixedHeight(180)
        self.setMouseTracking(True)
        self.setAccessibleName(name)
        T.changed.connect(self.update)

    def set_data(self, charge, span, end=None):
        self.runs, self.span, self.end = runs(charge), span, end or time.time()
        if self.unit != "%":
            high = max((v for run in self.runs for _, v, _ in run), default=0)
            self.top = next((t for t in (5, 10, 20, 30, 40, 60, 80, 100, 150, 200, 300) if t >= high), high or 10)
        if charge:
            now = max(charge)
            self.setAccessibleDescription(f"Latest level {now[1]:.0f} percent" if self.unit == "%" else f"Latest value {now[1]:.1f} {self.unit}")
        self.update()

    def _plot(self):
        return QRectF(self.LEFT, self.TOP, self.width() - self.LEFT - 4, self.height() - self.TOP - self.BOTTOM)

    def _at(self, when, value):
        r = self._plot()
        return QPointF(r.x() + (when - (self.end - self.span)) / self.span * r.width(), r.bottom() - value / self.top * r.height())

    def ticks(self):
        """(time, label) at whole hours or at midnights."""
        start = self.end - self.span
        day = QDateTime.fromSecsSinceEpoch(int(start))
        day.setTime(day.time().fromMSecsSinceStartOfDay(0))
        step = 86400 if self.span > 86400 else 6 * 3600 if self.span > 6 * 3600 else 3600 if self.span > 3600 else 900
        t = day.toSecsSinceEpoch()
        room = self._plot().width() / (self.span / step)
        out, n = [], 0
        while t <= self.end:
            if t >= start and (room >= 44 or n % 2 == 0):
                out.append((t, QLocale().toString(QDateTime.fromSecsSinceEpoch(int(t)), "ddd" if step == 86400 else "HH:mm")))
            n += t >= start
            t += step
        return out

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._plot()
        p.setFont(T.font(11))
        for v in (0, self.top / 2, self.top):
            y = round(self._at(self.end, v).y()) + .5
            p.setPen(QPen(T.divider, 1))
            p.drawLine(QPointF(r.x(), y), QPointF(r.right(), y))
            p.setPen(T.text2)
            p.drawText(QRectF(0, y - 8, self.LEFT - 8, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v:g}%" if self.unit == "%" else f"{v:g} {self.unit}")
        for when, label in self.ticks():
            x = self._at(when, 0).x()
            p.setPen(T.text2)
            p.drawText(QRectF(min(max(x - 30, r.x()), r.right() - 60), r.bottom() + 4, 60, 16), Qt.AlignHCenter, label)
        if not self.runs:
            p.drawText(r, Qt.AlignCenter, "No records in this time")
            return
        p.setClipRect(r.adjusted(0, -2, 0, 1))
        for run in self.runs:
            for a, b in zip(run, run[1:]):
                pa, pb = self._at(a[0], a[1]), self._at(b[0], b[1])
                colour = QColor(T.success if b[2] == CHARGING else T.accent)
                area = QPainterPath(pa)
                for point in (pb, QPointF(pb.x(), r.bottom()), QPointF(pa.x(), r.bottom())):
                    area.lineTo(point)
                fill = QColor(colour)
                fill.setAlpha(48)
                p.setRenderHint(QPainter.Antialiasing, False)
                p.fillPath(area, fill)
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(colour, 2, cap=Qt.RoundCap))
                p.drawLine(pa, pb)

    def mouseMoveEvent(self, e):
        points = [x for run in self.runs for x in run]
        if not points or not self._plot().contains(e.localPos()):
            Tip.hide_text()
            return
        when, value, state = min(points, key=lambda x: abs(self._at(x[0], x[1]).x() - e.x()))
        at = QLocale().toString(QDateTime.fromSecsSinceEpoch(int(when)), "ddd HH:mm")
        Tip.show_text(e.globalPos(), f"{at}: {f'{value:.0f}%' if self.unit == '%' else f'{value:.1f} {self.unit}'}, {STATE_NAMES.get(state, 'state unknown')}", self)
