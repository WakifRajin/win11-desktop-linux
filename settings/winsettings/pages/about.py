"""System > About."""
import os
import platform
import time

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication

from .. import disk, machine, system
from ..common import DeviceHeader, rename_pc
from ..controls import Label, Page
from ..packages import output
from ..widgets import PushButton


class About(Page):
    def build(self):
        self.add(DeviceHeader(self))
        rename = PushButton("Rename this PC")
        rename.clicked.connect(lambda: rename_pc(self.win, self.load))
        self.name = self.row("display", machine.host(), "Device name", rename)
        self.spec = self.expander("info", "Device specifications", "", self.copy("device"), open_=True)
        self.os = self.expander("windows", "System specifications", "", self.copy("os"), open_=True)
        self.section("Related settings")
        self.link("drive", "Storage", "What uses the space on your drives", "storage")
        self.link("update", "System Update", "Check for updates", "update")
        if system.has("software-properties-gtk"):
            self.link("chip", "Additional drivers", "Drivers for graphics cards and other hardware", lambda: system.start(["software-properties-gtk", "--open-tab=4"]))
        if system.has("gnome-control-center"):
            self.link("gear", "GNOME Settings", "Every other setting of the desktop below", lambda: system.gnome_panel())
        self.facts = {"device": [], "os": []}
        self.load()

    def copy(self, which):
        b = PushButton("Copy")

        def go():
            QApplication.clipboard().setText("\n".join(f"{k}\t{v}" for k, v in self.facts[which]))
            b.setText("Copied")
            QTimer.singleShot(1500, lambda: b.setText("Copy"))
        b.clicked.connect(go)
        return b

    def load(self):
        self.name.set_title(machine.host())

        def read():
            size, usable = machine.memory()
            total, _, free = disk.space("/")
            device = [("Device name", machine.host()), ("Processor", machine.processor()), ("Installed RAM", f"{size:.0f} GB ({usable:.1f} GB usable)"),
                      ("Graphics card", "\n".join(machine.graphics()) or "Not found"), ("Storage", f"{machine.size_text(free)} free of {machine.size_text(total)}"),
                      ("Device model", machine.model() or "Not known"), ("System type", f"{platform.architecture()[0].replace('bit', '-bit')} operating system, {platform.machine()} processor")]
            when = machine.installed_on()
            os_ = [("Edition", machine.os_name()), ("Kernel version", platform.release()), ("Installed on", time.strftime("%B %-d, %Y", time.localtime(when)) if when else "Not known"),
                   ("Desktop", desktop()), ("Window system", {"x11": "X11", "wayland": "Wayland"}.get(os.environ.get("XDG_SESSION_TYPE", ""), "Not known"))]
            return device, os_
        system.work(read, self._show)

    def _show(self, value, error):
        if error:
            return
        self.facts["device"], self.facts["os"] = value
        for card, key in ((self.spec, "device"), (self.os, "os")):
            card.clear()
            for k, v in self.facts[key]:
                r = card.row(k)
                lab = Label(v, 14, "text2", wrap=True)
                r.lay.addWidget(lab, 2)
                r.setMinimumHeight(44)


def desktop():
    return output(["gnome-shell", "--version"]).strip().replace("Shell ", "") or "Not known"
