"""What /proc and /sys say about the computer and its processes. No Qt in here."""
import os
import pwd
import re
import time

TICK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
CPUS = os.cpu_count() or 1
ME = os.getuid()
STATES = {"R": "Running", "S": "Sleeping", "D": "Waiting for disk", "T": "Suspended", "t": "Being debugged",
          "Z": "Ended (zombie)", "X": "Ended", "I": "Idle", "P": "Parked"}


def read(path, size=65536):
    """The contents of a small /proc or /sys file as text. Raises OSError."""
    fd = os.open(path, os.O_RDONLY)
    try:
        return os.read(fd, size).decode("utf-8", "replace")
    finally:
        os.close(fd)


def read_or(path, default=""):
    try:
        return read(path).strip()
    except OSError:
        return default


def read_int(path, default=None):
    try:
        return int(read(path))
    except (OSError, ValueError):
        return default


def boot_id():
    return read_or("/proc/sys/kernel/random/boot_id")


def boot_time():
    for line in read_or("/proc/stat").splitlines():
        if line.startswith("btime"):
            return int(line.split()[1])
    return 0


_users = {}


def user_name(uid):
    if uid not in _users:
        try:
            _users[uid] = pwd.getpwuid(uid).pw_name
        except KeyError:
            _users[uid] = str(uid)
    return _users[uid]


class Proc:
    """One process. Rates are None when Linux does not let us read them."""
    __slots__ = ("pid", "start", "ppid", "comm", "name", "uid", "state", "nice", "rt", "threads", "ticks", "rss", "mem", "virt",
                 "argv", "cmdline", "exe", "cgroup", "kernel", "cpu", "read_total", "write_total", "disk_read", "disk_write", "disk",
                 "net", "net_in", "net_out", "gpu", "gpu_engine", "gpu_mem", "seen", "d_ticks", "d_disk", "app",
                 "before", "child_read", "child_write")

    def __init__(self, pid, start):
        self.pid, self.start = pid, start
        self.ppid = self.uid = self.nice = self.threads = self.ticks = self.rss = self.mem = self.virt = self.seen = 0
        self.rt = self.kernel = False
        self.comm = self.name = self.state = self.exe = self.cgroup = self.gpu_engine = self.cmdline = ""
        self.argv = []
        self.cpu = 0.0
        self.read_total = self.write_total = self.disk_read = self.disk_write = self.disk = None
        self.net = self.net_in = self.net_out = self.gpu = self.gpu_mem = None
        self.d_ticks = self.d_disk = 0
        self.before = (None, None)
        self.child_read = self.child_write = 0      # of this reading's counters, what ended children handed over
        self.app = None

    @property
    def key(self):
        return (self.pid, self.start)

    @property
    def user(self):
        return user_name(self.uid)

    @property
    def status(self):
        return STATES.get(self.state, self.state)

    @property
    def mine(self):
        return self.uid == ME


def parse_stat(text):
    """/proc/PID/stat -> (comm, fields after it). The name may itself hold spaces and brackets."""
    a, b = text.index("("), text.rindex(")")
    return text[a + 1:b], text[b + 2:].split()


def start_of(pid):
    """Start time in clock ticks after boot, which with the PID identifies a process. None when it is gone."""
    try:
        return int(parse_stat(read(f"/proc/{pid}/stat"))[1][19])
    except (OSError, ValueError, IndexError):
        return None


def display_name(comm, argv):
    """The kernel cuts names to 15 letters; the command line has the rest."""
    if argv:
        base = os.path.basename(argv[0].split(" ")[0]).lstrip("-")
        if len(comm) == 15 and base.startswith(comm):
            return base
    return comm


class Processes:
    """Keeps every process and works out rates between two calls of update()."""

    def __init__(self):
        self.all = {}
        self.count = 0
        self.time = None
        self.own_io = {}

    def _static(self, p):
        """Things that seldom change: user, command line, program file, control group."""
        base = f"/proc/{p.pid}/"
        try:
            m = re.search(r"^Uid:\s+\d+\s+(\d+)", read(base + "status"), re.M)
            p.uid = int(m.group(1)) if m else 0
            raw = read(base + "cmdline")
            p.argv = [a for a in raw.rstrip("\0").split("\0")] if raw else []
            p.cmdline = " ".join(p.argv).strip()
            p.cgroup = read(base + "cgroup").strip().rpartition("::")[2]
        except (OSError, ValueError):
            pass
        try:
            p.exe = os.readlink(base + "exe").removesuffix(" (deleted)")
        except OSError:
            p.exe = ""
        p.kernel = p.pid == 2 or p.ppid == 2
        p.name = display_name(p.comm, p.argv)

    def update(self, now=None):
        now = now or time.monotonic()
        span = now - self.time if self.time else None
        self.time = now
        self.count += 1
        alive = {}
        for entry in os.listdir("/proc"):
            if not entry[0].isdigit():
                continue
            pid = int(entry)
            try:
                comm, f = parse_stat(read(f"/proc/{entry}/stat", 1024))
            except (OSError, ValueError):
                continue
            start = int(f[19])
            p = self.all.get(pid)
            new = p is None or p.start != start
            if new:
                p = Proc(pid, start)
            p.state, p.ppid, p.threads = f[0], int(f[1]), int(f[17])
            p.nice, p.rt = int(f[16]), f[38] in ("1", "2", "6")
            renamed, p.comm = comm != p.comm, comm
            if new or renamed or p.seen == 1 or (p.seen + pid) % 16 == 0:
                self._static(p)         # the second look catches a program that was still being started
            ticks = int(f[11]) + int(f[12])
            p.d_ticks = 0 if new else max(0, ticks - p.ticks)
            p.ticks = ticks
            p.cpu = p.d_ticks / TICK / span / CPUS * 100 if span and not new else 0.0
            if not p.kernel:
                self._memory(p)
                self._disk(p, new, span)
            p.seen += 1
            alive[pid] = p
        self._reaped(alive, span)
        self.all = alive
        return alive

    def _memory(self, p):
        try:
            s = read(f"/proc/{p.pid}/statm", 256).split()
            p.virt, p.rss = int(s[0]) * PAGE, int(s[1]) * PAGE
            p.mem = max(0, int(s[1]) - int(s[2])) * PAGE        # without what is shared with other programs
        except (OSError, IndexError, ValueError):
            pass

    def _disk(self, p, new, span):
        p.child_read = p.child_write = 0
        if p.uid != ME and ME != 0:
            p.read_total = p.write_total = p.disk_read = p.disk_write = p.disk = None
            p.d_disk = 0
            return
        p.before = (None, None) if new else (p.read_total, p.write_total)
        try:
            r, w = self._io(p.pid)
        except (OSError, ValueError, KeyError):
            # The last counters are kept: a process that is ending can no longer be read, and they are needed then.
            p.disk_read = p.disk_write = p.disk = None
            p.d_disk = 0
            return
        self._rates(p, r, w, span)

    def _io(self, pid):
        io = dict(line.split(": ") for line in read(f"/proc/{pid}/io", 512).splitlines())
        return int(io["read_bytes"]), max(0, int(io["write_bytes"]) - int(io["cancelled_write_bytes"]))

    def _rates(self, p, r, w, span, ended=(0, 0)):
        """ended: the counters of children that are gone, which Linux has added to this process's own."""
        if not span or p.before[0] is None:
            p.disk_read = p.disk_write = 0.0
            p.d_disk = 0
        else:
            dr, dw = max(0, r - p.before[0]), max(0, w - p.before[1])
            p.child_read, p.child_write = min(dr, ended[0]), min(dw, ended[1])
            dr, dw = dr - p.child_read, dw - p.child_write
            p.disk_read, p.disk_write, p.d_disk = dr / span, dw / span, dr + dw
        p.disk = p.disk_read + p.disk_write
        p.read_total, p.write_total = r, w

    def _reaped(self, alive, span):
        """Takes what ended processes had read and written off the rates of the parents that now carry it."""
        ended = {}
        for pid, p in self.all.items():
            if alive.get(pid) is p or p.read_total is None:
                continue
            up, passed = p.ppid, {pid}
            while up in self.all and alive.get(up) is not self.all[up] and up not in passed:     # the parent ended too
                passed.add(up)
                up = self.all[up].ppid
            if up in alive:
                r, w = ended.get(up, (0, 0))
                ended[up] = r + p.read_total, w + p.write_total
        for pid, gone in ended.items():
            p = alive[pid]
            if p.disk is None:
                continue
            try:
                r, w = self._io(pid)        # again: a child may have ended after the parent was first read
            except (OSError, ValueError, KeyError):
                r, w = p.read_total, p.write_total
            self._rates(p, r, w, span, gone)


# ---------------------------------------------------------------------- the computer
class Cpu:
    def __init__(self):
        self.last = {}
        self.total = 0.0
        self.kernel = 0.0
        self.cores = [0.0] * CPUS
        self.info = cpu_info()

    def update(self):
        for line in read("/proc/stat", 1 << 18).splitlines():
            if not line.startswith("cpu"):
                break
            name, *v = line.split()
            v = [int(x) for x in v[:8]]         # guest time is already part of user time
            total, idle, kernel = sum(v), v[3] + v[4], v[2] + v[5] + v[6]
            before = self.last.get(name)
            self.last[name] = (total, idle, kernel)
            if not before:
                continue
            dt = total - before[0]
            busy = max(0.0, min(100.0, 100 * (1 - (idle - before[1]) / dt))) if dt > 0 else 0.0
            if name == "cpu":
                self.total = busy
                self.kernel = max(0.0, min(busy, 100 * (kernel - before[2]) / dt)) if dt > 0 else 0.0
            else:
                n = int(name[3:])
                if n >= len(self.cores):
                    self.cores += [0.0] * (n + 1 - len(self.cores))
                self.cores[n] = busy

    def speed(self):
        """Average clock of all cores in Hz, or None."""
        v = [read_int(f"/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq") for i in range(CPUS)]
        v = [x for x in v if x]
        if v:
            return sum(v) / len(v) * 1000
        m = re.findall(r"^cpu MHz\s*: ([\d.]+)", read_or("/proc/cpuinfo"), re.M)
        return sum(map(float, m)) / len(m) * 1e6 if m else None


class CpuSensors:
    """Temperature and power of the processor. Where they are is looked up once."""
    # Names of drivers, and the labels for the whole processor in the order they are wanted.
    DRIVERS = {"coretemp": ("Package id",), "k10temp": ("Tdie", "Tctl"), "zenpower": ("Tdie", "Tctl"), "cpu_thermal": ("",), "scpi_sensors": ("CPU",)}

    def __init__(self, sys="/sys/class/"):
        self.heats, self.meters, self.last = [], [], None
        for h in _names(sys + "hwmon"):
            at = f"{sys}hwmon/{h}/"
            labels = self.DRIVERS.get(read_or(at + "name"))
            if not labels:
                continue
            found = {f[:-6]: read_or(f"{at}{f[:-6]}_label") for f in _names(at) if re.fullmatch(r"temp\d+_input", f)}
            for want in labels:
                hit = [f"{at}{t}_input" for t, label in found.items() if label.startswith(want)]
                if hit:
                    self.heats += hit           # one for each socket
                    break
        if not self.heats:
            zones = [(read_or(f"{sys}thermal/{z}/type"), f"{sys}thermal/{z}/temp") for z in _names(sys + "thermal") if z.startswith("thermal_zone")]
            self.heats = [p for kind, p in zones if kind == "x86_pkg_temp"] or [p for kind, p in zones if re.match(r"cpu|soc[-_]thermal", kind)]
        for d in _names(sys + "powercap"):      # Intel's meter, which AMD's processors have as well
            at = f"{sys}powercap/{d}/"
            if re.fullmatch(r"intel-rapl:\d+", d) and read_or(at + "name").startswith("package"):
                self.meters.append((at + "energy_uj", read_int(at + "max_energy_range_uj")))

    def heat(self):
        """The hottest sensor in degrees, or None."""
        v = [x / 1000 for x in map(read_int, self.heats) if x and 0 < x < 150_000]
        return max(v, default=None)

    def power(self, now):
        """Watts since the last call; None when there is no meter or nothing to compare with, -1 when only administrators may read it."""
        if not self.meters:
            return None
        used = [read_int(path) for path, _ in self.meters]
        if None in used:
            return -1 if not os.access(self.meters[0][0], os.R_OK) else None
        last, self.last = self.last, (now, used)
        if not last or now <= last[0]:
            return None
        spent = sum(b - a if b >= a else b - a + (top or 0) for a, b, (_, top) in zip(last[1], used, self.meters))
        return max(0.0, spent / 1e6 / (now - last[0]))


def _names(path):
    try:
        return sorted(os.listdir(path))
    except OSError:
        return []


def size_text(text):
    """'1280K' -> bytes"""
    m = re.match(r"(\d+)([KMG]?)", text or "")
    return int(m.group(1)) * {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3}[m.group(2)] if m else 0


def cpu_info():
    out = {"name": "Processor", "sockets": 1, "cores": CPUS, "logical": CPUS, "base": None, "virtual": None, "caches": {}}
    try:
        with open("/proc/cpuinfo") as f:
            text = f.read()
    except OSError:
        return out
    m = re.search(r"^model name\s*: (.+)$", text, re.M)
    if m:
        out["name"] = re.sub(r"\s+", " ", m.group(1))
    phys = re.findall(r"^physical id\s*: (\d+)", text, re.M)
    core = re.findall(r"^core id\s*: (\d+)", text, re.M)
    if phys and len(phys) == len(core):
        out["sockets"], out["cores"] = len(set(phys)), len(set(zip(phys, core)))
    flags = re.search(r"^flags\s*: (.+)$", text, re.M)
    words = flags.group(1).split() if flags else []
    if "hypervisor" in words:
        out["virtual"] = "Running in a virtual machine"
    elif "vmx" in words or "svm" in words:
        # The processor supports it; /dev/kvm exists only when the firmware has it switched on.
        out["virtual"] = "Enabled" if os.path.exists("/dev/kvm") else "Disabled"
    elif words:
        out["virtual"] = "Not supported"
    base = read_int("/sys/devices/system/cpu/cpu0/cpufreq/base_frequency")
    m = re.search(r"@ ([\d.]+)GHz", out["name"])
    out["base"] = base * 1000 if base else float(m.group(1)) * 1e9 if m else None
    seen = set()
    for i in range(CPUS):
        for n in range(6):
            d = f"/sys/devices/system/cpu/cpu{i}/cache/index{n}/"
            level = read_or(d + "level")
            if not level:
                break
            who = (level, read_or(d + "type"), read_or(d + "shared_cpu_list"))
            if who not in seen:
                seen.add(who)
                out["caches"][level] = out["caches"].get(level, 0) + size_text(read_or(d + "size"))
    return out


def memory():
    """Everything in /proc/meminfo, in bytes, plus 'Used' as `free` works it out."""
    out = {}
    for line in read("/proc/meminfo").splitlines():
        k, v = line.split(":")
        n = v.split()
        out[k] = int(n[0]) * (1024 if len(n) > 1 else 1)
    out["Used"] = out["MemTotal"] - out.get("MemAvailable", out["MemFree"])
    return out


def squeezed(proc="/proc/", sys="/sys/"):
    """Memory that Linux keeps compressed: (bytes that are in it, bytes it takes), or None when neither zram nor zswap is used."""
    inside = takes = 0
    on = False
    for line in read_or(proc + "swaps").splitlines()[1:]:
        m = re.match(r"/dev/(zram\d+)\s", line)
        v = read_or(f"{sys}block/{m.group(1)}/mm_stat").split() if m else []
        if len(v) > 2:
            on, inside, takes = True, inside + int(v[0]), takes + int(v[2])
    m = dict(re.findall(r"^(Zswap|Zswapped):\s+(\d+) kB", read_or(proc + "meminfo"), re.M))
    if int(m.get("Zswapped", 0)) or read_or(sys + "module/zswap/parameters/enabled") == "Y":
        on, inside, takes = True, inside + int(m.get("Zswapped", 0)) * 1024, takes + int(m.get("Zswap", 0)) * 1024
    return (inside, takes) if on else None


def unescape(text):
    return re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1), 8)), text)


def mounts():
    """'259:7' -> [mount points], shortest first"""
    out = {}
    for line in read_or("/proc/self/mountinfo").splitlines():
        f = line.split(" ")
        if f[3] == "/" or not f[4].startswith(("/snap", "/var/snap")):
            dev, source = f[2], unescape(f[f.index("-") + 2])
            if dev.startswith("0:") and source.startswith("/dev/"):         # btrfs gives a number of its own, not the disk's
                try:
                    n = os.stat(source).st_rdev
                    dev = f"{os.major(n)}:{os.minor(n)}" if n else dev
                except OSError:
                    pass
            out.setdefault(dev, []).append(unescape(f[4]))
    return {k: sorted(set(v), key=len) for k, v in out.items()}


class Disk:
    def __init__(self, name):
        self.name = name
        d = f"/sys/block/{name}/"
        self.model = re.sub(r"\s+", " ", read_or(d + "device/model")) or name
        self.size = (read_int(d + "size") or 0) * 512
        spins = read_or(d + "queue/rotational") == "1"
        bus = os.path.realpath(d)
        self.usb = "/usb" in bus
        self.kind = "SSD (NVMe)" if name.startswith("nvme") else "Removable" if read_or(d + "removable") == "1" else "HDD" if spins else "SSD"
        if self.usb:
            self.kind += " (USB)"
        self.last = None
        self.active = self.read = self.write = 0.0
        self.response = None
        self.mounted = []

    def find_mounts(self, table):
        d = f"/sys/block/{self.name}/"
        parts = [d] + [d + n + "/" for n in sorted(os.listdir(d)) if n.startswith(self.name)] if os.path.isdir(d) else []
        found = []
        for part in parts:
            dev = read_or(part + "dev")
            found += table.get(dev, [])[:1]
            try:
                for holder in os.listdir(part + "holders"):         # encrypted disks and LVM
                    found += table.get(read_or(part + f"holders/{holder}/dev"), [])[:1]
            except OSError:
                pass
        self.mounted = sorted(dict.fromkeys(found), key=len)

    def label(self):
        return f" ({' '.join(m if m == '/' else os.path.basename(m) for m in self.mounted[:1])})" if self.mounted else ""


class Disks:
    def __init__(self):
        self.all = {}
        self.time = None
        self.looked = 0

    def update(self, now=None):
        now = now or time.monotonic()
        span = now - self.time if self.time else None
        self.time = now
        names = sorted(n for n in os.listdir("/sys/block") if os.path.exists(f"/sys/block/{n}/device") and not n.startswith(("sr", "fd")))
        changed = names != list(self.all)
        if changed:
            self.all = {n: self.all.get(n) or Disk(n) for n in names}
        if changed or now - self.looked > 10:
            self.looked, table = now, mounts()
            for d in self.all.values():
                d.find_mounts(table)
        for name, d in self.all.items():
            try:
                v = [int(x) for x in read(f"/sys/block/{name}/stat").split()]
            except (OSError, ValueError):
                continue
            now_v = (v[0], v[2], v[3], v[4], v[6], v[7], v[9])      # reads, sectors, ms, writes, sectors, ms, busy ms
            if d.last and span:
                e = [max(0, a - b) for a, b in zip(now_v, d.last)]
                d.read, d.write = e[1] * 512 / span, e[4] * 512 / span
                d.active = min(100.0, e[6] / (span * 1000) * 100)
                ios = e[0] + e[3]
                d.response = (e[2] + e[5]) / ios if ios else 0.0
            d.last = now_v


class Adapter:
    def __init__(self, name):
        self.name = name
        d = f"/sys/class/net/{name}/"
        self.physical = os.path.exists(d + "device")
        self.wifi = os.path.isdir(d + "wireless") or os.path.exists(d + "phy80211")
        self.kind = "Wi-Fi" if self.wifi else "Ethernet" if self.physical else "Virtual"
        self.last = None
        self.sent = self.received = 0.0
        self.sent_total = self.received_total = 0
        self.up = False
        self.speed = None           # bits per second
        self.product = self._product(d)

    def _product(self, d):
        if not self.physical:
            return {"docker0": "Docker bridge", "tailscale0": "Tailscale tunnel"}.get(self.name, "Virtual adapter")
        v, p = read_or(d + "device/vendor"), read_or(d + "device/device")
        return pci_name(v, p) or read_or(d + "device/interface") or self.name


class Network:
    def __init__(self):
        self.all = {}
        self.time = None

    def update(self, now=None):
        now = now or time.monotonic()
        span = now - self.time if self.time else None
        self.time = now
        found = {}
        for name in sorted(os.listdir("/sys/class/net")):
            d = f"/sys/class/net/{name}/"
            if name == "lo" or not os.path.isdir(d):
                continue
            a = self.all.get(name) or Adapter(name)
            state, carrier = read_or(d + "operstate"), read_or(d + "carrier")
            a.up = state == "up" or (state == "unknown" and carrier == "1")
            if not a.physical and not a.up:
                continue            # a bridge or tunnel that is switched off is only clutter
            if not a.physical and name.startswith(("veth", "br-")):
                continue
            mbps = read_int(d + "speed")
            a.speed = mbps * 1e6 if mbps and mbps > 0 and a.physical else None
            rx, tx = read_int(d + "statistics/rx_bytes", 0), read_int(d + "statistics/tx_bytes", 0)
            if a.last and span:
                a.received, a.sent = max(0, rx - a.last[0]) / span, max(0, tx - a.last[1]) / span
            a.last = (rx, tx)
            a.received_total, a.sent_total = rx, tx
            found[name] = a
        order = {"Ethernet": 1, "Wi-Fi": 0, "Virtual": 2}
        self.all = dict(sorted(found.items(), key=lambda kv: (not kv[1].physical, order[kv[1].kind], kv[0])))


_pci = {}


def pci_name(vendor, device):
    """'0x8086', '0x46a3' -> 'Intel Corporation Alder Lake-P ...' from the system's own list."""
    vendor, device = vendor.removeprefix("0x"), device.removeprefix("0x")
    if not vendor or not device:
        return ""
    key = vendor + device
    if key in _pci:
        return _pci[key]
    _pci[key] = ""
    for path in ("/usr/share/misc/pci.ids", "/usr/share/hwdata/pci.ids"):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                maker = None
                for line in f:
                    if maker is None:
                        if line.startswith(vendor + "  "):
                            maker = line[6:].strip()
                    elif line.startswith("\t" + device + "  "):
                        _pci[key] = f"{maker} {line[7:].strip()}"
                        return _pci[key]
                    elif line[0] not in "\t#\n":
                        break
        except OSError:
            continue
    return ""


def load_average_threads():
    """Number of threads in the whole system."""
    try:
        return int(read("/proc/loadavg").split()[3].split("/")[1])
    except (OSError, ValueError, IndexError):
        return 0


def open_files():
    try:
        return int(read("/proc/sys/fs/file-nr").split()[0])
    except (OSError, ValueError):
        return None


def uptime():
    try:
        return float(read("/proc/uptime").split()[0])
    except (OSError, ValueError):
        return 0.0
