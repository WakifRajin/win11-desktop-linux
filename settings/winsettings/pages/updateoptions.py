"""System Update > Advanced options: only what this system's own update tools offer."""
import os

from gi.repository import GLib

from .. import autoupdate, secinfo, system
from ..controls import DropButton, Page, Switch
from ..manager import M
from ..widgets import PushButton

SOFTWARE = "org.gnome.software"
TIMES = (("now", "Right away"), *((f"{h:02d}:00", f"{h:02d}:00") for h in range(24)))
PAUSES = (("", "Not paused"), ("168h", "For 1 week"), ("672h", "For 4 weeks"), ("forever", "Until I resume"))


def button(text, fn):
    b = PushButton(text)
    b.clicked.connect(lambda: fn())
    return b


class Options(Page):
    def build(self):
        self.manager = M.name
        self.config, self.often = {}, None
        software = system.G(SOFTWARE)
        if self.manager == "apt":
            self.build_apt()
        elif self.manager == "dnf":
            self.section("Automatic updates")
            self.auto = Switch()
            self.auto.clicked.connect(self.set_timer)
            self.auto_row = self.row("update", "Install updates automatically", "Looking for dnf-automatic", self.auto)
            self.auto.setEnabled(False)
            self.timer = None
        elif self.manager == "pacman":
            self.note("This system is updated by hand: run “sudo pacman -Syu” in a terminal, or use your updater. Updating it unattended can break it.")
        if software.has("download-updates"):
            self.section("GNOME Software")
            self.switch("download", "Download updates automatically", "GNOME Software fetches them in the background", software, "download-updates")
            self.switch("bell", "Notify me about updates", "When GNOME Software has downloaded updates", software, "download-updates-notify")
        self.unattended = self.manager == "apt" and os.path.exists(autoupdate.UNATTENDED)
        if self.unattended:
            self.build_restart()
        self.build_snap()
        self.build_additional()

    # ------------------------------------------------------------------------------ apt
    def build_apt(self):
        self.section("Automatic updates")
        there = os.path.exists(autoupdate.UNATTENDED)
        self.often = DropButton(autoupdate.FREQUENCIES, None)
        self.often.chosen.connect(lambda v: self.save(autoupdate.periodic_file(), {autoupdate.LISTS: v}))
        self.often_row = self.row("history", "Check for updates", "How often the lists of updates are fetched", self.often)
        self.what = DropButton((), None)
        self.what.chosen.connect(lambda v: self.save(autoupdate.periodic_file(), autoupdate.mode_values(v, self.config)))
        self.what_row = self.row("update", "Install updates automatically",
                                 "" if there else "The package “unattended-upgrades” is missing, so updates cannot be installed by themselves.", self.what)
        self.unattended_there = there
        self.often.setEnabled(False)
        self.what.setEnabled(False)

    def read_apt(self):
        system.run(["apt-config", "dump"], self.got_apt)

    def got_apt(self, text, error):
        if error:
            self.often_row.set_text("The settings of apt could not be read.")
            return
        self.config = c = autoupdate.parse_config(text)
        value = autoupdate.days(c.get(autoupdate.LISTS))
        choices = list(autoupdate.FREQUENCIES)
        if value not in dict(choices):
            choices.append((value, f"Every {value} days"))
        self.often.set_choices(choices, value)
        self.often.setEnabled(True)
        security = "Install security updates" if autoupdate.only_security(c) else "Install them"
        choices = ([("install", security)] if self.unattended_there else []) + [("download", "Download only"), ("nothing", "Do nothing")]
        mode = autoupdate.mode(c)
        if mode == "install" and not self.unattended_there:
            mode = "download" if autoupdate.on(c.get(autoupdate.DOWNLOAD, "0")) else "nothing"
        self.what.set_choices(choices, mode)
        self.what.setEnabled(True)
        if self.unattended_there:
            self.what_row.set_text("Nothing happens while updates are never checked for" if value == "0" and mode != "nothing" else "What happens when updates are found")
        if self.unattended:
            self.show_restart()

    def save(self, path, values):
        """Written as administrator; then what apt now says is shown, whatever happened."""
        def done(_, error):
            self.win.complain(error, "The setting was not changed.")
            self.read_apt()
        system.as_admin(autoupdate.write_command(path, values), done)

    # -- restarting
    def build_restart(self):
        self.section("Get me up to date")
        self.reboot = Switch()
        self.reboot.clicked.connect(lambda on: self.save(autoupdate.reboot_file(), {autoupdate.REBOOT: "true" if on else "false"}))
        self.row("power", "Restart automatically when an update needs it", "Only after updates that were installed automatically; save your work", self.reboot)
        self.when = DropButton(TIMES, None)
        self.when.chosen.connect(lambda v: self.save(autoupdate.reboot_file(), {autoupdate.REBOOT_TIME: v}))
        self.when_row = self.row("clock", "Restart time", "", self.when)
        self.when_row.hide()
        self.reboot.setEnabled(False)

    def show_restart(self):
        on = autoupdate.on(self.config.get(autoupdate.REBOOT, "false"))
        self.reboot.setChecked(on)
        self.reboot.setEnabled(True)
        value = self.config.get(autoupdate.REBOOT_TIME, "now")
        self.when.set_choices(list(TIMES) + ([] if value in dict(TIMES) else [(value, value)]), value)
        self.when_row.setVisible(on)

    # ------------------------------------------------------------------------------ dnf
    def read_dnf(self):
        system.run(["systemctl", "list-unit-files", "--no-legend", "--no-pager", *autoupdate.DNF_TIMERS], self.got_dnf)

    def got_dnf(self, text, _):
        found = autoupdate.dnf_timer(text)
        if not found:
            self.auto.setChecked(False)
            self.auto.setEnabled(False)
            self.auto_row.set_text("The package “dnf-automatic” is missing, so updates cannot be installed by themselves.")
            return
        self.timer, enabled = found
        self.auto.setChecked(enabled)
        self.auto.setEnabled(True)
        installs = autoupdate.dnf_installs()
        title = "Install updates automatically" if installs else "Look for updates automatically"
        self.auto_row.set_title(title)
        self.auto.setAccessibleName(title)
        self.auto_row.set_text("" if installs else "dnf-automatic is set not to install them (apply_updates in its configuration file)" if installs is False else
                               "dnf-automatic does what its configuration file says")

    def set_timer(self, on):
        def done(_, error):
            self.win.complain(error, "The setting was not changed.")
            if error:
                self.auto.setChecked(not on)
            self.read_dnf()
        system.as_admin(["systemctl", "enable" if on else "disable", "--now", self.timer], done)

    # ----------------------------------------------------------------------------- snap
    def build_snap(self):
        self.snap = system.has("snap")
        if not self.snap:
            return
        self.section("Snap apps")
        self.snap_row = self.row("apps", "Automatic updates of Snap apps", "Reading the schedule")
        self.pause = DropButton(PAUSES, "")
        self.pause.chosen.connect(self.hold)
        self.resume = button("Resume updates", lambda: self.hold(""))
        self.pause_row = self.row("clock", "Pause updates of Snap apps", "", [self.pause, self.resume])
        self.pause_row.hide()
        self.resume.hide()
        self.can_hold = False

    def read_snap(self):
        system.run(["snap", "version"], self.got_version)

    def got_version(self, text, _):
        version = autoupdate.snapd_version(text)
        self.can_hold = bool(version) and version >= (2, 58)
        system.run(["snap", "refresh", "--time"], self.got_times)

    def got_times(self, text, error):
        said = autoupdate.snap_times(text)
        if error or not said:
            self.snap_row.set_text("The schedule could not be read.")
            self.pause_row.hide()
            return
        parts = [f"{name}: {said[key]}" for key, name in (("last", "Last"), ("next", "Next"), ("timer", "Schedule")) if said.get(key)]
        self.snap_row.set_text(" · ".join(parts))
        held = said.get("hold")
        self.pause_row.setVisible(self.can_hold)
        self.pause_row.set_text(f"Paused: {held}" if held else "Snap apps are otherwise updated by themselves")
        self.pause.set_value("")
        self.pause.setVisible(not held)
        self.resume.setVisible(bool(held))

    def hold(self, length):
        def done(_, error):
            self.win.complain(error, "The pause was not changed.")
            self.read_snap()
        system.as_admin(["snap", "refresh", f"--hold={length}" if length else "--unhold"], done)

    # ----------------------------------------------------------------------- additional
    def build_additional(self):
        self.section("Additional options")
        self.firmware = self.expander("chip", "Firmware updates", "Looking for devices")
        opener = next((p for p in ("gnome-firmware", "gnome-software") if system.has(p)), None)
        if opener:
            command = [opener] if opener == "gnome-firmware" else [opener, "--mode=updates"]
            self.button_row("download", "Install firmware updates", f"Opens {'Firmware' if opener == 'gnome-firmware' else 'GNOME Software'}", "Open",
                            lambda: self.open(command))
        if system.has("software-properties-gtk"):
            if system.has("ubuntu-drivers"):
                self.link("sliders", "Driver updates", "Drivers from the makers of your hardware", lambda: self.open(["software-properties-gtk", "--open-tab=4"]))
            self.link("globe", "Update sources", "Where this PC gets its software and updates", lambda: self.open(["software-properties-gtk"]))
        self.livepatch = None
        if system.has("canonical-livepatch"):
            self.livepatch = self.row("shield", "Livepatch", "Reading")

    def open(self, command):
        if not system.start(command):
            self.win.tell("System Update", "The program could not be opened.")

    def read_firmware(self):
        system.call(system.SYSTEM, *secinfo.FWUPD, "GetDevices", None, self.got_devices, timeout=60000)

    def got_devices(self, value, error):
        self.firmware.clear()
        if error or not value:
            self.firmware.set_text("Not available. It needs the firmware update service “fwupd”.")
            return
        found = autoupdate.updatable(value[0])
        if not found:
            self.firmware.set_text("No device here has firmware that can be updated this way.")
            return
        words = f"{len(found)} device{'s' * (len(found) != 1)} can be updated"
        self.firmware.set_text(words + " · looking for new versions")
        state = {"left": len(found), "new": 0}
        for ident, name, version in found:
            row = self.firmware.row(name, f"Version {version}" if version else "")

            def got(v, e, row=row, version=version):
                releases = v[0] if v and not e else []
                now = f"Version {version}" if version else ""
                then = f"Version {releases[0].get('Version', '')} is available" if releases else "No update is listed"
                row.set_text(" · ".join(x for x in (now, then) if x))
                state["new"] += bool(releases)
                state["left"] -= 1
                if not state["left"]:
                    n = state["new"]
                    self.firmware.set_text(words + " · " + (f"{n} update{'s' * (n != 1)} available" if n else "no update is listed"))
            system.call(system.SYSTEM, *secinfo.FWUPD, "GetUpgrades", GLib.Variant("(s)", (ident,)), got, timeout=60000)

    def opened(self):
        if self.manager == "apt":
            self.read_apt()
        elif self.manager == "dnf":
            self.read_dnf()
        if self.snap:
            self.read_snap()
        self.read_firmware()
        if self.livepatch:
            system.run(["canonical-livepatch", "status"], lambda text, e: self.livepatch.set_text(
                "Its status can only be read by an administrator, or it is not set up." if e else " · ".join(x.strip() for x in text.splitlines()[:4] if x.strip())))
