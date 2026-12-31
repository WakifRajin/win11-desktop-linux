"""Pieces that more than one page shows."""
from PyQt5.QtCore import QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath
from PyQt5.QtWidgets import QAbstractButton, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import machine, system
from .controls import Label, ask_text, draw_cover, keyboard_used
from .icons import art
from .pictures import thumb, wallpaper
from .system import BACKGROUND, G
from .theme import T
from .widgets import LinkButton, elide, focus_ring, rounded


class Panel(QWidget):
    """A plain card that holds anything."""

    def paintEvent(self, _):
        rounded(QPainter(self), self.rect(), 5, T.card, T.card_border)


class ScreenPicture(QWidget):
    """A small screen with the current background and, larger, a hint of the desktop."""

    def __init__(self, w=132, h=82, desktop=False):
        super().__init__()
        self.setFixedSize(w, h)
        self.pm, self.colour, self.desktop, self.own = None, None, desktop, ""
        G(BACKGROUND).changed.connect(lambda _: self.load())
        T.changed.connect(self.load)
        self.load()

    def show_picture(self, path):
        """Another one than the background."""
        self.own = path
        self.load()

    def load(self):
        path, self.colour = (self.own, None) if self.own else wallpaper()
        if self.colour is None:
            thumb(path, (self.width(), self.height()), self._have)
        self.update()

    def _have(self, pm):
        self.pm = pm
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.save()
        p.setClipPath(path)
        if self.colour is not None:
            p.fillRect(r, QColor(self.colour))
        elif self.pm is not None:
            draw_cover(p, r, self.pm)
        else:
            p.fillRect(r, T.control)
        if self.desktop:
            self._desktop(p, r)
        p.restore()
        rounded(p, self.rect(), 7, None, QColor("#4A4A4A" if T.dark else "#8A8F96"))
        rounded(p, self.rect().adjusted(1, 1, -1, -1), 6, None, QColor("#101010" if T.dark else "#33383E"))

    def _desktop(self, p, r):
        """A window and the taskbar in the current colours."""
        bar = QRectF(r.x(), r.bottom() - 12, r.width(), 12)
        p.fillRect(bar, QColor(32, 32, 32, 245) if T.dark else QColor(238, 241, 246, 245))
        from .system import taskbar
        left = taskbar().get("alignment") == "left"
        x = r.x() + 8 if left else r.center().x() - 26
        for i, c in enumerate(("#4CC2FF", "#FFC03A", "#35B8C8", "#8FA3B8", "#C93A1B")):
            rounded(p, QRectF(x + i * 11, bar.y() + 3, 6, 6), 1.5, QColor(c))
        win = QRectF(r.x() + r.width() * .42, r.y() + r.height() * .16, r.width() * .48, r.height() * .52)
        rounded(p, win, 5, QColor("#2B2B2B") if T.dark else QColor("#FBFCFD"), QColor("#4A4A4A" if T.dark else "#C4C7CC"))
        p.setFont(T.font(10))
        p.setPen(T.text)
        p.drawText(win.adjusted(8, 5, 0, 0), Qt.AlignLeft | Qt.AlignTop, "Aa")
        for i, k in enumerate((.72, .5, .62)):
            rounded(p, QRectF(win.x() + 8, win.y() + 24 + i * 10, (win.width() - 16) * k, 3.5), 1.7, T.text3)
        from . import looks
        choices, now = looks.accents()
        accent = next((QColor(c[2]) for c in choices if c[0] == now), T.accent)
        rounded(p, QRectF(win.right() - 38, win.bottom() - 17, 30, 10), 2.5, accent)


class StatusButton(QAbstractButton):
    """Icon, title and one line, at the right of the device header."""

    def __init__(self, picture, title, text=""):
        super().__init__()
        self.picture, self.line = picture, text
        self.setText(title)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        T.changed.connect(self.update)

    def say(self, title, line):
        self.setText(title)
        self.line = line
        self.setAccessibleName(f"{title}, {line}")
        self.update()

    def sizeHint(self):
        return QSize(196, 56)

    def paintEvent(self, _):
        p = QPainter(self)
        if self.underMouse():
            rounded(p, self.rect(), 5, T.nav_down if self.isDown() else T.nav_over)
        p.drawPixmap(10, 14, art(self.picture, 28, self.devicePixelRatioF()))
        w = self.width() - 58
        p.setFont(T.font())
        p.setPen(T.text)
        p.drawText(50, 9, w, 20, Qt.AlignVCenter, elide(T.font(), self.text(), w))
        p.setFont(T.font(12))
        p.setPen(T.text2)
        p.drawText(50, 29, w, 18, Qt.AlignVCenter, elide(T.font(12), self.line, w))
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect(), 5)


def good_host_name(text):
    import re
    if len(text) > 63:
        return "A name can have at most 63 characters."
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?", text):
        return "Use letters, digits and hyphens, without spaces."
    return ""


def rename_pc(win, then=lambda: None):
    from gi.repository import GLib
    name = ask_text(win, "Rename your PC", "You can use a combination of letters, hyphens, and numbers. Your computer will ask for a password.\n"
                    f"Current PC name: {machine.host()}", machine.host(), "Rename", good_host_name)
    if not name or name == machine.host():
        return

    def done(_, error):
        win.complain(error, "This PC was not renamed.")
        then()
    system.call(system.SYSTEM, "org.freedesktop.hostname1", "/org/freedesktop/hostname1", "org.freedesktop.hostname1", "SetStaticHostname",
                GLib.Variant("(sb)", (name, True)), done, write=True, timeout=120000)


class DeviceHeader(QWidget):
    """The picture, name and model of this PC, with the network and updates beside them."""

    def __init__(self, page):
        super().__init__()
        self.win = win = page.win
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 14)
        lay.setSpacing(16)
        lay.addWidget(ScreenPicture())
        words = QVBoxLayout()
        words.setSpacing(2)
        self.name = Label(machine.host(), 20, weight=QFont.DemiBold)
        self.model = Label(machine.model() or machine.os_name(), 12, "text2")
        rename = LinkButton("Rename")
        rename.setFocusPolicy(Qt.TabFocus)
        rename.clicked.connect(lambda: rename_pc(win, self.sync))
        words.addStretch(1)
        words.addWidget(self.name)
        words.addWidget(self.model)
        words.addWidget(rename, 0, Qt.AlignLeft)
        words.addStretch(1)
        lay.addLayout(words, 1)
        self.net = StatusButton("network", "Network", "")
        self.net.clicked.connect(lambda: win.go("network"))
        self.upd = StatusButton("update", "System Update", "")
        self.upd.clicked.connect(lambda: win.go("update"))
        lay.addWidget(self.net)
        lay.addWidget(self.upd)
        from . import net, updates
        net.N.changed.connect(self.sync)
        updates.U.changed.connect(self.sync)
        page.only_wide(self.net, 620)
        page.only_wide(self.upd, 790)
        net.N.start()
        self.sync()

    def sync(self):
        from . import net, updates
        self.name.setText(machine.host())
        self.net.say(*net.N.summary())
        self.upd.say("System Update", updates.U.when())
