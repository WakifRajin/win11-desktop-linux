"""System > For developers."""
import os

from PyQt5.QtWidgets import QApplication

from .. import devtools, grd, machine, system
from ..controls import DropButton, Page, Switch
from ..widgets import FlatButton
from .firewall import remote_ways


class Developers(Page):
    def build(self):
        self.units = {}
        self.section("SSH")
        if system.tool("sshd") or "sshd" in system.fakes:
            self.ssh = Switch()
            self.ssh.clicked.connect(self.turn_ssh)
            self.ssh_row = self.row("lock", "SSH server", "Looking", self.ssh)
            self.command = ""
            copy = FlatButton("copy", "", "Copy the command", size=14, height=32, mono=True, pad=9)
            copy.clicked.connect(lambda: QApplication.clipboard().setText(self.command))
            self.connect_row = self.row("link", "Connect from another computer with", "", copy)
            self.keys = self.expander("key", "Host key fingerprints", "Compare these when another computer connects for the first time")
            self.keys_read = False
            self.link("shield", "Firewall", "Port 22 must be open for other computers", "firewall")
        else:
            self.ssh = None
            self.note("The SSH server is not installed. It comes with the package “openssh-server” (“openssh” on Arch).")
        if devtools.explorer_there():
            self.section("File Explorer")
            self.hidden = self.explorer_switch("eye", "Show hidden files", "Files whose names begin with a dot", "show_hidden", False)
            self.endings = self.explorer_switch("document", "Show file name extensions", "Such as .txt and .py", "show_ext", True)
        self.terminal = None
        if system.has("xdg-terminal-exec"):
            choices = devtools.terminals()
            if len(choices) > 1:
                self.section("Terminal")
                self.terminal = DropButton(choices)
                self.terminal.chosen.connect(self.set_terminal)
                self.row("window", "Terminal", "For apps and shortcuts that follow the system’s choice", self.terminal)

    def explorer_switch(self, icon, title, text, key, default):
        s = Switch()
        s.key, s.default = key, default

        def put(on):
            try:
                if not system.DRY:
                    devtools.explorer_set(key, on)
                else:
                    system.log.append(["explorer", key, on])
            except (OSError, ValueError) as e:
                self.win.complain(e, "File Explorer’s setting was not changed.")
                s.setChecked(devtools.explorer_get(key, default))
        s.clicked.connect(put)
        self.row(icon, title, text + ". New File Explorer windows use this.", s)
        return s

    def set_terminal(self, entry):
        if system.DRY:
            system.log.append(["terminal", entry])
            return
        try:
            devtools.set_default_terminal(entry)
        except (OSError, UnicodeError) as e:
            self.win.complain(e, "The terminal was not changed.")

    def opened(self):
        if devtools.explorer_there() and hasattr(self, "hidden"):
            for s in (self.hidden, self.endings):
                s.setChecked(devtools.explorer_get(s.key, s.default))
        if self.terminal:
            self.terminal.set_value(devtools.default_terminal())
        if self.ssh is None:
            return
        self.load_ssh()
        grd.ip_addresses(self.show_address)
        if not self.keys_read:
            self.keys_read = True
            devtools.host_keys(self.show_keys)

    def show_address(self, found):
        user = os.environ.get("USER") or "user"
        self.command = f"ssh {user}@{found[0] if found else machine.host()}"
        self.connect_row.set_text(self.command)

    def show_keys(self, found):
        self.keys.clear()
        if not found:
            self.keys.row("No keys yet", "They are made when the server is first started")
        for kind, print_ in found:
            self.keys.row(kind, print_)

    def load_ssh(self):
        def listed(text, error):
            self.units = devtools.units(text)

            def active(text, error):
                on = "active" in (text or "").split()
                self.ssh.setChecked(on)
                at_start = "enabled" in self.units.values()
                self.ssh_row.set_text(("On: people with an account on this PC can sign in from the network" if on else "Off") + ("; starts with this PC" if at_start else ""))
            system.run(["systemctl", "is-active", *(self.units or ["ssh.service"])], active)
        system.run(["systemctl", "list-unit-files", "--no-legend", "--no-pager", *devtools.UNITS], listed)

    def turn_ssh(self, on):
        def done(_, error):
            self.win.complain(error, "The SSH server was not changed.")
            self.keys_read = False
            self.load_ssh()

        def off(now, _):
            if 22 in now and not self.win.ask("Turn off the SSH server?", f"{now[22]} After this, nobody can sign in again from another computer until the server is turned on on this PC.", yes="Turn off", danger=True):
                return self.ssh.setChecked(True)
            system.as_admin(["systemctl", "disable", "--now", *(self.units or ["ssh.service"])], done)

        if on:
            if not self.win.ask("Turn on the SSH server?", "Anyone on the network who knows an account’s password can then sign in to this PC and run commands.", yes="Turn on"):
                return self.ssh.setChecked(False)
            system.as_admin(["systemctl", "enable", "--now", devtools.unit_to_start(self.units)], done)
        else:
            remote_ways(off)
