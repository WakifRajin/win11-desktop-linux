"""Where the space goes. No Qt in here; all of it is slow and belongs in the background."""
import os
import subprocess
import time

from .manager import M

HOME = os.path.expanduser("~")
CACHE = os.environ.get("XDG_CACHE_HOME") or HOME + "/.cache"
DATA = os.environ.get("XDG_DATA_HOME") or HOME + "/.local/share"
TRASH = DATA + "/Trash"
REAL = {"ext2", "ext3", "ext4", "btrfs", "xfs", "zfs", "f2fs", "ntfs", "ntfs3", "fuseblk", "vfat", "exfat", "bcachefs", "jfs", "reiserfs"}


def user_folder(name):
    try:
        with open(os.path.join(os.environ.get("XDG_CONFIG_HOME") or HOME + "/.config", "user-dirs.dirs"), encoding="utf-8") as f:
            for line in f:
                if line.startswith(f"XDG_{name}_DIR="):
                    path = line.split("=", 1)[1].strip().strip('"').replace("$HOME", HOME)
                    return "" if os.path.realpath(path) == os.path.realpath(HOME) else path
    except OSError:
        pass
    return os.path.join(HOME, {"DOWNLOAD": "Downloads", "PICTURES": "Pictures", "DOCUMENTS": "Documents", "MUSIC": "Music", "VIDEOS": "Videos", "DESKTOP": "Desktop"}[name])


def du(paths, more=()):
    """Bytes in use below these folders, on their own disk."""
    paths = [p for p in paths if p and os.path.isdir(p)]
    if not paths:
        return 0
    try:
        out = subprocess.run(["nice", "-n", "15", "du", "-sxB1", "-c", *more, "--"] + paths, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=180).stdout
        return int(out.strip().splitlines()[-1].split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0


def space(path="/"):
    s = os.statvfs(path)
    return s.f_blocks * s.f_frsize, (s.f_blocks - s.f_bfree) * s.f_frsize, s.f_bavail * s.f_frsize


def drives():
    """[(mount point, device, type, total, used, free)], the system's first."""
    out, seen = [], set()
    try:
        with open("/proc/self/mounts", encoding="utf-8") as f:
            lines = [x.split() for x in f]
    except OSError:
        lines = []
    for dev, where, kind, *_ in lines:
        where = where.replace("\\040", " ")
        if kind not in REAL or dev in seen or where.startswith(("/boot", "/snap", "/var/snap")):
            continue
        seen.add(dev)
        try:
            out.append((where, dev, kind, *space(where)))
        except OSError:
            pass
    return sorted(out, key=lambda d: (d[0] != "/", d[0]))


CATEGORIES = [      # key, icon, title, what it is, folders
    ("apps", "apps", "Installed apps", "Programs and their files", lambda: ["/opt", "/var/lib/snapd/snaps", "/var/lib/flatpak", DATA + "/flatpak", "/usr/local", HOME + "/Applications"]),
    ("system", "windows", "System & reserved", "Linux and what comes with it", lambda: ["/usr", "/boot", "/lib/modules"]),
    ("documents", "document", "Documents", "", lambda: [user_folder("DOCUMENTS")]),
    ("pictures", "picture", "Pictures", "", lambda: [user_folder("PICTURES")]),
    ("music", "music", "Music", "", lambda: [user_folder("MUSIC")]),
    ("videos", "video", "Videos", "", lambda: [user_folder("VIDEOS")]),
    ("downloads", "download", "Downloads", "", lambda: [user_folder("DOWNLOAD")]),
    ("desktop", "display", "Desktop", "", lambda: [user_folder("DESKTOP")]),
    ("temp", "delete", "Temporary files", "Caches, trash and leftovers", lambda: [CACHE, TRASH, *M.cache, "/var/crash"]),
]


def measure(key):
    where = next(c[4] for c in CATEGORIES if c[0] == key)()
    return du(where, ("--exclude=/usr/local",) if key == "system" else ())


# ------------------------------------------------------------------------- temporary files
def old_downloads(days=30):
    folder, limit = user_folder("DOWNLOAD"), time.time() - days * 86400
    out = []
    try:
        for e in os.scandir(folder):
            if e.is_file(follow_symlinks=False) and max(e.stat().st_mtime, e.stat().st_atime) < limit:
                out.append((e.path, e.stat().st_size))
    except OSError:
        pass
    return out


CLEAN = [       # key, title, text, chosen at first, folders
    ("trash", "Trash", "Files you have deleted. They cannot be restored after this.", False, [TRASH]),
    ("thumbnails", "Thumbnails", "Small pictures of your files. They are made again when needed.", True, [CACHE + "/thumbnails"]),
    ("packages", "Downloaded update packages", "Already installed; they are only kept for installing them again. Asks for the password.", M.name != "pacman", list(M.cache)),
    ("crash", "Error reports", "Reports of crashed programs that were kept for sending. Asks for the password.", True, ["/var/crash"]),
    ("downloads", "Downloads that have not been opened for 30 days", "These files are moved to the trash, so check that you do not need them.", False, None),
]


def clean_size(key):
    if key == "downloads":
        return sum(s for _, s in old_downloads())
    size = du(next(c[4] for c in CLEAN if c[0] == key))
    return size if size > 64 * 1024 else 0


def clean_thumbnails():
    """Removes the pictures only, never following a link out of the folder."""
    base = CACHE + "/thumbnails"
    if os.path.islink(base):
        return
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for f in files:
            try:
                os.remove(os.path.join(root, f))
            except OSError:
                pass


# ------------------------------------------------------------------------- drives, as UDisks2 tells them
UDISKS = "org.freedesktop.UDisks2"
BLOCK, FILESYSTEM, PARTITION, TABLE = (f"{UDISKS}.{n}" for n in ("Block", "Filesystem", "Partition", "PartitionTable"))
DRIVE, ATA, NVME, ENCRYPTED = (f"{UDISKS}.{n}" for n in ("Drive", "Drive.Ata", "NVMe.Controller", "Encrypted"))
LOOP, SWAP = UDISKS + ".Loop", UDISKS + ".Swapspace"
# Folders the system itself lives in: what is mounted there is not offered for unmounting.
SYSTEM_FOLDERS = ("boot", "efi", "home", "usr", "var", "opt", "srv", "tmp", "snap", "nix", "root", "etc", "recovery")
NAMES = {"ext2": "Ext2", "ext3": "Ext3", "ext4": "Ext4", "btrfs": "Btrfs", "xfs": "XFS", "vfat": "FAT", "exfat": "exFAT", "ntfs": "NTFS", "f2fs": "F2FS",
         "swap": "Swap", "iso9660": "ISO 9660", "udf": "UDF", "crypto_LUKS": "Encrypted", "BitLocker": "BitLocker", "LVM2_member": "Logical volume group",
         "linux_raid_member": "RAID member", "zfs_member": "ZFS", "hfsplus": "HFS+", "apfs": "APFS"}
# The longest name each file system takes; udisks can rename these. The second group only while not mounted.
LABEL_ANYTIME = {"ext2": 16, "ext3": 16, "ext4": 16, "btrfs": 255}
LABEL_UNMOUNTED = {"vfat": 11, "exfat": 15, "ntfs": 128, "xfs": 12, "f2fs": 512, "udf": 126}
WARNINGS = {"spare": "little spare space is left", "temperature": "it is too hot", "degraded": "its reliability has dropped", "readonly": "it can only be read now",
            "volatile_mem": "its backup memory has failed", "pmr_readonly": "its persistent memory can only be read"}


def plain(value):
    """UDisks gives paths as bytes that end in a zero."""
    return bytes(value or ()).rstrip(b"\0").decode("utf-8", "replace")


def system_mount(path, home=HOME):
    if path == "/" or (path.split("/") + [""])[1] in SYSTEM_FOLDERS:
        return True
    return (home + "/").startswith(path.rstrip("/") + "/")


class Volume:
    """A partition, or a file system that fills a whole drive or lies on no drive."""

    def __init__(self, objects, path, home=HOME):
        o = objects[path]
        block, part = o.get(BLOCK, {}), o.get(PARTITION, {})
        self.path, self.device = path, plain(block.get("PreferredDevice") or block.get("Device"))
        self.number, self.offset = part.get("Number", 0), part.get("Offset", 0)
        self.size = part.get("Size") or block.get("Size", 0)
        self.label, self.part_name = block.get("IdLabel", ""), part.get("Name", "")
        self.kind, self.usage = block.get("IdType", ""), block.get("IdUsage", "")
        self.has_fs = FILESYSTEM in o
        self.mounts = [plain(m) for m in o.get(FILESYSTEM, {}).get("MountPoints", [])]
        self.hidden = bool(block.get("HintIgnore"))       # EFI, recovery and the like: not for every day
        self.read_only = bool(block.get("ReadOnly"))
        self.swapping = bool(o.get(SWAP, {}).get("Active"))
        self.encrypted = ENCRYPTED in o or self.kind in ("crypto_LUKS", "BitLocker")
        self.can_unlock = ENCRYPTED in o
        self.inside = None              # the unlocked content of an encrypted one
        if self.encrypted:
            inner = next((p for p, x in objects.items() if x.get(BLOCK, {}).get("CryptoBackingDevice") == path), None)
            self.inside = Volume(objects, inner, home) if inner else None
        self.system = self.swapping or any(system_mount(m, home) for m in self.mounts)
        if self.inside:
            # A volume group or swap under a lock is the system's own.
            self.system = self.system or self.inside.system or self.inside.kind in ("LVM2_member", "swap", "linux_raid_member")

    @property
    def title(self):
        return self.label or self.part_name or (f"Partition {self.number}" if self.number else self.device.rsplit("/", 1)[-1])

    @property
    def mounted(self):
        """The volume whose files can be reached: this one, or what was unlocked."""
        return self.inside if self.inside else self

    def label_limit(self):
        """The longest new name udisks takes for it now, or 0."""
        if not self.has_fs or self.hidden or self.read_only:
            return 0
        return LABEL_ANYTIME.get(self.kind) or (0 if self.mounts else LABEL_UNMOUNTED.get(self.kind, 0))


class Drive:
    def __init__(self, objects, path, home=HOME):
        o = objects[path]
        d = o.get(DRIVE, {})
        self.path = path
        self.model = " ".join(x for x in (d.get("Vendor", "").strip(), d.get("Model", "").strip()) if x) or "Drive"
        self.serial, self.firmware, self.size = d.get("Serial", ""), d.get("Revision", ""), d.get("Size", 0)
        self.bus, self.rate = d.get("ConnectionBus", ""), d.get("RotationRate", 0)
        self.optical = bool(d.get("Optical")) or any(str(m).startswith("optical") for m in d.get("MediaCompatibility", []))
        self.media = d.get("MediaAvailable", True)
        self.nvme = NVME in o
        self.removable = bool(d.get("Removable") or d.get("Ejectable") or d.get("MediaRemovable") or self.bus in ("usb", "sdio"))
        self.can_eject, self.can_power_off = bool(d.get("Ejectable")), bool(d.get("CanPowerOff"))
        blocks = {p: x for p, x in objects.items() if x.get(BLOCK, {}).get("Drive") == path and LOOP not in x}
        whole = [p for p, x in blocks.items() if PARTITION not in x]
        parts = [p for p, x in blocks.items() if PARTITION in x and not x[PARTITION].get("IsContainer")]
        if not parts:       # a stick without a partition table
            parts = [p for p in whole if TABLE not in blocks[p] and blocks[p][BLOCK].get("IdUsage")]
        self.volumes = sorted((Volume(objects, p, home) for p in parts), key=lambda v: (v.offset, v.device))
        self.device = plain(blocks[whole[0]][BLOCK].get("Device")) if whole else ""
        self.system = any(v.system for v in self.volumes)
        self.health, self.level, self.temperature, self.hours = health(o)

    @property
    def type_name(self):
        if self.optical:
            return "DVD or CD drive"
        if self.bus == "sdio":
            return "Memory card"
        solid = self.nvme or self.rate == 0
        kind = "SSD" if solid else "Hard disk"
        if self.bus == "usb":
            return "USB drive" if solid else "USB hard disk"
        return kind


def health(o):
    """(words, "ok" | "caution" | "danger" | "", °C or None, hours powered on or None). Only what SMART really says."""
    words, level, temperature, hours = "", "", None, None
    ata, nvme = o.get(ATA), o.get(NVME)
    if ata and ata.get("SmartSupported") and ata.get("SmartUpdated"):
        bad = ata.get("SmartNumBadSectors", 0)
        if ata.get("SmartFailing"):
            words, level = "At risk: the drive says it is failing. Back up your files now.", "danger"
        elif bad > 0:
            words, level = f"Caution: {bad} bad sector{'s' * (bad != 1)}", "caution"
        else:
            words, level = "Healthy", "ok"
        kelvin = ata.get("SmartTemperature", 0)
        temperature = kelvin - 273.15 if kelvin > 0 else None
        hours = ata.get("SmartPowerOnSeconds", 0) // 3600 or None
    elif nvme and nvme.get("SmartUpdated"):
        found = nvme.get("SmartCriticalWarning", [])
        if found:
            words, level = "At risk: " + ", ".join(WARNINGS.get(w, w) for w in found) + ". Back up your files.", "danger"
        else:
            words, level = "Healthy", "ok"
        kelvin = nvme.get("SmartTemperature", 0)
        temperature = kelvin - 273.15 if kelvin > 0 else None
        hours = nvme.get("SmartPowerOnHours") or None
    return words, level, temperature, hours


def udisks_drives(objects, home=HOME):
    """(drives, volumes that lie on no drive, such as logical volumes and disk images)."""
    drives_ = [Drive(objects, p, home) for p, o in objects.items() if DRIVE in o]
    drives_.sort(key=lambda d: (not d.system, d.removable, d.device, d.path))
    others = []
    for path, o in objects.items():
        block = o.get(BLOCK, {})
        if not block or block.get("Drive", "/") != "/" or block.get("CryptoBackingDevice", "/") != "/" or FILESYSTEM not in o:
            continue
        v = Volume(objects, path, home)
        if v.device.startswith("/dev/zram"):
            continue
        if LOOP in o:       # snaps keep one each; only images the user opened are worth showing
            backing = plain(o[LOOP].get("BackingFile"))
            if backing.startswith(("/var/lib/snapd", "/var/lib/flatpak")) or not any(m.startswith(("/media/", "/run/media/", "/mnt/")) for m in v.mounts):
                continue
        others.append(v)
    return drives_, sorted(others, key=lambda v: v.device)


def free_space(mounts):
    """{mount point: (total, free)}; slow disks must not hold the window."""
    out = {}
    for m in mounts:
        try:
            total, _, free = space(m)
            out[m] = (total, free)
        except OSError:
            pass
    return out
