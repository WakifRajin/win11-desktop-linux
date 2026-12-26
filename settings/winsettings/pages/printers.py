"""Bluetooth & devices > Printers & scanners."""
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import printing, system
from ..controls import DropButton, Expander, InfoBar, Label, Page, Row, Scroll, Spinner
from ..widgets import FluentDialog, PushButton


def button(text, fn, accent=False):
    b = PushButton(text, accent)
    b.clicked.connect(lambda: fn())
    return b


class Printers(Page):
    def build(self):
        self.start_button = button("Start printing", self.start_cups)
        self.trouble = self.add(InfoBar(button=self.start_button))
        self.add_row = self.button_row("add", "Add a printer or scanner", "Connect it or turn it on first. Network printers that need no setup appear below by themselves.",
                                       "Add device", self.add_device, accent=True)
        self.title = self.section("Printers")
        self.wait = self.row("printer", "Looking for printers", "", Spinner(18))
        self.none = self.row("printer", "No printers yet", "A printer that you add is shown here.")
        self.none.hide()
        self.spot = self.add(QWidget())
        self.spot.setFixedHeight(0)
        self.scan_title = self.section("Scanners")
        self.scan_title.hide()
        self.scan_spot = self.add(QWidget())
        self.scan_spot.setFixedHeight(0)
        self.scan_rows, self.cards, self.busy = [], {}, False
        if system.has("gnome-control-center"):
            self.section("Related settings")
            self.link("sliders", "Printer settings of the system", "Drivers, sharing and printer details", lambda: system.gnome_panel("printers"))
        self.tick = QTimer(self, interval=5000, timeout=self.refresh)

    def showEvent(self, e):
        super().showEvent(e)
        self.tick.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.tick.stop()

    def opened(self):
        self.refresh()
        printing.scanners(self.have_scanners)

    def add_device(self):
        if system.has("gnome-control-center"):
            system.gnome_panel("printers")
        elif system.has("system-config-printer"):
            system.start(["system-config-printer"])
        else:
            system.open_uri("http://localhost:631/admin")

    def start_cups(self):
        system.as_admin(["systemctl", "start", "cups"], lambda _, e: (self.win.complain(e, "Printing could not be started."), self.refresh()))

    def refresh(self):
        if not self.busy:
            self.busy = True
            printing.load(self.have)

    def have(self, state, printers):
        self.busy = False
        self.wait.hide()
        if state == "missing":
            self.trouble.say("Printing is not installed on this PC. Install the package “cups” to use printers.", "caution")
        elif state == "stopped":
            self.trouble.say("The printing service is not running.", "caution")
        else:
            self.trouble.say("")
        self.start_button.setVisible(state == "stopped")
        self.add_row.setVisible(state != "missing")
        self.title.setVisible(state == "ok")
        self.none.setVisible(state == "ok" and not printers)
        names = [p.name for p in printers]
        for gone in set(self.cards) - set(names):
            card = self.cards.pop(gone)
            card.hide()
            card.deleteLater()
        for n, p in enumerate(printers):
            card = self.cards.get(p.name)
            if card and card.printer.added != p.added:
                card.hide()
                card.deleteLater()
                card = None
            if not card:
                card = self.cards[p.name] = Card(self, p)
            card.show_printer(p)
            at = self.col.indexOf(self.spot) - len(printers) + n
            if self.col.indexOf(card) < 0:
                self.col.insertWidget(self.col.indexOf(self.spot), card)
            elif self.col.indexOf(card) != at:
                self.col.removeWidget(card)
                self.col.insertWidget(at, card)

    def have_scanners(self, found):
        for r in self.scan_rows:
            r.hide()
            r.deleteLater()
        self.scan_rows = []
        self.scan_title.setVisible(bool(found))
        app = next((a for a in ("simple-scan",) if system.has(a)), None)
        for _, name in found:
            control = button("Scan", lambda: system.start([app])) if app else None
            r = Row("copy", name, "Scanner", control)
            self.col.insertWidget(self.col.indexOf(self.scan_spot), r)
            self.scan_rows.append(r)


class Card(Expander):
    """One printer; its settings are read when it is first opened."""

    def __init__(self, page, printer):
        self.badge = Label("Default", 12, "text2")
        super().__init__("printer", printer.title, "", self.badge)
        self.page, self.printer, self.loaded = page, printer, False
        self.queue = self.default = None
        if printer.added:
            self.queue = button("Open print queue", lambda: Queue(page.win, self.printer).run())
            self.queue_row = self.row("Print queue", "", self.queue)
            self.row("Print a test page", "", button("Print", self.test))
        self.default = button("Set as default", self.make_default)
        self.default_row = self.row("Default printer", "", self.default)
        self.option_spot = self.row("Printing preferences", "Reading the options", Spinner(16))
        if printer.added:
            self.info = self.row("Printer details", "")
            self.remove_row = self.row("Remove this printer", "It has to be added again before you can use it", button("Remove", self.remove))

    def set_open(self, on, animate=True):
        if on and not self.loaded:
            self.loaded = True
            printing.options(self.printer.name, self.have_options)
        super().set_open(on, animate)

    def have_options(self, options, error):
        try:
            at = self.lines.indexOf(self.option_spot)
        except RuntimeError:
            return
        if not options:
            self.option_spot.set_text("This printer offers no options here." if not error else "The options could not be read.")
            for c in self.option_spot.controls:
                c.hide()
            return
        self.option_spot.hide()
        for key, title, choices, now in options:
            d = DropButton(choices, now)
            d.setAccessibleName(title)
            d.chosen.connect(lambda v, key=key: printing.set_option(self.printer.name, key, v, lambda e: self.page.win.complain(e, "The option was not saved.")))
            r = Row("", title, "", d, inside=True)
            at += 1
            self.lines.insertWidget(at, r)
            r.show()
        self._fit()

    def show_printer(self, p):
        self.printer = p
        self.set_title(p.title)
        self.set_text(p.status)
        self.badge.setVisible(p.default)
        self.default.setVisible(not p.default)
        self.default_row.set_text("This is your default printer" if p.default else "Apps print to the default printer unless you choose another")
        if p.added:
            self.queue_row.set_text(f"{p.jobs} waiting" if p.jobs else "Nothing is waiting to be printed")
            details = [x for x in (p.location and f"Location: {p.location}", p.uri and f"Address: {p.uri}") if x]
            self.info.set_text("\n".join(details))
            self.info.setVisible(bool(details))

    def make_default(self):
        printing.set_default(self.printer.name, lambda e: (self.page.win.complain(e, "The default printer was not changed."), self.page.refresh()))

    def test(self):
        printing.test_page(self.printer.name, lambda e: (self.page.win.complain(e, "The test page was not printed."), self.page.refresh()))

    def remove(self):
        if self.page.win.ask(f"Remove {self.printer.title}?", "The printer and its waiting documents are removed from this PC.", yes="Remove", danger=True):
            printing.remove(self.printer.name, lambda e: (self.page.win.complain(e, "The printer was not removed."), self.page.refresh()))


class Queue(FluentDialog):
    """The documents waiting on one printer."""

    def __init__(self, win, printer):
        super().__init__("Print queue", win, width=460)
        self.win, self.printer = win, printer
        self.text(printer.title, 20, QFont.DemiBold)
        area = Scroll()
        area.setFixedHeight(260)
        sheet = QWidget(objectName="sheet")
        self.list = QVBoxLayout(sheet)
        self.list.setContentsMargins(0, 0, 12, 0)
        self.list.setSpacing(4)
        self.empty = Label("Looking for documents", 14, "text2")
        self.list.addWidget(self.empty)
        self.list.addStretch(1)
        area.setWidget(sheet)
        self.body.addWidget(area)
        self.all = self.button("Cancel all", fn=self.cancel_all)
        self.all.setEnabled(False)
        self.button("Close", accent=True)
        self.rows, self.found = {}, []
        self.tick = QTimer(self, interval=3000, timeout=self.refresh)
        self.tick.start()
        self.refresh()

    def refresh(self):
        printing.jobs(self.printer.name, self.have)

    def have(self, found):
        try:
            self.empty.setText("Nothing is waiting to be printed.")
        except RuntimeError:
            return
        self.found = found
        self.empty.setVisible(not found)
        self.all.setEnabled(bool(found))
        ids = {j["id"] for j in found}
        for gone in set(self.rows) - ids:
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for j in found:
            if j["id"] not in self.rows:
                r = Row("document", j["name"], f"{j['user']}, {j['when']}", button("Cancel", lambda i=j["id"]: self.cancel(i)))
                self.list.insertWidget(self.list.count() - 1, r)
                self.rows[j["id"]] = r

    def cancel(self, job):
        printing.cancel(job, lambda e: (self.win.complain(e, "The document was not cancelled."), self.refresh()))

    def cancel_all(self):
        for j in self.found:
            self.cancel(j["id"])
