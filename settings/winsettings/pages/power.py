"""System > Power & battery."""
from gi.repository import GLib
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import machine, system
from ..batterygraph import BatteryGraph, summary
from ..controls import Bar, DropButton, Label, Page, Slider, Switch
from ..system import INTERFACE, POWER, SESSION_IDLE, G
from .personalization import Panel

STATES = {1: "Charging", 2: "On battery", 3: "Empty", 4: "Fully charged", 5: "Plugged in, not charging", 6: "On battery"}
MODES = {"power-saver": "Best power efficiency", "balanced": "Balanced", "performance": "Best performance"}
TIMES = (1, 2, 3, 5, 10, 15, 20, 25, 30, 45, 60, 120, 180, 240, 300)


def span(minutes):
    return f"{minutes} minute{'s' * (minutes != 1)}" if minutes < 60 else f"{minutes // 60} hour{'s' * (minutes != 60)}"


def left_text(seconds):
    h, m = seconds // 3600, seconds % 3600 // 60
    return (f"{h} hr " if h else "") + f"{m} min"


UPOWER = "org.freedesktop.UPower"
DEVICE = UPOWER + ".Device"
RANGES = [(86400, "Last 24 hours"), (7 * 86400, "Last 7 days")]


class Power(Page):
    def build(self):
        self.battery = system.Props(system.SYSTEM, "org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device", self)
        self.profiles = system.Props(system.SYSTEM, "net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "net.hadess.PowerProfiles", self)
        self.head = self.add(Panel())
        lay = QHBoxLayout(self.head)
        lay.setContentsMargins(20, 16, 20, 16)
        self.percent = Label("", 34, weight=QFont.DemiBold)
        lay.addWidget(self.percent)
        lay.addSpacing(16)
        words = QVBoxLayout()
        self.state = Label("", 14)
        self.left = Label("", 12, "text2")
        self.bar = Bar(0, 6)
        for w in (self.state, self.left, self.bar):
            words.addWidget(w)
        lay.addLayout(words, 1)
        self.head.hide()
        self.battery.changed.connect(self.charge)
        self.build_history()
        s = G(POWER)
        laptop = machine.is_laptop()
        self.section("Power")
        self.mode = DropButton()
        self.mode_row = self.row("speed", "Power mode", "Optimize your device based on power use and performance", self.mode)
        self.mode.chosen.connect(self._mode)
        self.profiles.changed.connect(self.modes)
        self.modes()
        sleep = self.expander("power", "Screen, sleep & lid timeouts" if laptop else "Screen and sleep", "Choose when your device turns off the screen and goes to sleep")
        self.idle = DropButton()
        idle = G(SESSION_IDLE)
        self.bind(idle, "idle-delay", lambda v: self.times(self.idle, v))
        self.idle.chosen.connect(lambda v: idle.set("idle-delay", v))
        sleep.row("Turn my screen off after", "", self.idle)
        for source, word in (("battery", "On battery power, "), ("ac", "When plugged in, " if laptop else "")):
            if source == "battery" and not laptop:
                continue
            d = DropButton()
            what, when = f"sleep-inactive-{source}-type", f"sleep-inactive-{source}-timeout"

            def show(_=None, d=d, what=what, when=when):
                self.times(d, 0 if s.get(what) == "nothing" else s.get(when))

            def choose(v, what=what, when=when):
                if v:
                    s.set(when, v)
                    if s.get(what) == "nothing":
                        s.set(what, "suspend")
                else:
                    s.set(what, "nothing")
            self.bind(s, what, show)
            self.bind(s, when, show)
            d.chosen.connect(choose)
            text = f"{word}make my device sleep after"
            sleep.row(text[0].upper() + text[1:], "", d)
        self.switch("", "Dim the screen when inactive", "", s, "idle-dim", into=sleep)
        buttons = self.expander("lid", "Lid & power button controls" if laptop else "Power button", "Choose what your device does when you press the power button")
        self.choice("", "Pressing the power button will make my PC", "", s, "power-button-action",
                    [("nothing", "Do nothing"), ("suspend", "Sleep"), ("hibernate", "Hibernate"), ("interactive", "Ask to shut down")], into=buttons)
        if laptop:
            buttons.row("Closing the lid", "Puts this PC to sleep, unless an external display is connected. That is decided by the system.")
        if laptop:
            self.section("Battery")
            saver = self.expander("leaf", "Energy saver", "Extend battery life by limiting some background activity", None, open_=True)
            self.switch("", "Turn energy saver on automatically when the battery is low", "", s, "power-saver-profile-on-low-battery", into=saver)
            on = Switch()
            on.clicked.connect(lambda v: self._mode("power-saver" if v else "balanced"))
            self.profiles.changed.connect(lambda: on.setChecked(self.profiles.get("ActiveProfile") == "power-saver"))
            self.saver_row = saver.row("Always use energy saver", "", on)
            self.switch("battery", "Battery percentage", "Show the percentage beside the battery icon", G(INTERFACE), "show-battery-percentage")
        self.keys = system.Props(system.SESSION, "org.gnome.SettingsDaemon.Power", "/org/gnome/SettingsDaemon/Power", "org.gnome.SettingsDaemon.Power.Keyboard", self)
        light = Slider(0, 100, 0)
        light.moved.connect(lambda v: self.keys.set("Brightness", "i", int(v)))
        self.keys_row = self.row("keyboard", "Keyboard backlight", "", light)
        self.keys_row.hide()

        def lit():
            v = self.keys.get("Brightness", -1)
            self.keys_row.setVisible(v is not None and v >= 0)
            light.set_value(v)
        self.keys.changed.connect(lit)
        self.section("Related settings")
        self.link("lock", "Screen lock", "Ask for the password after sleep", "screen-lock")
        self.link("plug", "Power Statistics", "Every measurement the system keeps, in its own tool",
                  lambda: system.start(["gnome-power-statistics"]) if system.has("gnome-power-statistics") else system.gnome_panel("power"))

    @staticmethod
    def times(button, seconds):
        list_ = [(m * 60, span(m)) for m in TIMES]
        if seconds and seconds not in dict(list_):
            list_ = sorted(list_ + [(seconds, span(max(1, round(seconds / 60))) if seconds >= 60 else f"{seconds} seconds")])
        button.set_choices(list_ + [(0, "Never")], seconds)

    def modes(self):
        have = [p.get("Profile") for p in self.profiles.get("Profiles", [])]
        self.mode_row.setVisible(bool(have))
        now = self.profiles.get("ActiveProfile")
        self.mode.set_choices([(k, v) for k, v in MODES.items() if k in have], now)
        why = self.profiles.get("PerformanceDegraded")
        self.mode_row.set_text("Performance is limited at the moment" + {"lap-detected": " because the device is on a lap", "high-operating-temperature": " because the device is hot"}.get(why, "")
                               if why else "Optimize your device based on power use and performance")

    def _mode(self, v):
        self.profiles.set("ActiveProfile", "s", v, lambda _, e: (e and self.win.complain(e), self.profiles.refresh()))

    def charge(self):
        b = self.battery
        there = bool(b.get("IsPresent")) and b.get("Type") == 2
        self.head.setVisible(there)
        if not there:
            return
        p, state = b.get("Percentage", 0), b.get("State", 0)
        self.percent.setText(f"{p:.0f}%")
        # Batteries stop short of 100% to last longer, and call themselves full there.
        held = state == 4 and p < 95
        self.state.setText("Plugged in, not charging" if held else STATES.get(state, "Battery"))
        secs = b.get("TimeToFull") if state == 1 else b.get("TimeToEmpty")
        self.left.setText((f"Fully charged in {left_text(secs)}" if state == 1 else f"Estimated time remaining: {left_text(secs)}") if secs else "")
        self.left.setVisible(bool(secs))
        self.bar.set_value(p / 100, "danger" if p <= 10 and state != 1 else "caution" if p <= 20 and state != 1 else "accent")

    # -- what the battery has recorded
    def build_history(self):
        self.device, self.props = None, {}
        self.history = self.add(Panel())
        lay = QVBoxLayout(self.history)
        lay.setContentsMargins(20, 14, 20, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(Label("Battery level", 14, weight=QFont.DemiBold), 1)
        self.range = DropButton(RANGES, 86400)
        self.range.setAccessibleName("Time shown")
        self.range.chosen.connect(lambda _: self.read_history())
        head.addWidget(self.range)
        lay.addLayout(head)
        self.graph = BatteryGraph()
        lay.addWidget(self.graph)
        self.totals = Label("", 12, "text2", wrap=True)
        lay.addWidget(self.totals)
        self.history.hide()
        self.health = self.expander("battery", "Battery health", "")
        self.health_rows = {key: self.health.row(title, "", Label("", 14, "text2")) for key, title in (
            ("Capacity", "Capacity left, compared with when it was new"), ("EnergyFull", "Holds when full"), ("EnergyFullDesign", "Held when new"),
            ("ChargeCycles", "Charge cycles"), ("Model", "Model"))}
        self.health.hide()

    def find_battery(self):
        """The real battery; the one for display has no history."""
        def listed(value, error):
            for path in (value[0] if value else []):
                system.get_all(system.SYSTEM, UPOWER, path, DEVICE, lambda v, e, path=path: self.got_device(path, v))
        system.call(system.SYSTEM, UPOWER, "/org/freedesktop/UPower", UPOWER, "EnumerateDevices", None, listed)

    def got_device(self, path, props):
        if not props or props.get("Type") != 2 or not props.get("PowerSupply") or self.device not in (None, path):
            return
        self.device, self.props = path, props
        self.show_health()
        if props.get("HasHistory"):
            self.read_history()

    def show_health(self):
        p = self.props
        values = {"Capacity": f"{p['Capacity']:.0f}%" if p.get("Capacity") else "", "Model": " ".join(x for x in (p.get("Vendor"), p.get("Model")) if x),
                  "ChargeCycles": str(p["ChargeCycles"]) if p.get("ChargeCycles", 0) > 0 else ""}
        for key in ("EnergyFull", "EnergyFullDesign"):
            values[key] = f"{p[key]:.1f} Wh" if p.get(key) else ""
        for key, row in self.health_rows.items():
            row.setVisible(bool(values[key]))
            row.controls[0].setText(values[key])
        self.health.setVisible(any(values.values()))
        self.health.set_text(f"{values['Capacity']} of its first capacity" if values["Capacity"] else "What the battery reports about itself")

    def read_history(self):
        span_, path = self.range.value, self.device
        if not path:
            return
        got = {}

        def part(kind, value, error):
            got[kind] = value[0] if value else []
            if len(got) == 2 and span_ == self.range.value:
                self.show_history(got["charge"], got["rate"], span_)
        for kind in ("charge", "rate"):
            system.call(system.SYSTEM, UPOWER, path, DEVICE, "GetHistory", GLib.Variant("(suu)", (kind, span_, 500)),
                        lambda v, e, kind=kind: part(kind, v, e))

    def show_history(self, charge, rate, span_):
        self.history.show()
        self.graph.set_data(charge, span_)
        self.totals.setText(summary(charge, rate))

    def opened(self):
        for x in (self.battery, self.profiles, self.keys):
            x.refresh()
        if self.device:
            self.read_history()
        self.find_battery()

