"""Privacy & security > Device security."""
from gi.repository import GLib

from .. import secinfo, system
from ..controls import Page
from ..system import PRIVACY, G
from ..widgets import PushButton

BOLT = (system.SYSTEM, "org.freedesktop.bolt")
BOLT_PATH, BOLT_IFACE, BOLT_DEVICE = "/org/freedesktop/bolt", "org.freedesktop.bolt1.Manager", "org.freedesktop.bolt1.Device"


class Security(Page):
    def build(self):
        self.note("What this PC reports about its protection. This is not a virus scanner.")
        self.section("Secure boot")
        boot = secinfo.secure_boot()
        self.row("lock", "Secure boot",
                 "Not available: this PC starts in legacy BIOS mode" if not secinfo.uefi() else "The state could not be read" if boot is None else
                 "On. Only signed system software can start this PC." if boot else "Off. It can be turned on in the firmware (BIOS) setup of this PC.")
        self.section("Security processor")
        version = secinfo.tpm()
        self.row("chip", "Trusted Platform Module (TPM)", "No security processor was found" if version is None else f"Present, version {version}" if version else "Present")

        self.section("Data encryption")
        self.disk = self.row("drive", "Device encryption", "Looking")

        self.section("Core isolation")
        mode = secinfo.lockdown()
        if mode:
            self.row("shield", "Kernel lockdown", {"none": "Off", "integrity": "On: the running system kernel cannot be changed", "confidentiality":
                     "On: the system kernel cannot be changed or read out"}.get(mode, mode))
        self.row("shield", "Memory access protection", "On: the processor’s IOMMU keeps devices out of memory that is not theirs" if secinfo.iommu() else
                 "Off or not available. Look for “VT-d” or “IOMMU” in the firmware setup.")
        found = secinfo.weaknesses()
        if found:
            bad = secinfo.open_weaknesses(found)
            card = self.expander("chip", "Processor weaknesses", f"Not protected against: {', '.join(bad)}. Install updates." if bad else
                                 f"{len(found)} known weaknesses checked; the system protects against those that apply")
            for name, text in found:
                card.row(name[:1].upper() + name[1:], text)

        self.section("Firmware protection")
        self.firmware = self.expander("shield", "Firmware security level", "Asking the firmware updater")
        self.asked = False

        if system.tool("usbguard") or "usbguard" in system.fakes:
            p = G(PRIVACY)
            if p.has("usb-protection"):
                self.section("USB protection")
                card = self.expander("plug", "Block new USB devices", "Devices that are plugged in while nobody is looking are not used", self.switch_for(p, "usb-protection"))
                self.choice("", "When", "", p, "usb-protection-level", [("lockscreen", "While the screen is locked"), ("always", "Always")], into=card)

        self.thunder = []
        self.thunder_title = self.section("Thunderbolt")
        self.thunder_card = self.expander("plug", "Thunderbolt and USB4 devices", "Devices must be allowed before they work", open_=True)
        self.thunder_title.hide()
        self.thunder_card.hide()

    def opened(self):
        def disks(text, error):
            found = secinfo.encrypted(text)
            if found is None:
                self.disk.set_text("It could not be told whether the drive is encrypted")
                return
            system_, home = found
            self.disk.set_text("On: the system drive is encrypted" if system_ else "The system drive is not encrypted; the drive with your files is" if home else
                               "Off: whoever has this PC’s drive can read the files on it. Encryption is chosen when the system is installed.")
        system.run(["lsblk", "-J", "-o", "NAME,TYPE,MOUNTPOINT"], disks)
        if not self.asked:
            self.asked = True
            system.call(system.SYSTEM, *secinfo.FWUPD, "GetHostSecurityAttrs", None, self.show_firmware, timeout=60000)
        self.load_thunderbolt()

    def show_firmware(self, value, error):
        found = secinfo.checks(value[0]) if value else []
        if not found:
            self.asked = False
            self.firmware.set_text("Not available. It needs the firmware update service “fwupd”.")
            return
        passed = sum(ok for _, ok, _ in found)
        summary = f"{passed} of {len(found)} checks passed"
        self.firmware.set_text(summary)
        self.firmware.clear()
        for name, ok, text in found:
            self.firmware.row(name, ("Passed. " if ok else "Not passed. ") + text)

        def got(v, error):
            level = secinfo.level(v[0]) if v else None
            if level:
                number, runtime = level
                self.firmware.set_text(f"Level {number} of 4 (HSI) · {summary}" + (" · something in the running system lowers the protection" if runtime else ""))
        system.call(system.SYSTEM, secinfo.FWUPD[0], secinfo.FWUPD[1], "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (secinfo.FWUPD[2], "HostSecurityId")), got)

    # ----------------------------------------------------------------------- Thunderbolt
    def load_thunderbolt(self):
        def listed(value, error):
            paths = list(value[0]) if value else []
            found = {}
            self.thunder_title.setVisible(bool(paths))
            self.thunder_card.setVisible(bool(paths))
            for path in paths:
                system.get_all(*BOLT, path, BOLT_DEVICE, lambda v, e, path=path: (found.__setitem__(path, v), len(found) == len(paths) and self.show_thunderbolt(
                    [found[p] for p in paths])))
        system.call(*BOLT, BOLT_PATH, BOLT_IFACE, "ListDevices", None, listed)

    def show_thunderbolt(self, devices):
        devices = [d for d in devices if d.get("Type") != "host"]
        self.thunder_card.clear()
        if not devices:
            self.thunder_card.row("No Thunderbolt device has been connected")
        for d in devices:
            status, stored = d.get("Status", ""), d.get("Stored", False)
            words = {"disconnected": "Not connected", "connected": "Connected, not allowed yet", "authorized": "Allowed", "connecting": "Connecting",
                     "authorizing": "Being allowed", "auth-error": "Could not be allowed"}.get(status, status)
            buttons = []
            if status in ("connected", "auth-error"):
                allow = PushButton("Always allow")
                allow.clicked.connect(lambda _=False, uid=d.get("Uid", ""): self.bolt("EnrollDevice", GLib.Variant("(sss)", (uid, "auto", ""))))
                buttons.append(allow)
            if stored:
                forget = PushButton("Forget")
                forget.clicked.connect(lambda _=False, uid=d.get("Uid", ""): self.bolt("ForgetDevice", GLib.Variant("(s)", (uid,))))
                buttons.append(forget)
            self.thunder_card.row(f"{d.get('Vendor', '')} {d.get('Name', '')}".strip() or "Device", words, buttons)

    def bolt(self, method, args):
        def done(_, error):
            self.win.complain(error, "The device was not changed.")
            self.load_thunderbolt()
        system.call(*BOLT, BOLT_PATH, BOLT_IFACE, method, args, done, write=True, timeout=120000)
