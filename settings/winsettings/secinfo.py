"""What this PC says about its own protection. No Qt."""
import glob
import json
import os

FWUPD = ("org.freedesktop.fwupd", "/", "org.freedesktop.fwupd")
SYS = "/sys"


def _read(path, binary=False):
    try:
        with open(path, "rb" if binary else "r") as f:
            return f.read() if binary else f.read().strip()
    except (OSError, UnicodeError):
        return b"" if binary else ""


def uefi():
    return os.path.isdir(f"{SYS}/firmware/efi")


def secure_boot():
    """True, False or None when it cannot be told."""
    for path in glob.glob(f"{SYS}/firmware/efi/efivars/SecureBoot-*"):
        data = _read(path, True)
        if len(data) >= 5:          # four bytes of attributes, then the value
            return data[4] == 1
    return None


def tpm():
    """"2.0", "1.2", "" for a module of unknown version, or None when there is none."""
    if not os.path.exists(f"{SYS}/class/tpm/tpm0"):
        return None
    return {"2": "2.0", "1": "1.2"}.get(_read(f"{SYS}/class/tpm/tpm0/tpm_version_major"), "")


def lockdown():
    """"none", "integrity", "confidentiality" or "" when the kernel has no such thing."""
    text = _read(f"{SYS}/kernel/security/lockdown")
    return text.split("[", 1)[1].split("]", 1)[0] if "[" in text else ""


def iommu():
    try:
        return bool(os.listdir(f"{SYS}/class/iommu"))
    except OSError:
        return False


def weaknesses():
    """[(name, what the kernel says)] for the processor."""
    folder = f"{SYS}/devices/system/cpu/vulnerabilities"
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [(n.replace("_", " "), _read(f"{folder}/{n}")) for n in names]


def open_weaknesses(found):
    return [name for name, text in found if text.startswith(("Vulnerable", "KVM: Vulnerable"))]


def encrypted(text):
    """From "lsblk -J -o NAME,TYPE,MOUNTPOINT": is the system, and is /home, on an encrypted volume? None: not found."""
    where = {}

    def walk(nodes, inside):
        for node in nodes:
            here = inside or node.get("type") == "crypt"
            mounted = node.get("mountpoints") or [node.get("mountpoint")]
            for m in mounted:
                if m:
                    where[m] = where.get(m, False) or here
            walk(node.get("children", []), here)
    try:
        walk(json.loads(text)["blockdevices"], False)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if "/" not in where:
        return None
    return where["/"], where.get("/home", where["/"])


def checks(attributes):
    """[(name, passed, description)] of fwupd's host security attributes, without those that have nothing to say."""
    out = []
    for a in attributes or []:
        flags = a.get("Flags", 0)
        if flags & 2:           # obsoleted: another line says the same better
            continue
        out.append((a.get("Name") or a.get("Summary") or a.get("AppstreamId", "?"), bool(flags & 1), a.get("Description", "")))
    return sorted(out, key=lambda c: (c[1], c[0].casefold()))


def level(text):
    """"HSI:3! (v2.0.20)" -> (3, True when something is wrong at runtime), or None."""
    head = (text or "").split(" ")[0]
    if not head.startswith("HSI:"):
        return None
    number = head[4:].rstrip("!")
    return (int(number), head.endswith("!")) if number.isdigit() else None
