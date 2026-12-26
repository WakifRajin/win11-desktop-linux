"""Accounts: the picture, the name and the password of this account."""
import os

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QFont, QImageReader, QPainter
from PyQt5.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from .. import system, user
from ..controls import Flow, Label, Page, Row, Switch, Tile, ask_text
from ..pictures import thumb
from ..system import SCREENSAVER, G
from ..widgets import PushButton
from .personalization import Panel

FACES = "/usr/share/pixmaps/faces"


class Portrait(QWidget):
    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)
        user.watch(self.update)

    def paintEvent(self, _):
        from ..window import Avatar
        Avatar.paint(QPainter(self), QRect(0, 0, self.width(), self.height()), self.devicePixelRatioF())


class Who(Panel):
    def __init__(self, size):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(20)
        lay.addWidget(Portrait(size))
        words = QVBoxLayout()
        words.setSpacing(2)
        self.name, self.kind = Label("", 20, weight=QFont.DemiBold), Label("", 14, "text2")
        words.addStretch(1)
        words.addWidget(self.name)
        words.addWidget(self.kind)
        words.addStretch(1)
        lay.addLayout(words, 1)
        user.watch(self.sync)
        self.sync()

    def sync(self):
        self.name.setText(user.full_name())
        self.kind.setText(f"{user.login()}, {'Administrator' if user.is_admin() else 'Standard user'}, local account")


class Accounts(Page):
    def build(self):
        self.add(Who(72))
        self.link("person", "Your info", "Account picture and name", "your-info")
        self.link("key", "Sign-in options", "Password, sign in automatically, screen lock", "sign-in")
        self.link("people", "Other users", "Add people who use this PC, change their account type", "other-users")
        self.link("mail", "Email & accounts", "Accounts for mail, calendar, contacts and files", lambda: system.gnome_panel("online-accounts"))


class YourInfo(Page):
    def build(self):
        self.add(Who(96))
        self.section("Adjust your photo")
        browse = PushButton("Browse files")
        browse.clicked.connect(self.browse)
        self.row("folder", "Choose a file", "", browse)
        card = self.expander("picture", "Pictures of this PC", "Choose one of the pictures that came with the system", open_=True)
        self.faces = Row("", "", "", inside=True)
        self.faces.lay.setContentsMargins(52, 14, 16, 14)
        self.faces.a.hide()
        box = QWidget()
        self.flow = Flow(box, 8)
        self.faces.words.addWidget(box)
        card.add(self.faces)
        try:
            names = sorted(x for x in os.listdir(FACES) if x.lower().endswith((".jpg", ".png", ".jpeg")))[:36]
        except OSError:
            names = []
        card.setVisible(bool(names))
        for n in names:
            t = Tile((56, 56), n.rsplit(".", 1)[0].replace("-", " ").capitalize(), 28)
            t.clicked.connect(lambda _, p=os.path.join(FACES, n): self.use(p))
            thumb(os.path.join(FACES, n), (56, 56), t.set_picture)
            self.flow.addWidget(t)
        self.section("Account")
        b = PushButton("Edit")
        b.clicked.connect(self.rename)
        self.name = self.row("rename", "Account name", "", b)
        user.watch(self.sync)
        self.sync()

    def sync(self):
        self.name.set_text(user.full_name())

    def rename(self):
        name = ask_text(self.win, "Account name", "The name shown on the sign-in screen and in Start. Your sign-in name and folder stay the same.", user.full_name(), "Save",
                        check=lambda t: "This name cannot contain a colon or comma." if set(t) & set(":,") else "")
        if name and name != user.full_name():
            user.set_name(name, lambda e: self.win.complain(e, "The name was not changed."))

    def browse(self):
        from ..disk import HOME, user_folder
        path, _ = QFileDialog.getOpenFileName(self.win, "Choose a picture", user_folder("PICTURES") or HOME, "Pictures (*.jpg *.jpeg *.png *.webp *.bmp *.gif)")
        if path:
            self.use(path)

    def use(self, path):
        """The system wants a small square picture."""
        def shrink():
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            image = reader.read()
            if image.isNull():
                raise system.Failed("This file is not a picture that can be used.")
            n = min(image.width(), image.height())
            image = image.copy((image.width() - n) // 2, (image.height() - n) // 2, n, n).scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            folder = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "win11-settings")
            os.makedirs(folder, exist_ok=True)
            out = os.path.join(folder, "account.png")
            if not image.save(out, "PNG"):
                raise system.Failed("The picture could not be prepared.")
            return out

        def ready(out, error):
            if error:
                self.win.complain(error, "The picture was not changed.")
            else:
                user.set_picture(out, lambda e: self.win.complain(e, "The picture was not changed."))
        system.work(shrink, ready)


class SignIn(Page):
    def build(self):
        self.section("Ways to sign in")
        self.link("key", "Password", "Change it in the user settings of the system, which asks for the present one", lambda: system.gnome_panel("system", "users"))
        if os.path.isdir("/var/lib/fprint") or system.has("fprintd-enroll"):
            self.link("access", "Fingerprint", "Set up sign-in with a fingerprint reader", lambda: system.gnome_panel("system", "users"))
        self.section("Additional settings")
        self.auto = Switch()
        self.auto.clicked.connect(self.set_auto)
        self.row("person", "Sign in automatically", "Start this PC without asking for your password", self.auto)
        lock = G(SCREENSAVER)
        self.switch("lock", "Require sign-in after being away", "Lock the screen once it has turned off", lock, "lock-enabled")
        self.choice("clock", "Ask for the password", "Counted from when the screen turns off", lock, "lock-delay",
                    [(0, "At once"), (30, "After 30 seconds"), (60, "After 1 minute"), (300, "After 5 minutes"), (900, "After 15 minutes"), (3600, "After 1 hour")])
        self.switch("moon", "Lock when this PC goes to sleep", "", lock, "ubuntu-lock-on-suspend")
        self.link("lock", "Screen lock", "When the screen turns off, and what the lock screen shows", "screen-lock")
        user.watch(self.sync)
        self.sync()

    def set_auto(self, on):
        self.auto.setChecked(not on)
        if on and not self.win.ask("Sign in automatically?", "Anyone who turns this PC on can then use your account and see your files.", yes="Turn on"):
            return

        def done(error):
            self.win.complain(error, "This was not changed.")
            if not error and system.DRY:
                self.auto.setChecked(on)
            else:
                self.sync()
        user.set_automatic_login(on, done)

    def sync(self):
        self.auto.setChecked(bool(user.props().get("AutomaticLogin")))
