"""Collects everything once per tick on its own thread and hands the window one Snapshot."""
import time
from collections import deque

from PyQt5.QtCore import QObject, QRunnable, QThread, QThreadPool, pyqtSignal, pyqtSlot

from . import apps, gpu, procfs, sockets
from .history import History

POINTS = 61


class Snapshot:
    """What was measured at one moment. Lists are new each time; Proc objects live on."""
    __slots__ = ("when", "procs", "groups", "cpu", "cpu_kernel", "cores", "speed", "cpu_heat", "cpu_power", "threads", "files", "uptime", "mem", "squeezed", "disks", "nets", "cards",
                 "windows_ok", "windows_why", "net_failed", "cost")


class Collector(QObject):
    ready = pyqtSignal(object)

    def __init__(self, history_path=None):
        super().__init__()
        self.wifi = {}      # Wi-Fi adapter -> (when it was asked, its speed)
        self.history_path = history_path
        self.windows = None

    def _begin(self):
        self.procs, self.cpu, self.sensors = procfs.Processes(), procfs.Cpu(), procfs.CpuSensors()
        self.disks, self.net = procfs.Disks(), procfs.Network()
        self.files = sockets.Files()
        self.traffic = sockets.NetworkUse(self.files, procfs.ME)
        self.graphics = gpu.Graphics(self.files)
        self.windows, self.index = apps.Windows(), apps.Index()
        self.history = History(self.history_path)
        self.scanned = 0
        self.known = set()

    @pyqtSlot(object)
    def sample(self, watched=None):
        """watched: PCI address of the graphics card on screen, if any."""
        if self.windows is None:
            self._begin()
        now, cost = time.monotonic(), time.thread_time()
        procs = self.procs.update(now)
        # Look through open files again for new programs, for ones that opened something later, and at the start.
        mine = {pid for pid, p in procs.items() if p.uid == procfs.ME and p.seen > 1}
        new = mine - self.known
        self.known = mine
        if not self.scanned or (new and now - self.scanned > 1.5) or now - self.scanned > 10:
            self.files.scan(procs)
            self.scanned = now
        self.cpu.update()
        self.disks.update(now)
        self.net.update(now)
        sums = self.traffic.update(procs, now, True)
        self.graphics.update(procs, now, watched)
        self.windows.update()
        s = Snapshot()
        s.groups = apps.group(procs, self.windows, self.index)
        self.history.add(procs, sums)
        s.when, s.procs = now, procs
        s.cpu, s.cpu_kernel, s.cores, s.speed = self.cpu.total, self.cpu.kernel, list(self.cpu.cores), self.cpu.speed()
        s.cpu_heat, s.cpu_power, s.squeezed = self.sensors.heat(), self.sensors.power(now), procfs.squeezed()
        s.threads, s.files, s.uptime = procfs.load_average_threads(), procfs.open_files(), procfs.uptime()
        s.mem, s.disks, s.nets, s.cards = procfs.memory(), list(self.disks.all.values()), list(self.net.all.values()), self.graphics.cards
        for card in s.nets:
            if card.wifi and card.up:
                card.speed = self.wifi_speed(card.name)
        s.windows_ok, s.windows_why, s.net_failed = self.windows.ok, self.windows.why, self.traffic.failed
        s.cost = time.thread_time() - cost
        self.ready.emit(s)

    def wifi_speed(self, name):
        """The rate of the Wi-Fi link in bits per second, which only NetworkManager tells. Asked every few seconds."""
        from .performance import wifi_details      # it imports this module
        asked, speed = self.wifi.get(name, (-60, None))
        if time.monotonic() - asked > 5:
            speed = wifi_details(name).get("bitrate")
            self.wifi[name] = time.monotonic(), speed
        return speed

    @pyqtSlot()
    def forget_history(self):
        if self.windows is not None:
            self.history.clear()
            self.history.save()

    @pyqtSlot()
    def finish(self):
        if self.windows is not None:
            self.history.save()
        QThread.currentThread().quit()


class Series:
    """The last minute of every graph."""

    def __init__(self):
        self.data = {}

    def __getitem__(self, key):
        return self.data.get(key) or deque([], POINTS)

    def put(self, key, value):
        d = self.data.get(key)
        if d is None:
            d = self.data[key] = deque([], POINTS)
        d.append(value)

    def add(self, s):
        self.put("cpu", s.cpu)
        self.put("cpu:kernel", s.cpu_kernel)
        for i, v in enumerate(s.cores):
            self.put(f"core:{i}", v)
        self.put("mem", s.mem["Used"])
        for d in s.disks:
            self.put(f"disk:{d.name}:active", d.active)
            self.put(f"disk:{d.name}:read", d.read)
            self.put(f"disk:{d.name}:write", d.write)
        for a in s.nets:
            self.put(f"net:{a.name}:in", a.received)
            self.put(f"net:{a.name}:out", a.sent)
        for c in s.cards:
            self.put(f"gpu:{c.address}", c.use)
            self.put(f"gpu:{c.address}:memory", c.memory)
            for e in {"3D", "Copy", "Video Encode", "Video Decode", "Video Processing", "Memory controller", *c.engines}:
                self.put(f"gpu:{c.address}:{e}", c.engines.get(e, 0.0 if c.engines else None))


class Sampler(QObject):
    """Main-thread side: ask() starts a sample unless one is still being taken."""
    ready = pyqtSignal(object)
    _ask, _forget, _finish = pyqtSignal(object), pyqtSignal(), pyqtSignal()

    def __init__(self, history_path=None):
        super().__init__()
        self.series, self.last, self.busy = Series(), None, False
        self.worker, self.thread = Collector(history_path), QThread()
        self.thread.setObjectName("sampler")
        self.worker.moveToThread(self.thread)
        self._ask.connect(self.worker.sample)
        self._forget.connect(self.worker.forget_history)
        self._finish.connect(self.worker.finish)
        self.worker.ready.connect(self._got)
        self.thread.start(QThread.LowPriority)

    @property
    def history(self):
        return getattr(self.worker, "history", None)

    def ask(self, watched=None):
        if not self.busy:
            self.busy = True
            self._ask.emit(watched)

    def _got(self, s):
        self.busy = False
        first = self.last is None
        self.last = s
        if not first:               # the first reading has nothing to compare with, so its rates are not real
            self.series.add(s)
        self.ready.emit(s)

    def forget_history(self):
        self._forget.emit()

    def stop(self):
        if self.thread.isRunning():
            self._finish.emit()
            self.thread.wait(3000)


# ------------------------------------------------------------------------ background work
class _Signals(QObject):
    done = pyqtSignal(object, object)


class _Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.signals = fn, _Signals()

    def run(self):
        try:
            r, e = self.fn(), None
        except Exception as ex:
            r, e = None, ex
        try:
            self.signals.done.emit(r, e)
        except RuntimeError:        # the program is closing
            pass


_jobs = set()


def in_background(fn, then=None):
    """Runs fn on another thread; then(result, exception) runs on the main one."""
    job = _Job(fn)
    job.setAutoDelete(False)
    _jobs.add(job)

    def done(r, e):
        _jobs.discard(job)
        if then:
            then(r, e)
        elif e:
            raise e
    job.signals.done.connect(done)
    QThreadPool.globalInstance().start(job)
