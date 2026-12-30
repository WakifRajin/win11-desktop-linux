"""Windows with several fields, and lists of facts."""
from PyQt5.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import QApplication, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget

from . import screens
from .controls import DropButton, Label, Scroll, Switch
from .theme import T
from .widgets import Check, FlatButton, FluentDialog, PushButton, TextField, rounded


class SecretField(TextField):
    """A password, with an eye at its end that shows it."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setEchoMode(QLineEdit.Password)
        self.eye = FlatButton("eye", "", "Show or hide the password", parent=self, size=14, height=26, mono=True, pad=7)
        self.eye.setFocusPolicy(Qt.NoFocus)
        self.eye.setCursor(Qt.ArrowCursor)
        self.eye.clicked.connect(lambda: self.setEchoMode(QLineEdit.Password if self.echoMode() == QLineEdit.Normal else QLineEdit.Normal))
        self.setTextMargins(0, 0, 30, 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.eye.sizeHint().width()
        self.eye.setGeometry(self.width() - w - 3, (self.height() - 26) // 2, w, 26)


class FileField(QWidget):
    """The path of a file, with a button to choose it."""

    def __init__(self, text="", title="Choose a file", kinds="All files (*)"):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.line, browse = TextField(text), PushButton("Browse")
        self.textChanged = self.line.textChanged
        lay.addWidget(self.line, 1)
        lay.addWidget(browse)

        def choose():
            path, _ = QFileDialog.getOpenFileName(self.window(), title, "", kinds)
            if path:
                self.line.setText(path)
        browse.clicked.connect(choose)
        self.setFocusProxy(self.line)

    def text(self):
        return self.line.text()

    def setText(self, text):
        self.line.setText(text)

    def setAccessibleName(self, name):
        super().setAccessibleName(name)
        self.line.setAccessibleName(name)


class Form(FluentDialog):
    """Named fields below each other; it scrolls when the screen is too low. run() gives {key: value} or None.

    check(values) returns what is wrong, or "". shape(values) may call show() to hide what does not apply.
    """

    def __init__(self, win, title, ok="Save", text="", width=460, check=None, shape=None):
        super().__init__(title, win, width=width)
        self.look, self.shape, self.fields, self.touched = check, shape, {}, False
        self.scroll, self.sheet = Scroll(), QWidget(objectName="sheet")
        self.col = QVBoxLayout(self.sheet)
        self.col.setContentsMargins(0, 0, 14, 0)
        self.col.setSpacing(4)
        self.scroll.setWidget(self.sheet)
        self.body.setContentsMargins(24, 12, 10, 14)
        self.body.addWidget(self.scroll)
        if text:
            self.words(text)
        self.wrong = Label("", 12, "danger", wrap=True)
        self.wrong.setMinimumHeight(18)
        self.body.addWidget(self.wrong)
        self.go = self.button(ok, accent=True, fn=self.accept)
        self.button("Cancel")

    # -- contents
    def words(self, text, colour="text", px=14):
        lab = Label(text, px, colour, wrap=True)
        lab.setContentsMargins(0, 0, 0, 6)
        self.col.addWidget(lab)
        return lab

    def heading(self, key, text):
        lab = Label(text, 14, weight=63)
        lab.setContentsMargins(0, 10, 0, 2)
        self.col.addWidget(lab)
        self.fields[key] = (None, lab, None, None)
        return lab

    def _add(self, key, label, widget, read, changed):
        lab = Label(label, 12, "text2") if label else None
        if lab:
            lab.setContentsMargins(0, 6, 0, 0)
            self.col.addWidget(lab)
        widget.setAccessibleName(label)
        self.col.addWidget(widget)
        self.fields[key] = (lab, widget, read, None)
        changed.connect(lambda *_: self.refresh(True))
        return widget

    def field(self, key, label, value="", secret=False, hint=""):
        f = (SecretField if secret else TextField)(str(value or ""))
        f.setPlaceholderText(hint)
        f.returnPressed.connect(lambda: self.go.isEnabled() and self.accept())
        return self._add(key, label, f, lambda: f.text() if secret else f.text().strip(), f.textChanged)

    def file(self, key, label, value="", kinds="All files (*)"):
        f = FileField(str(value or ""), label, kinds)
        return self._add(key, label, f, lambda: f.text().strip(), f.textChanged)

    def choice(self, key, label, choices, value):
        d = DropButton(choices, value if any(c == value for c, _ in choices) else choices[0][0], most=500)
        d.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        return self._add(key, label, d, lambda: d.value, d.chosen)

    def check(self, key, text, on=False):
        c = Check(text)
        c.setChecked(bool(on))
        self._add(key, "", c, c.isChecked, c.toggled)
        c.setAccessibleName(text)
        return c

    def switch(self, key, text, on=False):
        hold, s = QWidget(), Switch(bool(on))
        lay = QHBoxLayout(hold)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(Label(text, wrap=True), 1)
        lay.addWidget(s)
        self._add(key, "", hold, s.isChecked, s.toggled)
        s.setAccessibleName(text)
        return s

    def show_only(self, **which):
        """key=False hides a field with its label."""
        for key, on in which.items():
            for w in self.fields[key][:2]:
                if w is not None:
                    w.setVisible(bool(on))

    def values(self):
        return {k: read() for k, (_, _, read, _) in self.fields.items() if read}

    # -- behaviour
    def refresh(self, touched=False):
        self.touched = self.touched or touched
        v = self.values()
        if self.shape:
            self.shape(v)
        bad = self.look(v) if self.look else ""
        self.go.setEnabled(not bad)
        self.wrong.setText(bad if self.touched and bad else "")
        self.fit()

    def accept(self):
        v = self.values()
        if not (self.look and self.look(v)):
            self.finish(v)

    def fit(self):
        self.col.activate()
        area = screens.room()
        inner = self.width() - 2 * self.SHADOW - 34
        want = self.col.heightForWidth(inner) if self.col.hasHeightForWidth() else self.col.sizeHint().height()
        h = max(60, min(want, area.height() - 230))
        if h != self.scroll.height() or self.scroll.minimumHeight() != h:
            self.scroll.setFixedHeight(h)
            if self.isVisible():
                QTimer.singleShot(0, self._shrink)

    def _shrink(self):
        try:
            self.fit_size()
            low = self.y() + self.height() - self.SHADOW - screens.room().bottom()
            if low > 0:         # it grew over the edge of the screen
                self.move(self.x(), max(screens.room().top() - self.SHADOW, self.y() - low))
        except RuntimeError:
            pass

    def open(self):
        self.refresh()
        first = next((w for _, w, read, _ in self.fields.values() if read and w.isEnabledTo(self) and not w.isHidden()), None)
        if first is not None:
            QTimer.singleShot(0, first.setFocus)
        return super().open()


class Facts(QWidget):
    """Names and values side by side, below each other when it is narrow. The values can be selected."""

    def __init__(self, copy=True):
        super().__init__()
        self.pairs, self.labels, self.stacked, self.first, self.inside = [], [], None, False, True
        outer = QHBoxLayout(self)
        outer.setContentsMargins(52, 12, 16, 14)
        outer.setSpacing(12)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(20)
        outer.addLayout(self.grid, 1)
        self.copy = PushButton("Copy")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText("\n".join(f"{k}:\t{v}" for k, v in self.pairs)))
        outer.addWidget(self.copy, 0, Qt.AlignTop)
        self.copy.setVisible(copy)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        T.changed.connect(self.update)

    def set_pairs(self, pairs):
        pairs = [(k, str(v)) for k, v in pairs]
        if pairs == self.pairs:
            return
        if [k for k, _ in pairs] == [k for k, _ in self.pairs]:     # only values changed: a selection elsewhere stays
            for (_, lab), (_, v) in zip(self.labels, pairs):
                lab.setText(v)
        else:
            for pair in self.labels:
                for lab in pair:
                    lab.hide()
                    lab.setParent(None)
                    lab.deleteLater()
            self.labels = []
            for k, v in pairs:
                a, b = Label(k + ":", wrap=True), Label(v, 14, "text2", wrap=True)
                b.setTextInteractionFlags(Qt.TextSelectableByMouse)
                b.setCursor(Qt.IBeamCursor)
                b.setAccessibleName(f"{k}: {v}")
                self.labels.append((a, b))
            self.stacked = None
            self._place()
        self.pairs = pairs

    def _place(self):
        stacked = self.width() < 480
        if stacked == self.stacked:
            return
        self.stacked = stacked
        for i, (a, b) in enumerate(self.labels):
            a.setMinimumWidth(0 if stacked else 180)
            a.setMaximumWidth(16777215 if stacked else 220)
            if stacked:
                self.grid.addWidget(a, 2 * i, 0)
                self.grid.addWidget(b, 2 * i + 1, 0)
            else:
                self.grid.addWidget(a, i, 0, Qt.AlignTop)
                self.grid.addWidget(b, i, 1, Qt.AlignTop)
        self.grid.setColumnStretch(0 if stacked else 1, 1)
        self.grid.setColumnStretch(1 if stacked else 0, 0)
        self.grid.setVerticalSpacing(2 if stacked else 6)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place()

    def paintEvent(self, _):
        if self.inside:
            QPainter(self).fillRect(0, 0, self.width(), 1, T.card_line)
        else:
            rounded(QPainter(self), self.rect(), 5, T.card, T.card_border)


class QrPicture(QWidget):
    def __init__(self, matrix, size=196):
        super().__init__()
        self.matrix = matrix
        self.setFixedSize(QSize(size, size))
        self.setAccessibleName("QR code")

    def paintEvent(self, _):
        p = QPainter(self)
        rounded(p, self.rect(), 6, QColor("white"))
        n = len(self.matrix) + 8            # four empty squares on each side, or phones do not see it
        k = self.width() / n
        # Edges are placed on whole device pixels, so that no light lines show between the squares.
        d = self.devicePixelRatioF()

        def at(i):
            return round((i + 4) * k * d) / d
        for y, row in enumerate(self.matrix):
            for x, on in enumerate(row):
                if on:
                    p.fillRect(QRectF(at(x), at(y), at(x + 1) - at(x), at(y + 1) - at(y)), QColor("black"))


def fold(widget, on):
    """Shows or hides a part of an expander; the expander follows."""
    widget.setVisible(on)
    QApplication.postEvent(widget.parentWidget() or widget, QEvent(QEvent.LayoutRequest))
