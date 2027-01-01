"""System > Nearby sharing: what this PC offers to other devices."""
import os

from gi.repository import GLib
from PyQt5.QtWidgets import QApplication, QFileDialog, QVBoxLayout, QWidget

from .. import bt, machine, shares, system
from ..controls import Page, Row, Switch, clear_layout
from ..forms import Form
from ..system import G
from ..widgets import PushButton

NAME = "org.gnome.SettingsDaemon.Sharing"
PATH = "/org/gnome/SettingsDaemon/Sharing"
FILES, MEDIA = "gnome-user-share-webdav", "rygel"
SCHEMA = "org.gnome.desktop.file-sharing"
STATUS = {0: "This PC is not connected to a network.", 1: "Sharing is not possible on a mobile network.", 2: "Sharing is not possible on a network without protection.", 3: ""}
CARRIERS = {"802-11-wireless": "Wi-Fi", "802-3-ethernet": "Ethernet"}
GSCONNECT = "gsconnect@andyholmes.github.io"
SHELL_DIRS = ("~/.local/share/gnome-shell/extensions", "/usr/local/share/gnome-shell/extensions", "/usr/share/gnome-shell/extensions")


def there(program):
    return program in system.fakes or system.tool(program) is not None


def phone_link():
    """The command that opens the settings of the phone connection, or None."""
    app = next((a for a in ("kdeconnect-settings", "kdeconnect-app") if there(a)), None)
    if app:
        return [app]
    if any(os.path.isdir(os.path.join(os.path.expanduser(d), GSCONNECT)) for d in SHELL_DIRS):
        return ["gnome-extensions", "prefs", GSCONNECT]
    return None


class Sharing(Page):
    def build(self):
        self.pc = machine.host()
        copy = PushButton("Copy")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.pc))
        self.discover = self.row("display", "Discoverable as", self.pc, copy)
        self.status = self.note("")
        self.status.hide()
        self.daemon = None
        self.services = {}          # service -> {card, networks or None, box}

        self.section("Share with devices on this network")
        if shares.user_share_there():
            self.file_sharing()
        else:
            self.row("folder", "File sharing", "Install the package “gnome-user-share” to share your Public folder with devices on this network.")
        if there("rygel"):
            self.media_sharing()
        else:
            self.row("video", "Media sharing", "Install the package “rygel” to play your music, videos and pictures on other devices.")

        self.section("Sharing with Windows computers")
        if there("net") and there("smbd"):
            add = PushButton("Share a folder")
            add.clicked.connect(self.add_share)
            self.samba = self.expander("folder", "Shared folders", "Looking", add, open_=True)
            self.folder_list = []
            self.hint = self.note("Your account is not in the group “sambashare”, so sharing is refused. An administrator can add it to the group; then sign in again.")
            self.hint.setVisible(shares.outside_group())
        else:
            self.samba = None
            self.row("folder", "Shared folders", "Install Samba (package “samba”) to share folders with Windows computers.")

        phone = phone_link()
        if bt.receives_files() or phone:
            self.section("Related settings")
        if bt.receives_files():
            self.link("bluetooth", "Receive files by Bluetooth", "Set up on Bluetooth & devices", "devices")
        if phone:
            self.link("phone", "Phone link", "Connect a phone to this PC", lambda: system.start(phone))

        self.sharing = system.Props(system.SESSION, NAME, PATH, NAME, parent=self)
        self.sharing.changed.connect(self.changed)

        def named(v, error):
            self.pc = v.get("PrettyHostname") or v.get("Hostname") or self.pc
            self.discover.set_text(self.pc)
        system.get_all(system.SYSTEM, "org.freedesktop.hostname1", "/org/freedesktop/hostname1", "org.freedesktop.hostname1", named)

    def opened(self):
        self.sharing.refresh()
        if self.samba:
            self.load_shares()

    # -- the sharing service of the desktop
    def service(self, ident, icon, title, text):
        card = self.expander(icon, title, text)
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        card.add(holder)
        self.services[ident] = {"card": card, "box": box, "text": text, "networks": None, "error": ""}
        return card

    def changed(self):
        if not self.sharing.ready:
            return
        self.daemon = "SharingStatus" in self.sharing.values
        words = STATUS.get(self.sharing.get("SharingStatus"), "") if self.daemon else "The sharing service of this desktop is not running, so sharing cannot be switched on."
        self.status.setText(words)
        self.status.setVisible(bool(words) and bool(self.services))
        for ident in self.services:
            self.list_networks(ident)

    def list_networks(self, ident):
        s = self.services[ident]
        if not self.daemon:
            self.fill_networks(ident)
            return

        def got(v, error):
            s["networks"] = [] if error else [tuple(x) for x in v[0]]
            s["error"] = "This version of GNOME cannot switch this on." if error else ""
            self.fill_networks(ident)
        system.call(system.SESSION, NAME, PATH, NAME, "ListNetworks", GLib.Variant("(s)", (ident,)), got)

    def fill_networks(self, ident):
        s = self.services[ident]
        clear_layout(s["box"])
        current, status = self.sharing.get("CurrentNetwork", ""), self.sharing.get("SharingStatus")
        enabled = {n[0]: n for n in s["networks"] or []}
        rows = []
        if self.daemon and current and not s["error"]:
            rows.append((current, self.sharing.get("CurrentNetworkName", "") or "This network", "Connected now", status == 3))
        rows += [(u, name or "Unnamed network", CARRIERS.get(kind, "Network"), True) for u, name, kind in enabled.values() if u != current]
        for uuid, name, text, can in rows:
            sw = Switch(uuid in enabled)
            sw.setEnabled(can or uuid in enabled)
            sw.clicked.connect(lambda on, u=uuid: self.share_on(ident, u, on))
            row = Row("", name, text, sw, inside=True)
            s["box"].addWidget(row)
        if s["error"]:
            s["box"].addWidget(Row("", s["error"], inside=True))
        on = [name or "a network" for _, name, _ in enabled.values()]
        s["card"].set_text("On for " + ", ".join(on) if on else s["text"])
        s["card"]._fit()

    def share_on(self, ident, network, on):
        def done(_, error):
            if error:
                self.win.complain(error, "Sharing was not changed.")
            self.list_networks(ident)
        if on:
            system.call(system.SESSION, NAME, PATH, NAME, "EnableService", GLib.Variant("(s)", (ident,)), done, write=True)
        else:
            system.call(system.SESSION, NAME, PATH, NAME, "DisableService", GLib.Variant("(ss)", (ident, network)), done, write=True)

    # -- file sharing
    def file_sharing(self):
        card = self.service(FILES, "folder", "File sharing", "Share your Public folder over WebDAV")
        public = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PUBLIC_SHARE) or os.path.expanduser("~/Public")
        open_ = PushButton("Open")
        open_.clicked.connect(lambda: system.open_path(public))
        card.row("Shared folder", public, open_)
        card.row("Address", f"dav://{machine.host()}.local")
        settings = G(SCHEMA)
        if settings.has("require-password"):
            sw = Switch()
            text = isinstance(settings.get("require-password"), str)       # "never", "on_write" or "always"; once a yes or no
            self.bind(settings, "require-password", lambda v: sw.setChecked(v != "never" if text else bool(v)), sw)
            sw.clicked.connect(lambda on: settings.set("require-password", ("always" if on else "never") if text else on))
            card.row("Require password", "", sw)
        b = PushButton("Set password")
        b.clicked.connect(self.password)
        self.password_row = card.row("Password", "", b)
        self.show_password()

    def show_password(self):
        self.password_row.set_text(f"Set. The user name is “{shares.USER}”." if shares.has_password() else "Not set")

    def password(self):
        form = Form(self.win, "Set a password", text=f"Other devices sign in as “{shares.USER}” with it.",
                    check=lambda v: "Enter a password." if not v["password"] else "")
        form.field("password", "Password", secret=True)
        got = form.run()
        if not got:
            return
        try:
            shares.set_password(got["password"])
        except OSError as e:
            self.win.complain(e, "The password was not saved.")
        self.show_password()

    # -- media sharing
    def media_sharing(self):
        card = self.service(MEDIA, "video", "Media sharing", "Play your music, videos and pictures on other devices")
        add = PushButton("Add folder")
        add.clicked.connect(self.add_media)
        card.row("Media folders", "What other devices can see", add)
        holder = QWidget()
        self.media_box = QVBoxLayout(holder)
        self.media_box.setContentsMargins(0, 0, 0, 0)
        self.media_box.setSpacing(0)
        card.add(holder)
        self.media_card = card
        self.fill_media()

    def fill_media(self, entries=None):
        self.entries = shares.media_folders() if entries is None else entries
        clear_layout(self.media_box)
        for e in self.entries:
            path = shares.folder_path(e)
            b = PushButton("Remove")
            b.clicked.connect(lambda _=False, e=e: self.put_media([x for x in self.entries if x != e]))
            self.media_box.addWidget(Row("", os.path.basename(path.rstrip("/")) or path, path, b, inside=True))
        self.media_card._fit()

    def add_media(self):
        path = QFileDialog.getExistingDirectory(self.win, "Share a folder", os.path.expanduser("~"))
        if path and path not in [shares.folder_path(e) for e in self.entries]:
            self.put_media(self.entries + [path])

    def put_media(self, entries):
        try:
            shares.set_media_folders(entries)
        except (OSError, system.Failed) as e:
            self.win.complain(e, "The shared folders were not changed.")
            return
        self.fill_media(entries)

    # -- Samba
    def load_shares(self):
        def got(text, error):
            self.folder_list = [] if error else shares.parse_usershares(text)
            self.samba.clear()
            for s in self.folder_list:
                b = PushButton("Stop sharing")
                b.clicked.connect(lambda _=False, n=s["name"]: self.remove_share(n))
                self.samba.row(s["name"], f"{s['path']}  |  {'Changes allowed' if s['writable'] else 'Read only'}{'  |  Guests allowed' if s['guests'] else ''}", b)
            self.samba.set_text(f"Samba refused: {error}" if error else "Folders that other computers can open" if self.folder_list else "No folder is shared")
        system.run(["net", "usershare", "info"], got)

    def add_share(self):
        path = QFileDialog.getExistingDirectory(self.win, "Choose the folder to share", os.path.expanduser("~"))
        if not path:
            return
        try:
            if os.stat(path).st_uid != os.getuid():
                self.win.tell("Settings", "Only a folder of your own can be shared.", path)
                return
        except OSError as e:
            self.win.complain(e, "This folder cannot be shared.")
            return
        taken = [s["name"] for s in self.folder_list]
        form = Form(self.win, "Share a folder", ok="Share", text=path, check=lambda v: shares.bad_name(v["name"], taken))
        form.field("name", "Name seen on the network", os.path.basename(path.rstrip("/"))[:80])
        form.choice("writable", "Others may", [(False, "Only read"), (True, "Read and change")], False)
        form.check("guests", "Also people without an account on this PC (guests)")
        got = form.run()
        if got:
            self.samba_run(shares.share_command(got["name"], path, got["writable"], got["guests"]), "The folder was not shared.")

    def remove_share(self, name):
        self.samba_run(["net", "usershare", "delete", name], "Sharing was not stopped.")

    def samba_run(self, command, what):
        def done(_, error):
            if error:
                self.win.complain(error, what)
            self.load_shares()
        system.run(command, done, write=True)
