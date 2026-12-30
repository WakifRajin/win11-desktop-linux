"""Power & battery > Battery details: all that the battery reports, live, and its history."""
from gi.repository import GLib
from PyQt5.QtCore import QDateTime, QLocale, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import powerdata, system
from ..batterygraph import BatteryGraph, summary
from ..controls import Bar, DropButton, InfoBar, Label, Page
from ..forms import Facts
from ..powerdata import DEVICE, UPOWER, span_text, state_text
from .personalization import Panel

RANGES = [(3600, "Last hour"), (6 * 3600, "Last 6 hours"), (86400, "Last 24 hours"), (7 * 86400, "Last 7 days")]


def health(p):
    """What is left of the first capacity, in percent, or None."""
    now, design = p.get("EnergyFull", 0), p.get("EnergyFullDesign", 0)
    if now > 0 and design > 0:
        return min(100, now / design * 100)
    return p.get("Capacity") or None


def facts(p):
    """(name, value) for what the battery really reports."""
    state = p.get("State", 0)
    out = [("Manufacturer", p.get("Vendor")), ("Model", p.get("Model")), ("Serial number", p.get("Serial")), ("Technology", powerdata.TECHNOLOGY.get(p.get("Technology"))),
           ("Status", state_text(p)), ("Charge", f"{p.get('Percentage', 0):.0f}%")]
    if state == 1 and p.get("TimeToFull"):
        out.append(("Time until full", span_text(p["TimeToFull"])))
    if state in (2, 6) and p.get("TimeToEmpty"):
        out.append(("Time remaining", span_text(p["TimeToEmpty"])))
    for key, name in (("Energy", "Energy now"), ("EnergyFull", "Holds when full"), ("EnergyFullDesign", "Held when new")):
        out.append((name, f"{p[key]:.1f} Wh" if p.get(key) else ""))
    rate = p.get("EnergyRate", 0)
    out.append(("Charging with" if state == 1 else "Power draw", f"{rate:.1f} W" if rate > 0 else ""))
    out.append(("Voltage", f"{p['Voltage']:.2f} V" if p.get("Voltage") else ""))
    out.append(("Charge cycles", str(p["ChargeCycles"]) if p.get("ChargeCycles", 0) > 0 else ""))
    out.append(("Temperature", f"{p['Temperature']:.0f} °C" if p.get("Temperature") else ""))
    if p.get("UpdateTime"):
        out.append(("Last measured", QLocale().toString(QDateTime.fromSecsSinceEpoch(int(p["UpdateTime"])).time(), QLocale.ShortFormat)))
    return [(k, v) for k, v in out if v]


class Battery(Page):
    def build(self):
        self.path, self.watched = None, {}
        self.devices = powerdata.Devices(self)
        self.devices.changed.append(self.found)
        self.none = self.add(InfoBar())
        self.which = DropButton()
        self.which_row = self.row("battery", "Battery", "", self.which)
        self.which.chosen.connect(self.choose)
        self.which_row.hide()
        self.health = self.row("battery", "Battery health", "", Bar(0, 6, width=180))
        self.health.hide()
        self.card = self.expander("info", "Battery information", "", open_=True)
        self.facts = Facts()
        self.card.add(self.facts)
        self.card.hide()
        self.range = DropButton(RANGES, 86400)
        self.range.setAccessibleName("Time shown")
        self.range.chosen.connect(lambda _: self.read_history())
        self.charge_panel, self.charge_graph, self.totals = self.graph_panel("Charge level", BatteryGraph(), self.range)
        self.rate_panel, self.rate_graph, _ = self.graph_panel("Power", BatteryGraph("W", "Power over time"))
        self.timer = QTimer(self, interval=30000, timeout=self.again)

    def graph_panel(self, title, graph, control=None):
        panel = self.add(Panel())
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(20, 14, 20, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(Label(title, 14, weight=QFont.DemiBold), 1)
        if control:
            head.addWidget(control)
        lay.addLayout(head)
        lay.addWidget(graph)
        words = Label("", 12, "text2", wrap=True)
        lay.addWidget(words)
        words.setVisible(bool(control))
        panel.hide()
        return panel, graph, words

    def found(self):
        all_ = self.devices.batteries()
        self.none.say("" if all_ else "No battery was found. This page shows the health and history of a laptop battery.")
        self.which_row.setVisible(len(all_) > 1)
        if self.path not in all_:
            self.path = next(iter(all_), None)
        self.which.set_choices([(p, " ".join(x for x in (v.get("Vendor"), v.get("Model")) if x) or p.rsplit("_", 1)[-1]) for p, v in all_.items()], self.path)
        if not self.path:
            for w in (self.health, self.card, self.charge_panel, self.rate_panel):
                w.hide()
            return
        self.watch(self.path)
        self.show_values(all_[self.path])
        self.read_history()

    def choose(self, path):
        self.path = path
        self.found()

    def watch(self, path):
        """Follows this battery while the page is shown."""
        if path in self.watched:
            return
        props = self.watched[path] = system.Props(system.SYSTEM, UPOWER, path, DEVICE, self)
        props.changed.connect(lambda: path == self.path and props.values and self.show_values(props.values))

    def show_values(self, p):
        left = health(p)
        self.health.setVisible(left is not None)
        if left is not None:
            self.health.set_text(f"Holds {left:.0f}% of what it held when new" + ("" if left >= 80 else ". It is worn, so it runs out sooner."))
            self.health.controls[0].set_value(left / 100, "accent" if left >= 60 else "caution")
        self.card.show()
        self.facts.set_pairs(facts(p))
        self.card.set_text(f"{p.get('Percentage', 0):.0f}%, {state_text(p).lower()}")

    def read_history(self):
        span_, path = self.range.value, self.path
        if not path or not self.devices.found.get(path, {}).get("HasHistory"):
            self.charge_panel.hide()
            self.rate_panel.hide()
            return
        got = {}

        def part(kind, value, error):
            got[kind] = value[0] if value else []
            if len(got) == 2 and span_ == self.range.value and path == self.path:
                self.show_history(got["charge"], got["rate"], span_)
        for kind in ("charge", "rate"):
            system.call(system.SYSTEM, UPOWER, path, DEVICE, "GetHistory", GLib.Variant("(suu)", (kind, span_, 500)), lambda v, e, kind=kind: part(kind, v, e))

    def show_history(self, charge, rate, span_):
        self.charge_panel.show()
        self.charge_graph.set_data(charge, span_)
        self.totals.setText(summary(charge, rate))
        self.rate_panel.setVisible(bool(rate))
        self.rate_graph.set_data(rate, span_)

    def again(self):
        self.devices.read()

    def opened(self):
        for props in self.watched.values():
            props.refresh()
        self.devices.read()
        self.timer.start()

    def closed(self):
        self.timer.stop()
