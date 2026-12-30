"""Waiting that does not depend on how busy the computer is."""
import threading
import time

from PyQt5.QtTest import QTest


def settle(ms=60):
    """At least this long, until answers that lead to further questions had their turns and background work is done."""
    start, rounds = time.monotonic(), 0
    while rounds < 15 or (time.monotonic() - start) * 1000 < ms or (threading.active_count() > 1 and time.monotonic() - start < 4):
        QTest.qWait(3)
        rounds += 1
