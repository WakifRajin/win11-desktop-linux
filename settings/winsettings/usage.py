"""How much was sent and received. Linux itself only counts since the start; vnStat remembers more, where it is installed."""
import json

from . import system
from .machine import read, size_text


def understand(text, days=30):
    """{adapter: [(date, received, sent)]} from vnstat --json d, the newest day last."""
    try:
        got = json.loads(text)
    except ValueError:
        return {}
    unit = 1 if str(got.get("jsonversion", "2")) != "1" else 1024
    out = {}
    for one in got.get("interfaces", []):
        t = one.get("traffic", {})
        lines = [("{year:04}-{month:02}-{day:02}".format(**d["date"]), d["rx"] * unit, d["tx"] * unit) for d in t.get("day") or t.get("days") or []]
        out[one.get("name") or one.get("id")] = sorted(lines)[-days:]
    return out


def look(done):
    """done(history or None). None: nothing on this computer keeps it."""
    if not system.has("vnstat"):
        done(None)
        return
    system.run(["vnstat", "--json", "d", "30"], lambda text, e: done(understand(text) if not e else None))


def since_start(iface):
    got = [read(f"/sys/class/net/{iface}/statistics/{f}") for f in ("rx_bytes", "tx_bytes")]
    return tuple(map(int, got)) if all(g.isdigit() for g in got) else (0, 0)


def words(received, sent):
    return f"{size_text(received + sent)}: {size_text(received)} received, {size_text(sent)} sent"
