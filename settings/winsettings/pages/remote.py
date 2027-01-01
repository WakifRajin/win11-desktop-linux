"""System > Remote Desktop, through gnome-remote-desktop: sharing this desktop, and remote sign-in to the PC."""
import os

from gi.repository import Gio, GLib
from PyQt5.QtWidgets import QApplication, QVBoxLayout, QWidget

from .. import grd, keyring, machine, system
from ..controls import DropButton, Page, Switch, clear_layout
from ..forms import Form
from ..system import G
from ..widgets import FlatButton, PushButton

RDP, VNC = "org.gnome.desktop.remote-desktop.rdp", "org.gnome.desktop.remote-desktop.vnc"
UNIT = "gnome-remote-desktop.service"
SERVER = (system.SYSTEM, "org.gnome.RemoteDesktop", "/org/gnome/RemoteDesktop/Rdp/Server", "org.gnome.RemoteDesktop.Rdp.Server")


def copy_button(text_of, name):
    b = FlatButton("copy", "", f"Copy {name}", size=14, height=32, mono=True, pad=9)
    b.clicked.connect(lambda: QApplication.clipboard().setText(text_of()))
    return b


class Remote(Page):
    def build(self):
        rdp = G(RDP)
        if not rdp or not (system.has("grdctl") or "grdctl" in system.fakes):
            self.note("Remote Desktop needs GNOME’s remote desktop service, which is not installed. It comes with the package “gnome-remote-desktop”.")
            self.ready = False
            return
        self.ready, self.password, self.name, self.shown = True, "", "", False

        self.on = Switch()
        self.on.clicked.connect(self.turn)
        self.held(self.on, rdp, "enable")
        card = self.expander("remote", "Remote Desktop", "Connect to and control this desktop from another device, while you are signed in", self.on, open_=True)
        self.switch("", "Let others control this PC", "Off: they can only watch", rdp, "view-only", on=False, off=True, into=card)
        self.choice("", "What they see", "", rdp, "screen-share-mode", [("mirror-primary", "The main screen"), ("extend", "A new screen of its own")], into=card)
        self.status = card.row("Status", "Looking")

        self.section("How to connect to this PC")
        host = machine.host()
        self.row("display", "PC name", f"{host}  ·  {host}.local on networks that find names by themselves", copy_button(lambda: host, "the PC name"))
        self.ips = []
        self.address = self.row("globe", "IP address", "Looking", copy_button(lambda: self.ips[0] if self.ips else "", "the address"))
        change = PushButton("Change")
        change.clicked.connect(self.change_port)
        self.port = self.row("plug", "Port", "", change)
        self.bind(rdp, "port", lambda _: self.show_port(), change)
        self.bind(rdp, "negotiate-port", lambda _: self.show_port(), change)

        self.section("Sign-in details for remote devices")
        self.name_copy, self.pass_copy = copy_button(lambda: self.name, "the user name"), copy_button(lambda: self.password, "the password")
        self.user_row = self.row("person", "User name", "", self.name_copy)
        self.eye = FlatButton("eye", "", "Show or hide the password", size=14, height=32, mono=True, pad=9)
        self.eye.clicked.connect(self.reveal)
        self.pass_row = self.row("key", "Password", "", [self.eye, self.pass_copy])
        self.change = PushButton("Change")
        self.change.clicked.connect(self.change_words)
        self.words_row = self.row("rename", "Change user name and password", "Kept in your keyring, apart from the password of your account", self.change)
        self.print_row = self.row("shield", "Certificate fingerprint", "", copy_button(lambda: grd.fingerprint(rdp.get("tls-cert", "")), "the fingerprint"))

        self.system = QWidget()
        self.add(self.system)
        self.lines = QVBoxLayout(self.system)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setSpacing(4)
        self.remote = None          # the properties of the system's service, once it has answered

    # ------------------------------------------------------------------ this desktop
    def opened(self):
        if not self.ready:
            return
        self.shown = False
        self.on.setChecked(bool(G(RDP).get("enable")))
        self.show_port()
        self.show_print()
        self.load_words()
        self.load_status()
        grd.ip_addresses(self.show_addresses)
        system.get_all(*SERVER, self.show_remote)

    def show_addresses(self, found):
        self.ips = found
        self.address.set_text(", ".join(found) if found else "Not connected to a network")

    def show_port(self):
        s = G(RDP)
        more = "; another one is taken when it is in use" if s.get("negotiate-port") else ""
        self.port.set_text(f"{s.get('port', 3389)}{more}")

    def show_print(self):
        found = grd.fingerprint(G(RDP).get("tls-cert", ""))
        self.print_row.set_text(found or "A certificate is made when Remote Desktop is first turned on")

    def load_status(self):
        def got(text, error):
            running = (text or "").strip() == "active"
            on = G(RDP).get("enable")
            self.status.set_text(("Ready for connections" if running else "Turned on, but the service is not running") if on else "Turned off")
        system.run(["systemctl", "--user", "is-active", UNIT], got)

    def load_words(self, unlock=False):
        def got(secret, error):
            self.name, self.password = grd.unpack(secret) if secret else ("", "")
            locked = isinstance(error, keyring.Locked)
            self.eye.setEnabled(bool(self.password) or locked)
            self.user_row.set_text(self.name or ("The keyring is locked; select the eye to unlock it" if locked else
                                                 "The keyring did not answer" if error else "Not set yet; made when Remote Desktop is turned on"))
            self.show_password()
        keyring.lookup(grd.SCHEMA, got, unlock)

    def show_password(self):
        self.name_copy.setEnabled(bool(self.name))
        self.pass_copy.setEnabled(bool(self.password))
        self.pass_row.set_text((self.password if self.shown else "•" * 8) if self.password else "Not set")

    def reveal(self):
        if not self.password:
            self.shown = True
            return self.load_words(unlock=True)
        self.shown = not self.shown
        self.show_password()

    def store(self, name, password, then):
        def done(error):
            self.win.complain(error, "The user name and password were not saved.")
            if error:
                self.on.setChecked(bool(G(RDP).get("enable")))
                return
            self.name, self.password = name, password
            self.user_row.set_text(name)
            self.eye.setEnabled(True)
            self.show_password()
            then()
        keyring.store(grd.SCHEMA, grd.LABEL, grd.pack(name, password), done)

    def change_words(self):
        values = words_form(self.win, "Sign-in details", self.name or os.environ.get("USER", ""), self.password or grd.new_password())
        if values:
            self.store(values["name"].strip(), values["password"], lambda: None)

    def change_port(self):
        s = G(RDP)
        form = Form(self.win, "Port", "Save", check=lambda v: "" if v["port"].isascii() and v["port"].isdigit() and 1024 <= int(v["port"]) <= 65535 else "Enter a number from 1024 to 65535.")
        form.field("port", "Port", s.get("port", 3389))
        form.switch("negotiate", "Take another port when this one is in use", s.get("negotiate-port", True))
        values = form.run()
        if values:
            s.set("port", int(values["port"]))
            s.set("negotiate-port", values["negotiate"])

    def turn(self, on):
        if not on:
            return self.stop()
        if not self.win.ask("Turn on Remote Desktop?", "People who know the user name and password can see this desktop from the network, and control it if you allow that.", yes="Turn on"):
            return self.on.setChecked(False)
        self.need_certificate()

    def back(self, error, what):
        self.win.complain(error, what)
        self.on.setChecked(bool(G(RDP).get("enable")))

    def need_certificate(self):
        s = G(RDP)
        if os.path.isfile(s.get("tls-cert", "")) and os.path.isfile(s.get("tls-key", "")):
            return self.need_words()

        def made(key, cert, error):
            if error:
                return self.back(error, "No certificate could be made, so Remote Desktop was not turned on.")
            s.set("tls-cert", cert)
            s.set("tls-key", key)
            self.show_print()
            self.need_words()
        grd.make_certificate(grd.cert_folder(), made)

    def need_words(self):
        def got(secret, error):
            if error:
                return self.back(error, "The keyring could not be read, so Remote Desktop was not turned on.")
            if secret and all(grd.unpack(secret)):
                self.name, self.password = grd.unpack(secret)
                return self.start()
            self.store(os.environ.get("USER") or "user", grd.new_password(), self.start)
        keyring.lookup(grd.SCHEMA, got, unlock=True)

    def start(self):
        G(RDP).set("enable", True)

        def done(_, error):
            if error:
                G(RDP).set("enable", False)
                return self.back(error, "The Remote Desktop service did not start.")
            self.on.setChecked(True)
            self.load_status()
            self.load_words()
        system.run(["systemctl", "--user", "enable", "--now", UNIT], done, write=True)

    def stop(self):
        G(RDP).set("enable", False)

        def done(_, error):
            self.win.complain(error, "The Remote Desktop service was not stopped.")
            self.load_status()
        if G(VNC).get("enable"):
            self.load_status()          # the same service still shares the screen by VNC
        else:
            system.run(["systemctl", "--user", "disable", "--now", UNIT], done, write=True)

    # ------------------------------------------------------------------- remote login
    def show_remote(self, values, error):
        there = bool(values) and "Enabled" in values
        if there == (self.remote is not None):
            if there:
                self.remote = values
                self.fill_remote()
            return
        clear_layout(self.lines)
        self.remote = values if there else None
        if not there:
            return
        body, self.into = self.into, self.lines
        self.section("Remote login").setContentsMargins(2, 18, 0, 6)
        self.login = Switch()
        self.login.clicked.connect(self.turn_login)
        self.login_row = self.row("signout", "Remote login", "", self.login)
        change = PushButton("Change")
        change.clicked.connect(self.change_login)
        self.row("person", "Remote login user name and password", "Separate from your account. After connecting, you sign in to your account as usual.", change)
        self.into = body
        self.fill_remote()

    def fill_remote(self):
        v = self.remote
        on = bool(v.get("Enabled"))
        self.login.setChecked(on)
        port = v.get("Port", -1)
        where = f" Port {port}." if on and port and port > 0 else ""
        self.login_row.set_text(("On: this PC can be signed in to from another device." if on else "Sign in to this PC from another device, even when nobody is signed in here.") + where)

    def reload_remote(self):
        system.get_all(*SERVER, self.show_remote)

    def failed(self, error):
        self.win.complain(error, "Remote login was not changed.")
        self.reload_remote()

    def turn_login(self, on):
        if not on:
            return system.as_admin(["grdctl", "--system", "rdp", "disable"], lambda _, e: self.failed(e))
        values = words_form(self.win, "Turn on remote login", os.environ.get("USER", ""), grd.new_password(), "Turn on",
                            "Anyone who knows these can reach the sign-in screen of this PC from the network. Your password is asked for to set this up.")
        if not values:
            return self.login.setChecked(False)

        def words(error):
            if error:
                return self.failed(error)
            self.set_login(values, lambda: system.as_admin(["grdctl", "--system", "rdp", "enable"], lambda _, e: self.failed(e)))
        if self.remote.get("TlsCert"):
            words(None)
        else:
            self.give_certificate(words)

    def change_login(self):
        values = words_form(self.win, "Remote login", os.environ.get("USER", ""), grd.new_password(), "Save", "These replace the ones set before.")
        if values:
            self.set_login(values, lambda: self.win.tell("Remote login", "The user name and password were saved."))

    def set_login(self, values, then):
        args = GLib.Variant("(a{sv})", ({"username": GLib.Variant("s", values["name"].strip()), "password": GLib.Variant("s", values["password"])},))

        def done(_, error):
            if error:
                return self.failed(error)
            then()
        system.call(*SERVER, "SetCredentials", args, done, write=True, timeout=120000)

    def give_certificate(self, done):
        """The system's service takes a certificate over as open files and keeps its own copies."""
        folder = grd.temporary_folder()

        def finish(error):
            grd.remove_folder(folder)
            done(error)

        def made(key, cert, error):
            if error:
                return finish(error)
            import_certificate(cert, key, finish)
        grd.make_certificate(folder, made)


def import_certificate(cert, key, done):
    if system.DRY:
        system.log.append(["org.gnome.RemoteDesktop.Rdp.Server.ImportCertificate", os.path.basename(cert), os.path.basename(key)])
        return done(None)

    def go(con):
        if con is None:
            return done(system.Failed("The system service is not available."))
        fds, opened = Gio.UnixFDList.new(), []
        try:
            for path in (cert, key):
                fd = os.open(path, os.O_RDONLY)
                opened.append(fd)
                fds.append(fd)          # the list keeps a copy of its own
        except (OSError, GLib.Error) as e:
            return done(system.Failed(str(e)))
        finally:
            for fd in opened:
                os.close(fd)

        def ready(c, result):
            try:
                c.call_with_unix_fd_list_finish(result)
            except GLib.Error as e:
                return done(system.Failed("" if "Not authorized" in e.message or "Dismissed" in e.message else system.error_text(e)))
            done(None)
        args = GLib.Variant("((sh)(sh))", ((os.path.basename(cert), 0), (os.path.basename(key), 1)))
        con.call_with_unix_fd_list(SERVER[1], SERVER[2], SERVER[3], "ImportCertificate", args, None, Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, 120000, fds, None, ready)
    system.bus(system.SYSTEM, go)


def words_form(win, title, name, password, ok="Save", text=""):
    form = Form(win, title, ok, text, check=lambda v: grd.good_words(v["name"].strip(), v["password"]))
    form.field("name", "User name", name)
    form.field("password", "Password", password, secret=True)
    return form.run()
