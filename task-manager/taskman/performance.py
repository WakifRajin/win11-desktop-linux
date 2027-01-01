"""The Performance page: a list of parts of the computer on the left, graphs and figures of one on the right."""
import os
import socket
import struct
from fcntl import ioctl

from PyQt5.QtCore import QPoint, QPointF, QRect, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import QAbstractScrollArea, QApplication, QScrollArea, QWidget

from . import fmt, procfs
from .sampler import POINTS, in_background
from .settings import S
from .theme import T
from .tip import Tip
from .widgets import FluentScrollBar, SmoothScroller, elide, focus_ring, rounded

NO = "Not available"
SIZES = [n * unit for unit in (1024, 1024**2, 1024**3) for n in (1, 2, 5, 10, 20, 50, 100, 200, 500)][6:]
STEPS = [n * 10**e for e in range(4, 12) for n in (1, 2.5, 5)]


def nice_top(values, bits):
    """A round upper end for a graph without a natural one."""
    peak = max([v for v in values if v is not None], default=0) * (8 if bits else 1)
    if bits:
        return next((s for s in STEPS if s >= peak * 1.05), STEPS[-1]) / 8
    return next((s for s in SIZES if s >= peak * 1.05), SIZES[-1])


def draw_graph(p, rect, lines, top, colour, grid=(10, 10), border=True):
    """lines: [(values, dashed, filled)], newest value at the right edge."""
    r = QRectF(rect)
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    p.fillRect(r, T.graph_back)
    if grid:
        p.setPen(QPen(T.graph_grid, 1))
        for i in range(1, grid[0]):
            x = r.left() + r.width() * i / grid[0]
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        for i in range(1, grid[1]):
            y = r.top() + r.height() * i / grid[1]
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
    p.setRenderHint(QPainter.Antialiasing)
    p.setClipRect(r)
    step = r.width() / (POINTS - 1)
    for values, dashed, filled in lines:
        n = len(values)
        pts, runs = [], []
        for i, v in enumerate(values):
            if v is None:
                if pts:
                    runs.append(pts)
                pts = []
                continue
            y = r.bottom() - r.height() * max(0.0, min(1.0, v / top if top else 0))
            pts.append(QPointF(r.right() - (n - 1 - i) * step, y))
        if pts:
            runs.append(pts)
        for pts in runs:
            if filled:
                c = QColor(colour)
                c.setAlphaF(.20 if T.dark else .16)
                p.setPen(Qt.NoPen)
                p.setBrush(c)
                p.drawPolygon(QPolygonF([QPointF(pts[0].x(), r.bottom())] + pts + [QPointF(pts[-1].x(), r.bottom())]))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(colour, 1.2, Qt.DashLine if dashed else Qt.SolidLine))
            p.drawPolyline(QPolygonF(pts))
    if border:
        c = QColor(colour)
        c.setAlphaF(.75)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(c, 1))
        p.setRenderHint(QPainter.Antialiasing, False)
        p.drawRect(r.adjusted(0, 0, -1, -1))
    p.restore()


def adapter_addresses(name):
    """-> (IPv4 or '', [IPv6])"""
    v4, v6 = "", []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        v4 = socket.inet_ntoa(ioctl(s.fileno(), 0x8915, struct.pack("256s", name[:15].encode()))[20:24])
    except OSError:
        pass
    finally:
        s.close()
    for line in procfs.read_or("/proc/net/if_inet6").splitlines():
        f = line.split()
        if f[5] == name:
            v6.append(socket.inet_ntop(socket.AF_INET6, bytes.fromhex(f[0])))
    v6.sort(key=lambda a: a.startswith("fe80"))
    return v4, v6


def wifi_details(name):
    """SSID, signal, band and link speed from NetworkManager. {} without it."""
    from gi.repository import Gio, GLib
    nm = "org.freedesktop.NetworkManager"
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

        def props(path, interface):
            return bus.call_sync(nm, path, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (interface,)), None, 0, 3000, None).unpack()[0]
        path = bus.call_sync(nm, "/org/freedesktop/NetworkManager", nm, "GetDeviceByIpIface", GLib.Variant("(s)", (name,)), None, 0, 3000, None).unpack()[0]
        w = props(path, nm + ".Device.Wireless")
        out = {"bitrate": w.get("Bitrate", 0) * 1000 or None}
        if w.get("ActiveAccessPoint", "/") != "/":
            ap = props(w["ActiveAccessPoint"], nm + ".AccessPoint")
            f = ap.get("Frequency", 0)
            out.update(ssid=bytes(ap.get("Ssid", [])).decode("utf-8", "replace"), strength=ap.get("Strength"),
                       band="6 GHz" if f > 5925 else "5 GHz" if f > 4900 else "2.4 GHz" if f else "")
        return out
    except GLib.Error:
        return {}


class Part:
    """One entry of the list. The figures come from the latest snapshot."""

    def __init__(self, key, kind, index=0, name=""):
        self.key, self.kind, self.index, self.name = key, kind, index, name

    def __eq__(self, o):
        return isinstance(o, Part) and o.key == self.key

    def __hash__(self):
        return hash(self.key)

    @property
    def colour(self):
        return getattr(T, "g_" + self.kind)


def parts_of(s):
    out = [Part("cpu", "cpu"), Part("mem", "mem")]
    out += [Part("disk:" + d.name, "disk", i, d.name) for i, d in enumerate(s.disks)]
    out += [Part("net:" + a.name, "net", i, a.name) for i, a in enumerate(s.nets)]
    out += [Part("gpu:" + c.address, "gpu", i, c.address) for i, c in enumerate(s.cards)]
    return out


class Reader:
    """Turns a snapshot into titles, graphs and figures for one part."""

    def __init__(self, page):
        self.page = page
        self.net_extra, self.net_asked = {}, {}

    @property
    def s(self):
        return self.page.snap

    def find(self, part):
        s = self.s
        pool = {"disk": ({d.name: d for d in s.disks}), "net": ({a.name: a for a in s.nets}), "gpu": ({c.address: c for c in s.cards})}.get(part.kind)
        return pool.get(part.name) if pool is not None else None

    def item(self, part):
        """-> (title, line 1, line 2)"""
        s = self.s
        if part.kind == "cpu":
            return "CPU", f"{s.cpu:.0f}%  {fmt.ghz(s.speed)}" if s.speed else f"{s.cpu:.0f}%", ""
        if part.kind == "mem":
            used, all_ = s.mem["Used"], s.mem["MemTotal"]
            return "Memory", f"{used / 2**30:.1f}/{all_ / 2**30:.1f} GB ({100 * used / all_:.0f}%)", ""
        x = self.find(part)
        if x is None:
            return part.name, "Removed", ""
        if part.kind == "disk":
            return f"Disk {part.index}{x.label()}", x.kind, f"{x.active:.0f}%"
        if part.kind == "net":
            return x.kind if x.physical else x.name, x.name if x.physical else x.product, f"S: {fmt.bits(x.sent)}  R: {fmt.bits(x.received)}" if x.up else "Not connected"
        use = NO if x.use is None else f"{x.use:.0f}%" + (f"  ({x.temperature:.0f} °C)" if x.temperature else "")
        return f"GPU {part.index}", x.name, "Asleep" if x.asleep else use

    def mini(self, part):
        """-> (lines, top) for the small graph"""
        g = self.page.series
        if part.kind == "cpu":
            return [(g["cpu"], False, True)], 100
        if part.kind == "mem":
            return [(g["mem"], False, True)], self.s.mem["MemTotal"]
        if part.kind == "disk":
            return [(g[part.key + ":active"], False, True)], 100
        if part.kind == "net":
            i, o = g[part.key + ":in"], g[part.key + ":out"]
            return [(i, False, True), (o, True, False)], nice_top([*i, *o], True)
        return [(g[part.key], False, True)], 100

    def full(self, part):
        """-> dict(title, device, rows of graphs, big figures, small figures, note)"""
        return getattr(self, "_" + part.kind)(part)

    def _cpu(self, part):
        s, g, info = self.s, self.page.series, self.page.cpu_info
        if S["cores"]:
            n = len(s.cores)
            across = next((c for c in (4, 6, 8, 12, 16) if n / c <= c * .8), 16) if n > 4 else 2
            graphs = [dict(lines=[(g[f"core:{i}"], False, True)], top=100, grid=(6, 5), tip=f"CPU {i}: {s.cores[i]:.0f}%", tall=n > across) for i in range(n)]
            rows = [graphs[i:i + across] for i in range(0, n, across)]
            head = ("% Utilization over " + self.page.span(), "100%")
        else:
            rows = [[dict(lines=[(g["cpu"], False, True)], top=100, left="% Utilization", right="100%")]]
            head = None
        c = info["caches"]
        return dict(title="CPU", device=info["name"], rows=rows, head=head, big=[
            ("Utilization", f"{s.cpu:.0f}%"), ("Speed", fmt.ghz(s.speed)), None,
            ("Processes", f"{len(s.procs):,}"), ("Threads", f"{s.threads:,}"), ("Open files", f"{s.files:,}" if s.files is not None else NO), None,
            ("Up time", fmt.up(s.uptime)), *([("Temperature", f"{s.cpu_heat:.0f} °C")] if s.cpu_heat else [])], small=[
            ("Base speed:", fmt.ghz(info["base"]) if info["base"] else NO), ("Sockets:", str(info["sockets"])), ("Cores:", str(info["cores"])),
            ("Logical processors:", str(info["logical"])), ("Virtualization:", info["virtual"] or NO), *((f"L{k} cache:", fmt.size(v)) for k, v in sorted(c.items())),
            *([("Power draw:", "Needs administrator" if s.cpu_power < 0 else f"{s.cpu_power:.0f} W")] if s.cpu_power is not None else [])])

    def _mem(self, part):
        m, g, gb = self.s.mem, self.page.series, 2**30
        all_, used, free = m["MemTotal"], m["Used"], m["MemFree"]
        dirty = m.get("Dirty", 0) + m.get("Writeback", 0)
        cached = max(0, all_ - used - free - dirty)
        swap, swap_used = m.get("SwapTotal", 0), m.get("SwapTotal", 0) - m.get("SwapFree", 0)
        packed = self.s.squeezed            # None without compressed memory
        text = "Memory used by programs, drivers and the kernel"
        if packed and packed[0]:
            text += f". {fmt.size(packed[1])} of it is compressed memory, which holds {fmt.size(packed[0])} and so saves {fmt.size(max(0, packed[0] - packed[1]))}"
        bar = [("In use", used, text), ("Modified", dirty, "Changed data that has to be written to disk before the memory can be reused"),
               ("Standby", cached, "Cached files. Linux gives this memory up as soon as a program needs it"), ("Free", free, "Memory that holds nothing")]
        return dict(title="Memory", device=f"{all_ / gb:.1f} GB", rows=[[dict(lines=[(g["mem"], False, True)], top=all_, left="Memory usage", right=f"{all_ / gb:.1f} GB")]], bar=bar, big=[
            ("In use (Compressed)", f"{used / gb:.1f} GB ({fmt.size(packed[1])})") if packed else ("In use", f"{used / gb:.1f} GB"), ("Available", f"{m.get('MemAvailable', 0) / gb:.1f} GB"), None,
            ("Committed", f"{m.get('Committed_AS', 0) / gb:.1f}/{m.get('CommitLimit', 0) / gb:.1f} GB"), ("Cached", f"{(m.get('Cached', 0) + m.get('Buffers', 0) + m.get('SReclaimable', 0)) / gb:.1f} GB"), None,
            ("Swap in use", f"{swap_used / gb:.1f}/{swap / gb:.1f} GB" if swap else "No swap"), ("Shared", fmt.size(m.get("Shmem", 0)))], small=[
            ("Kernel, reclaimable:", fmt.size(m.get("SReclaimable", 0))), ("Kernel, fixed:", fmt.size(m.get("SUnreclaim", 0))), ("Page tables:", fmt.size(m.get("PageTables", 0))),
            ("Speed:", "Needs administrator"), ("Slots used:", "Needs administrator")])

    def _disk(self, part):
        d, g = self.find(part), self.page.series
        if d is None:
            return None
        r, w = g[part.key + ":read"], g[part.key + ":write"]
        top = nice_top([*r, *w], False)
        where = d.mounted[0] if d.mounted else None
        try:
            v = os.statvfs(where) if where else None
        except OSError:
            v = None
        return dict(title=f"Disk {part.index}{d.label()}", device=d.model, rows=[
            [dict(lines=[(g[part.key + ":active"], False, True)], top=100, left="Active time", right="100%", weight=3)],
            [dict(lines=[(r, False, True), (w, True, False)], top=top, left="Disk transfer rate", right=fmt.rate(top), weight=2)]], big=[
            ("Active time", f"{d.active:.0f}%"), ("Average response time", f"{d.response:.1f} ms" if d.response is not None else "—"), None,
            ("Read speed", fmt.rate(d.read), "solid"), ("Write speed", fmt.rate(d.write), "dash")], small=[
            ("Capacity:", fmt.size(d.size)), ("Type:", d.kind), ("Name:", "/dev/" + d.name), ("System disk:", "Yes" if "/" in d.mounted else "No"),
            *([(f"Free on {where}:", f"{fmt.size(v.f_bavail * v.f_frsize)} of {fmt.size(v.f_blocks * v.f_frsize)}")] if v else []), ("Mounted at:", ", ".join(d.mounted) or "Not mounted")])

    def _net(self, part):
        a, g = self.find(part), self.page.series
        if a is None:
            return None
        x = self._ask_net(a)
        i, o = g[part.key + ":in"], g[part.key + ":out"]
        top = nice_top([*i, *o], True)
        v4, v6 = x.get("addresses", ("", []))
        small = [("Adapter name:", a.name), ("Connection type:", a.kind + (f" ({x['band']})" if x.get("band") else ""))]
        if a.wifi:
            small += [("SSID:", x.get("ssid") or NO), ("Signal strength:", f"{x['strength']}%" if x.get("strength") is not None else NO)]
        speed = x.get("bitrate") or a.speed
        small += [("Link speed:", f"{speed / 1e6:,.0f} Mbps" if speed else NO), ("IPv4 address:", v4 or "None"), ("IPv6 address:", v6[0] if v6 else "None"),
                  ("Received since start:", fmt.size(a.received_total)), ("Sent since start:", fmt.size(a.sent_total))]
        return dict(title=a.kind if a.physical else a.name, device=a.product, rows=[[dict(lines=[(i, False, True), (o, True, False)], top=top, left="Throughput", right=fmt.bits(top))]],
                    big=[("Send", fmt.bits(a.sent), "dash"), ("Receive", fmt.bits(a.received), "solid")] if a.up else [("Status", "Not connected")], small=small)

    def _ask_net(self, a):
        """Address and Wi-Fi details, looked up in the background every few seconds while shown."""
        if self.s.when - self.net_asked.get(a.name, -99) > 5:
            self.net_asked[a.name] = self.s.when
            in_background(lambda: {"addresses": adapter_addresses(a.name), **(wifi_details(a.name) if a.wifi else {})}, lambda r, e: self._net_got(a.name, r))
        return self.net_extra.get(a.name, {})

    def _net_got(self, name, r):
        if r is not None and self.net_extra.get(name) != r:
            self.net_extra[name] = r
            self.page.view.refresh()

    @staticmethod
    def _clock(c):
        return "Resting" if c.clock == 0 else f"{c.clock:,} MHz" if c.clock else NO

    @staticmethod
    def _place(c):
        return "On the processor's chip" if c.on_chip else c.address

    def _gpu(self, part):
        c, g = self.find(part), self.page.series
        if c is None:
            return None
        if c.use is None and not c.asleep:
            known = [*([("GPU memory", fmt.size(c.memory))] if c.memory else []), *([("Clock", self._clock(c))] if c.clock is not None else []),
                     *([("GPU temperature", f"{c.temperature:.0f} °C")] if c.temperature else [])]
            return dict(title=f"GPU {part.index}", device=c.name, rows=[], big=[("Utilization", NO), *known], small=[("Driver:", c.driver or "None"), ("Location:", self._place(c))],
                        note="This card's driver does not report how much it is used" + (" unless an administrator switches that on." if c.switched_off else "."))
        names = ["3D", "Copy", "Video Encode", "Video Decode"] if c.nvidia else ["3D", "Copy", "Video Decode", "Video Processing"]
        if c.on_chip:               # each kind has other parts
            names = list(c.engines)[:4]
        if c.nvidia:
            names[1] = "Memory controller"
        graphs = [dict(lines=[(g[f"{part.key}:{n}"], False, True)], top=100, left=n, right=f"{c.engines.get(n, 0):.0f}%", grid=(6, 5), weight=2) for n in names]
        top = c.memory_total if c.dedicated and c.memory_total else self.s.mem["MemTotal"]
        what = "Dedicated GPU memory usage" if c.dedicated else "Shared GPU memory usage (your programs)"
        rows = [*(graphs[i:i + 2] for i in range(0, len(graphs), 2)), [dict(lines=[(g[part.key + ":memory"], False, True)], top=top, left=what, right=fmt.size(top), weight=1.4)]]
        small = [("Driver:", c.driver), *([("Driver version:", c.version)] if c.version else []), ("Location:", self._place(c))]
        if c.power is not None:
            small.append(("Power, with CPU:" if c.with_cpu else "Power draw:", f"{c.power:.0f} W"))
        note = "" if c.nvidia else "Linux shows a normal user only the use by their own programs, so the use by system services is not included."
        if c.asleep:
            note = "This card is switched off to save power. Task Manager does not wake it."
        return dict(title=f"GPU {part.index}", device=c.name, rows=rows, big=[
            ("Utilization", "0%" if c.asleep else f"{c.use:.0f}%"), ("GPU memory", f"{fmt.size(c.memory)}" + (f" / {fmt.size(c.memory_total)}" if c.memory_total else "")), None,
            ("Clock", self._clock(c)), ("GPU temperature", f"{c.temperature:.0f} °C" if c.temperature else NO)], small=small, note=note)


class PartList(SmoothScroller, QAbstractScrollArea):
    picked = pyqtSignal(object)
    H, PAD = 66, 8

    def __init__(self, page):
        super().__init__()
        self.page, self.parts, self.current, self.hover = page, [], "cpu", None
        self.init_scrolling()
        self.setStyleSheet("QAbstractScrollArea { background: transparent; }")
        self.viewport().setAutoFillBackground(False)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)

    def _scrolled(self):
        if self.viewport().underMouse():     # the highlight stays with the pointer, not with the entry
            i = self._at(self.viewport().mapFromGlobal(QCursor.pos()))
            self.hover = self.parts[i].key if i is not None else None
        self.viewport().update()

    def set_parts(self, parts):
        self.parts = parts
        self._range()
        self.viewport().update()

    def _range(self):
        page = self.viewport().height()
        self.verticalScrollBar().setPageStep(page)
        self.verticalScrollBar().setRange(0, max(0, len(self.parts) * self.H + 2 * self.PAD - page))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._range()

    def rect_of(self, i):
        return QRect(self.PAD, self.PAD + i * self.H - self.verticalScrollBar().value(), self.viewport().width() - 2 * self.PAD, self.H - 2)

    def paintEvent(self, _):
        if self.page.snap is None:
            return
        p = QPainter(self.viewport())
        fb, f = T.font(13, QFont.DemiBold), T.font(11)
        for i, part in enumerate(self.parts):
            r = self.rect_of(i)
            if r.bottom() < 0 or r.top() > self.viewport().height():
                continue
            picked = part.key == self.current
            if picked or part.key == self.hover:
                c = QColor(T.row_sel if picked else T.row_hover)
                rounded(p, r, 5, c)
            if picked:
                rounded(p, QRectF(r.x(), r.y() + 20, 3, r.height() - 40), 1.5, T.accent)
            lines, top = self.page.reader.mini(part)
            box = QRect(r.x() + 10, r.y() + 9, 62, 46)
            draw_graph(p, box, lines, top, part.colour, grid=None)
            title, one, two = self.page.reader.item(part)
            x, w = box.right() + 11, r.right() - box.right() - 16
            y = r.y() + (15 if not two else 6)
            p.setFont(fb)
            p.setPen(T.text)
            p.drawText(QRect(x, y, w, 20), Qt.AlignVCenter, elide(fb, title, w))
            p.setFont(f)
            p.setPen(T.text2)
            p.drawText(QRect(x, y + 19, w, 17), Qt.AlignVCenter, elide(f, one, w))
            if two:
                p.drawText(QRect(x, y + 35, w, 17), Qt.AlignVCenter, elide(f, two, w))
            if picked and self.hasFocus() and QApplication.instance().property("kbd"):
                focus_ring(p, r)

    def _at(self, pos):
        i = (pos.y() + self.verticalScrollBar().value() - self.PAD) // self.H
        return i if 0 <= i < len(self.parts) else None

    def pick(self, key):
        self.current = key
        i = next((i for i, x in enumerate(self.parts) if x.key == key), None)
        if i is not None:
            r, bar = self.rect_of(i), self.verticalScrollBar()
            if r.top() < 0:
                bar.setValue(bar.value() + r.top() - self.PAD)
            elif r.bottom() > self.viewport().height():
                bar.setValue(bar.value() + r.bottom() - self.viewport().height() + self.PAD)
            self.picked.emit(self.parts[i])
        self.viewport().update()

    def mousePressEvent(self, e):
        i = self._at(e.pos())
        if i is not None:
            self.pick(self.parts[i].key)

    def mouseMoveEvent(self, e):
        i = self._at(e.pos())
        self.hover = self.parts[i].key if i is not None else None
        self.viewport().update()

    def leaveEvent(self, e):
        self.hover = None
        self.viewport().update()

    def wheelEvent(self, e):
        self.scroll_by_wheel(e)

    def contextMenuEvent(self, e):
        self.page.menu(e.globalPos() if e.reason() != e.Keyboard else self.mapToGlobal(QPoint(60, 40)))

    def keyPressEvent(self, e):
        i = next((i for i, x in enumerate(self.parts) if x.key == self.current), 0)
        to = {Qt.Key_Down: i + 1, Qt.Key_Up: i - 1, Qt.Key_Home: 0, Qt.Key_End: len(self.parts) - 1}.get(e.key())
        if to is None:
            return super().keyPressEvent(e)
        if self.parts:
            self.pick(self.parts[max(0, min(len(self.parts) - 1, to))].key)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.viewport().update()

    focusOutEvent = focusInEvent


class PartView(QWidget):
    """Everything about the chosen part, painted in one go."""
    PAD = 20

    def __init__(self, page):
        super().__init__()
        self.page, self.part, self.tips = page, Part("cpu", "cpu"), []
        self.setMouseTracking(True)

    def show_part(self, part):
        self.part = part
        self.refresh()

    def refresh(self):
        if self.page.snap is not None:
            self.setMinimumHeight(self._layout(None))
        self.update()

    def paintEvent(self, _):
        if self.page.snap is not None:
            p = QPainter(self)
            self._layout(p)

    def text(self, p, r, text, font, colour, align=Qt.AlignLeft):
        p.setFont(font)
        p.setPen(colour)
        p.drawText(r, Qt.AlignVCenter | align, text)

    def _layout(self, p):
        """Draws, or with p=None only works out the least height."""
        d = self.page.reader.full(self.part)
        pad, w = self.PAD, max(200, self.width() - 2 * self.PAD)
        small, mid = T.font(11), T.font(12)
        if d is None:
            if p:
                self.text(p, QRect(pad, 16, w, 40), "This device was removed.", T.font(14), T.text2)
            return 100
        # The figures come first, because the graphs take the height that is left.
        bigs, x, y, line = [], 0, 0, 46
        limit = w if w < 520 else int(w * .56)
        big_font = T.font(19)
        for b in d["big"]:
            if b is None:
                x, y = 0, y + line
                continue
            bw = max(QFontMetrics(small).horizontalAdvance(b[0]), QFontMetrics(big_font).horizontalAdvance(b[1])) + 26 + (10 if len(b) > 2 else 0)
            if x and x + bw > limit:
                x, y = 0, y + line
            bigs.append((x, y, bw, b))
            x += max(bw, 96)
        big_h = y + line
        side = w >= 520
        sx = limit + 10 if side else 0
        room = w - sx
        label_w = min(max((QFontMetrics(mid).horizontalAdvance(k) for k, _ in d["small"]), default=0) + 14, room // 2)
        small_h = len(d["small"]) * 19
        lower = max(big_h, small_h) if side else big_h + 8 + small_h
        note_h = QFontMetrics(small).boundingRect(QRect(0, 0, w, 500), Qt.TextWordWrap, d["note"]).height() + 12 if d.get("note") else 0
        bar_h = 62 if d.get("bar") else 0
        head = 50 + (18 if d.get("head") else 0)
        rows = d["rows"]
        labelled = [any(g.get("left") for g in r) for r in rows]
        fixed = sum(19 if lab else 0 for lab in labelled) + 8 * max(0, len(rows) - 1) + 18
        least = head + fixed + sum(120 if len(rows) == 1 else 44 for _ in rows) + bar_h + 14 + lower + note_h + 14
        if p is None:
            return least
        self.tips = []
        dpr_right = QRect(pad, 10, w, 36)
        title_font = T.font(22, QFont.DemiBold)
        tw = QFontMetrics(title_font).horizontalAdvance(d["title"])
        self.text(p, dpr_right, d["title"], title_font, T.text)
        dev = QRect(pad + tw + 20, 12, max(0, w - tw - 20), 34)
        self.text(p, dev, elide(T.font(14), d["device"], dev.width()), T.font(14), T.text, Qt.AlignRight)
        y = 50
        if d.get("head"):
            self.text(p, QRect(pad, y - 2, w, 18), d["head"][0], small, T.text2)
            self.text(p, QRect(pad, y - 2, w, 18), d["head"][1], small, T.text2, Qt.AlignRight)
            y += 18
        space = max(0, self.height() - y - fixed - bar_h - 14 - lower - note_h - 14)
        whole = sum(r[0].get("weight", 1) for r in rows) or 1
        colour = self.part.colour
        for r, lab in zip(rows, labelled):
            h = max(24, int(space * r[0].get("weight", 1) / whole))
            each = (w - 8 * (len(r) - 1)) / len(r)
            if len(rows) > 1 and len(rows[0]) > len(r) and not lab:
                each = (w - 8 * (len(rows[0]) - 1)) / len(rows[0])
            for i, g in enumerate(r):
                gx = pad + i * (each + 8)
                top = y
                if lab:
                    self.text(p, QRectF(gx, y, each, 18), elide(small, g["left"], each - 60), small, T.text2)
                    self.text(p, QRectF(gx, y, each, 18), g["right"], small, T.text2, Qt.AlignRight)
                    top += 19
                box = QRectF(round(gx), top, round(each), h)
                draw_graph(p, box, g["lines"], g["top"], colour, g.get("grid", (20, 10) if each > 420 else (10, 10)))
                if g.get("tip"):
                    self.tips.append((box, g["tip"]))
            y += h + (19 if lab else 0) + 8
        y -= 8 if rows else 0
        if rows:
            self.text(p, QRect(pad, int(y), w, 18), self.page.span(), small, T.text2)
            self.text(p, QRect(pad, int(y), w, 18), "0", small, T.text2, Qt.AlignRight)
        y += 18
        if d.get("bar"):
            self._bar(p, QRect(pad, int(y) + 4, w, 40), d["bar"], colour, small)
            y += bar_h
        y = int(y) + 14
        for bx, by, bw, b in bigs:
            fx = pad + bx
            if len(b) > 2:
                p.setPen(QPen(colour, 2, Qt.DotLine if b[2] == "dash" else Qt.SolidLine))
                p.drawLine(fx + 1, y + by + 3, fx + 1, y + by + 37)
                fx += 9
            self.text(p, QRect(fx, y + by, bw + 40, 16), b[0], small, T.text2)
            self.text(p, QRect(fx, y + by + 15, bw + 40, 25), b[1], big_font, T.text)
        sy = y if side else y + big_h + 8
        for i, (k, v) in enumerate(d["small"]):
            self.text(p, QRect(pad + sx, sy + i * 19, label_w, 19), elide(mid, k, label_w - 6), mid, T.text2)
            vr = QRect(pad + sx + label_w, sy + i * 19, room - label_w, 19)
            shown = elide(mid, v, vr.width())
            self.text(p, vr, shown, mid, T.text3 if v in (NO, "Needs administrator") else T.text)
            if shown != v:
                self.tips.append((QRectF(vr), v))
        if d.get("note"):
            p.setFont(small)
            p.setPen(T.text2)
            p.drawText(QRect(pad, y + lower + 8, w, note_h), Qt.TextWordWrap, d["note"])
        return least

    def _bar(self, p, r, parts, colour, font):
        self.text(p, QRect(r.x(), r.y(), r.width(), 16), "Memory composition", font, T.text2)
        box = QRectF(r.x(), r.y() + 18, r.width(), 28)
        p.fillRect(box, T.graph_back)
        whole, x = sum(v for _, v, _ in parts) or 1, box.x()
        for (name, v, tip), alpha in zip(parts, (.34, .7, .14, 0)):
            w = box.width() * v / whole
            c = QColor(colour)
            c.setAlphaF(alpha)
            p.fillRect(QRectF(x, box.y(), w, box.height()), c)
            p.setPen(QPen(colour, 1))
            p.drawLine(QPointF(x, box.y()), QPointF(x, box.bottom()))
            if QFontMetrics(font).horizontalAdvance(name) + 12 < w:
                self.text(p, QRectF(x + 6, box.y(), w, box.height()), name, font, T.text)
            self.tips.append((QRectF(x, box.y(), max(w, 6), box.height()), f"{name} ({fmt.size(v)})\n{tip}"))
            x += w
        p.setPen(QPen(colour, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(box.adjusted(0, 0, -1, -1))

    def mouseMoveEvent(self, e):
        tip = next((t for r, t in self.tips if r.contains(QPointF(e.pos()))), "")
        if tip:
            Tip.show_text(e.globalPos(), tip, self)
        else:
            Tip.hide_text()

    def contextMenuEvent(self, e):
        self.page.menu(e.globalPos())

    def as_text(self):
        d = self.page.reader.full(self.part)
        if not d:
            return ""
        lines = [d["title"], "", "\t" + d["device"], ""] + [f"\t{k}\t{v}" for k, v in d["small"]] + [""] + [f"\t{b[0]}\t{b[1]}" for b in d["big"] if b]
        return "\n".join(lines) + "\n"


class ViewScroll(QScrollArea):
    def __init__(self, view):
        super().__init__()
        self.setFrameShape(QScrollArea.NoFrame)
        self.setVerticalScrollBar(FluentScrollBar(Qt.Vertical, self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setStyleSheet("QScrollArea { background: transparent; }")
        self.setWidget(view)
        self.viewport().setAutoFillBackground(False)
        view.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.NoFocus)
