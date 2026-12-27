"""The clock of the animations: one step for each picture of the display, whatever its refresh rate."""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from PyQt5.QtCore import QEventLoop, QTimer, pyqtProperty    # noqa: E402
from PyQt5.QtWidgets import QApplication, QWidget       # noqa: E402

app = QApplication.instance() or QApplication([])
from explorer import frames                 # noqa: E402


def wait(ms):
    """QTest.qWait() sleeps in between, which no clock can keep up with."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec_()


class Box(QWidget):
    _at = 0.
    at = pyqtProperty(float, lambda s: s._at, lambda s, v: setattr(s, "_at", v))


class Frames(unittest.TestCase):
    def setUp(self):
        self.box = Box()
        self.box.show()
        self.addCleanup(self.box.deleteLater)

    def test_period(self):
        for rate, expected in ((60, 60), (59.94, 59.94), (75, 75), (144, 144), (240, 240), (0, 60), (-1, 60), (1e9, 60)):
            handle = mock.Mock()
            handle.screen().refreshRate.return_value = rate
            window = mock.Mock()
            window.window().windowHandle.return_value = handle
            self.assertAlmostEqual(1 / frames.period(window), expected)
        window.window().windowHandle.return_value = None
        self.assertAlmostEqual(1 / frames.period(window), 60)

    def test_pace(self):
        for rate in (60, 75, 144, 165):
            with mock.patch.object(frames, "period", lambda _: 1 / rate):
                steps = []
                beat = frames.Beat(self.box, steps.append)
                beat.start()
                wait(500)
                beat.stop()
            self.assertAlmostEqual(len(steps), rate / 2, delta=rate * .08)
            self.assertAlmostEqual(sum(steps), .5, delta=.06)

    def test_other_display(self):
        """The pace changes at once when the window goes to another display."""
        rate = [60]
        with mock.patch.object(frames, "period", lambda _: 1 / rate[0]):
            steps = []
            beat = frames.Beat(self.box, steps.append)
            beat.start()
            wait(300)
            slow, rate[0] = len(steps), 144
            wait(300)
            beat.stop()
        self.assertGreater(len(steps) - slow, slow * 1.8)

    def test_move(self):
        for hidden in (False, True):
            self.box.setVisible(not hidden)
            move, over = frames.Move(self.box, "at"), []
            move.setDuration(150)
            move.setStartValue(0.)
            move.setEndValue(5.)
            move.finished.connect(lambda: over.append(time.monotonic()))
            then = time.monotonic()
            move.start()
            self.assertTrue(move.running())
            wait(300)
            self.assertEqual((self.box.at, len(over), move.running()), (5., 1, False))
            self.assertAlmostEqual(over[0] - then, .15, delta=.05)

    def test_stop(self):
        steps = []
        beat = frames.Beat(self.box, lambda t: (steps.append(t), beat.stop()))
        beat.start()
        wait(100)
        self.assertEqual(len(steps), 1)
        self.assertFalse(beat.timer.isActive())

    def test_same_in_all(self):
        mine = (HERE / "explorer/frames.py").read_text()
        for other in ("settings/winsettings", "task-manager/taskman"):
            path = HERE.parent / other / "frames.py"
            if path.exists():
                self.assertEqual(path.read_text(), mine, other)


if __name__ == "__main__":
    unittest.main()
