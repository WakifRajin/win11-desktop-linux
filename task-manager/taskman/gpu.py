"""Graphics cards: use per card and per process.

Intel and AMD: the kernel reports the time each program kept each engine busy (/proc/PID/fdinfo). An ordinary user
sees this only for their own programs, so the card's use is the sum of those.
NVIDIA: asked from the driver's own library, libnvidia-ml.
Graphics in the chip of most ARM computers (Mali, Adreno, VideoCore): as Intel and AMD, but they have no PCI address. A
program's connection to one says only the name of the driver.
"""
import ctypes
import os
import re

from .procfs import pci_name, read, read_int, read_or

ENGINES = {"render": "3D", "gfx": "3D", "rcs": "3D", "copy": "Copy", "dma": "Copy", "bcs": "Copy",
           "video": "Video Decode", "dec": "Video Decode", "vcs": "Video Decode", "vcn": "Video Decode", "dec_1": "Video Decode",
           "video-enhance": "Video Processing", "vecs": "Video Processing", "enc": "Video Encode", "enc_1": "Video Encode",
           "compute": "Compute", "ccs": "Compute",
           # Mali
           "fragment": "3D", "vertex-tiler": "Geometry", "panthor": "3D", "pp": "3D", "gp": "Geometry",
           # Adreno, VideoCore, Vivante
           "gpu": "3D", "bin": "Geometry", "tfu": "Copy", "csd": "Compute", "cache_clean": None, "cpu": None,      # those two are not drawing
           "pipe-3D": "3D", "pipe-2D": "2D", "pipe-VG": "Vector graphics"}
UNIT = {"": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}


def parse_fdinfo(text):
    """-> (driver, card address, client id, {engine: (busy, capacity, total or None)}, memory bytes)"""
    pairs = dict(line.split(":\t", 1) if ":\t" in line else line.partition(":")[::2] for line in text.splitlines() if ":" in line)
    engines, memory, old_memory = {}, 0, 0
    for k, v in pairs.items():
        v = v.split()
        if not v:
            continue
        if k.startswith("drm-engine-capacity-") or k.startswith("drm-total-cycles-"):
            continue
        if k.startswith("drm-engine-"):
            name = k[11:]
            engines[name] = (int(v[0]), int(pairs.get("drm-engine-capacity-" + name, "1").split()[0]) or 1, None)
        elif k.startswith("drm-cycles-"):
            name = k[11:]
            total = pairs.get("drm-total-cycles-" + name)
            if total:
                engines[name] = (int(v[0]), int(pairs.get("drm-engine-capacity-" + name, "1").split()[0]) or 1, int(total.split()[0]))
        elif k.startswith("drm-resident-"):
            memory += int(v[0]) * UNIT.get(v[1] if len(v) > 1 else "", 1)
        elif k.startswith("drm-memory-"):
            old_memory += int(v[0]) * UNIT.get(v[1] if len(v) > 1 else "", 1)
    return (pairs.get("drm-driver", "").strip(), pairs.get("drm-pdev", "").strip(), pairs.get("drm-client-id", "").strip(), engines, memory or old_memory)


class Card:
    nvidia = False
    on_chip = False             # part of the processor's chip, without a PCI address
    switched_off = False        # the driver could tell the use, but an administrator has to switch that on
    IDLE_WAIT = 15              # seconds between looks at a card nobody uses, so that it can power down

    def __init__(self, address, driver, node):
        self.address, self.driver, self.node = address, driver, node
        self.dev = f"/sys/bus/pci/devices/{address}/"
        name = pci_name(read_or(self.dev + "vendor"), read_or(self.dev + "device"))
        m = re.search(r"\[([^\]]+)\]$", name)
        maker = name.split(" ")[0].title() if name else ""
        self.name = f"{maker} {m.group(1)}" if m else name or "Graphics card"
        self.use = None             # percent of the busiest engine; None when unknown
        self.engines = {}           # name -> percent
        self.memory = self.memory_total = self.temperature = self.clock = self.power = None
        self.version = ""
        self.asleep = False
        self.dedicated = False
        self.with_cpu = False       # the power is that of the whole chip, processor included
        self.asked, self.busy = None, None

    def rests(self, now, needed):
        """Whether to leave the card alone, because each question to AMD's driver wakes it or keeps it awake."""
        self.asleep = self.driver == "amdgpu" and read_or(self.dev + "power/runtime_status") == "suspended"
        if self.asleep:
            self.use, self.engines, self.memory, self.temperature, self.clock, self.power = 0.0, {}, None, None, None, None
            self.asked = None
            return True
        if self.driver == "amdgpu" and not needed and self.busy == 0 and self.asked is not None and now - self.asked < self.IDLE_WAIT \
                and read_or(self.dev + "power/control") == "auto":
            return True
        self.asked = now
        return False

    def sensors(self):
        self.clock = read_int(f"/sys/class/drm/{self.node}/gt_act_freq_mhz")       # 0 while the card rests
        self.busy = read_int(self.dev + "gpu_busy_percent")
        if self.busy is not None:                               # amdgpu knows the use of the whole card
            self.use = float(self.busy)
        total = read_int(self.dev + "mem_info_vram_total")
        if total:
            self.memory_total, self.memory, self.dedicated = total, read_int(self.dev + "mem_info_vram_used"), True
        try:
            for h in os.listdir(self.dev + "hwmon"):
                at = f"{self.dev}hwmon/{h}/"
                t = read_int(at + "temp1_input")
                self.temperature = t / 1000 if t else None
                # Millionths of a watt. Which of the two there is depends on the card.
                power = next((v for v in (read_int(at + "power1_average"), read_int(at + "power1_input")) if v is not None), None)
                self.power = power / 1e6 if power is not None else None
                if self.driver == "amdgpu":
                    hz = read_int(at + "freq1_input")
                    self.clock = round(hz / 1e6) if hz is not None else None
                    self.with_cpu = not os.path.exists(at + "freq2_input")      # only cards of their own have a clock for memory
        except OSError:
            pass


# ------------------------------------------------------------------------- NVIDIA
class _Use(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _Memory(ctypes.Structure):
    """Version 2, which tells what the driver keeps for itself from what programs use."""
    _fields_ = [("version", ctypes.c_uint), ("total", ctypes.c_ulonglong), ("reserved", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _ProcessUse(ctypes.Structure):
    _fields_ = [("pid", ctypes.c_uint), ("stamp", ctypes.c_ulonglong), ("sm", ctypes.c_uint), ("mem", ctypes.c_uint), ("enc", ctypes.c_uint), ("dec", ctypes.c_uint)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("pid", ctypes.c_uint), ("memory", ctypes.c_ulonglong), ("gi", ctypes.c_uint), ("ci", ctypes.c_uint)]


class NvidiaCard(Card):
    nvidia = True
    lib = None

    def __init__(self, address, node):
        super().__init__(address, "nvidia", node)
        self.handle = None
        self.asked = self.stamp = 0
        self.per_process = {}
        self.dedicated = True

    def _open(self):
        if self.handle:
            return True
        try:
            if NvidiaCard.lib is None:
                lib = ctypes.CDLL("libnvidia-ml.so.1")
                if lib.nvmlInit_v2():
                    return False
                NvidiaCard.lib = lib
            h = ctypes.c_void_p()
            if self.lib.nvmlDeviceGetHandleByPciBusId_v2(self.address.encode(), ctypes.byref(h)):
                return False
        except (OSError, AttributeError):
            return False
        self.handle = h
        text = ctypes.create_string_buffer(96)
        if not self.lib.nvmlDeviceGetName(h, text, 96):
            self.name = text.value.decode()
            if not self.name.startswith("NVIDIA"):
                self.name = "NVIDIA " + self.name
        if not self.lib.nvmlSystemGetDriverVersion(text, 96):
            self.version = text.value.decode()
        return True

    def _number(self, call, *args):
        v = ctypes.c_uint()
        return v.value if not getattr(self.lib, call)(self.handle, *args, ctypes.byref(v)) else None

    def poll(self, now, watched):
        """Asks the driver, but lets a sleeping card sleep."""
        self.asleep = read_or(self.dev + "power/runtime_status") == "suspended"
        if self.asleep:
            self.use, self.engines, self.memory, self.temperature, self.clock, self.power = 0.0, {}, None, None, None, None
            self.per_process = {}
            return
        if not watched and self.use == 0 and not self.per_process and now - self.asked < self.IDLE_WAIT:
            return
        self.asked = now
        if not self._open():
            self.use, self.engines = None, {}
            return
        use, mem = _Use(), _Memory(version=ctypes.sizeof(_Memory) | 2 << 24)
        self.use = None if self.lib.nvmlDeviceGetUtilizationRates(self.handle, ctypes.byref(use)) else float(use.gpu)
        self.engines = {} if self.use is None else {"3D": self.use, "Memory controller": float(use.memory)}
        for name, call in (("Video Encode", "nvmlDeviceGetEncoderUtilization"), ("Video Decode", "nvmlDeviceGetDecoderUtilization")):
            v, period = ctypes.c_uint(), ctypes.c_uint()
            if not getattr(self.lib, call)(self.handle, ctypes.byref(v), ctypes.byref(period)):
                self.engines[name] = float(v.value)
        try:
            if not self.lib.nvmlDeviceGetMemoryInfo_v2(self.handle, ctypes.byref(mem)):
                self.memory, self.memory_total = mem.used, mem.total
        except AttributeError:      # a driver older than 2021
            pass
        self.temperature = self._number("nvmlDeviceGetTemperature", 0)
        self.clock = self._number("nvmlDeviceGetClockInfo", 0)
        power = self._number("nvmlDeviceGetPowerUsage")
        self.power = power / 1000 if power is not None else None
        self._processes()

    def _processes(self):
        out = {}
        for call in ("nvmlDeviceGetGraphicsRunningProcesses_v3", "nvmlDeviceGetComputeRunningProcesses_v3"):
            n, rows = ctypes.c_uint(256), (_ProcessInfo * 256)()
            try:
                if not getattr(self.lib, call)(self.handle, ctypes.byref(n), rows):
                    for r in rows[:n.value]:
                        out[r.pid] = [0.0, "3D", r.memory if r.memory < 1 << 60 else None]
            except AttributeError:
                pass
        n, rows = ctypes.c_uint(1024), (_ProcessUse * 1024)()
        if not self.lib.nvmlDeviceGetProcessUtilization(self.handle, rows, ctypes.byref(n), ctypes.c_ulonglong(self.stamp)):
            newest = {}
            for r in rows[:n.value]:
                self.stamp = max(self.stamp, r.stamp)
                if r.pid not in newest or r.stamp > newest[r.pid].stamp:
                    newest[r.pid] = r
            for pid, r in newest.items():
                best = max((r.sm, "3D"), (r.enc, "Video Encode"), (r.dec, "Video Decode"))
                if best[0] <= 100:
                    o = out.setdefault(pid, [0.0, "3D", None])
                    o[0], o[1] = float(best[0]), best[1]
        self.per_process = {k: tuple(v) for k, v in out.items()}


# ------------------------------------------------------------------ graphics on the chip
CHIPS = {"panfrost": "Arm Mali", "panthor": "Arm Mali", "lima": "Arm Mali", "msm": "Qualcomm Adreno", "v3d": "Broadcom VideoCore", "vc4": "Broadcom VideoCore",
         "asahi": "Apple GPU", "etnaviv": "Vivante", "tegra": "NVIDIA Tegra", "powervr": "Imagination PowerVR"}


def chip_driver(name):
    """The name a driver gives itself in fdinfo, from the one it has as a part of the system."""
    if name.startswith(("msm", "adreno")):
        return "msm"
    return {"vc4-drm": "vc4", "drm": "tegra", "tegra-drm": "tegra"}.get(name, name)


def chip_name(driver, compatible):
    """compatible: what the device tree says the graphics are, such as "arm,mali-t860" or "qcom,adreno-730.1"."""
    m = re.search(r"arm,mali-([tg]?\d+)", compatible)
    if m:
        return f"Arm Mali-{m.group(1).upper()}"
    m = re.search(r"qcom,adreno-(\d{3})", compatible)
    if m:
        return f"Qualcomm Adreno {m.group(1)}"
    for part, name in (("2711-v3d", "VI"), ("2712-v3d", "VII"), ("2835-vc4", "IV")):
        if part in compatible:
            return f"Broadcom VideoCore {name}"
    return CHIPS.get(driver) or "Graphics card"


class ChipCard(Card):
    on_chip = True

    def __init__(self, address, driver, node, dev, platform="/sys/bus/platform/devices/", thermal="/sys/class/thermal/"):
        super().__init__(address, driver, node)
        self.dev = self.core = dev + "/"
        if driver == "msm":         # the screen and the graphics are two devices there, and the first one is the card
            self.core = next((platform + d + "/" for d in _listed(platform) if d.endswith(".gpu")), self.core)
        self.name = chip_name(driver, read_or(self.core + "of_node/compatible").replace("\0", " "))
        self.heat = next((thermal + z + "/temp" for z in _listed(thermal) if z.startswith("thermal_zone") and re.match(r"gpu", read_or(thermal + z + "/type"))), None)

    def rests(self, now, needed):
        return False                # nothing here wakes it

    def sensors(self):
        self.switched_off = read_or(self.dev + "profiling") == "0"
        speed = next((v for v in (read_int(f"{self.core}devfreq/{d}/cur_freq") for d in _listed(self.core + "devfreq")) if v), None)
        self.clock = 0 if speed and read_or(self.core + "power/runtime_status") == "suspended" else round(speed / 1e6) if speed else None
        t = read_int(self.heat) if self.heat else None
        self.temperature = t / 1000 if t and t > 0 else None


def _listed(path):
    try:
        return sorted(os.listdir(path))
    except OSError:
        return []


# ----------------------------------------------------------------------------- all
def find_chips(root="/sys/class/drm"):
    """Cards that are no PCI devices. Those without a node for drawing only drive a screen, and are left out."""
    out = []
    for node in _listed(root):
        real = os.path.realpath(f"{root}/{node}/device")
        if not re.fullmatch(r"card\d+", node) or os.path.basename(os.path.realpath(real + "/subsystem")) not in ("platform", "host1x"):
            continue
        if not any(n.startswith("renderD") for n in _listed(real + "/drm")) or not os.path.exists(real + "/driver"):
            continue
        driver = chip_driver(os.path.basename(os.path.realpath(real + "/driver")))
        if driver in CHIPS:
            out.append(ChipCard(os.path.basename(real), driver, node, real))
    return out


def find_cards():
    cards = []
    try:
        nodes = sorted((n for n in os.listdir("/sys/class/drm") if re.fullmatch(r"card\d+", n)), key=lambda n: os.path.basename(os.path.realpath(f"/sys/class/drm/{n}/device")))
    except OSError:
        return []
    for node in nodes:
        real = os.path.realpath(f"/sys/class/drm/{node}/device")
        address = os.path.basename(real)
        driver = os.path.basename(os.path.realpath(real + "/driver")) if os.path.exists(real + "/driver") else ""
        if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.\d", address):
            continue
        cards.append(NvidiaCard(address, node) if driver == "nvidia" else Card(address, driver, node))
    return cards + find_chips()


class Graphics:
    def __init__(self, files):
        self.files = files
        self.cards = find_cards()
        self.by_address = {c.address: c for c in self.cards}
        self.last = {}
        self.time = None

    def update(self, procs, now, watched=None):
        """Fills in gpu, gpu_engine and gpu_mem. watched: address of the card on screen."""
        chips = {c.driver: c.address for c in self.cards if c.on_chip}
        span = now - self.time if self.time else None
        self.time = now
        for p in procs.values():
            p.gpu, p.gpu_engine, p.gpu_mem = (0.0, "", 0) if p.pid in self.files.readable else (None, "", None)
        clients, sums, memory = {}, {}, {}
        for pid, fds in self.files.graphics.items():
            p = procs.get(pid)
            if p is None:
                continue
            for fd in fds:
                try:
                    driver, address, client, engines, mem = parse_fdinfo(read(f"/proc/{pid}/fdinfo/{fd}", 4096))
                except (OSError, ValueError, IndexError):
                    continue
                address = address or chips.get(driver, "")
                if not client or (address, client) in clients:
                    continue                # the same connection to the card, opened twice
                clients[(address, client)] = engines
                memory[address] = memory.get(address, 0) + mem
                p.gpu_mem = (p.gpu_mem or 0) + mem
                old = self.last.get((address, client))
                if not old or not span or address not in self.by_address:
                    continue
                index = self.cards.index(self.by_address[address])
                for name, (busy, capacity, total) in engines.items():
                    if name not in old:
                        continue
                    spent = busy - old[name][0]
                    whole = total - old[name][2] if total and old[name][2] else span * 1e9
                    pct = max(0.0, min(100.0, 100 * spent / whole / capacity)) if whole > 0 else 0.0
                    nice = ENGINES.get(name, name)
                    if nice is None:
                        continue
                    sums.setdefault(address, {}).setdefault(nice, 0.0)
                    sums[address][nice] += pct
                    if pct > (p.gpu or 0):
                        p.gpu, p.gpu_engine = pct, f"GPU {index} - {nice}"
        self.last = clients
        for i, c in enumerate(self.cards):
            if c.nvidia:
                c.poll(now, watched == c.address)
                for pid, (use, engine, mem) in c.per_process.items():
                    p = procs.get(pid)
                    if p is not None:
                        p.gpu_mem = (p.gpu_mem or 0) + (mem or 0)
                        if use >= (p.gpu or 0):
                            p.gpu, p.gpu_engine = use, f"GPU {i} - {engine}"
            else:
                c.engines = {k: min(100.0, v) for k, v in sums.get(c.address, {}).items()}
                tells = any(a == c.address and (engines or not c.on_chip) for (a, _), engines in clients.items())
                c.use = max(c.engines.values(), default=0.0) if tells or c.driver in ("i915", "xe", "amdgpu") else None
                if not c.dedicated:
                    c.memory = memory.get(c.address, 0)
                if not c.rests(now, watched == c.address or c.address in memory):
                    c.sensors()
