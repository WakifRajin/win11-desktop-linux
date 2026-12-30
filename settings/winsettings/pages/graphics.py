"""System > Display > Graphics."""
from PyQt5.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from .. import gpus, machine, system
from ..controls import DropButton, InfoBar, Page, PickDialog, Row, clear_layout
from ..widgets import PushButton
from .notifications import app_icon

SWITCHEROO = (system.SYSTEM, "net.hadess.SwitcherooControl", "/net/hadess/SwitcherooControl", "net.hadess.SwitcherooControl")
MODES = [("nvidia", "NVIDIA only (performance)"), ("on-demand", "On demand (NVIDIA when asked)"), ("intel", "Integrated only (saves power)")]


class Graphics(Page):
    def build(self):
        self.gpus, self.apps, self.added, self.found, self.names = [], [], set(), [], None
        self.restart = self.add(InfoBar())
        self.section("Graphics cards").setContentsMargins(2, 4, 0, 6)      # the message above it is seldom there
        self.card_box = self._box()
        self.mode = None
        if system.tool("prime-select") or "prime-select" in system.fakes:
            self.mode = DropButton(MODES)
            self.mode.chosen.connect(self.change_mode)
            self.mode_was = None
            self.mode_row = self.row("chip", "Graphics mode", "Which card draws this PC. A restart is needed after a change.", self.mode)
            self.mode_row.hide()
        self.options = self.section("Custom options for apps")
        self.add_button = PushButton("Add an app")
        self.add_button.clicked.connect(self.pick)
        self.add_row = self.row("apps", "Choose the graphics card for an app", "It applies the next time the app is opened.", self.add_button)
        self.app_box = self._box()
        self.lack = self.note("To choose the card for each app, install the package “switcheroo-control”.")
        for w in (self.options, self.add_row, self.lack):
            w.hide()
        self.switcheroo = system.Props(*SWITCHEROO, parent=self)
        self.switcheroo.changed.connect(self.fill)

    def _box(self):
        """A column of its own, so that its rows can be made anew."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.add(w)
        return lay

    def opened(self):
        def got(v, error):
            self.found = v or []
            self.fill()
        system.work(gpus.cards, got)

        def apps(v, error):
            self.apps = v or []
            self.fill()
        system.work(gpus.apps, apps)
        self.switcheroo.refresh()
        if self.mode:
            system.run(["prime-select", "query"], self.have_mode)

    def have_mode(self, text, error):
        v = text.strip()
        if error or v not in dict(MODES):
            return
        self.mode_was = v
        self.mode.set_value(v)
        self.mode_row.show()

    def change_mode(self, value):
        if not self.win.ask("Change the graphics mode?", "The change takes effect after this PC is restarted. An administrator password is needed.", yes="Change"):
            self.mode.set_value(self.mode_was)
            return

        def done(_, error):
            if error:
                self.mode.set_value(self.mode_was)
                self.win.complain(error, "The graphics mode was not changed.")
            else:
                self.mode_was = value
                self.restart.say("Restart this PC to use the new graphics mode.", "caution")
        system.as_admin(["prime-select", value], done)

    # -- the lists
    def fill(self):
        if not self.switcheroo.ready:
            return
        self.gpus = gpus.from_switcheroo(self.switcheroo.values)
        if not self.gpus and self.names is None:
            self.names = []

            def have(v, error):
                self.names = v or []
                self.fill_cards()
            system.work(machine.graphics, have)
        self.fill_cards()
        self.fill_apps()

    def listed(self):
        """[(name, the kernel's card or None, is the default)]"""
        if self.gpus:
            return [(g["name"], gpus.match(g, self.found), g["default"]) for g in self.gpus]
        out = []
        for name in self.names or []:
            card = gpus.match({"vendor": gpus.vendor_of(name)}, self.found)
            out.append((name, card, bool(card and card["boot"])))
        return out

    def fill_cards(self):
        cards = self.listed()
        lines = []
        for name, card, default in cards:
            words = [f"Driver: {card['driver']}" if card and card["driver"] else "", "Default card" if default and len(cards) > 1 else ""]
            lines.append((name, "  |  ".join(x for x in words if x)))
        if not lines and (self.gpus or self.names is not None):
            lines = [("No graphics card was found", "")]
        self.lack.setVisible(not self.gpus and len(self.found) > 1)
        if lines == getattr(self, "lines", None):
            return
        self.lines = lines
        clear_layout(self.card_box)
        for name, text in lines:
            self.card_box.addWidget(Row("chip", name, text))

    def names_of_cards(self):
        default = next((g["name"] for g in self.gpus if g["default"]), "")
        other = next((g["name"] for g in self.gpus if not g["default"]), "")
        return default, other

    def choices(self, app):
        """Only what makes a difference: the other card, or the default one (by the maker's own choice or by writing that)."""
        default, other = self.names_of_cards()
        fast = gpus.other_is_faster(self.gpus)
        there = f"{'High performance' if fast else 'Power saving'} ({other})"
        here = f"{'Power saving' if fast else 'High performance'} ({default})" if app.maker else "Let the system decide"
        return [(False, here), (True, there)]

    def fill_apps(self):
        on = len(self.gpus) > 1
        self.options.setVisible(on)
        self.add_row.setVisible(on)
        shown = [a for a in self.apps if on and (a.said or a.id in self.added)]
        now = [(a.id, a.name, a.other, a.maker) for a in shown], self.names_of_cards()
        if now == getattr(self, "shown", None):
            return
        self.shown = now
        clear_layout(self.app_box)
        for a in shown:
            d = DropButton(self.choices(a), a.other, most=430)
            d.chosen.connect(lambda v, a=a: self.put(a, v))
            d.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)         # a long card name is cut short in a narrow window
            d.setMinimumWidth(110)
            row = Row("", a.name, "Set by the app’s maker" if a.maker and a.other else "", d, picture=app_icon(a.icon or "application-x-executable"))
            self.app_box.addWidget(row)

    def pick(self):
        have = {a.id for a in self.apps if a.said or a.id in self.added}
        items = [(a.id, a.name, "") for a in self.apps if a.id not in have]
        ident = PickDialog(self.win, "Add an app", items, ok="Add").run()
        if ident:
            self.added.add(ident)
            self.fill_apps()

    def put(self, app, other):
        self.added.add(app.id)          # it stays in the list after going back

        def done(_, error):
            if error:
                self.win.complain(error, "The graphics card of this app was not changed.")
            self.shown = None
            self.opened()
        system.work(lambda: gpus.choose(app, other), done)
