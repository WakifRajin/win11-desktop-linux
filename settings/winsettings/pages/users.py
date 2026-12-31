"""Accounts > Other users."""
import os

from PyQt5.QtCore import QDateTime, QLocale, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PyQt5.QtWidgets import QFileDialog, QLineEdit

from .. import locales, system, user
from ..controls import DropButton, Expander, InfoBar, Page, Spinner, Switch, ask_text, draw_cover
from ..disk import HOME, user_folder
from ..theme import T
from ..widgets import Check, FluentDialog, PushButton, Radio, TextField
from .accounts import square_picture

KINDS = [(user.STANDARD, "Standard user"), (user.ADMIN, "Administrator")]
SHORTEST = 6


def face(account, size, dpr):
    """The account's picture in a circle, or its initials."""
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    r = QRectF(0, 0, size, size)
    path = QPainterPath()
    path.addEllipse(r)
    p.setClipPath(path)
    file = account.get("IconFile", "")
    picture = QPixmap(file) if file and os.path.isfile(file) else QPixmap()
    if not picture.isNull():
        draw_cover(p, r, picture.scaled(pm.width(), pm.height(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
    else:
        p.fillRect(r, QColor("#5C6E83"))
        words = (account.get("RealName") or account.get("UserName", "?")).split()
        p.setFont(T.font(round(size * .4), QFont.DemiBold))
        p.setPen(QColor("#FFF"))
        p.drawText(r, Qt.AlignCenter, "".join(w[0] for w in (words[:1] + words[1:][-1:])).upper())
    p.end()
    return pm


def name_of(a):
    return a.get("RealName") or a.get("UserName", "")


def password_fields(d):
    """Two fields for a new password. Gives (fields, complaint()); the text stays in them."""
    first, second = TextField(), TextField()
    for field, hint in ((first, "New password"), (second, "Confirm password")):
        field.setEchoMode(QLineEdit.Password)
        field.setPlaceholderText(hint)
        field.setAccessibleName(hint)
        d.body.addWidget(field)
    see = Check("Show characters")
    see.toggled.connect(lambda on: [f.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password) for f in (first, second)])
    d.body.addWidget(see)

    def complaint():
        if len(first.text()) < SHORTEST:
            return f"Use at least {SHORTEST} characters." if first.text() else ""
        return "The passwords do not match." if second.text() and second.text() != first.text() else ""
    return (first, second, see), complaint


class Users(Page):
    def build(self):
        self.trouble = self.add(InfoBar())
        self.add_row = self.button_row("add", "Add account", "Give someone else their own sign-in, files and settings", "Add account", self.add_account, accent=True)
        self.section("Other users")
        self.wait = self.row("people", "Looking for accounts", "", Spinner(18))
        self.none = self.row("people", "No other users", "Only you use this PC.")
        self.none.hide()
        self.spot = self.add(InfoBar())
        self.cards = []
        self.seen, self.languages = None, []
        if system.has("malcontent-control"):
            self.section("Family")
            self.link("people", "Family safety", "Limit apps and websites for a child’s account", lambda: system.start(["malcontent-control"]))
        if not user.is_admin():
            self.note("You are a standard user. Changing accounts asks for the password of an administrator.")

    def opened(self):
        def have(codes, error):
            self.languages, self.seen = codes or [], None
            self.load()
        self.load()
        system.work(locales.installed, have)

    def load(self):
        user.list_others(self.have)

    def have(self, accounts, error):
        self.wait.hide()
        self.trouble.say("The list of accounts could not be read. The accounts service may not be running." if error else "", "caution")
        self.add_row.setEnabled(not error)
        self.none.setVisible(not accounts and not error)
        now = [(a["path"], a.get("RealName"), a.get("AccountType"), a.get("online"), a.get("IconFile"), a.get("Language"), a.get("AutomaticLogin"),
                a.get("PasswordMode"), a.get("LoginTime"), len(self.languages)) for a in accounts]
        if now == self.seen:
            return
        self.seen = now
        was_open = {c.account["path"] for c in self.cards if c.is_open}
        for c in self.cards:
            c.hide()
            self.col.removeWidget(c)
            c.deleteLater()
        # Somebody must be left who can manage this PC. The one using it is not in this list.
        admins = [a["path"] for a in accounts if a.get("AccountType") == user.ADMIN]
        last = admins[0] if len(admins) == 1 and not user.is_admin() else None
        self.cards = [Card(self, a, a["path"] in was_open, a["path"] == last) for a in accounts]
        for c in self.cards:
            self.col.insertWidget(self.col.indexOf(self.spot), c)

    def done(self, error, what):
        self.win.complain(error, what)
        self.seen = None
        self.load()

    def add_account(self):
        taken = user.taken_logins()
        d = FluentDialog("Add account", self.win, width=420)
        d.text("Who is going to use this PC?", 14, QFont.DemiBold)
        full, login = TextField(), TextField()
        for text, field, hint in (("Name", full, "Full name"), ("User name", login, "Used to sign in and for the home folder")):
            d.text(text, 12, colour="text2")
            field.setPlaceholderText(hint)
            field.setAccessibleName(text)
            d.body.addWidget(field)
        d.text("Account type", 12, colour="text2")
        kind = DropButton(KINDS, user.STANDARD)
        kind.setAccessibleName("Account type")
        d.body.addWidget(kind, 0, Qt.AlignLeft)
        d.text("Password", 12, colour="text2")
        now, later = Radio("Set a password now"), Radio("Let them set it when they first sign in")
        now.setChecked(True)
        d.body.addWidget(now)
        d.body.addWidget(later)
        fields, complaint = password_fields(d)
        wrong = d.text("", 12, colour="danger")
        ok = d.button("Add", accent=True, fn=lambda: d.finish(True))
        d.button("Cancel")
        typed = [False]

        def look():
            name = login.text()
            bad = (user.bad_login(name, taken) if name else "") or (complaint() if now.isChecked() else "")
            wrong.setText(bad)
            ready = full.text().strip() and name and not bad and not set(full.text()) & set(":,")
            ok.setEnabled(bool(ready and (later.isChecked() or (fields[0].text() and fields[0].text() == fields[1].text()))))

        def suggest(text):
            if not typed[0]:
                login.setText(user.suggest_login(text, taken))
            look()
        full.textChanged.connect(suggest)
        login.textEdited.connect(lambda t: typed.__setitem__(0, bool(t)))
        for field in (login, fields[0], fields[1]):
            field.textChanged.connect(look)
        now.toggled.connect(lambda on: ([f.setVisible(on) for f in fields], look(), d.fit_size()))
        look()
        full.setFocus()
        if not d.run():
            return
        password = fields[0].text() if now.isChecked() else ""
        for f in fields[:2]:
            f.clear()
        self.add_row.button.setEnabled(False)

        def made(error, exists):
            self.add_row.button.setEnabled(True)
            self.done(error, "The account was added, but its password was not set. Set it from the list." if exists else "The account was not added.")
        user.create(login.text(), full.text().strip(), kind.value, password, made)

    def rename(self, a):
        name = ask_text(self.win, "Full name", f"The name shown on the sign-in screen for {a.get('UserName', '')}.", a.get("RealName", ""), "Save",
                        check=lambda t: "This name cannot contain a colon or comma." if set(t) & set(":,") else "")
        if name and name != a.get("RealName"):
            user.set_full_name(a["path"], name, lambda e: self.done(e, "The name was not changed."))

    def picture(self, a):
        path, _ = QFileDialog.getOpenFileName(self.win, "Choose a picture", user_folder("PICTURES") or HOME, "Pictures (*.jpg *.jpeg *.png *.webp *.bmp *.gif)")
        if path:
            self.use_picture(a, path)

    def use_picture(self, a, path):
        def ready(out, error):
            if error:
                self.win.complain(error, "The picture was not changed.")
            else:
                user.set_icon(a["path"], out, lambda e: self.done(e, "The picture was not changed."))
        system.work(lambda: square_picture(path), ready)

    def set_language(self, a, code):
        user.set_language(a["path"], code, lambda e: self.done(e, "The language was not changed."))

    def set_auto(self, a, on):
        if on and not self.win.ask(f"Sign in {name_of(a)} automatically?", "Anyone who turns this PC on can then use this account and see its files.", yes="Turn on"):
            self.seen = None
            self.load()
            return
        user.set_automatic_login_of(a["path"], on, lambda e: self.done(e, "This was not changed."))

    def next_sign_in(self, a):
        if self.win.ask("Set a new password at the next sign-in?", f"{name_of(a)} chooses a password when they next sign in. Until then no password is needed for this account.", yes="Continue"):
            user.set_password(a["path"], "", lambda e: self.done(e, "The password was not reset."))

    def set_type(self, a, kind):
        if kind == user.STANDARD and a.get("AccountType") == user.ADMIN and not self.win.ask(
                f"Make {name_of(a)} a standard user?", "They can then no longer change the system, install apps or manage accounts.", yes="Change"):
            self.seen = None
            self.load()
            return
        user.set_type(a["path"], kind, lambda e: self.done(e, "The account type was not changed."))

    def set_password(self, a):
        d = FluentDialog("Change password", self.win, width=400)
        d.text(f"Choose a new password for {name_of(a)}. Files that they protected with the old one stay locked.")
        fields, complaint = password_fields(d)
        wrong = d.text("", 12, colour="danger")
        ok = d.button("Change", accent=True, fn=lambda: d.finish(True))
        d.button("Cancel")

        def look():
            wrong.setText(complaint())
            ok.setEnabled(bool(len(fields[0].text()) >= SHORTEST and fields[0].text() == fields[1].text()))
        for f in fields[:2]:
            f.textChanged.connect(look)
        look()
        fields[0].setFocus()
        if not d.run():
            return
        password = fields[0].text()
        for f in fields[:2]:
            f.clear()
        user.set_password(a["path"], password, lambda e: self.done(e, "The password was not changed."))

    def remove(self, a):
        name = name_of(a)
        d = FluentDialog("Remove account", self.win, width=440)
        d.text(f"Remove {name}?", 20, QFont.DemiBold)
        d.text(f"You can delete the account together with everything in its home folder ({a.get('HomeDirectory') or 'their files'}), "
               "or delete the account and leave the files on this PC.")
        d.text("Deleted files cannot be brought back.", 12, colour="text2")
        d.button("Delete account and files", "files")
        d.button("Keep files", "keep")
        d.button("Cancel", accent=True)
        choice = d.run()
        if choice not in ("files", "keep"):
            return
        if choice == "files" and not self.win.ask(f"Delete {name}’s files?", "All their documents, pictures and settings are deleted for good.", yes="Delete", danger=True):
            return
        user.delete(a["Uid"], choice == "files", lambda e: self.done(e, "The account was not removed."))


class Card(Expander):
    def __init__(self, page, a, open_, last_admin=False):
        kind = dict(KINDS).get(a.get("AccountType"), "Standard user")
        line = ", ".join([kind] + ["signed in"] * bool(a.get("online")))
        super().__init__("", name_of(a), line, open_=open_, picture=lambda size, dpr: face(a, size, dpr))
        self.account = a
        self.kind = DropButton(KINDS, a.get("AccountType", user.STANDARD))
        self.kind.chosen.connect(lambda v: page.set_type(a, v))
        self.kind.setEnabled(not last_admin)
        only = ". The only administrator, so this stays" if last_admin else ""
        self.row("Account type", f"Sign-in name: {a.get('UserName', '')}{only}", self.kind)
        rename = PushButton("Change name")
        rename.clicked.connect(lambda: page.rename(a))
        self.row("Full name", a.get("RealName", ""), rename)
        browse = PushButton("Choose picture")
        browse.clicked.connect(lambda: page.picture(a))
        self.row("Account picture", "", browse)
        b = PushButton("Change password")
        b.clicked.connect(lambda: page.set_password(a))
        later = PushButton("Set at next sign-in")
        later.clicked.connect(lambda: page.next_sign_in(a))
        later.setEnabled(a.get("PasswordMode") != user.AT_SIGN_IN)
        self.row("Password", "To be chosen at the next sign-in" if a.get("PasswordMode") == user.AT_SIGN_IN else "", [later, b])
        self.auto = Switch(bool(a.get("AutomaticLogin")))
        self.auto.clicked.connect(lambda v: page.set_auto(a, v))
        self.row("Sign in automatically", "Start this PC with this account without a password", self.auto)
        if page.languages:
            now = locales.plain(a.get("Language") or "")
            choices = [("", "Same as the system")] + [(c, locales.name(c)) for c in page.languages]
            self.language = DropButton(choices if now in dict(choices) else choices + [(now, locales.name(now))], now)
            self.language.chosen.connect(lambda v: page.set_language(a, v))
            self.row("Language", "Used after the next sign-in", self.language)
        when = a.get("LoginTime", 0)
        self.row("Last sign-in", QLocale().toString(QDateTime.fromSecsSinceEpoch(when), QLocale.ShortFormat) if when > 0 else "Not known")
        gone = PushButton("Remove")
        gone.clicked.connect(lambda: page.remove(a))
        gone.setEnabled(not a.get("online") and not last_admin)
        self.row("Account and data", "The only administrator can't be removed" if last_admin else
                 "They have to sign out before the account can be removed" if a.get("online") else "", gone)
