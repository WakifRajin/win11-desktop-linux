"""Numbers as Task Manager writes them."""


def pct(v, digits=1):
    return "—" if v is None else f"{v:.{digits}f}%"


def mb(v):
    return "—" if v is None else f"{v / 1048576:,.1f} MB"


def kb(v):
    return "—" if v is None else f"{v / 1024:,.0f} K"


def mbs(v):
    """Disk speed"""
    if v is None:
        return "—"
    v /= 1048576
    return "0 MB/s" if v == 0 else "0.1 MB/s" if v < .1 else f"{v:,.1f} MB/s"


def mbps(v):
    """Bytes per second -> megabits per second"""
    if v is None:
        return "—"
    v = v * 8 / 1e6
    return "0 Mbps" if v == 0 else "0.1 Mbps" if v < .1 else f"{v:,.1f} Mbps"


def bits(v):
    """Bytes per second -> Kbps, Mbps or Gbps, for one adapter"""
    v = (v or 0) * 8
    for unit, n in (("Gbps", 1e9), ("Mbps", 1e6)):
        if v >= n:
            return f"{v / n:.1f} {unit}"
    return f"{v / 1e3:.0f} Kbps" if v >= 1e4 or v == 0 else f"{v / 1e3:.1f} Kbps"


def rate(v):
    """Bytes per second for one disk"""
    v = v or 0
    for unit, n in (("GB/s", 1024**3), ("MB/s", 1024**2)):
        if v >= n:
            return f"{v / n:.1f} {unit}"
    return f"{v / 1024:.0f} KB/s"


def size(v):
    if v is None:
        return "—"
    for unit, n in (("TB", 1024**4), ("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)):
        if v >= n:
            x = v / n
            return f"{x:.0f} {unit}" if x >= 100 else f"{x:.1f} {unit}"
    return f"{v:.0f} bytes"


def usage(v):
    """App history amounts"""
    return "0 MB" if v == 0 else "0.1 MB" if v < 104858 else f"{v / 1048576:,.1f} MB"


def clock(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def up(seconds):
    s = int(seconds)
    return f"{s // 86400}:{s // 3600 % 24:02d}:{s // 60 % 60:02d}:{s % 60:02d}"


def ghz(v):
    return "—" if v is None else f"{v / 1e9:.2f} GHz"
