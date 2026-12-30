"""Settings of automatic updates: apt's periodic and unattended settings, dnf's timer, snapd's pause and fwupd's devices. No Qt."""
import glob
import os
import re

APT_DIR = "/etc/apt/apt.conf.d"
UNATTENDED = "/usr/bin/unattended-upgrade"
DNF_CONF = ("/etc/dnf/automatic.conf", "/etc/dnf/dnf5-plugins/automatic.conf", "/usr/share/dnf5/dnf5-plugins/automatic.conf")
DNF_TIMERS = ("dnf5-automatic.timer", "dnf-automatic.timer")

LISTS = "APT::Periodic::Update-Package-Lists"
INSTALL = "APT::Periodic::Unattended-Upgrade"
DOWNLOAD = "APT::Periodic::Download-Upgradeable-Packages"
REBOOT = "Unattended-Upgrade::Automatic-Reboot"
REBOOT_TIME = "Unattended-Upgrade::Automatic-Reboot-Time"
FREQUENCIES = (("1", "Daily"), ("2", "Every 2 days"), ("7", "Weekly"), ("14", "Every 2 weeks"), ("0", "Never"))

# Run as administrator: python3 -I -c WRITE file key value [key value ...]. Values are arguments only; other lines stay.
WRITE = r'''
import os, re, sys
path, pairs = sys.argv[1], sys.argv[2:]
try:
    with open(path, encoding="utf-8", errors="surrogateescape") as f:
        text = f.read()
except FileNotFoundError:
    text = ""
for key, value in zip(pairs[::2], pairs[1::2]):
    line = '%s "%s";' % (key, value)
    text, found = re.subn(r'(?mi)^[ \t]*%s[ \t]+"[^"\n]*"[ \t]*;' % re.escape(key), lambda m: line, text)
    if not found:
        text += ("\n" if text and not text.endswith("\n") else "") + line + "\n"
with open(path + ".new", "w", encoding="utf-8", errors="surrogateescape") as f:
    f.write(text)
os.chmod(path + ".new", 0o644)
os.replace(path + ".new", path)
'''


def parse_config(text):
    """{key: value} of `apt-config dump`; lists (keys ending in ::) are collected."""
    out = {}
    for key, value in re.findall(r'^(\S+) "(.*)";$', text, re.M):
        if key.endswith("::"):
            out.setdefault(key, []).append(value)
        else:
            out[key] = value
    return out


def on(value):
    return str(value).lower() not in ("", "0", "false", "no", "off", "disable", "without")


def days(value):
    """apt writes "1", "7" or "always", and also "7d"."""
    v = str(value or "0").strip().lower()
    if v == "always":
        return "1"
    m = re.fullmatch(r"(\d+)d?", v)
    return m.group(1) if m else v


def mode(config):
    """What happens with updates that are found: install, download or nothing."""
    return "install" if on(config.get(INSTALL, "0")) else "download" if on(config.get(DOWNLOAD, "0")) else "nothing"


def mode_values(choice, config):
    values = {INSTALL: "1" if choice == "install" else "0", DOWNLOAD: "0" if choice == "nothing" else "1"}
    if choice != "nothing" and days(config.get(LISTS)) == "0":
        values[LISTS] = "1"         # without new lists nothing is ever found
    return values


def only_security(config):
    """Whether unattended-upgrades is told to take security updates and nothing else from the updates pocket."""
    origins = config.get("Unattended-Upgrade::Allowed-Origins::", []) + config.get("Unattended-Upgrade::Origins-Pattern::", [])
    return bool(origins) and not any("-updates" in o or "label=Debian," in o for o in origins)


def periodic_file():
    """Where the periodic settings are kept: 20auto-upgrades, or 10periodic when only that one has them."""
    first, second = os.path.join(APT_DIR, "20auto-upgrades"), os.path.join(APT_DIR, "10periodic")

    def has_them(path):
        try:
            with open(path, errors="replace") as f:
                return "Periodic" in f.read()
        except OSError:
            return False
    return second if has_them(second) and not has_them(first) else first


def reboot_file():
    return os.path.join(APT_DIR, "52win11-settings")


def write_command(path, values):
    return ["python3", "-I", "-c", WRITE, path, *(x for pair in values.items() for x in pair)]


def dnf_installs(paths=DNF_CONF):
    """Whether dnf-automatic installs what it finds; None when no configuration says."""
    for path in paths:
        try:
            with open(path, errors="replace") as f:
                found = re.findall(r"^\s*apply_updates\s*=\s*(\S+)", f.read(), re.M)
        except OSError:
            continue
        if found:
            return found[-1].lower() in ("yes", "true", "1", "on")
    return None


def dnf_timer(text):
    """(unit, enabled) of `systemctl list-unit-files`, or None."""
    found = {w[0]: w[1] for w in (x.split() for x in text.splitlines()) if len(w) >= 2}
    there = [u for u in DNF_TIMERS if u in found]
    if not there:
        return None
    unit = next((u for u in there if found[u] == "enabled"), there[0])
    return unit, found[unit] == "enabled"


def snapd_version(text):
    m = re.search(r"^snapd\s+(\d+)\.(\d+)", text, re.M)
    return (int(m.group(1)), int(m.group(2))) if m else None


def snap_times(text):
    """{"last": ..., "next": ..., "hold": ...} of `snap refresh --time`."""
    return dict(re.findall(r"^(\w+):[ \t]*(.+?)[ \t]*$", text, re.M))


UPDATABLE = 2           # FWUPD_DEVICE_FLAG_UPDATABLE


def updatable(devices):
    """[(id, name, version)] of fwupd's devices whose firmware can be replaced."""
    out = []
    for d in devices:
        name, maker = d.get("Name", "") or "Device", d.get("Vendor", "")
        if d.get("Flags", 0) & UPDATABLE and d.get("DeviceId"):
            out.append((d["DeviceId"], name if not maker or maker.split()[0] in name else f"{maker} {name}", d.get("Version", "")))
    return out
