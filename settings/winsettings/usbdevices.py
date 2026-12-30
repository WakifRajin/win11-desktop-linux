"""What is plugged into the USB ports, from /sys. No Qt."""
import os
import re

SYS = "/sys/bus/usb/devices"
IDS = ("/usr/share/hwdata/usb.ids", "/usr/share/misc/usb.ids", "/usr/share/usb.ids")
HUB = "09"
# in this order the first one names a device with several
KINDS = ("Camera", "Bluetooth", "Audio", "Storage", "Printer", "Keyboard", "Mouse", "Phone or scanner", "Security key or card reader", "Network",
         "Input device", "Wireless", "Serial port", "Other")


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def driver(path):
    link = os.path.join(path, "driver")
    return os.path.basename(os.path.realpath(link)) if os.path.exists(link) else ""


def names():
    """The devices there are (no interfaces, no root hubs); cheap enough to ask every few seconds."""
    try:
        return sorted(n for n in os.listdir(SYS) if re.fullmatch(r"\d+-[\d.]+", n))
    except OSError:
        return []


def ids_names(wanted, files=IDS):
    """{(vendor, product): (vendor name, product name)} for the ids asked for, from the system's list."""
    out = {k: ("", "") for k in wanted}
    path = next((p for p in files if os.path.exists(p)), None)
    if not path or not wanted:
        return out
    vendor, maker = "", ""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("C "):
                break               # after the makers come the classes
            if line[:1] not in ("\t", "#", "\n"):
                vendor, maker = line[:4], line[4:].strip()
                for k in wanted:
                    if k[0] == vendor:
                        out[k] = (maker, out[k][1])
            elif line.startswith("\t") and not line.startswith("\t\t"):
                k = (vendor, line[1:5])
                if k in out:
                    out[k] = (maker, line[5:].strip())
    return out


def kind(cls, sub, protocol):
    """One interface class in words."""
    if cls == "03":
        return {("01", "01"): "Keyboard", ("01", "02"): "Mouse"}.get((sub, protocol), "Input device")
    if cls == "e0":
        return "Bluetooth" if (sub, protocol) == ("01", "01") else "Wireless"
    return {"01": "Audio", "02": "Network" if sub != "02" else "Serial port", "06": "Phone or scanner", "07": "Printer", "08": "Storage",
            "0b": "Security key or card reader", "0e": "Camera", "0a": ""}.get(cls, "Other")


def kinds(interfaces):
    found = {kind(*i) for i in interfaces} - {""}
    if len(found) > 1:
        found.discard("Other")
    for special in ("Keyboard", "Mouse"):
        if special in found:
            found.discard("Input device")
    return [k for k in KINDS if k in found] or ["Other"]


def speed(mbit, version=""):
    """'USB 2.0, 480 Mbit/s'."""
    try:
        v = float(mbit)
    except ValueError:
        return ""
    name = {1.5: "USB 1.0", 12: "USB 1.1", 480: "USB 2.0", 5000: "USB 3.2 Gen 1", 10000: "USB 3.2 Gen 2", 20000: "USB 3.2 Gen 2×2", 40000: "USB4"}.get(v, f"USB {version}".strip())
    return f"{name}, {v / 1000:g} Gbit/s" if v >= 1000 else f"{name}, {v:g} Mbit/s"


def power(text):
    """bMaxPower such as '500mA': the most it may draw."""
    m = re.fullmatch(r"(\d+)mA", text)
    if not m:
        return ""
    return "Powers itself" if m[1] == "0" else f"Up to {m[1]} mA"


def devices(ids=None):
    """Everything but hubs. Slow enough to be called in the background."""
    out = []
    for n in names():
        base = os.path.join(SYS, n)
        if read(base + "/bDeviceClass") == HUB:
            continue
        interfaces, drivers = [], []
        for i in sorted(os.listdir(base)):
            if i.startswith(n + ":"):
                p = os.path.join(base, i)
                interfaces.append((read(p + "/bInterfaceClass"), read(p + "/bInterfaceSubClass"), read(p + "/bInterfaceProtocol")))
                if driver(p) and driver(p) not in drivers:
                    drivers.append(driver(p))
        control = read(base + "/power/control")
        out.append({"port": n, "product": read(base + "/product"), "maker": read(base + "/manufacturer"), "ids": (read(base + "/idVendor"), read(base + "/idProduct")),
                    "serial": read(base + "/serial"), "kinds": kinds(interfaces), "speed": speed(read(base + "/speed"), read(base + "/version")),
                    "power": power(read(base + "/bMaxPower")), "drivers": drivers, "built_in": read(base + "/removable") == "fixed",
                    "saving": {"auto": "On: it may sleep while unused", "on": "Off: always powered"}.get(control, "")})
    listed = ids_names([d["ids"] for d in out if not (d["product"] and d["maker"])], ids or IDS)
    for d in out:
        maker, product = listed.get(d["ids"], ("", ""))
        d["maker"] = d["maker"] or maker
        d["name"] = d["product"] or product or (f"{d['maker']} device" if d["maker"] else f"USB device {d['ids'][0]}:{d['ids'][1]}")
    return sorted(out, key=lambda d: (d["built_in"], d["name"].casefold()))
