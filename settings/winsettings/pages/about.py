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
        self.serial = None
        self.section("Related settings")
        self.link("drive", "Storage", "What uses the space on your drives", "storage")
        self.link("shield", "Device security", "Secure boot, security processor, data encryption", "device-security")
        self.link("remote", "Remote Desktop", "Connect to this PC from another device", "remote-desktop")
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
            bits = platform.architecture()[0].replace("bit", "-bit")
            drives = machine.drives()
            storage = "\n".join(f"{machine.size_text(n)} {name}".strip() for name, n in drives)
            device = [("Device name", machine.host()), ("Processor", machine.processor_line()), ("Installed RAM", f"{size:.0f} GB ({usable:.1f} GB usable)"),
                      ("Graphics card", "\n".join(machine.graphics()) or "Not found"),
                      ("Storage", (storage + "\n" if storage else "") + f"{machine.size_text(free)} free of {machine.size_text(total)} on the system drive"),
                      ("Device model", machine.model() or "Not known")]
            device += [(k, v) for k, v in (("Serial number", machine.dmi("product_serial")), ("BIOS version", machine.firmware())) if v]
            device += [("System type", f"{bits} operating system, {platform.machine()} processor")]
            when = machine.installed_on()
            os_ = [("Edition", machine.os_name())]
            if machine.os_version():
                os_.append(("Version", machine.os_version()))
            os_ += [("Installed on", time.strftime("%B %-d, %Y", time.localtime(when)) if when else "Not known"), ("Kernel version", platform.release()),
                    ("Desktop", desktop()), ("Window system", {"x11": "X11", "wayland": "Wayland"}.get(os.environ.get("XDG_SESSION_TYPE", ""), "Not known")),
                    ("Firmware type", "UEFI" if os.path.isdir("/sys/firmware/efi") else "BIOS (legacy)")]
            virtual = output(["systemd-detect-virt"]).strip() if system.has("systemd-detect-virt") else ""
            if virtual:
                os_.append(("Virtualization", "None: runs on the hardware itself" if virtual == "none" else f"Runs in a virtual machine or container ({virtual})"))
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
        self.serial_row()

    def serial_row(self):
        """Most PCs let only an administrator read the serial number, so it is fetched when asked for."""
        if any(k == "Serial number" for k, _ in self.facts["device"]) or not os.path.exists("/sys/class/dmi/id/product_serial"):
            return
        show = PushButton("Show")
        show.clicked.connect(self.read_serial)
        self.spec.row("Serial number", "Only an administrator can read it", show).setMinimumHeight(44)

    def read_serial(self):
        def done(text, error):
            self.win.complain(error, "The serial number could not be read.")
            if error:
                return
            number = (text or "").strip()
            self.facts["device"].append(("Serial number", number if number.casefold() not in machine.JUNK else "The maker did not set one"))
            self._show((self.facts["device"], self.facts["os"]), None)
        system.as_admin(["cat", "/sys/class/dmi/id/product_serial"], done)


def desktop():
    return output(["gnome-shell", "--version"]).strip().replace("Shell ", "") or "Not known"
