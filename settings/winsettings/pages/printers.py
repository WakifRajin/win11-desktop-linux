"""Bluetooth & devices > Printers & scanners: what CUPS knows, adding and changing printers, their queues, and scanners."""
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QVBoxLayout, QWidget

from .. import printing, system
from ..controls import Bar, DropButton, Expander, InfoBar, Label, Page, PickDialog, Row, Scroll, Spinner
from ..forms import Form
from ..widgets import FluentDialog, PushButton

KEEP, EVERYWHERE, LIST = "keep", "everywhere", "list"
DRIVERLESS = (EVERYWHERE, "Driverless (IPP Everywhere), recommended")
FROM_LIST = (LIST, "Choose from the list of drivers")


def button(text, fn, accent=False):
    b = PushButton(text, accent)
    b.clicked.connect(lambda: fn())
    return b


def pick_driver(parent, ident, done):
    """Reads the drivers CUPS has, asks which, and calls done(driver). parent: a window that stays while they are read."""
    got = {}

    def have(key, found, error):
        got[key] = found, error
        if len(got) < (2 if ident else 1) or getattr(parent, "done_flag", False):
            return
        every, error = got["all"]
        if not every:
            done(None, error or system.Failed("No drivers were found."))
            return
        fit = got.get("fit", ([], None))[0]
        best = {m for m, _ in fit}
        items = [(m, t, "Suggested for this printer") for m, t in fit] + [(m, t, "") for m, t in every if m not in best]
        done(PickDialog(parent, "Choose a driver", items, ok="Select").run(), None)
    printing.models(lambda f, e: have("all", f, e))
    if ident:
        printing.models(lambda f, e: have("fit", f, e), ident)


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
        self.scan_rows, self.cards, self.busy, self.names = [], {}, False, []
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
        AddPrinter(self).run()
        self.refresh()
        printing.scanners(self.have_scanners)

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
        self.add_row.setVisible(state == "ok")
        self.title.setVisible(state == "ok")
        self.none.setVisible(state == "ok" and not printers)
        self.names = [p.name for p in printers]
        for gone in set(self.cards) - set(self.names):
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
        app = "simple-scan" if system.has("simple-scan") or "simple-scan" in system.fakes else None
        for _, name in found:
            control = button("Scan", lambda: system.start([app])) if app else None
            r = Row("copy", name, "Scanner" if app else "Scanner. Install “simple-scan” (Document Scanner) to scan.", control)
            self.col.insertWidget(self.col.indexOf(self.scan_spot), r)
            self.scan_rows.append(r)


class Card(Expander):
    """One printer; what takes a while is read when it is first opened."""

    def __init__(self, page, printer):
        self.badge = Label("Default", 12, "text2")
        super().__init__("printer", printer.title, "", self.badge)
        self.page, self.printer, self.loaded, self.about, self.supply_rows = page, printer, False, {}, []
        if printer.added:
            self.queue_row = self.row("Print queue", "", button("Open print queue", self.open_queue))
            self.row("Print a test page", "", button("Print", self.test))
            self.pause = button("Pause printing", self.toggle_pause)
            self.pause_row = self.row("Pause printing", "Documents wait in the queue while the printer is paused", self.pause)
        self.default = button("Set as default", self.make_default)
        self.default_row = self.row("Default printer", "", self.default)
        self.option_spot = self.row("Printing preferences", "Reading the options", Spinner(16))
        if printer.added:
            self.edit_row = self.row("Printer properties", "Name, location, address, driver and sharing", button("Edit", self.edit))
            self.info = self.row("Printer information", "")
            self.remove_row = self.row("Remove this printer", "It has to be added again before you can use it", button("Remove", self.remove))

    def set_open(self, on, animate=True):
        if on and not self.loaded:
            self.loaded = True
            printing.options(self.printer.name, self.have_options)
            self.read_details()
        super().set_open(on, animate)

    def read_details(self):
        printing.details(self.printer.name, self.have_details)

    def alive(self):
        try:
            self.lines.count()
            return True
        except RuntimeError:
            return False

    def have_details(self, about):
        if not self.alive():
            return
        self.about = about
        if self.printer.added:
            facts = [("Model", about.get("printer-make-and-model")), ("Location", about.get("printer-location")), ("Address", about.get("device-uri") or self.printer.uri)]
            self.info.set_text("\n".join(f"{k}: {v}" for k, v in facts if v))
        for r in self.supply_rows:
            self.lines.removeWidget(r)
            r.hide()
            r.deleteLater()
        self.supply_rows = []
        at = self.lines.indexOf(self.edit_row) if self.printer.added else self.lines.count()
        for name, level, colour in printing.supplies(about):
            bar = Bar(0 if level is None else level / 100, 6, width=160)
            r = Row("", name, "Level unknown" if level is None else f"{level}% left" + (", running low" if level <= 10 else ""), bar, inside=True)
            self.lines.insertWidget(at, r)
            r.show()
            at += 1
            self.supply_rows.append(r)
        self._fit()

    def have_options(self, options, error):
        if not self.alive():
            return
        if not options:
            self.option_spot.set_text("This printer offers no options here." if not error else "The options could not be read.")
            for c in self.option_spot.controls:
                c.hide()
            return
        self.option_spot.hide()
        at = self.lines.indexOf(self.option_spot)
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
            word = "Resume printing" if p.state == "stopped" else "Pause printing"
            self.pause.setText(word)
            self.pause_row.set_title(word)

    def after(self, what):
        def done(e):
            self.page.win.complain(e, what)
            self.page.refresh()
        return done

    def open_queue(self):
        Queue(self.page.win, self.printer).run()
        self.page.refresh()

    def toggle_pause(self):
        printing.pause(self.printer.name, self.printer.state != "stopped", self.after("That did not work."))

    def make_default(self):
        printing.set_default(self.printer.name, self.after("The default printer was not changed."))

    def test(self):
        printing.test_page(self.printer.name, self.after("The test page was not printed."))

    def remove(self):
        if self.page.win.ask(f"Remove {self.printer.title}?", "The printer and its waiting documents are removed from this PC.", yes="Remove", danger=True):
            printing.remove(self.printer.name, self.after("The printer was not removed."))

    def edit(self):
        """Read first, so that the window shows what is true."""
        def have(about):
            self.have_details(about)
            printing.server_shares(lambda shares: edit_printer(self, shares))
        printing.details(self.printer.name, have)


def edit_printer(card, server_shares):
    win, name, about = card.page.win, card.printer.name, card.about
    title, location, uri = about.get("printer-info", card.printer.title), about.get("printer-location", ""), about.get("device-uri") or card.printer.uri
    shared = about.get("printer-is-shared") == "true"

    def check(v):
        if not v["title"]:
            return "Type a name."
        return "" if v["uri"] == uri else printing.bad_address(v["uri"])

    form = Form(win, "Printer properties", "Save", check=check)
    form.field("title", "Name", title)
    form.field("location", "Location", location)
    form.field("uri", "Address", uri)
    form.choice("driver", f"Driver (now: {about.get('printer-make-and-model') or 'unknown'})",
                [(KEEP, "Keep the present driver")] + ([DRIVERLESS] if printing.driverless_capable(uri) else []) + [FROM_LIST], KEEP)
    form.check("shared", "Share this printer with other computers on the network", shared)
    values = form.run()
    if not values:
        return
    changes = []
    for key, flag, old in (("title", "-D", title), ("location", "-L", location), ("uri", "-v", uri)):
        if values[key] != old:
            changes += [flag, values[key]]
    if values["shared"] != shared:
        changes += ["-o", f"printer-is-shared={'true' if values['shared'] else 'false'}"]

    def saved(e):
        win.complain(e, "The printer was not changed.")
        if card.alive():
            card.read_details()
        card.page.refresh()
        if not e and values["shared"] and not shared and not server_shares:
            if win.ask("Turn on printer sharing?", "This PC does not offer printers to others yet. Turning that on lets computers on your network see and use shared printers.",
                       yes="Turn on"):
                printing.share_server(lambda error: win.complain(error, "Printer sharing was not turned on."))

    def apply():
        if changes:
            printing.modify(name, changes, saved)

    if values["driver"] == KEEP:
        apply()
    elif values["driver"] == EVERYWHERE:
        changes += ["-m", "everywhere"]
        apply()
    else:
        def chosen(model, error):
            win.complain(error, "The list of drivers could not be read.")
            if model:
                changes.extend(["-m", model])
                apply()
        pick_driver(win, "", chosen)


class AddPrinter(FluentDialog):
    """Lists the printers that are connected or announce themselves; others are added by their address."""

    def __init__(self, page):
        super().__init__("Add a printer or scanner", page.win, width=480)
        self.page, self.win, self.rows, self.adding = page, page.win, [], False
        self.text("Turn the printer on and connect it. Scanners need not be added: they are listed by themselves.")
        area = Scroll()
        area.setFixedHeight(280)
        sheet = QWidget(objectName="sheet")
        self.list = QVBoxLayout(sheet)
        self.list.setContentsMargins(0, 0, 12, 0)
        self.list.setSpacing(4)
        self.look = Row("printer", "Looking for printers", "", Spinner(18))
        self.list.addWidget(self.look)
        self.list.addStretch(1)
        area.setWidget(sheet)
        self.body.addWidget(area)
        self.status = self.text("", weight=QFont.DemiBold)
        self.button("Add manually", fn=self.manually)
        self.button("Cancel")
        printing.find(self.have)

    def have(self, found):
        if self.done_flag:
            return
        self.look.hide()
        if not found:
            self.look.set_title("No printers found")
            self.look.set_text("Add it by its address with “Add manually”.")
            for c in self.look.controls:
                c.hide()
            self.look.show()
            return
        for f in found:
            r = Row("printer", f.title, f"{f.way}{', ' + f.location if f.location else ''}", link="page")
            r.clicked.connect(lambda f=f: self.chosen(f))
            self.list.insertWidget(self.list.count() - 1, r)
            self.rows.append(r)

    def chosen(self, f):
        if self.adding:
            return
        choices = ([DRIVERLESS] if printing.driverless_capable(f.uri) else []) + [FROM_LIST]
        form = Form(self, f"Add {f.title}", "Add", check=lambda v: "" if v["name"] else "Type a name.")
        form.field("name", "Name", f.title)
        form.field("location", "Location", f.location)
        form.choice("driver", "Driver", choices, choices[0][0])
        values = form.run()
        if values:
            self.install(f.uri, values, f.ident)

    def manually(self):
        if self.adding:
            return

        def address(v):
            return printing.make_address(v["kind"], v["host"], v["path"])

        def shape(v):
            form.show_only(path=v["kind"] != "socket" and "://" not in v["host"])
            form.fields["path"][0].setText({"smb": "Name of the shared printer", "lpd": "Queue name (usually “lp”)"}.get(v["kind"], "Path (usually “ipp/print”)"))
            choices = ([DRIVERLESS] if printing.driverless_capable(address(v)) else []) + [FROM_LIST]
            driver = form.fields["driver"][1]
            if [c for c, _ in choices] != [c for c, _ in driver.choices]:
                driver.set_choices(choices, choices[0][0])

        def check(v):
            if not v["host"]:
                return "Type the name or the address of the printer."
            return printing.bad_address(address(v)) or ("" if v["name"] else "Type a name.")
        form = Form(self, "Add a printer by address", "Add", check=check, shape=shape)
        form.choice("kind", "Type", list(printing.PROTOCOLS), "ipp")
        form.field("host", "Printer name or IP address", hint="printer.local or 192.168.1.20")
        form.field("path", "Path")
        form.field("name", "Name")
        form.field("location", "Location")
        form.choice("driver", "Driver", [DRIVERLESS, FROM_LIST], EVERYWHERE)
        values = form.run()
        if values:
            self.install(address(values), values, "")

    def install(self, uri, values, ident):
        self.adding = True
        name = printing.queue_name(values["name"], self.page.names)

        def add(model):
            self.status.setText(f"Adding {values['name']}")
            printing.add(name, uri, model, values["name"], values["location"], added)

        def added(error):
            self.adding = False
            if self.done_flag:
                self.win.complain(error, "The printer was not added.")
                self.page.refresh()
                return
            self.status.setText("")
            if error:
                self.win.complain(error, "The printer was not added. Check the address and that the printer is on.")
                return
            self.finish(True)

        def chosen(model, error):
            if error:
                self.win.complain(error, "The list of drivers could not be read.")
            if model:
                add(model)
            else:
                self.adding = False
                self.status.setText("")

        if values["driver"] == EVERYWHERE:
            add("everywhere")
        else:
            self.status.setText("Reading the list of drivers")
            pick_driver(self, ident, chosen)


class Queue(FluentDialog):
    """The documents waiting on one printer."""

    def __init__(self, win, printer):
        super().__init__("Print queue", win, width=580)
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
        self.paused = printer.state == "stopped"
        self.pause = self.button("Resume printing" if self.paused else "Pause printing", fn=self.toggle)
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
        if self.done_flag:
            return
        self.found = found
        self.empty.setText("Nothing is waiting to be printed.")
        self.empty.setVisible(not found)
        self.all.setEnabled(bool(found))
        ids = {j["id"] for j in found}
        for gone in set(self.rows) - ids:
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for j in found:
            r = self.rows.get(j["id"])
            if not r:
                hold = button("Hold", lambda i=j["id"]: self.hold_job(i))
                r = Row("document", j["name"], "", [hold, button("Cancel", lambda i=j["id"]: self.cancel(i))])
                r.hold = hold
                self.list.insertWidget(self.list.count() - 1, r)
                self.rows[j["id"]] = r
            r.held = j.get("held", False)
            r.hold.setText("Resume" if r.held else "Hold")
            r.set_text(f"{'Held, ' if r.held else ''}{j['user']}, {j['when']}")

    def did(self, what):
        def done(e):
            self.win.complain(e, what)
            if not self.done_flag:
                self.refresh()
        return done

    def toggle(self):
        want = not self.paused

        def done(e):
            if not e:
                self.paused = want
                if not self.done_flag:
                    self.pause.setText("Resume printing" if want else "Pause printing")
            self.did("That did not work.")(e)
        printing.pause(self.printer.name, want, done)

    def hold_job(self, job):
        printing.hold(job, not self.rows[job].held, self.did("The document was not changed."))

    def cancel(self, job):
        printing.cancel(job, self.did("The document was not cancelled."))

    def cancel_all(self):
        printing.cancel_all([j["id"] for j in self.found], self.did("Not every document was cancelled."))
