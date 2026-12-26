"""Facts about this computer. No Qt in here, except for thumbnails."""
import os
import platform
import re
import socket
import subprocess


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def os_name():
    m = re.search(r'^PRETTY_NAME="?(.*?)"?$', read("/etc/os-release"), re.M)
    return m.group(1) if m else platform.system()


JUNK = ("", "system product name", "to be filled by o.e.m.", "default string", "system manufacturer", "none", "not specified")


def model():
    maker, name, version = (read(f"/sys/class/dmi/id/{k}") for k in ("sys_vendor", "product_name", "product_version"))
    if maker.casefold().startswith("lenovo") and version.casefold() not in JUNK:
        name = version          # Lenovo keeps the name people know there
    maker = "" if maker.casefold() in JUNK or name.casefold().startswith(maker.casefold().split()[0] if maker else "\0") else maker
    maker = re.sub(r",? (Inc\.?|Corp(oration|\.)?|Co\.,? Ltd\.?|Ltd\.?|COMPUTER INC\.?)$", "", maker).strip()
    maker = {"Micro-Star International": "MSI", "ASUSTeK": "ASUS", "Hewlett-Packard": "HP"}.get(maker, maker)
    return " ".join(x for x in (maker, "" if name.casefold() in JUNK else name) if x)


def processor():
    m = re.search(r"^model name\s*:\s*(.*)$", read("/proc/cpuinfo"), re.M)
    name = m.group(1) if m else platform.processor() or platform.machine()
    name = re.sub(r"\((R|TM|tm)\)", "", name)
    return re.sub(r"\s+", " ", re.sub(r" CPU @.*| \d+-Core Processor", "", name)).strip()


def memory():
    """Installed (rounded to what is sold) and usable, in GB."""
    m = re.search(r"MemTotal:\s*(\d+)", read("/proc/meminfo"))
    usable = int(m.group(1)) / 1048576 if m else 0
    sizes = [2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64, 96, 128, 192, 256, 384, 512, 1024]
    return next((s for s in sizes if s >= usable), round(usable)), usable


def graphics():
    try:
        out = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = []
    for line in out.splitlines():
        part = re.findall(r'"([^"]*)"', line)
        if len(part) >= 3 and re.search("VGA|3D|Display", part[0]):
            nice = re.search(r"\[(.*?)\]", part[2])
            maker = re.sub(r" (Corporation|Inc\.?|Technologies).*|Advanced Micro Devices.*", lambda m: "AMD" if m.group(0).startswith("Adv") else "", part[1])
            found.append(f"{maker.strip()} {nice.group(1) if nice else part[2]}")
    return found


def host():
    return socket.gethostname()


def machine_id():
    return read("/etc/machine-id")


def installed_on():
    for path in ("/var/log/installer", "/etc/machine-id", "/lost+found"):
        try:
            return os.stat(path).st_mtime
        except OSError:
            continue
    return None


def is_laptop():
    return any(read(f"/sys/class/power_supply/{d}/type") == "Battery" and read(f"/sys/class/power_supply/{d}/scope") != "Device" for d in _supplies())


def _supplies():
    try:
        return os.listdir("/sys/class/power_supply")
    except OSError:
        return []


def input_devices():
    """Names of attached mice, touchpads and keyboards, from the kernel's list."""
    out = {"mouse": [], "touchpad": [], "keyboard": [], "touch": []}
    for block in read("/proc/bus/input/devices").split("\n\n"):
        name = re.search(r'N: Name="(.*)"', block)
        hand = re.search(r"H: Handlers=(.*)", block)
        if not name or not hand:
            continue
        name, hand = name.group(1), hand.group(1).split()
        if re.search("touchpad|trackpad", name, re.I):
            out["touchpad"].append(name)
        elif re.search("touchscreen|touch screen", name, re.I):
            out["touch"].append(name)
        elif any(h.startswith("mouse") for h in hand):
            out["mouse"].append(name)
        elif "sysrq" in hand and "leds" in hand:
            out["keyboard"].append(name)
    return out


def size_text(n, digits=1):
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") or n >= 100 else f"{n:.{digits}f} {unit}"
        n /= 1024
