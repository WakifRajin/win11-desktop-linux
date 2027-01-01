"""Properties of a service, as in the Services of Windows, with what it wrote to its log."""
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QTextBlockFormat, QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import QApplication, QGridLayout, QLabel, QSizePolicy, QTextEdit

from . import fmt, services
from .icons import art
from .sampler import in_background
from .theme import T
from .widgets import FluentDialog, FluentMenu, SmoothScroller

EVERY = 3000            # ms between looks while it is open
TIMES = 116             # pixels for the times at the left


def when(seconds):
    return time.strftime("%d %b, %H:%M:%S", time.localtime(seconds))


class LogView(SmoothScroller, QTextEdit):
    def __init__(self):
        super().__init__()
        self.init_scrolling()
        self.setReadOnly(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAccessibleName("Log")
        self.document().setDocumentMargin(10)
        self.document().setUndoRedoEnabled(False)
        self.entries, self.note = None, "Reading the log…"
        self.selectionChanged.connect(self.whole)
        T.changed.connect(self.draw)
        self.draw()

    def show_log(self, entries, note):
        if (entries, note) != (self.entries, self.note):
            self.entries, self.note = entries, note
            self.draw()

    def draw(self):
        bar = self.verticalScrollBar()
        new = not self.toPlainText() or self.entries is None
        at, low = bar.value(), new or bar.value() >= bar.maximum() - 4
        self.setStyleSheet(f"QTextEdit {{ background: {T.css('control')}; border: 1px solid {T.css('stroke')}; border-radius: 5px; color: {T.css('text')}; }}")
        plain, dim, bad, bold = (QTextCharFormat() for _ in range(4))
        for f, colour, weight in ((plain, T.text, QFont.Normal), (dim, T.text2, QFont.Normal), (bad, T.danger, QFont.Normal), (bold, T.text, QFont.DemiBold)):
            f.setFont(T.font(12, weight))
            f.setForeground(colour)
        block = QTextBlockFormat()
        block.setBottomMargin(3)
        if self.entries:
            block.setLeftMargin(TIMES)
            block.setTextIndent(-TIMES)
        self.setTabStopDistance(TIMES)
        kept = self.textCursor().anchor(), self.textCursor().position()
        self.clear()
        c = QTextCursor(self.document())
        c.setBlockFormat(block)
        for i, (seconds, level, text) in enumerate(self.entries or ()):
            if i:
                c.insertBlock()
            c.insertText(when(seconds) + "\t", dim)
            c.insertText(text.replace("\n", "\u2028"), bad if level <= 3 else bold if level == 4 else plain)
        if not self.entries:
            c.insertText(self.note, dim)
        if kept[0] != kept[1] and max(kept) < self.document().characterCount():
            c.setPosition(kept[0])
            c.setPosition(kept[1], QTextCursor.KeepAnchor)
            self.setTextCursor(c)
        bar.setValue(bar.maximum() if low else at)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self.verticalScrollBar().setValue(self.verticalScrollBar().maximum()))

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.whole()

    def whole(self):
        """Qt paints only what changed, which at 125% leaves a line at the edge."""
        self.update()
        self.viewport().update()

    def wheelEvent(self, e):
        self.scroll_by_wheel(e)

    def contextMenuEvent(self, e):
        m = FluentMenu(self)
        m.item("Copy", self.copy, "copy", "Ctrl+C", enabled=self.textCursor().hasSelection())
        m.item("Select all", self.selectAll, "select_all", "Ctrl+A")
        m.open_at(e.globalPos())

    def as_text(self):
        return "\n".join(f"{when(s)}\t{text}" for s, _, text in self.entries or ())


class ServiceProperties(FluentDialog):
    ROWS = ("Description:", "Path to executable:", "Startup type:", "Service status:", "Account:", "Process ID:", "Memory:", "Settings file:")

    def __init__(self, parent, service):
        super().__init__(f"{service.title} Properties", parent, art("gear", 16, 2.0), width=640)
        self.scope, self.name, self.busy = service.scope, service.name, False
        head = self.text(service.title, 16, QFont.DemiBold)
        head.setTextInteractionFlags(Qt.TextSelectableByMouse)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(1, 1)
        self.values = {}
        for i, name in enumerate(self.ROWS):
            a, b = QLabel(name), QLabel("—")
            for lab, colour in ((a, "text2"), (b, "text")):
                lab.setFont(T.font(12))
                lab.setTextFormat(Qt.PlainText)
                lab.setStyleSheet(f"color: {T.css(colour)}")
            b.setTextInteractionFlags(Qt.TextSelectableByMouse)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            b.setWordWrap(False)
            b.setAccessibleName(name)
            grid.addWidget(a, i, 0)
            grid.addWidget(b, i, 1)
            self.values[name] = b
        self.body.addLayout(grid)
        self.body.addSpacing(4)
        self.text("Log", 13, QFont.DemiBold)
        self.log = LogView()
        self.log.setFixedHeight(230)
        self.body.addWidget(self.log)
        self.copy = self.button("Copy log", fn=lambda: QApplication.clipboard().setText(self.log.as_text()))
        self.copy.setEnabled(False)
        self.button("Close", accent=True)
        self.facts({"description": service.description, "status": service.status, "startup": service.startup, "pid": service.pid})
        self.timer = QTimer(self, interval=EVERY, timeout=self.look)
        self.timer.start()
        self.look()

    def facts(self, d):
        status = d.get("status", "")
        if d.get("since"):
            status += f"  (since {when(d['since'])})"
        if status.startswith("Failed") and d.get("result"):
            status += f", error code {d['code']}" if d["result"] == "exit-code" else f", {d['result'].replace('-', ' ')}"
        for name, text in (("Description:", d.get("description")), ("Path to executable:", d.get("command")), ("Startup type:", d.get("startup")), ("Service status:", status),
                           ("Account:", d.get("account")), ("Process ID:", str(d["pid"]) if d.get("pid") else ""), ("Memory:", fmt.size(d["memory"]) if d.get("memory") is not None else ""),
                           ("Settings file:", d.get("file"))):
            lab, text = self.values[name], text or "—"
            if lab.property("whole") != text:
                lab.setProperty("whole", text)
                self.fit(lab)

    def fit(self, lab):
        """Long texts end in …, and are shown whole under the pointer."""
        whole = lab.property("whole") or "—"
        short = lab.fontMetrics().elidedText(whole, Qt.ElideRight, lab.width()) if lab.width() > 100 else whole
        lab.setText(short)
        lab.setToolTip(whole if short != whole else "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, lambda: [self.fit(x) for x in self.values.values()])

    def look(self):
        if self.busy or self.done_flag:
            return
        self.busy = True
        scope, name = self.scope, self.name

        def read():
            try:
                facts = services.manager(scope).details(name)
            except services.ServiceError:
                facts = None
            return facts, services.log(scope, name)
        in_background(read, self.got)

    def got(self, r, error):
        if self.done_flag:
            return
        self.busy = False
        if error:
            return self.log.show_log([], "The log could not be read.")
        facts, (entries, note) = r
        if facts:
            self.facts(facts)
        self.log.show_log(entries, note)
        self.copy.setEnabled(bool(entries))
