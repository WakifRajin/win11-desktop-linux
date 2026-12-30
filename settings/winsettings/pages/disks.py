"""Storage > Disks & volumes: every drive with its health and partitions, through UDisks2."""
from gi.repository import GLib

from .. import disk, system
from ..controls import Bar, Expander, InfoBar, Page, Row
from ..forms import Facts, Form
from ..machine import size_text
from ..widgets import PushButton

NOTHING = GLib.Variant("(a{sv})", ({},))


def button(text, fn, accent=False):
    b = PushButton(text, accent)
    b.clicked.connect(lambda: fn())
    return b


def volume_text(v, free):
    """The second line of a partition."""
    inner = v.mounted
    kind = disk.NAMES.get(v.kind, v.kind.upper()) if v.kind else "No file system"
    if v.encrypted:
        kind = "Encrypted" + (f", {disk.NAMES.get(inner.kind, inner.kind)}" if v.inside and inner.kind else " and locked" if not v.inside else "")
    parts = [kind, size_text(v.size)]
    if inner.mounts:
        where = inner.mounts[0]
        if where in free:
            parts.append(f"{size_text(free[where][1])} free")
        parts.append(f"Mounted at {where}")
    elif inner.swapping:
        parts.append("In use as swap")
    elif inner.has_fs:
        parts.append("Not mounted")
    if v.read_only:
        parts.append("Read only")
    return " · ".join(parts)


class Disks(Page):
    def build(self):
        self.tree = system.Tree(system.SYSTEM, disk.UDISKS, "/org/freedesktop/UDisks2", self)
        self.info = self.add(InfoBar())
        self.lines = []
        self.cards, self.free, self.shown, self.busy, self.trim, self.wear = {}, {}, None, set(), "", {}
        self.at = self.col.count()
        self.section("More")
        if system.has("gnome-disks"):
            self.link("drive", "Create, format and resize partitions", "This is done in the Disks app", lambda: system.start(["gnome-disks"]))
        else:
            self.row("drive", "Create, format and resize partitions", "Install GNOME Disks (gnome-disk-utility) to do this")
        self.tree.changed.connect(self.sync)

    def opened(self):
        self.shown = None
        self.tree.start() if not self.tree.watching else self.tree.refresh()

        def timer(text, error):
            self.trim = text.strip()
            self.shown = None
            self.tree.ready and self.sync()
        if system.has("systemctl"):
            system.run(["systemctl", "is-enabled", "fstrim.timer"], timer)

    def model(self):
        return disk.udisks_drives(self.tree.objects)

    def sync(self):
        drives, others = self.model()
        self.info.say("" if drives or others or not self.tree.ready else "Drive information is not available. It comes from the UDisks service (package udisks2).", "caution")
        mounts = [m for v in [x for d in drives for x in d.volumes] + others for m in v.mounted.mounts[:1]]
        for d in drives:
            if d.nvme and d.path not in self.wear:
                self.read_wear(d.path)

        def got(found, error):
            self.free = found or {}
            self.show_all(drives, others)
        system.work(lambda: disk.free_space(mounts), got)

    def read_wear(self, path):
        """How much of an SSD's life is used up."""
        self.wear[path] = None

        def got(value, error):
            if value and "percent_used" in value[0]:
                self.wear[path] = value[0]["percent_used"]
                self.shown = None
                self.sync()
        system.call(system.SYSTEM, disk.UDISKS, path, disk.NVME, "SmartGetAttributes", NOTHING, got)

    def show_all(self, drives, others):
        state = repr(([(vars(d) | {"volumes": [self.state_of(v) for v in d.volumes]}) for d in drives], [self.state_of(v) for v in others],
                      {m: size_text(f[1]) for m, f in self.free.items()}, sorted(self.busy), self.trim, self.wear))
        if state == self.shown:
            return              # temperatures and counters change often; only rebuild for what can be seen
        self.shown = state
        opened = {key: card.is_open for key, card in self.cards.items()}
        for w in self.lines:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.lines, self.cards = [], {}
        for d in drives:
            self.drive_card(d, opened.get(d.path, d.removable or len(drives) == 1 or d.system))
        if others:
            card = self.cards["others"] = Expander("drive", "Other volumes", "Logical volumes, RAID and opened disk images", None, opened.get("others", True))
            for v in others:
                self.volume_row(card, v)
            self.place(card)

    @staticmethod
    def state_of(v):
        return (v.path, v.title, v.kind, v.size, v.mounts, v.swapping, v.system, v.inside and Disks.state_of(v.inside))

    def place(self, widget):
        self.col.insertWidget(self.at + len(self.lines), widget)
        self.lines.append(widget)

    def drive_card(self, d, open_):
        head = [d.type_name, size_text(d.size) if d.media else "No disc or card inside"]
        if d.health:
            head.append("Healthy" if d.level == "ok" else d.health.split(":")[0])
        if d.temperature is not None:
            head.append(f"{d.temperature:.0f} °C")
        control = None
        if d.removable and not d.system and d.media and (d.can_eject or d.can_power_off or any(v.mounted.mounts for v in d.volumes)):
            control = button("Eject", lambda: self.eject(d.path))
            control.setEnabled(d.path not in self.busy)
        card = self.cards[d.path] = Expander("drive", d.model, " · ".join(head), control, open_)
        if d.level in ("caution", "danger"):
            card.add(Row("warning", "Drive health", d.health))
        for v in d.volumes:
            self.volume_row(card, v)
        if d.media and not d.volumes:
            card.row("No partitions", "This drive is empty or has not been set up.")
        if self.trim and d.type_name == "SSD":
            card.row("Optimize (TRIM)", "Runs by itself every week" if self.trim == "enabled" else "The weekly clean-up of this system (fstrim.timer) is turned off")
        facts = Facts()
        wear = self.wear.get(d.path)
        pairs = [("Model", d.model), ("Serial number", d.serial), ("Type", d.type_name), ("Connection", "NVMe" if d.nvme else {"usb": "USB", "sdio": "SD", "": ""}.get(d.bus, d.bus)),
                 ("Capacity", size_text(d.size) if d.size else ""), ("Device", d.device), ("Firmware", d.firmware), ("Health", d.health or "The drive does not report it"),
                 ("Temperature", f"{d.temperature:.0f} °C" if d.temperature is not None else ""), ("Life used", f"{wear}% of what it is rated for" if wear is not None else ""),
                 ("Powered on for", f"{d.hours:,} hours" if d.hours else "")]
        facts.set_pairs([(k, v) for k, v in pairs if v])
        card.add(facts)
        self.place(card)

    def volume_row(self, card, v):
        inner = v.mounted
        controls = []
        if inner.mounts:
            controls.append(button("Open", lambda: system.open_path(inner.mounts[0])))
        if not v.hidden:
            if v.can_unlock and not v.inside:
                controls.append(button("Unlock", lambda: self.unlock(v.path), True))
            elif inner.has_fs and not inner.mounts and not inner.swapping:
                controls.append(button("Mount", lambda: self.mount(inner.path)))
            elif inner.mounts and not v.system:
                controls.append(button("Unmount", lambda: self.unmount(inner.path)))
            if v.inside and v.can_unlock and not v.system:
                controls.append(button("Lock", lambda: self.lock(v.path)))
            if inner.label_limit():
                controls.append(button("Rename", lambda: self.rename(inner.path)))
        for c in controls:
            c.setEnabled(v.path not in self.busy and inner.path not in self.busy)
        title = v.title if v.title != v.device.rsplit("/", 1)[-1] else v.device
        used = None
        if inner.mounts and inner.mounts[0] in self.free:
            total, free = self.free[inner.mounts[0]]
            used = Bar((total - free) / total if total else 0, 4, "danger" if total and free < total * .05 else "accent", width=80)
        r = Row("lock" if v.encrypted else "drive", title, volume_text(v, self.free) + (" · Part of the system" if v.system else ""),
                ([used] if used else []) + controls)
        r.volume = v
        card.add(r)

    # -- doing things
    def done(self, path, what):
        def answer(_, error):
            self.busy.discard(path)
            if error:
                self.win.complain(error, what)
            self.shown = None
            self.tree.refresh()
        return answer

    def act(self, path, iface, method, args, what):
        self.busy.add(path)
        self.tree.method(path, iface, method, args, self.done(path, what), timeout=120000)

    def mount(self, path):
        self.act(path, disk.FILESYSTEM, "Mount", NOTHING, "The volume could not be mounted.")

    def unmount(self, path):
        self.act(path, disk.FILESYSTEM, "Unmount", NOTHING, "The volume could not be unmounted. Close the files and programs that use it.")

    def find(self, path):
        drives, others = self.model()
        return next((v for v in [x for d in drives for x in d.volumes] + others if path in (v.path, v.mounted.path)), None)

    def unlock(self, path):
        v = self.find(path)
        if not v:
            return
        f = Form(self.win, f"Unlock “{v.title}”", "Unlock", "Enter the password of this encrypted volume.", check=lambda x: "" if x["password"] else "Enter the password.")
        f.field("password", "Password", secret=True)
        values = f.run()
        if values:
            self.act(path, disk.ENCRYPTED, "Unlock", GLib.Variant("(sa{sv})", (values["password"], {})), "The volume could not be unlocked. Check the password.")

    def rename(self, path):
        v = self.find(path)
        v = v and v.mounted
        if not v or not v.label_limit():
            return
        limit = v.label_limit()
        f = Form(self.win, "Rename volume", "Rename", check=lambda x: f"At most {limit} characters." if len(x["name"].encode()) > limit else "")
        f.field("name", "Name", v.label)
        values = f.run()
        if values and values["name"] != v.label:
            self.act(v.path, disk.FILESYSTEM, "SetLabel", GLib.Variant("(sa{sv})", (values["name"], {})), "The name could not be changed.")

    def chain(self, key, steps, what):
        """One call after the other; the first failure stops."""
        self.busy.add(key)

        def step(_=None, error=None):
            if error:
                self.done(key, what)(None, error)
            elif steps:
                path, iface, method = steps.pop(0)
                self.tree.method(path, iface, method, NOTHING, step, timeout=120000)
            else:
                self.done(key, what)(None, None)
        step()

    @staticmethod
    def closing(v):
        """The steps that let go of a volume."""
        steps = [(v.mounted.path, disk.FILESYSTEM, "Unmount")] if v.mounted.mounts else []
        return steps + ([(v.path, disk.ENCRYPTED, "Lock")] if v.inside and v.can_unlock else [])

    def lock(self, path):
        v = self.find(path)
        if v and not v.system:
            self.chain(path, self.closing(v), "The volume could not be locked. Close the files and programs that use it.")

    def eject(self, path):
        d = next((d for d in self.model()[0] if d.path == path), None)
        if not d or d.system:
            return
        steps = [s for v in d.volumes for s in self.closing(v)]
        if d.can_eject:
            steps.append((d.path, disk.DRIVE, "Eject"))
        if d.can_power_off:
            steps.append((d.path, disk.DRIVE, "PowerOff"))
        self.chain(path, steps, "The drive could not be ejected. Close the files and programs that use it.")
