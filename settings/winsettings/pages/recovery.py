"""System > Recovery: ways out of trouble that keep what is on the PC."""
import os

from gi.repository import GLib

from .. import restarts, system
from ..controls import Page
from ..widgets import PushButton

BOOT, MODULES = "/boot", "/usr/lib/modules"


class Recovery(Page):
    def build(self):
        self.link("shield", "Fix problems with a troubleshooter", "See what went wrong and restart what is stuck", "troubleshoot")
        self.link("update", "Fix problems using System Update", "Install the latest updates; many problems are fixed by them", "update")
        self.section("Recovery options")
        self.restart_rows = {}
        for kind, icon, title, text in (("firmware", "chip", "Restart into the firmware settings (UEFI)", "Advanced startup: change how this PC starts, or start from a USB drive"),
                                        ("menu", "power", "Restart into the boot menu", "Advanced startup: choose an earlier kernel or another system")):
            go = PushButton("Restart now")
            go.clicked.connect(lambda _=False, k=kind: self.restart(k))
            self.restart_rows[kind] = self.row(icon, title, text, go)
            self.restart_rows[kind].hide()
        self.neither = self.row("power", "Advanced startup", "This PC cannot be told from here to start into its firmware settings or boot menu. "
                                                             "Press the key shown on screen while it starts.")
        self.neither.hide()
        programs = restarts.restore_programs(system.has)
        for title, text, program in programs:
            self.button_row("history", title, text, "Open", lambda p=program: self.open(p))
        if not programs:
            self.row("history", "Restore points", "No program that can restore the system or your files is installed (such as Timeshift, snapper or Déjà Dup).")
        self.kernels = self.expander("chip", "Earlier versions of the system kernel", "")
        self.answers = {}

    def open(self, program):
        if not system.start([program]):
            self.win.tell("Recovery", "The program could not be opened.")

    def opened(self):
        for kind, (question, *_) in restarts.KINDS.items():
            system.call(system.SYSTEM, *restarts.LOGIN, question, None, lambda v, e, k=kind: self.answered(k, v))
        system.work(lambda: restarts.kernels(BOOT, MODULES), self.show_kernels)

    def answered(self, kind, value):
        self.answers[kind] = bool(value) and restarts.possible(value[0])
        self.restart_rows[kind].setVisible(self.answers[kind])
        self.neither.setVisible(len(self.answers) == len(restarts.KINDS) and not any(self.answers.values()))

    def show_kernels(self, found, error):
        found = found or []
        running = os.uname().release
        others = len([v for v in found if v != running])
        self.kernels.set_text("The installed versions cannot be listed" if not found else "No other version is installed" if not others else
                              ("One other version is" if others == 1 else f"{others} other versions are") + " installed. If the PC does not start well, pick one in the boot menu.")
        self.kernels.clear()
        for version in found:
            self.kernels.row(f"Linux {version}", "Running now" if version == running else "")
        if found and running not in found:
            self.kernels.row(f"Linux {running}", "Running now; it is no longer installed")

    # -- restarting
    def restart(self, kind):
        place = "the firmware settings" if kind == "firmware" else "the boot menu"
        if not self.win.ask("Restart now?", f"The PC restarts into {place}. Save your work first: open apps are closed.", yes="Restart now"):
            return
        _, method, signature, on, off = restarts.KINDS[kind]

        def ask_logind(name, variant, done):
            system.call(system.SYSTEM, *restarts.LOGIN, name, variant, done, write=True, timeout=120000)

        def rebooted(_, error):
            if error:           # or the next ordinary restart would go there
                ask_logind(method, GLib.Variant(signature, (off,)), None)
                self.win.complain(error, "The PC was not restarted.")

        def marked(_, error):
            if error:
                self.win.complain(error, "The PC was not restarted.")
            else:
                ask_logind("Reboot", GLib.Variant("(b)", (True,)), rebooted)
        ask_logind(method, GLib.Variant(signature, (on,)), marked)
