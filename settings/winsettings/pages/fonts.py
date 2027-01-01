"""Personalization > Fonts."""
import os

from PyQt5.QtCore import QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen
from PyQt5.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from .. import fonts, system
from ..controls import InfoBar, Label, Page, PickDialog, Scroll, Slider, Spinner, keyboard_used
from ..icons import glyph
from ..system import INTERFACE, WM, G
from ..theme import T
from ..widgets import FluentDialog, PushButton, TextField, elide, focus_ring, rounded

PANGRAM = "The quick brown fox jumps over the lazy dog"
USED = (("font-name", "Interface font", "Menus, buttons and window contents of apps"),
        ("document-font-name", "Document font", "Text of documents that do not choose their own"),
        ("monospace-font-name", "Monospace font", "Terminals and code"))
_samples = {}


def sample_of(family):
    """A line this font can write: English, or the sample of its own script."""
    if family not in _samples:
        db = QFontDatabase()
        systems = db.writingSystems(family)
        _samples[family] = PANGRAM if not systems or QFontDatabase.Latin in systems else db.writingSystemSample(systems[0]) or PANGRAM
    return _samples[family]


def split_font(value):
    """("Ubuntu Sans", 11) from "Ubuntu Sans 11"."""
    name, _, size = value.rpartition(" ")
    try:
        float(size)
        return name, size
    except ValueError:
        return value, "11"


def font_of(family, style, px):
    f = QFontDatabase().font(family, style, 12) if style else QFont(family)
    if f.family() != family:
        f.setFamily(family)
    f.setPixelSize(px)
    return f


def style_order(style):
    s = style.lower()
    weights = ("thin", "extralight", "light", "semilight", "book", "regular", "medium", "semibold", "bold", "extrabold", "black")
    plain = s.replace(" ", "").replace("italic", "").replace("oblique", "")
    weight = next((i for i, w in enumerate(weights) if plain.endswith(w)), 5)
    return ("condensed" in s or "cond" in s, weight, "italic" in s or "oblique" in s, s)


class DropZone(QWidget):
    """Where font files are dropped, with a button for choosing them."""

    def __init__(self, browse):
        super().__init__()
        self.over = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(60, 14, 16, 14)
        words = QVBoxLayout()
        words.setSpacing(1)
        words.addWidget(Label("Add fonts", 14, weight=QFont.DemiBold))
        words.addWidget(Label("Drag and drop .ttf or .otf files here to install them for your account", 12, "text2", wrap=True))
        lay.addLayout(words, 1)
        self.button = PushButton("Browse files")
        self.button.clicked.connect(browse)
        lay.addWidget(self.button)
        self.setMinimumHeight(72)
        T.changed.connect(self.update)

    def set_over(self, on):
        self.over = on
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rounded(p, self.rect(), 6, T.band_fill if self.over else T.card)
        p.setPen(QPen(T.accent if self.over else T.text3, 1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 6, 6)
        p.drawPixmap(20, (self.height() - 24) // 2, glyph("download", 24, T.accent, self.devicePixelRatioF(), True))


class FontGrid(QWidget):
    """Cards of font families. Only what can be seen is painted, so thousands are no burden."""
    chosen = pyqtSignal(str)
    H, GAP = 104, 6

    def __init__(self, page):
        super().__init__()
        self.page, self.items, self.at, self.over, self.cols = page, [], 0, None, 1
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Available fonts")
        T.changed.connect(self.update)

    def show_items(self, items):
        """items: (family, number of styles)."""
        self.items, self.at, self.over = items, 0, None
        self._fit()
        self.update()

    def _fit(self):
        self.cols = max(1, min(3, self.width() // 300))
        rows = (len(self.items) + self.cols - 1) // self.cols
        self.setFixedHeight(max(0, rows * (self.H + self.GAP) - self.GAP))

    def resizeEvent(self, e):
        if e.size().width() != e.oldSize().width():
            self._fit()
            self.update()

    def rect_of(self, n):
        w = (self.width() - (self.cols - 1) * self.GAP) / self.cols
        col, row = n % self.cols, n // self.cols
        x = round(col * (w + self.GAP))
        return QRect(x, row * (self.H + self.GAP), round((col + 1) * (w + self.GAP)) - self.GAP - x, self.H)

    def at_pos(self, pos):
        row = pos.y() // (self.H + self.GAP)
        for n in range(row * self.cols, min(len(self.items), (row + 1) * self.cols)):
            if self.rect_of(n).contains(pos):
                return n
        return None

    def paintEvent(self, e):
        p = QPainter(self)
        step = self.H + self.GAP
        first, last = max(0, e.rect().top() // step), e.rect().bottom() // step
        small = T.font(12)
        for n in range(first * self.cols, min(len(self.items), (last + 1) * self.cols)):
            family, styles = self.items[n]
            r = self.rect_of(n)
            rounded(p, r, 5, T.card_hover if n == self.over else T.card, T.card_border)
            inner = r.adjusted(16, 10, -16, -10)
            sample = font_of(family, "", 24)
            p.save()
            p.setClipRect(inner.adjusted(0, 0, 0, -26))
            p.setFont(sample)
            p.setPen(T.text)
            p.drawText(inner.adjusted(0, 0, 0, -26), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine, elide(sample, sample_of(family), inner.width()))
            p.restore()
            count = f"{styles} style{'s' * (styles != 1)}"
            p.setFont(small)
            p.setPen(T.text2)
            p.drawText(QRect(inner.x(), inner.bottom() - 17, inner.width(), 18), Qt.AlignVCenter | Qt.AlignRight, count)
            p.setPen(T.text)
            p.drawText(QRect(inner.x(), inner.bottom() - 17, inner.width() - 66, 18), Qt.AlignVCenter, elide(small, family, inner.width() - 66))
            if n == self.at and self.hasFocus() and keyboard_used():
                focus_ring(p, r, 5)

    def mouseMoveEvent(self, e):
        n = self.at_pos(e.pos())
        if n != self.over:
            self.over = n
            self.update()

    def leaveEvent(self, _):
        self.over = None
        self.update()

    def mouseReleaseEvent(self, e):
        n = self.at_pos(e.pos())
        if n is not None and e.button() == Qt.LeftButton:
            self.at = n
            self.chosen.emit(self.items[n][0])

    def keyPressEvent(self, e):
        k = e.key()
        moves = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -self.cols, Qt.Key_Down: self.cols, Qt.Key_PageUp: -self.cols * 4,
                 Qt.Key_PageDown: self.cols * 4, Qt.Key_Home: -len(self.items), Qt.Key_End: len(self.items)}
        if k in moves and self.items:
            self.at = max(0, min(len(self.items) - 1, self.at + moves[k]))
            r = self.rect_of(self.at)
            y = self.mapTo(self.page.sheet, r.topLeft()).y()
            self.page.ensureVisible(0, y + self.H // 2, 0, self.H // 2 + 12)
            self.update()
        elif k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self.items:
            self.chosen.emit(self.items[self.at][0])
        else:
            super().keyPressEvent(e)


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.text, self.shown = "", QFont()
        self.setFixedHeight(132)

    def say(self, text, font):
        self.text, self.shown = text, font
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        rounded(p, self.rect(), 5, T.card, T.card_border)
        p.setFont(self.shown)
        p.setPen(T.text)
        p.setClipRect(self.rect().adjusted(12, 6, -12, -6))
        p.drawText(self.rect().adjusted(14, 8, -14, -8), Qt.AlignVCenter | Qt.TextWordWrap, self.text)


class Styles(QWidget):
    """The styles of a family, each written in itself."""
    picked = pyqtSignal(str)
    H = 34

    def __init__(self, family, styles):
        super().__init__()
        self.setObjectName("sheet")
        self.family, self.styles = family, styles
        self.at = styles.index("Regular") if "Regular" in styles else 0
        self.setFixedHeight(len(styles) * self.H)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Styles")

    def paintEvent(self, e):
        p = QPainter(self)
        for n in range(max(0, e.rect().top() // self.H), min(len(self.styles), e.rect().bottom() // self.H + 1)):
            r = QRect(0, n * self.H, self.width() - 14, self.H - 2)
            if n == self.at:
                rounded(p, r, 4, T.subtle_checked)
                rounded(p, QRectF(r.x(), r.center().y() - 8, 3, 16), 1.5, T.accent)
            sample = font_of(self.family, self.styles[n], 15)
            p.setFont(sample)
            p.setPen(T.text)
            p.drawText(r.adjusted(14, 0, -150, 0), Qt.AlignVCenter | Qt.TextSingleLine, elide(sample, sample_of(self.family), r.width() - 164))
            p.setFont(T.font(12))
            p.setPen(T.text2)
            p.drawText(r.adjusted(r.width() - 140, 0, -8, 0), Qt.AlignVCenter | Qt.AlignRight, elide(T.font(12), self.styles[n], 132))
            if n == self.at and self.hasFocus() and keyboard_used():
                focus_ring(p, r, 4)

    def choose(self, n):
        self.at = max(0, min(len(self.styles) - 1, n))
        self.picked.emit(self.styles[self.at])
        self.update()

    def mousePressEvent(self, e):
        self.choose(e.y() // self.H)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            self.choose(self.at + (1 if e.key() == Qt.Key_Down else -1))
        else:
            super().keyPressEvent(e)


class FontDialog(FluentDialog):
    """One family: a preview of any size, its styles and where it lives."""

    def __init__(self, page, family, entry, shares):
        super().__init__(family, page.win, width=520)
        self.family = family
        names = sorted(entry["styles"], key=style_order)
        self.files = sorted(entry["files"])
        self.preview = Preview()
        self.body.addWidget(self.preview)
        row = QHBoxLayout()
        self.sample = TextField(sample_of(family))
        self.sample.setAccessibleName("Preview text")
        self.sample.setPlaceholderText("Type to preview")
        self.sample.setCursorPosition(0)
        self.size = Slider(12, 96, 32, text=lambda v: f"{v:.0f} px", width=130)
        self.size.setAccessibleName("Preview size")
        row.addWidget(self.sample, 1)
        row.addWidget(self.size)
        self.body.addLayout(row)
        self.styles = Styles(family, names)
        scroll = Scroll()
        scroll.setFixedHeight(min(5, len(names)) * Styles.H)
        scroll.setWidget(self.styles)
        self.body.addWidget(scroll)
        QTimer.singleShot(0, lambda: scroll.ensureVisible(0, self.styles.at * Styles.H + Styles.H // 2, 0, 2 * Styles.H))
        where = os.path.dirname(self.files[0])
        self.text(elide(T.font(12), f"{len(self.files)} file{'s' * (len(self.files) != 1)} in {where}", 470, Qt.ElideMiddle), 12, colour="text2", wrap=False)
        self.mine = any(fonts.own(f) for f in self.files)
        if self.mine:
            if not all(fonts.own(f) for f in self.files):
                self.text("A copy is also installed for everyone on this PC. Uninstalling removes only yours.", 12, colour="text2")
            if shares:
                self.text(f"Its files also hold: {', '.join(shares[:4])}. Uninstalling removes these too.", 12, colour="text2")
            self.button("Uninstall", "uninstall")
        else:
            self.text("Installed for everyone on this PC, so it is removed with the system's package manager.", 12, colour="text2")
        self.button("Close", accent=True)
        self.styles.picked.connect(lambda _: self.sync())
        self.size.moved.connect(lambda _: self.sync())
        self.sample.textChanged.connect(lambda _: self.sync())
        self.sync()

    def sync(self):
        style = self.styles.styles[self.styles.at]
        self.preview.say(self.sample.text() or sample_of(self.family), font_of(self.family, style, int(self.size.value)))


class Fonts(Page):
    def build(self):
        self.families, self.busy, self.again = {}, False, False
        self.zone = self.add(DropZone(self.browse))
        self.status = self.add(InfoBar())
        used = self.expander("text", "Fonts used by the desktop", "Interface, documents and monospace")
        self.used = {}
        schema = G(INTERFACE)
        for key, title, text in USED:
            if not schema.has(key):
                continue
            b = PushButton("", chevron=True)
            b.setAccessibleName(title)
            b.clicked.connect(lambda _, k=key, t=title: self.pick(k, t))
            used.row(title, text, b)
            self.used[key] = b
            self.bind(schema, key, lambda v, b=b: (b.setText(split_font(v)[0]), b.updateGeometry()), b)
        reset = PushButton("Reset")
        reset.clicked.connect(lambda: [schema.reset(k) for k in self.used])
        self.held(reset, schema, *self.used)
        used.row("Default fonts", "Go back to the fonts the system came with", reset)
        used.setVisible(bool(self.used))
        self.rendering(schema)
        head = QWidget()
        lay = QHBoxLayout(head)
        lay.setContentsMargins(2, 18, 0, 4)
        lay.addWidget(Label("Available fonts", 14, weight=QFont.DemiBold))
        self.count = Label("", 12, "text2")
        lay.addWidget(self.count)
        lay.addStretch(1)
        self.find = TextField()
        self.find.setPlaceholderText("Search fonts")
        self.find.setAccessibleName("Search fonts")
        self.find.setClearButtonEnabled(True)
        self.find.setMaximumWidth(280)
        self.find.textChanged.connect(lambda _: self.filter())
        lay.addWidget(self.find, 1)
        self.add(head)
        self.spin = Spinner(28)
        self.add(self.spin)
        self.col.setAlignment(self.spin, Qt.AlignHCenter)
        self.none = self.add(Label("", 14, "text2"))
        self.none.setAlignment(Qt.AlignHCenter)
        self.none.setContentsMargins(0, 24, 0, 0)
        self.none.hide()
        self.grid = self.add(FontGrid(self))
        self.grid.chosen.connect(self.details)
        self.viewport().setAcceptDrops(True)

    def rendering(self, s):
        """What Windows calls ClearType."""
        keys = ("font-antialiasing", "font-hinting", "font-rgba-order")
        if not any(s.has(k) for k in keys):
            return
        card = self.expander("eye", "Text rendering", "How sharp and how smooth text looks, as ClearType on Windows")
        self.choice("", "Smooth edges", "Subpixel suits most flat screens; grayscale suits high resolutions and turned screens", s, keys[0],
                    [("rgba", "Subpixel"), ("grayscale", "Grayscale"), ("none", "Off")], into=card)
        self.choice("", "Fit letters to the pixels", "More is sharper, less keeps the shape of the letters", s, keys[1],
                    [("none", "Off"), ("slight", "Slightly"), ("medium", "Medium"), ("full", "Fully")], into=card)
        order = self.choice("", "Order of the colors in a pixel", "Change it when letters have colored edges", s, keys[2],
                            [("rgb", "Red, green, blue"), ("bgr", "Blue, green, red"), ("vrgb", "Red above blue"), ("vbgr", "Blue above red"), ("rgba", "Chosen by the system")], into=card)
        if order:
            self.bind(s, keys[0], lambda v: order.setEnabled(v == "rgba"))
        w = G(WM)
        if w.has("titlebar-font"):
            b = PushButton("", chevron=True)
            b.setAccessibleName("Title bar font")
            b.clicked.connect(lambda: self.pick("titlebar-font", "Title bar font", w))
            card.row("Title bar font", "For windows whose title bar is drawn by the desktop", b)
            self.bind(w, "titlebar-font", lambda v: (b.setText(split_font(v)[0]), b.updateGeometry()), b)
        reset = PushButton("Reset")
        reset.clicked.connect(lambda: ([s.reset(k) for k in keys], w.reset("titlebar-font"), w.reset("titlebar-uses-system-font")))
        self.held(reset, s, *keys)
        card.row("Default rendering", "Go back to what the system came with", reset)

    def opened(self):
        self.load()

    def load(self):
        def got(found, error):
            self.spin.hide()
            found = found or {}
            if error:
                self.status.say("The list of fonts could not be read.", "danger")
            if found != self.families or not found:
                self.families = found
                self.filter()
        system.work(fonts.listing, got)

    def filter(self):
        words = self.find.text().casefold().split()
        items = [(f, len(e["styles"])) for f, e in self.families.items() if all(w in f.casefold() for w in words)]
        self.grid.show_items(items)
        self.count.setText(f"{len(items)} of {len(self.families)}" if words else f"{len(items)}" if items else "")
        self.none.setText("No fonts match your search" if words else "No fonts were found")
        self.none.setVisible(not items and self.spin.isHidden())

    # -- installing
    def browse(self):
        from ..disk import HOME, user_folder
        paths, _ = QFileDialog.getOpenFileNames(self.win, "Add fonts", user_folder("DOWNLOAD") or HOME, "Fonts (*.ttf *.otf *.ttc *.otc)")
        if paths:
            self.install(paths)

    @staticmethod
    def dropped(e):
        return [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile() and u.toLocalFile().lower().endswith(fonts.KINDS)]

    def dragEnterEvent(self, e):
        if self.dropped(e):
            e.acceptProposedAction()
            self.zone.set_over(True)

    def dragMoveEvent(self, e):
        if self.dropped(e):
            e.acceptProposedAction()

    def dragLeaveEvent(self, _):
        self.zone.set_over(False)

    def dropEvent(self, e):
        self.zone.set_over(False)
        paths = self.dropped(e)
        if paths:
            e.acceptProposedAction()
            self.install(paths)

    def install(self, paths):
        if self.busy:
            return
        self.busy = True
        self.zone.button.setEnabled(False)
        self.status.say("Installing fonts…", "info")

        def got(value, error):
            self.busy = False
            self.zone.button.setEnabled(True)
            if error:
                self.status.say(f"The fonts were not installed. {error}", "danger")
                return
            done, bad = value
            for path in done:
                QFontDatabase.addApplicationFont(path)      # this program's list was made before
            _samples.clear()
            said = []
            if done:
                said.append(f"Installed {len(done)} font file{'s' * (len(done) != 1)}.")
            said += [f"{name}: {why}." for name, why in bad[:4]]
            self.status.say(" ".join(said), "caution" if bad else "ok")
            self.load()
        system.work(lambda: fonts.install(paths), got)

    # -- one family
    def details(self, family):
        entry = self.families.get(family)
        if not entry:
            return
        shares = [f for f, e in self.families.items() if f != family and entry["files"] & e["files"]]
        d = FontDialog(self, family, entry, shares)
        if d.run() == "uninstall":
            self.uninstall(family, d.files)

    def uninstall(self, family, files):
        if not self.win.ask("Uninstall font", f"Uninstall {family}?", "Its files are removed from your font folder. Apps that use it show another font.", "Uninstall", True):
            return

        def got(removed, error):
            done = f"{family} was uninstalled." if not error and len(removed) == len(files) else f"Your files of {family} were removed. The copy installed for everyone stays."
            self.status.say(f"{family} was not uninstalled. {error}" if error else done, "danger" if error else "ok")
            self.load()
        system.work(lambda: fonts.remove(files), got)

    def pick(self, key, title, schema=None):
        schema = schema or G(INTERFACE)
        now, size = split_font(schema.get(key))
        mono = key.startswith("monospace")
        items = [(f, f, "") for f, e in self.families.items() if e["mono"] or not mono]
        if not items:
            return
        family = PickDialog(self.win, title, items, now).run()
        if family:
            schema.set(key, f"{family} {size}")
            if key == "titlebar-font":
                schema.set("titlebar-uses-system-font", False)      # or the choice is ignored
