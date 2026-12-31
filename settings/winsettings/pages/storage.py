"""System > Storage, with its temporary files."""
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import disk, system
from ..controls import Bar, InfoBar, Label, Page, Row, Segments
from ..machine import size_text
from ..manager import M
from ..system import PRIVACY, G
from ..widgets import Check, PushButton
from ..common import Panel

COLOURS = {"apps": "#0F8BDE", "system": "#6C7A89", "documents": "#E8A33D", "pictures": "#C94F9B", "music": "#E0594B", "videos": "#8661C5",
           "downloads": "#2FA36B", "desktop": "#3AA6B9", "temp": "#B0B7BF", "other": "#8D99A6"}
OPENS = {"documents": "DOCUMENTS", "pictures": "PICTURES", "music": "MUSIC", "videos": "VIDEOS", "downloads": "DOWNLOAD", "desktop": "DESKTOP"}


def size_label():
    """As wide for one size as for another, so that the bars after them start in one line."""
    label = Label("", 12, "text2")
    label.setFixedWidth(64)
    label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    return label


class Storage(Page):
    def build(self):
        self.sizes, self.fresh = {}, False
        top = self.add(Panel())
        lay = QVBoxLayout(top)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(8)
        self.name = Label("", 14, weight=QFont.DemiBold)
        self.line = Label("", 12, "text2")
        self.bar = Segments()
        line = QHBoxLayout()
        line.addWidget(self.name, 1)
        line.addWidget(self.line)
        lay.addLayout(line)
        lay.addWidget(self.bar)
        self.rows = {}
        for key, icon, title, text, _ in disk.CATEGORIES:
            r = Row(icon, title, text, link="page" if key in ("apps", "temp") else "out" if key in OPENS else "")
            r.base = text
            r.size = size_label()
            r.meter = Bar(None, 4, width=150)
            r.put(r.size)
            r.put(r.meter)
            if key == "apps":
                r.clicked.connect(lambda: self.win.go("installed-apps"))
            elif key == "temp":
                r.clicked.connect(lambda: self.win.go("temporary-files"))
            elif key in OPENS:
                r.clicked.connect(lambda k=key: system.open_path(disk.user_folder(OPENS[k]) or disk.HOME))
            self.rows[key] = self.add(r)
        self.other = self.row("folder", "Other", "Other files in your home folder, hidden settings of apps, and files of other users")
        self.other.size = size_label()
        self.other.meter = Bar(None, 4, width=150)
        self.other.put(self.other.size)
        self.other.put(self.other.meter)
        for r in [*self.rows.values(), self.other]:       # all the bars below each other, with an arrow or without
            m = r.lay.contentsMargins()
            r.lay.setContentsMargins(m.left(), m.top(), 42, m.bottom())
        self.section("Storage management")
        p = G(PRIVACY)
        tidy = self.expander("sparkle", "Clean up automatically", "Deletes old trash and temporary files, as Storage Sense does on Windows")
        self.switch("", "Delete temporary files automatically", "", p, "remove-old-temp-files", into=tidy)
        self.switch("", "Empty the trash automatically", "", p, "remove-old-trash-files", into=tidy)
        self.choice("", "Delete files that are older than", "", p, "old-files-age", [(1, "1 day"), (7, "7 days"), (14, "14 days"), (30, "30 days"), (60, "60 days")], into=tidy)
        self.link("delete", "Temporary files", "Choose what to delete now", "temporary-files")
        self.previews_and_warning()
        self.link("drive", "Disks & volumes", "Drives, their health and partitions", "disks")
        if system.has("baobab"):
            self.link("search", "Find large folders", "Open Disk Usage Analyzer", lambda: system.start(["baobab"]))
        self.more = self.expander("drive", "Storage used on other drives", "")
        self.more.hide()        # until there is one, rather than appearing and going away

    def previews_and_warning(self):
        t, h = G("org.gnome.desktop.thumbnail-cache"), G("org.gnome.settings-daemon.plugins.housekeeping")
        if t:
            kept = self.expander("picture", "File previews", "Small pictures of your files, kept so that folders open faster")
            self.switch("", "Make previews", "Off: files show the icon of their kind", G("org.gnome.desktop.thumbnailers"), "disable-all", on=False, off=True, into=kept)
            self.choice("", "Delete previews that are older than", "", t, "maximum-age", [(30, "30 days"), (90, "90 days"), (180, "180 days"), (365, "1 year"), (-1, "Never")], into=kept)
            self.choice("", "Space for previews", "", t, "maximum-size", [(128, "128 MB"), (256, "256 MB"), (512, "512 MB"), (1024, "1 GB"), (-1, "No limit")], into=kept)
        if h.has("free-percent-notify"):
            low = self.expander("warning", "Low space warning", "A notification when a drive is almost full")
            self.slider("", "Warn when less than this is free", "", h, "free-percent-notify", 0, 25, scale=100, label=lambda v: f"{v:.0f}%" if v else "Off", into=low)
            self.choice("", "But not while there is still more than", "", h, "free-size-gb-no-notify", [(1, "1 GB"), (2, "2 GB"), (5, "5 GB"), (10, "10 GB"), (20, "20 GB")], into=low)
            self.choice("", "Warn again after", "", h, "min-notify-period", [(10, "10 minutes"), (60, "1 hour"), (240, "4 hours"), (1440, "1 day")], into=low)

    def opened(self):
        self.drives()
        if not self.fresh:
            self.fresh = True
            self.left = [c[0] for c in disk.CATEGORIES]
            self._next()
            self._next()        # two at a time

    def drives(self):
        def got(found, error):
            if error or not found:
                return
            _, dev, kind, self.total, self.used, free = found[0]
            self.name.setText(f"This PC (/) - {size_text(self.total)}")
            self.line.setText(f"{size_text(self.used)} used, {size_text(free)} free")
            others = found[1:]
            self.more.setVisible(bool(others))
            self.more.set_text(f"{len(others)} more drive{'s' * (len(others) != 1)}")
            self.more.clear()
            for where, dev, kind, total, used, free in others:
                bar = Bar(used / total if total else 0, 4, "danger" if free < total * .05 else "accent", width=150)
                r = Row("drive", where.rsplit("/", 1)[-1] or where, f"{size_text(used)} used of {size_text(total)}, {dev}, {kind}", bar, link="out", inside=True)
                r.clicked.connect(lambda w=where: system.open_path(w))
                self.more.add(r)
            self.sync()
        system.work(disk.drives, got)

    def _next(self):
        if not self.left:
            return
        key = self.left.pop(0)

        def got(size, error):
            self.sizes[key] = size or 0
            self.sync()
            self._next()
        system.work(lambda: disk.measure(key), got)

    def sync(self):
        used = getattr(self, "used", 0) or sum(self.sizes.values()) or 1
        for key, r in self.rows.items():
            if key in self.sizes:
                r.size.setText(size_text(self.sizes[key]))
                r.meter.set_value(self.sizes[key] / used)
        done = len(self.sizes) == len(disk.CATEGORIES)
        rest = max(0, used - sum(self.sizes.values()))
        if done:
            self.other.size.setText(size_text(rest))
            self.other.meter.set_value(rest / used)
        total = getattr(self, "total", used)
        parts = [(self.sizes[k] / total, QColor(COLOURS[k])) for k in self.rows if k in self.sizes]
        self.bar.set_parts(parts + [(rest / total, QColor(COLOURS["other"]))])


class Temporary(Page):
    def build(self):
        self.note("These files can be deleted now. Choose what you no longer need.")
        self.info = self.add(InfoBar())
        top = self.add(Panel())
        lay = QHBoxLayout(top)
        lay.setContentsMargins(20, 14, 16, 14)
        self.sum = Label("Looking for files", 14, weight=QFont.DemiBold)
        lay.addWidget(self.sum, 1)
        self.go = PushButton("Remove files", True)
        self.go.clicked.connect(self.clean)
        self.again = PushButton("Refresh", glyph_name="refresh")
        self.again.clicked.connect(self.scan)
        lay.addWidget(self.again)
        lay.addWidget(self.go)
        self.lines, self.sizes = {}, {}
        for key, title, text, on, _ in disk.CLEAN:
            c = Check("")
            c.setFixedWidth(28)
            c.setChecked(on)
            r = self.row("", title, text)
            r.size = Label("", 12, "text2")
            r.put(r.size)
            r.lay.insertWidget(0, c)
            r.lay.setContentsMargins(16, 11, 16, 11)
            c.setAccessibleName(title)
            c.toggled.connect(self.sync)
            r.mouseReleaseEvent = lambda e, c=c: c.isEnabled() and c.toggle()
            r.check = c
            self.lines[key] = r

    def opened(self):
        self.info.say("")
        self.scan()

    def scan(self):
        self.sizes = {}
        self.sync()
        for key in self.lines:
            system.work(lambda k=key: disk.clean_size(k), lambda v, e, k=key: (self.sizes.__setitem__(k, v or 0), self.sync()))

    def chosen(self):
        return [k for k, r in self.lines.items() if r.check.isChecked() and self.sizes.get(k)]

    def sync(self):
        for k, r in self.lines.items():
            r.size.setText("Checking" if k not in self.sizes else size_text(self.sizes[k]) if self.sizes[k] else "Nothing to delete")
            r.check.setEnabled(bool(self.sizes.get(k)))
        ready = len(self.sizes) == len(self.lines)
        total = sum(self.sizes[k] for k in self.chosen())
        self.sum.setText(f"Total selected: {size_text(total)}" if ready else "Looking for files")
        self.go.setEnabled(ready and total > 0)
        self.again.setEnabled(ready)

    def clean(self):
        what = self.chosen()
        names = "\n".join(f"• {self.lines[k].a.text()} ({size_text(self.sizes[k])})" for k in what)
        keep = "\n\nOld downloads go to the trash. Everything else is deleted for good." if "downloads" in what else "\n\nThis cannot be undone."
        if not self.win.ask("Remove these files?", names + keep, yes="Remove files", danger=True):
            return
        self.go.setEnabled(False)
        self.again.setEnabled(False)
        self.sum.setText("Removing files")
        sizes = dict(self.sizes)
        before = sum(sizes[k] for k in what)
        todo, errors, skipped, current = list(what), [], [], [None]

        def step(*result):
            if len(result) > 1 and result[1] is not None:
                if str(result[1]):
                    errors.append(str(result[1]))
                else:           # the password window was cancelled
                    skipped.append(current[0])
            if not todo:
                removed = before - sum(sizes[k] for k in skipped)
                said = [f"Some files could not be removed: {errors[0]}"] if errors else [f"{size_text(removed)} of temporary files were removed."] if len(skipped) < len(what) else []
                if skipped:
                    said.append(f"Skipped because the password was not given: {', '.join(self.lines[k].a.text() for k in skipped)}.")
                self.info.say(" ".join(said), "caution" if errors or skipped else "ok")
                self.scan()
                return
            key = current[0] = todo.pop(0)
            if key == "trash":
                system.run(["gio", "trash", "--empty"], step, write=True)
            elif key == "thumbnails":
                if system.DRY:
                    system.log.append(["remove", "thumbnails"])
                    step()
                else:
                    system.work(disk.clean_thumbnails, step)
            elif key == "packages":
                system.as_admin(M.clean, step)
            elif key == "crash":
                system.as_admin(["find", "/var/crash", "-xdev", "-type", "f", "-delete"], step)
            else:
                files = [p for p, _ in disk.old_downloads()]
                system.run(["gio", "trash", "--"] + files, step, write=True)
        # Downloads go to the trash; they must not vanish with it in the same go.
        todo.sort(key=lambda k: k == "downloads")
        step()
