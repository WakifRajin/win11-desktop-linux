"""System Update."""
import time

from PyQt5.QtCore import QFileSystemWatcher
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import system, updates
from ..controls import Bar, InfoBar, Label, Page, Switch
from ..icons import art
from ..manager import M
from ..ourselves import update as ours
from ..updates import U
from ..widgets import PushButton
from .personalization import Panel


class Update(Page):
    def build(self):
        head = self.add(Panel())
        lay = QHBoxLayout(head)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(18)
        self.pic = Label("")
        lay.addWidget(self.only_wide(self.pic, 560))
        words = QVBoxLayout()
        words.setSpacing(3)
        self.title, self.line, self.bar = Label("", 20, weight=QFont.DemiBold), Label("", 12, "text2"), Bar(None, 3)
        for w in (self.title, self.line, self.bar):
            words.addWidget(w)
        lay.addLayout(words, 1)
        self.go = PushButton("Check for updates", True)
        self.go.clicked.connect(self.main)
        lay.addWidget(self.go)
        self.trouble = self.add(InfoBar())
        restart = PushButton("Restart now", True)
        restart.clicked.connect(self.restart)
        self.again = self.add(InfoBar("Your device needs a restart to finish installing updates.", "caution", restart))
        self.card = self.expander("update", "Updates available", "", open_=True)
        if ours:
            self.section("Windows 11 Desktop")
            self.mine = self.row("windows", f"Windows 11 Desktop {ours.version()}", "", self._button("Check for updates", self.open_ours))
            tell = Switch()
            tell.setChecked(ours.automatic())
            tell.clicked.connect(lambda on: ours.save(automatic=on))
            self.row("bell", "Tell me about new versions", "Looks on GitHub once a day and shows a notification", tell)
            # Its own window may find or install one meanwhile.
            self.watch = QFileSystemWatcher([str(ours.NOTES.parent)] if ours.NOTES.parent.is_dir() else [], self)
            self.watch.directoryChanged.connect(lambda _: self.sync_ours())
        self.section("More options")
        self.look = self.row("search", "Check again", "Fetch the lists of updates from the internet", self._button("Check for updates", lambda: U.look(True)))
        self.link("history", "Update history", "What was installed, updated and removed", "update-history")
        if system.has("software-properties-gtk"):
            self.link("sliders", "Advanced options", "Automatic updates, how often to check, sources", lambda: system.start(["software-properties-gtk", "--open-tab=2"]))
        self.note("Updates come from the makers of your Linux system. They are installed by its own updater, which asks for your password.")
        U.changed.connect(self.sync)
        self.sync()

    def _button(self, text, fn):
        b = PushButton(text)
        b.clicked.connect(lambda: fn())
        return b

    def open_ours(self):
        system.start(ours.window_command())

    def sync_ours(self):
        new, looked = ours.offered(), ours.load().get("looked")
        self.mine.set_title(f"Windows 11 Desktop {ours.version()}")
        self.mine.set_text(f"Version {new['version']} is available" if new else "Last checked: " + updates.ago(looked))
        self.mine.controls[0].setText("Update" if new else "Check for updates")
        self.mine.controls[0].accent = bool(new)
        self.mine.controls[0].updateGeometry()

    def opened(self):
        if not U.known:
            U.look()
        self.sync()

    def main(self):
        if U.list and U.known or not U.can_look():
            self.install()
        else:
            U.look(True)

    def install(self):
        """The system's own updater does it, with its password window and its safety checks."""
        apt, snaps = [u for u in U.list if u.source == "System"], [u for u in U.list if u.source == "Snap"]
        if apt or not snaps:
            for command in M.updaters:
                if system.has(command[0]):
                    system.start(command)
                    return
            self.win.tell("System Update", "No updater was found. " + (f"Install the updates in a terminal with: {M.upgrade}" if M.upgrade else "Install the updates as your system describes it."))
            return
        self.go.setEnabled(False)
        self.line.setText("Installing updates of Snap apps")
        system.run(["snap", "refresh"], lambda _, e: (self.win.complain(e, "The Snap apps were not updated."), U.look()), write=True)

    def restart(self):
        system.start(["gnome-session-quit", "--reboot"])       # asks first, with a countdown

    def sync(self):
        self.pic.setPixmap(art("update", 56, self.devicePixelRatioF()))
        if ours:
            self.sync_ours()
        n = len(U.list)
        self.bar.setVisible(U.busy)
        self.go.setEnabled(not U.busy)
        self.go.setText("Download & install" if n and U.known and not U.busy else "Check for updates" if U.can_look() else "Open updater")
        self.go.updateGeometry()
        self.look.setVisible(bool(n) and not U.busy)
        self.title.setText("Checking for updates..." if U.busy else f"{n} update{'s' * (n != 1)} available" if n else "You're up to date" if U.known and U.can_look() else "System Update")
        self.line.setText("" if U.busy else "Last checked: " + updates.ago(U.stamp()) if U.can_look() else "This system has an updater of its own")
        self.line.setVisible(not U.busy)
        self.trouble.say(U.error, "caution")
        self.again.setVisible(U.restart_needed())
        self.card.setVisible(bool(n) and not U.busy)
        safe = sum(u.security for u in U.list)
        self.card.set_title("Updates available")
        self.card.set_text(", ".join(x for x in (f"{safe} security update{'s' * (safe != 1)}" if safe else "", f"{n - safe} other" if safe and n > safe else "") if x))
        seen = [(u.name, u.new) for u in U.list]
        if seen != getattr(self, "seen", None):
            self.seen = seen
            self.card.clear()
            for u in U.list[:60]:
                r = self.card.row(u.name, (f"{u.old} to {u.new}" if u.old else u.new) + ("  |  Security" if u.security else "  |  Snap" if u.source == "Snap" else ""))
                r.setMinimumHeight(50)
            if n > 60:
                self.card.row(f"and {n - 60} more")


class History(Page):
    def build(self):
        self.wait = self.row("history", "Reading the history", "")
        self.filled = False

    def opened(self):
        system.work(updates.history, self._have)

    def _have(self, found, error):
        self.wait.set_title("No history" if error or not found else "")
        self.wait.setVisible(bool(error or not found))
        if self.filled or error:
            return
        self.filled, month, last = True, None, self.col.takeAt(self.col.count() - 1)
        for when, word, names in found[:60]:
            m = time.strftime("%B %Y", time.localtime(when))
            if m != month:
                month = m
                self.section(m)
            title = f"{word} {names[0][0]}" if len(names) == 1 else f"{word} {len(names)} packages"
            e = self.expander({"Updated": "update", "Installed": "download"}.get(word, "delete"), title, updates.ago(when))
            text = Label("\n".join(f"{n}  {v}" for n, v in names[:80]) + (f"\nand {len(names) - 80} more" if len(names) > 80 else ""), 12, "text2", wrap=True)
            text.setContentsMargins(52, 10, 16, 12)
            e.lines.addWidget(text)
            e._fit()
        self.col.addItem(last)
