"""Readings, grouping, startup entries and actions. Acts only on processes and services it starts itself."""
import atexit
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HOME = tempfile.mkdtemp(prefix="taskman-data-")
atexit.register(shutil.rmtree, HOME, True)
os.environ.update(XDG_CONFIG_HOME=HOME + "/config", XDG_STATE_HOME=HOME + "/state", XDG_CONFIG_DIRS=HOME + "/system", XDG_CURRENT_DESKTOP="ubuntu:GNOME")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from taskman import actions, apps, fmt, gpu, history, procfs, services, sockets, startup  # noqa: E402

started = []


def spawn(*cmd, **kw):
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    started.append(p)
    return p


def tearDownModule():
    for p in started:
        if p.poll() is None:
            p.kill()
        p.wait()


def key(pid):
    return (pid, procfs.start_of(pid))


class Readings(unittest.TestCase):
    def test_stat_with_odd_names(self):
        comm, f = procfs.parse_stat("12 (a) b (c)) S 3 " + " ".join(map(str, range(5, 53))))
        self.assertEqual((comm, f[0], f[1]), ("a) b (c)", "S", "3"))

    def test_every_process_is_listed(self):
        mine = set(procfs.Processes().update())
        ps = {int(x) for x in subprocess.run(["ps", "-e", "-o", "pid="], capture_output=True, text=True).stdout.split()}
        self.assertLess(len(mine ^ ps), 12)         # a few come and go in between
        self.assertIn(os.getpid(), mine)

    def test_cpu_disk_and_memory_of_a_known_load(self):
        code = "import time,os\nb=bytearray(80<<20)\nf=open(%r,'wb')\ne=time.time()+3\nwhile time.time()<e:\n f.seek(0); f.write(os.urandom(4<<20)); f.flush(); os.fdatasync(f.fileno())"
        p = spawn(sys.executable, "-c", code % (HOME + "/load"))
        procs, cpu = procfs.Processes(), procfs.Cpu()
        time.sleep(.6)
        procs.update()
        cpu.update()
        a = time.monotonic()
        before = sum(int(x) for x in procfs.parse_stat(procfs.read(f"/proc/{p.pid}/stat"))[1][11:13])
        time.sleep(1.2)
        x = procs.update()[p.pid]
        cpu.update()
        after = sum(int(v) for v in procfs.parse_stat(procfs.read(f"/proc/{p.pid}/stat"))[1][11:13])
        expect = (after - before) / procfs.TICK / (time.monotonic() - a) / procfs.CPUS * 100
        self.assertAlmostEqual(x.cpu, expect, delta=1.0)
        self.assertGreater(x.cpu, 100 / procfs.CPUS * .2)
        self.assertLess(x.cpu, 100 / procfs.CPUS * 1.15)
        self.assertGreater(x.mem, 80 << 20)
        self.assertLess(x.mem, 110 << 20)
        self.assertGreater(x.disk_write, 1 << 20)
        self.assertEqual(x.user, procfs.user_name(os.getuid()))
        self.assertTrue(x.name.startswith("python3"))
        self.assertIn("urandom", x.cmdline)
        self.assertGreater(cpu.total, 0)

    def test_an_ended_child_is_not_counted_twice(self):
        code = ("import os,subprocess,sys,time\n"
                "c=subprocess.Popen([sys.executable,'-c',\"import os,time\\nf=open(%r,'wb'); f.write(os.urandom(16<<20)); f.flush(); os.fsync(f.fileno())\\nopen(%r,'w')\\ntime.sleep(2)\"])\n"
                "c.wait(); open(%r,'w'); time.sleep(30)") % (HOME + "/child-load", HOME + "/child-wrote", HOME + "/child-gone")
        p = spawn(sys.executable, "-c", code)

        def wait_for(path):
            end = time.time() + 20
            while not os.path.exists(path):
                self.assertLess(time.time(), end)
                time.sleep(.02)
        wait_for(HOME + "/child-wrote")
        procs, h = procfs.Processes(), history.History(HOME + "/child.json")
        app = type("G", (), {"name": "Writer", "icon": ""})()

        def look():
            found = procs.update()
            mine = {x.pid: x for x in actions.tree(found, p.pid)}
            for x in mine.values():
                x.app = app
            h.add(mine, {})
            return mine
        self.assertEqual(len(look()), 2)
        wait_for(HOME + "/child-gone")
        x = look()[p.pid]
        self.assertGreaterEqual(x.child_write, 16 << 20)        # Linux did hand it to the parent
        self.assertLess(x.d_disk, 4 << 20)
        self.assertLess(h.apps["Writer"]["write"], 24 << 20)

    def test_btrfs_is_found_by_its_device(self):
        line = "33 2 0:35 /@ / rw shared:1 - btrfs /dev/fake-part rw\n34 2 0:5 / /run rw - tmpfs tmpfs rw\n"
        real_read, real_stat = procfs.read_or, procfs.os.stat
        procfs.read_or = lambda path, default="": line
        procfs.os.stat = lambda path: type("S", (), {"st_rdev": os.makedev(259, 3)})()
        try:
            self.assertEqual(procfs.mounts(), {"259:3": ["/"], "0:5": ["/run"]})
        finally:
            procfs.read_or, procfs.os.stat = real_read, real_stat

    def test_other_users_values_are_unknown_not_zero(self):
        if os.getuid() == 0:
            self.skipTest("root sees everything")
        p = procfs.Processes()
        p.update()
        one = p.update()[1]
        self.assertEqual((one.uid, one.disk), (0, None))
        self.assertEqual(fmt.mbs(one.disk), "—")

    def test_memory_like_free(self):
        m = procfs.memory()
        f = subprocess.run(["free", "-b"], capture_output=True, text=True).stdout.splitlines()[1].split()
        self.assertEqual(m["MemTotal"], int(f[1]))
        self.assertAlmostEqual(m["Used"], int(f[2]), delta=150 << 20)

    def test_disks_and_adapters(self):
        d = procfs.Disks()
        d.update()
        blocks = subprocess.run(["lsblk", "-dbno", "NAME,SIZE,TYPE"], capture_output=True, text=True).stdout.split("\n")
        real = {x.split()[0]: int(x.split()[1]) for x in blocks if x.endswith("disk") and os.path.exists(f"/sys/block/{x.split()[0]}/device")}
        self.assertEqual({k: v.size for k, v in d.all.items()}, real)
        n = procfs.Network()
        n.update()
        self.assertNotIn("lo", n.all)

    def test_priority_of_the_process(self):
        p = spawn("sleep", "30", preexec_fn=lambda: os.nice(7))
        x = procfs.Processes().update()[p.pid]
        self.assertEqual((x.nice, x.threads, actions.priority_name(x.nice)), (7, 1, "Below normal"))


class Network(unittest.TestCase):
    def test_tcp_traffic_is_given_to_its_process(self):
        address = next((a for a in self.addresses() if not a.startswith("127.")), None)
        if not address:
            self.skipTest("no network address")
        server = socket.create_server((address, 0))
        code = "import socket,sys,time\ns=socket.create_connection((sys.argv[1],int(sys.argv[2])))\ntime.sleep(1)\ns.sendall(b'x'*3000000)\ntime.sleep(5)"
        p = spawn(sys.executable, "-c", code, address, str(server.getsockname()[1]))
        conn, _ = server.accept()
        got = []

        def drain():
            n = 0
            while n < 3000000:
                n += len(conn.recv(1 << 20))
            got.append(n)
        t = threading.Thread(target=drain)
        t.start()
        files = sockets.Files()
        use, procs = sockets.NetworkUse(files, os.getuid()), procfs.Processes()
        use.update(procs.update(), time.monotonic(), True)
        t.join(8)
        time.sleep(.2)
        sums = use.update(procs.update(), time.monotonic(), True)
        self.assertAlmostEqual(sums[p.pid][0], 3000000, delta=2000)
        self.assertAlmostEqual(sums[os.getpid()][1], 3000000, delta=2000)
        self.assertGreater(procs.all[p.pid].net_out, 0)
        if os.getuid():
            self.assertIsNone(procs.all[1].net)
        conn.close()
        server.close()

    @staticmethod
    def addresses():
        return subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()


class Graphics(unittest.TestCase):
    INTEL = "pos:\t0\ndrm-driver:\ti915\ndrm-client-id:\t7\ndrm-pdev:\t0000:00:02.0\ndrm-resident-system0:\t2048 KiB\ndrm-engine-render:\t%d ns\ndrm-engine-video:\t0 ns\ndrm-engine-capacity-video:\t2\n"

    def test_fdinfo(self):
        driver, address, client, engines, mem = gpu.parse_fdinfo(self.INTEL % 5000)
        self.assertEqual((driver, address, client, mem), ("i915", "0000:00:02.0", "7", 2 << 20))
        self.assertEqual(engines, {"render": (5000, 1, None), "video": (0, 2, None)})

    def test_fdinfo_with_cycles(self):
        e = gpu.parse_fdinfo("drm-driver:\txe\ndrm-client-id:\t1\ndrm-pdev:\t0000:03:00.0\ndrm-cycles-rcs:\t50\ndrm-total-cycles-rcs:\t200\n")[3]
        self.assertEqual(e, {"rcs": (50, 1, 200)})

    def test_use_per_process(self):
        files = sockets.Files()
        files.readable, files.graphics = {5}, {5: ["1", "2"]}
        g = gpu.Graphics(files)
        g.cards = [gpu.Card("0000:00:02.0", "i915", "card9")]
        g.by_address = {"0000:00:02.0": g.cards[0]}
        p, other, busy = procfs.Proc(5, 1), procfs.Proc(6, 1), [0]
        real, gpu.read = gpu.read, lambda path, size=0: self.INTEL % busy[0]
        try:
            g.update({5: p, 6: other}, 10.0)
            busy[0] = 250_000_000
            g.update({5: p, 6: other}, 11.0)
        finally:
            gpu.read = real
        self.assertAlmostEqual(p.gpu, 25.0)         # and not 50 for the second, identical file
        self.assertEqual((p.gpu_engine, other.gpu), ("GPU 0 - 3D", None))
        self.assertAlmostEqual(g.cards[0].use, 25.0)

    def amd(self, control="auto", **files):
        """A card as AMD's driver shows it, in a folder."""
        dev = tempfile.mkdtemp(dir=HOME) + "/"
        os.makedirs(dev + "hwmon/hwmon3")
        os.mkdir(dev + "power")
        self.put(dev, **{"power/control": control, "power/runtime_status": "active", "gpu_busy_percent": 0, "mem_info_vram_total": 8 << 30, "mem_info_vram_used": 1 << 30,
                         "hwmon/hwmon3/temp1_input": 45000, "hwmon/hwmon3/freq1_input": 1500000000, **files})
        g = gpu.Graphics(sockets.Files())
        c = gpu.Card("0000:03:00.0", "amdgpu", "card9")
        c.dev, g.cards, g.by_address = dev, [c], {c.address: c}
        return g, c

    @staticmethod
    def put(dev, **files):
        for name, value in files.items():
            with open(dev + name, "w") as f:
                f.write(f"{value}\n")

    def test_amd_card(self):
        g, c = self.amd(**{"gpu_busy_percent": 37, "hwmon/hwmon3/power1_average": 35400000, "hwmon/hwmon3/freq2_input": 1000000000})
        g.update({}, 1.0)
        self.assertEqual((c.use, c.clock, c.power, c.temperature, c.memory, c.memory_total, c.with_cpu), (37.0, 1500, 35.4, 45.0, 1 << 30, 8 << 30, False))

    def test_amd_chip_with_graphics(self):
        g, c = self.amd(**{"hwmon/hwmon3/power1_input": 12000000, "hwmon/hwmon3/freq1_input": 0})
        g.update({}, 1.0)
        self.assertEqual((c.clock, c.power, c.with_cpu), (0, 12.0, True))

    def test_amd_without_the_readings(self):
        g, c = self.amd()
        os.remove(c.dev + "hwmon/hwmon3/freq1_input")
        g.update({}, 1.0)
        self.assertEqual((c.clock, c.power), (None, None))

    def test_a_sleeping_amd_card_is_not_asked(self):
        g, c = self.amd(**{"power/runtime_status": "suspended", "gpu_busy_percent": 99})
        c.sensors = lambda: self.fail("asked")
        g.update({}, 1.0, watched=c.address)
        self.assertEqual((c.asleep, c.use, c.clock, c.power, c.memory), (True, 0.0, None, None, None))

    def test_an_idle_amd_card_may_fall_asleep(self):
        def looks(control, times, busy=0, watched=None):
            g, c = self.amd(control, gpu_busy_percent=busy)
            seen, real = [], c.sensors
            c.sensors = lambda: (seen.append(1), real())
            for t in times:
                g.update({}, float(t), watched=watched)
            self.assertEqual((c.memory, c.clock), (1 << 30, 1500))
            return len(seen)
        self.assertEqual(looks("auto", range(1, 17)), 2)
        self.assertEqual(looks("auto", range(1, 17), watched="0000:03:00.0"), 16)
        self.assertEqual(looks("auto", range(1, 17), busy=5), 16)
        self.assertEqual(looks("on", range(1, 17)), 16)


class Tree(unittest.TestCase):
    """Made-up /sys folders, for hardware this computer does not have."""

    def setUp(self):
        self.root = tempfile.mkdtemp() + "/"
        self.addCleanup(shutil.rmtree, self.root)

    def put(self, **files):
        for name, value in files.items():
            os.makedirs(os.path.dirname(self.root + name), exist_ok=True)
            with open(self.root + name, "w") as f:
                f.write(f"{value}\n")

    def card(self, node, device, driver, bus="platform", draws=True, **files):
        at = f"devices/{device}/"
        os.makedirs(self.root + at + f"drm/{node}")
        if draws:
            os.makedirs(self.root + at + "drm/renderD128")
        for link, to in (("driver", f"bus/{bus}/drivers/{driver}"), ("subsystem", f"bus/{bus}")):
            os.makedirs(self.root + to, exist_ok=True)
            os.symlink(self.root + to, self.root + at + link)
        os.makedirs(self.root + f"class/drm/{node}")
        os.symlink(self.root + at, self.root + f"class/drm/{node}/device")
        self.put(**{at + k: v for k, v in files.items()})


class ChipGraphics(Tree):
    def cards(self):
        return gpu.find_chips(self.root + "class/drm")

    def use(self, cards, texts):
        """What is measured when the connection of process 5 says the first text, and a second later the other one."""
        files = sockets.Files()
        files.readable, files.graphics = {5}, {5: ["1"]}
        g, p = gpu.Graphics(files), procfs.Proc(5, 1)
        g.cards, g.by_address = cards, {c.address: c for c in cards}
        real = gpu.read
        try:
            for i, text in enumerate(texts):
                gpu.read = lambda path, size=0, t=text: t if "/fdinfo/" in path else real(path)
                g.update({5: p}, 10.0 + i)
        finally:
            gpu.read = real
        return p

    def test_raspberry_pi(self):
        self.card("card0", "fec00000.v3d", "v3d", **{"of_node/compatible": "brcm,2711-v3d\0"})
        self.card("card1", "gpu", "vc4-drm", draws=False)          # only drives the screen
        c, = cards = self.cards()
        self.assertEqual((c.name, c.address, c.on_chip), ("Broadcom VideoCore VI", "fec00000.v3d", True))
        text = "drm-driver:\tv3d\ndrm-client-id:\t4\ndrm-engine-bin: \t%d ns\ndrm-engine-render: \t%d ns\ndrm-engine-cpu: \t%d ns\ndrm-jobs-bin: \t9 jobs\ndrm-resident-memory:\t3 MiB\n"
        p = self.use(cards, [text % (0, 0, 0), text % (100_000_000, 400_000_000, 900_000_000)])
        self.assertAlmostEqual(c.use, 40.0)
        self.assertEqual({k: round(v) for k, v in c.engines.items()}, {"Geometry": 10, "3D": 40})      # and not the work of the processor
        self.assertEqual((p.gpu_engine, p.gpu_mem, c.memory), ("GPU 0 - 3D", 3 << 20, 3 << 20))

    def test_mali(self):
        self.card("card1", "fde60000.gpu", "panfrost", **{"of_node/compatible": "rockchip,rk3568-mali\0arm,mali-bifrost\0", "profiling": 0, "devfreq/fde60000.gpu/cur_freq": 600000000,
                                                        "power/runtime_status": "active"})
        c, = cards = self.cards()
        text = "drm-driver:\tpanfrost\ndrm-client-id:\t4\ndrm-maxfreq-fragment:\t800000000 Hz\ndrm-curfreq-fragment:\t600000000 Hz\ndrm-resident-memory:\t8 MiB\n"
        self.use(cards, [text, text])
        self.assertEqual((c.name, c.use, c.switched_off, c.clock, c.memory), ("Arm Mali", None, True, 600, 8 << 20))      # unknown, and not 0%
        text += "drm-engine-fragment:\t%d ns\ndrm-cycles-fragment:\t77\n"
        self.put(**{"devices/fde60000.gpu/profiling": 1, "devices/fde60000.gpu/power/runtime_status": "suspended"})
        self.use(cards, [text % 0, text % 250_000_000])
        self.assertEqual((round(c.use), c.switched_off, c.clock), (25, False, 0))

    def test_adreno(self):
        self.card("card0", "ae00000.display-subsystem", "msm-mdss", **{"of_node/compatible": "qcom,sm8450-mdss"})
        self.put(**{"platform/3d00000.gpu/of_node/compatible": "qcom,adreno-730.1\0qcom,adreno", "platform/3d00000.gpu/devfreq/3d00000.gpu/cur_freq": 401000000,
                    "thermal/thermal_zone0/type": "cpu0-thermal", "thermal/thermal_zone0/temp": 60000, "thermal/thermal_zone1/type": "gpu0-thermal", "thermal/thermal_zone1/temp": 47100})
        c = gpu.ChipCard("ae00000.display-subsystem", self.cards()[0].driver, "card0", self.root + "devices/ae00000.display-subsystem", self.root + "platform/", self.root + "thermal/")
        text = "drm-driver:\tmsm\ndrm-client-id:\t4\ndrm-engine-gpu:\t%d ns\n"
        self.use([c], [text % 0, text % 500_000_000])
        self.assertEqual((c.driver, c.name, round(c.use), c.clock, c.temperature), ("msm", "Qualcomm Adreno 730", 50, 401, 47.1))

    def test_what_is_no_card(self):
        self.card("card0", "vgem", "vgem")
        self.card("card1", "0000:00:02.0", "i915", bus="pci")
        self.assertEqual(self.cards(), [])


class ProcessorSensors(Tree):
    def sensors(self):
        return procfs.CpuSensors(self.root)

    def test_two_sockets(self):
        for i, t in ((0, 51000), (1, 64000)):
            self.put(**{f"hwmon/hwmon{i}/name": "coretemp", f"hwmon/hwmon{i}/temp1_label": f"Package id {i}", f"hwmon/hwmon{i}/temp1_input": t,
                        f"hwmon/hwmon{i}/temp2_label": "Core 0", f"hwmon/hwmon{i}/temp2_input": 99000})
        self.put(**{"hwmon/hwmon2/name": "nvme", "hwmon/hwmon2/temp1_input": 90000})
        self.assertEqual(self.sensors().heat(), 64.0)

    def test_amd_and_arm(self):
        self.put(**{"hwmon/hwmon0/name": "k10temp", "hwmon/hwmon0/temp1_label": "Tctl", "hwmon/hwmon0/temp1_input": 72000, "hwmon/hwmon0/temp2_label": "Tdie", "hwmon/hwmon0/temp2_input": 62000})
        self.assertEqual(self.sensors().heat(), 62.0)
        shutil.rmtree(self.root + "hwmon")
        self.put(**{"thermal/thermal_zone0/type": "cpu-thermal", "thermal/thermal_zone0/temp": 48300, "thermal/thermal_zone1/type": "gpu-thermal", "thermal/thermal_zone1/temp": 90000})
        self.assertEqual(self.sensors().heat(), 48.3)

    def test_power(self):
        meter = "powercap/intel-rapl:0/energy_uj"
        self.put(**{"powercap/intel-rapl:0/name": "package-0", meter: 1_000_000, "powercap/intel-rapl:0/max_energy_range_uj": 90_000_000, "powercap/intel-rapl:1/name": "psys", "powercap/intel-rapl:1/energy_uj": 5})
        c = self.sensors()
        self.assertIsNone(c.power(1.0))
        self.put(**{meter: 31_000_000})
        self.assertAlmostEqual(c.power(3.0), 15.0)
        self.put(**{meter: 1_000_000})              # the meter began again
        self.assertAlmostEqual(c.power(5.0), 30.0)
        os.chmod(self.root + meter, 0)
        if os.getuid():
            self.assertEqual(c.power(6.0), -1)

    def test_nothing_there(self):
        c = self.sensors()
        self.assertEqual((c.heat(), c.power(1.0)), (None, None))


class CompressedMemory(Tree):
    SWAPS = "Filename Type Size Used Priority\n"

    def look(self):
        return procfs.squeezed(self.root + "proc/", self.root + "sys/")

    def test_none(self):
        self.put(**{"proc/swaps": self.SWAPS + "/swap.img file 100 0 -2", "proc/meminfo": "MemTotal: 9 kB\nZswap: 0 kB\nZswapped: 0 kB", "sys/module/zswap/parameters/enabled": "N",
                    "sys/block/zram0/mm_stat": "9 9 9"})       # a zram disk that is not for swap
        self.assertIsNone(self.look())

    def test_zram_and_zswap(self):
        self.put(**{"proc/swaps": self.SWAPS + "/dev/zram0 partition 100 0 100", "proc/meminfo": "Zswap: 10 kB\nZswapped: 30 kB", "sys/block/zram0/mm_stat": " 4096000 1000000 1200000 0 1300000 5 0 0 0"})
        self.assertEqual(self.look(), (4096000 + 30720, 1200000 + 10240))

    def test_switched_on_and_still_empty(self):
        self.put(**{"proc/swaps": self.SWAPS, "sys/module/zswap/parameters/enabled": "Y"})
        self.assertEqual(self.look(), (0, 0))


def fake(pid, ppid, name, exe="", cgroup="", uid=None, argv=None):
    p = procfs.Proc(pid, pid * 10)
    p.ppid, p.comm, p.name, p.exe, p.cgroup, p.uid, p.argv = ppid, name, name, exe or "/usr/bin/" + name, cgroup, os.getuid() if uid is None else uid, argv or [name]
    p.kernel = pid == 2 or ppid == 2
    return p


class FakeWindows:
    ok = True

    def __init__(self, titles, partial=False):
        self.list, self.classes, self.partial = titles, {}, partial


class Grouping(unittest.TestCase):
    def group(self, procs, titles, partial=False, known=()):
        index = apps.Index()
        index.checked, index.stamp = time.monotonic(), ()
        for name in known:
            index.by_id[name] = index.by_program[name] = apps.Entry(name, "", {"Name": name.title(), "Exec": name})
        return {g.main.pid: g for g in apps.group({p.pid: p for p in procs}, FakeWindows(titles, partial), index)}

    def test_helpers_of_an_app_that_opened_another(self):
        scope = "/user.slice/app.slice/app-gnome-browser-20.scope"
        procs = [fake(10, 1, "systemd"), fake(20, 10, "browser", cgroup=scope), fake(15, 10, "viewer", cgroup=scope), fake(23, 10, "crash-helper", cgroup=scope)]
        g = self.group(procs, {15: ["A file"], 20: ["A page"]}, known=["browser", "viewer"])
        self.assertEqual({p.pid for p in g[20].procs}, {20, 23})
        self.assertEqual({p.pid for p in g[15].procs}, {15})
        g = self.group(procs, {15: ["A file"], 20: ["A page"]})        # nobody knows whose it is
        self.assertEqual(g[23].kind, "background")

    def test_wayland_apps_are_apps(self):
        scope = "/user.slice/app.slice/app-gnome-calculator-20.scope"
        procs = [fake(10, 1, "systemd"), fake(20, 10, "calculator", cgroup=scope), fake(30, 10, "viewer")]
        g = self.group(procs, {30: ["A file"]}, partial=True, known=["calculator"])
        self.assertEqual((g[20].kind, g[20].name, g[30].kind), ("app", "Calculator", "app"))
        self.assertEqual(self.group(procs, {30: ["A file"]}, known=["calculator"])[20].kind, "background")

    def test_apps_background_and_system(self):
        scope = "/user.slice/app.slice/app-gnome-browser-20.scope"
        procs = [fake(1, 0, "systemd", uid=0), fake(2, 0, "kthreadd", uid=0), fake(3, 2, "kworker", uid=0), fake(10, 1, "systemd"), fake(11, 10, "gnome-shell"),
                 fake(20, 11, "browser", cgroup=scope), fake(21, 20, "browser", cgroup=scope), fake(22, 21, "renderer"), fake(23, 10, "crash-helper", cgroup=scope),
                 fake(30, 20, "editor"), fake(40, 10, "tool"), fake(41, 40, "tool"), fake(42, 40, "other")]
        g = self.group(procs, {20: ["A page"], 30: ["A file"]})
        self.assertEqual({p.pid for p in g[20].procs}, {20, 21, 22, 23})
        self.assertEqual((g[20].kind, g[20].titles), ("app", ["A page"]))
        self.assertEqual({p.pid for p in g[30].procs}, {30})        # started from the browser, but an app itself
        self.assertEqual(({p.pid for p in g[40].procs}, g[40].kind), ({40, 41}, "background"))
        self.assertEqual({p.pid for p in g[42].procs}, {42})
        self.assertEqual((g[2].name, len(g[2].procs), g[2].kind), ("Kernel threads", 2, "system"))
        self.assertEqual((g[11].kind, g[1].kind), ("system", "system"))
        self.assertEqual(sum(len(x.procs) for x in g.values()), len(procs))

    def test_unknown_values_in_sums(self):
        self.assertIsNone(apps.total([None, None]))
        self.assertEqual(apps.total([None, 2, 3]), 5)

    def test_real_processes_are_each_counted_once(self):
        procs = procfs.Processes().update()
        groups = apps.group(procs, FakeWindows({}), apps.Index())
        self.assertEqual(sorted(p.pid for g in groups for p in g.procs), sorted(procs))

    def test_scope_names(self):
        for text, want in ((r"/a/app-gnome-google\x2dchrome-595252.scope", "google-chrome"), ("/a/app-com.google.Chrome-5.scope", "com.google.Chrome"),
                           ("/a/app-remmina@autostart.service", "remmina"), ("/a/snap.firefox.firefox-1a2b.scope", "firefox_firefox"), ("/system.slice/cron.service", "")):
            self.assertEqual(apps.scope_app(text), want)

    def test_commands(self):
        self.assertEqual(apps.split_command('"/opt/My App/run" --x %U'), ["/opt/My App/run", "--x"])
        self.assertEqual(apps.program_of(["env", "A=b", "/bin/tool", "x"]), "/bin/tool")


class Startup(unittest.TestCase):
    """On copies in a temporary folder; the real autostart folders are never opened."""
    BASE = "# note\n[Desktop Entry]\nType=Application\nName=Demo\nName[xx]=Other\nExec=true --flag\n\n[Desktop Action a]\nName=Act\nHidden=keep\n"

    def setUp(self):
        self.user, self.system = HOME + "/config/autostart", HOME + "/system/autostart"
        for d in (self.user, self.system):
            subprocess.run(["rm", "-rf", d])
            os.makedirs(d)
        self.assertTrue(startup.user_dir().startswith(HOME))
        self.assertEqual(startup.system_dirs(), [self.system])

    def put(self, d, name, text):
        with open(f"{d}/{name}", "w") as f:
            f.write(text)

    def get(self, d, name):
        with open(f"{d}/{name}") as f:
            return f.read()

    def item(self, name):
        return next(i for i in startup.items() if i.file == name)

    def test_user_entry_off_and_on(self):
        self.put(self.user, "a.desktop", self.BASE)
        self.assertEqual((self.item("a.desktop").status, self.item("a.desktop").source), ("Enabled", "User"))
        startup.set_enabled(self.item("a.desktop"), False)
        self.assertFalse(self.item("a.desktop").enabled)
        self.assertEqual(self.get(self.user, "a.desktop"), self.BASE.replace("--flag\n", "--flag\nHidden=true\n"))
        startup.set_enabled(self.item("a.desktop"), True)
        self.assertEqual(self.get(self.user, "a.desktop"), self.BASE)

    def test_gnome_switch(self):
        self.put(self.user, "g.desktop", self.BASE.replace("--flag\n", "--flag\nX-GNOME-Autostart-enabled=false\n"))
        self.assertFalse(self.item("g.desktop").enabled)
        startup.set_enabled(self.item("g.desktop"), True)
        self.assertTrue(self.item("g.desktop").enabled)
        self.assertIn("X-GNOME-Autostart-enabled=true", self.get(self.user, "g.desktop"))

    def test_system_entry_is_overridden_not_changed(self):
        self.put(self.system, "s.desktop", self.BASE)
        startup.set_enabled(self.item("s.desktop"), False)
        self.assertEqual(self.get(self.system, "s.desktop"), self.BASE)
        i = self.item("s.desktop")
        self.assertEqual((i.enabled, i.source, i.name), (False, "System", "Demo"))
        startup.set_enabled(i, True)
        self.assertTrue(self.item("s.desktop").enabled)
        self.assertEqual(os.listdir(self.user), [])         # nothing is left behind

    def test_entries_for_other_desktops(self):
        self.put(self.system, "k.desktop", self.BASE.replace("--flag\n", "--flag\nOnlyShowIn=KDE;\n"))
        self.put(self.system, "n.desktop", self.BASE.replace("--flag\n", "--flag\nNoDisplay=true\nTryExec=no-such-program-x\n"))
        self.assertEqual(self.item("k.desktop").status, "Not used here")
        n = self.item("n.desktop")
        self.assertEqual((n.hidden, n.reason), (True, "The program is not installed"))


class Actions(unittest.TestCase):
    def test_end(self):
        p = spawn("sleep", "60")
        self.assertEqual(actions.end([key(p.pid)]), ([], []))
        self.assertEqual(p.wait(2), -signal.SIGTERM)

    def test_end_one_that_refuses(self):
        p = spawn(sys.executable, "-c", "import signal,time\nsignal.signal(15,signal.SIG_IGN)\nopen(%r,'w')\ntime.sleep(60)" % (HOME + "/ready"))
        while not os.path.exists(HOME + "/ready"):
            time.sleep(.02)
        self.assertEqual(actions.end([key(p.pid)], grace=.4), ([], []))
        self.assertEqual(p.wait(2), -signal.SIGKILL)

    def test_ending_as_administrator_asks_once(self):
        """The root step, here without root on our own processes."""
        p = spawn(sys.executable, "-c", "import signal,time\nsignal.signal(15,signal.SIG_IGN)\nopen(%r,'w')\ntime.sleep(60)" % (HOME + "/ready-root"))
        q = spawn("sleep", "60")
        while not os.path.exists(HOME + "/ready-root"):
            time.sleep(.02)
        asked, real = [], actions._pkexec
        actions._pkexec = lambda *a: (asked.append(a), subprocess.run(a, timeout=10))
        try:
            self.assertEqual(actions.end([key(p.pid), key(q.pid)], grace=.4, as_root=True), ([], []))
        finally:
            actions._pkexec = real
        self.assertEqual((len(asked), p.wait(2), q.wait(2)), (1, -signal.SIGKILL, -signal.SIGTERM))

    def test_a_reused_number_is_left_alone(self):
        p = spawn("sleep", "60")
        pid, start = key(p.pid)
        self.assertRaises(actions.Gone, actions.send, (pid, start - 1), signal.SIGKILL)
        actions.end([(pid, start - 1)])
        self.assertIsNone(p.poll())

    def test_end_of_a_system_process_is_denied(self):
        if os.getuid() == 0:
            self.skipTest("root may")
        # Signal 0 only asks for permission; nothing is ever sent to it.
        self.assertRaises(actions.Denied, actions.send, key(1), 0)

    def test_tree(self):
        p = spawn("sh", "-c", "sleep 61 & sh -c 'sleep 62; true' & wait")
        time.sleep(.3)
        procs = procfs.Processes().update()
        tree = actions.tree(procs, p.pid)
        self.assertEqual((len(tree), tree[-1].pid), (4, p.pid))
        self.assertEqual(actions.end([x.key for x in tree]), ([], []))
        self.assertFalse(any(actions.alive(x.key) for x in tree))

    def test_priority(self):
        p = spawn("sleep", "60")
        actions.set_priority(key(p.pid), 5)
        self.assertEqual(os.getpriority(os.PRIO_PROCESS, p.pid), 5)
        if os.getuid():
            self.assertRaises(actions.Denied, actions.set_priority, key(p.pid), 0)
            self.assertEqual(os.getpriority(os.PRIO_PROCESS, p.pid), 5)

    def test_critical(self):
        self.assertTrue(actions.is_critical(fake(1, 0, "systemd")))
        self.assertTrue(actions.is_critical(fake(9, 1, "gnome-shell")))
        self.assertFalse(actions.is_critical(fake(9, 1, "chrome")))

    def test_run(self):
        out = HOME + "/ran file"
        actions.run(f"touch '{out}'")
        end = time.time() + 5
        while not os.path.exists(out) and time.time() < end:
            time.sleep(.05)
        self.assertTrue(os.path.exists(out))
        for text in ("", "no-such-program-x", "'open"):
            self.assertRaises(OSError, actions.run, text)

    def test_root_script_checks_the_start_time(self):
        """The part that runs as root, here without root and on our own process."""
        p = spawn("sleep", "60")
        pid, start = key(p.pid)
        run = lambda s: subprocess.run(["/bin/sh", "-c", actions.ROOT_END, "sh", "5", f"{pid}:{s}"], timeout=10)     # noqa: E731
        run(start - 1)
        time.sleep(.1)
        self.assertIsNone(p.poll())
        run(start)
        self.assertEqual(p.wait(2), -signal.SIGTERM)
        p = spawn("sleep", "60")
        pid, start = key(p.pid)
        nice = lambda s: subprocess.run(["/bin/sh", "-c", actions.ROOT_NICE, "sh", "4", str(pid), str(s)], capture_output=True).returncode      # noqa: E731
        self.assertEqual((nice(start - 1), os.getpriority(os.PRIO_PROCESS, pid)), (3, 0))
        self.assertEqual((nice(start), os.getpriority(os.PRIO_PROCESS, pid)), (0, 4))


class History(unittest.TestCase):
    def test_counts_only_what_is_new(self):
        path = HOME + "/h.json"
        h = history.History(path)
        p = fake(50, 1, "tool")
        p.app = type("G", (), {"name": "Tool", "icon": ""})()
        p.ticks, p.read_total, p.write_total = 200, 1000, 50
        h.add({50: p}, {})
        p.ticks, p.read_total = 300, 1500
        h.add({50: p}, {50: (10, 20)})
        h.save()
        h = history.History(path)               # Task Manager was closed and opened again
        p.ticks = 350
        h.add({50: p}, {})
        a = h.apps["Tool"]
        self.assertAlmostEqual(a["cpu"], 350 / procfs.TICK)
        self.assertEqual((a["read"], a["write"], a["up"], a["down"]), (1500, 50, 10, 20))
        h.clear()
        p.ticks = 360
        h.add({50: p}, {})
        self.assertAlmostEqual(h.apps["Tool"]["cpu"], 10 / procfs.TICK)

    def test_damaged_file(self):
        with open(HOME + "/bad.json", "w") as f:
            f.write('{"since": 1, "apps": []}')
        self.assertEqual(history.History(HOME + "/bad.json").apps, {})


class Services(unittest.TestCase):
    """Uses only a throwaway unit of the user's own service manager."""
    NAME = f"taskman-test-{os.getpid()}.service"

    def setUp(self):
        r = subprocess.run(["systemctl", "--user", "show", "-p", "Version"], capture_output=True)
        if r.returncode:
            self.skipTest("no user service manager")

    def state(self):
        out = subprocess.run(["systemctl", "--user", "show", self.NAME, "-p", "ActiveState,MainPID"], capture_output=True, text=True).stdout
        d = dict(x.split("=") for x in out.split())
        return d["ActiveState"], int(d["MainPID"])

    def test_start_stop_restart(self):
        folder = f"/run/user/{os.getuid()}/systemd/user"        # runtime units; gone after a restart in any case
        os.makedirs(folder, exist_ok=True)
        path = f"{folder}/{self.NAME}"
        with open(path, "w") as f:
            f.write("[Unit]\nDescription=Task Manager test\n[Service]\nExecStart=/bin/sleep 300\n")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        try:
            m = services.manager("User")
            find = lambda: next(s for s in m.list() if s.name == self.NAME)      # noqa: E731
            self.assertEqual((find().status, find().description), ("Stopped", "Task Manager test"))
            self.assertEqual(m.act("Start", self.NAME), "active")
            s = find()
            self.assertEqual((s.status, ("active", s.pid)), ("Running", self.state()))
            m.act("Restart", self.NAME)
            again = find().pid
            self.assertNotEqual(again, s.pid)
            self.assertEqual(("active", again), self.state())
            m.act("Stop", self.NAME)
            self.assertEqual((find().status, self.state()), ("Stopped", ("inactive", 0)))
        finally:
            subprocess.run(["systemctl", "--user", "stop", self.NAME], capture_output=True)
            os.remove(path)
            subprocess.run(["systemctl", "--user", "daemon-reload"])

    def test_same_running_services_as_systemctl(self):
        for scope, flag in (("System", "--system"), ("User", "--user")):
            out = subprocess.run(["systemctl", flag, "list-units", "--type=service", "--state=running", "--plain", "--no-legend"], capture_output=True, text=True).stdout
            theirs = {line.split()[0] for line in out.splitlines()}
            ours = {s.name for s in services.manager(scope).list() if s.status == "Running"}
            self.assertLess(len(ours ^ theirs), 3, ours ^ theirs)

    def test_critical(self):
        s = services.Service()
        for name, want in (("gdm.service", True), ("systemd-logind.service", True), ("user@1000.service", True), ("cups.service", False)):
            s.name = name
            self.assertEqual(s.critical, want)

    def test_details_and_log(self):
        """A service of ours that writes to its log and then fails."""
        folder, path = f"/run/user/{os.getuid()}/systemd/user", f"/run/user/{os.getuid()}/systemd/user/{self.NAME}"
        os.makedirs(folder, exist_ok=True)
        with open(path, "w") as f:
            f.write("[Unit]\nDescription=Task Manager test\n[Service]\nType=oneshot\nExecStart=/bin/sh -c 'echo taskman says hello; exit 3'\n")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        try:
            m = services.manager("User")
            with self.assertRaises(services.ServiceError) as caught:
                m.act("Restart", self.NAME)
                raise services.ServiceError("it should have failed")
            self.assertNotIn("should have", str(caught.exception))
            d = m.details(self.NAME)
            self.assertEqual((d["status"], d["description"], d["code"], d["file"], d["pid"], d["memory"]), ("Failed", "Task Manager test", 3, path, 0, None))
            self.assertIn("taskman says hello", d["command"])
            end = time.time() + 10
            while time.time() < end and not any("hello" in text for _, _, text in services.log("User", self.NAME)[0]):
                time.sleep(.2)
            entries, note = services.log("User", self.NAME)
            self.assertIn("taskman says hello", [text for _, _, text in entries])
            self.assertEqual(note, "")
            self.assertLess(abs(entries[-1][0] - time.time()), 60)
        finally:
            subprocess.run(["systemctl", "--user", "reset-failed", self.NAME], capture_output=True)
            os.remove(path)
            subprocess.run(["systemctl", "--user", "daemon-reload"])

    def test_log_entries(self):
        lines = [{"__REALTIME_TIMESTAMP": "1000000", "PRIORITY": "3", "MESSAGE": "\x1b[31mbad\x1b[0m\x07 end"}, {"__REALTIME_TIMESTAMP": "2000000", "MESSAGE": [104, 105, 255]},
                 {"__REALTIME_TIMESTAMP": "3000000", "MESSAGE": None}, {"MESSAGE": "without a time"}]
        got = services.log_entries("\n".join(map(json.dumps, lines)) + "\nnot json\n")
        self.assertEqual(got, [(1.0, 3, "bad  end"), (2.0, 6, "hi\ufffd"), (3.0, 6, "(a very long message)")])

    def test_why_a_log_is_empty(self):
        def ends(out="", err="", code=0):
            return lambda *a, **k: subprocess.CompletedProcess(a, code, out, err)

        def missing(*a, **k):
            raise FileNotFoundError
        for run, want in ((ends(err="Hint: You are currently not seeing messages from other users and the system."), "administrators"), (ends(out="-- No entries --"), "written nothing"), (missing, "keeps no log")):
            entries, note = services.log("System", "x.service", run)
            self.assertEqual(entries, [])
            self.assertIn(want, note)

    def test_missing_service(self):
        self.assertRaises(services.ServiceError, services.manager("User").act, "Start", "taskman-not-there.service")


class Numbers(unittest.TestCase):
    def test_texts(self):
        self.assertEqual([fmt.pct(0.04), fmt.mb(1048576 * 1500), fmt.mbs(0), fmt.mbs(1), fmt.mbps(125000), fmt.mbps(None)], ["0.0%", "1,500.0 MB", "0 MB/s", "0.1 MB/s", "1.0 Mbps", "—"])
        self.assertEqual([fmt.up(90061), fmt.clock(3725), fmt.size(512), fmt.size(3 << 30), fmt.bits(1000), fmt.rate(2048)], ["1:01:01:01", "1:02:05", "512 bytes", "3.0 GB", "8.0 Kbps", "2 KB/s"])


if __name__ == "__main__":
    unittest.main()
