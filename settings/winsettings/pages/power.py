"""System > Power & battery."""
import re

from gi.repository import GLib
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import machine, powerdata, system
from ..batterygraph import BatteryGraph, summary
from ..controls import Bar, DropButton, Label, Page, Slider, Switch
from ..powerdata import DEVICE, ROOT, UPOWER, span_text, state_text
from ..system import INTERFACE, POWER, SESSION_IDLE, G
from ..common import Panel

MODES = {"power-saver": "Best power efficiency", "balanced": "Balanced", "performance": "Best performance"}
# The daemon has had two names; tuned answers to both.
PROFILES = (("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"), ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles"))
DEGRADED = {"lap-detected": "because the device is on your lap", "high-operating-temperature": "because the device is hot"}
TIMES = (1, 2, 3, 5, 10, 15, 20, 25, 30, 45, 60, 120, 180, 240, 300)
RANGES = [(86400, "Last 24 hours"), (7 * 86400, "Last 7 days")]
LID = {"ignore": "Do nothing", "suspend": "Sleep", "hibernate": "Hibernate", "lock": "Lock", "poweroff": "Shut down",
       "suspend-then-hibernate": "Sleep, then hibernate", "hybrid-sleep": "Hybrid sleep", "reboot": "Restart", "halt": "Halt"}
CRITICAL = {"HybridSleep": "Hybrid sleep", "Hibernate": "Hibernate", "PowerOff": "Shut down", "Suspend": "Sleep", "Ignore": "Do nothing"}
# logind only reads its files; the values come from the lists above, never from outside.
LID_FILE = "/etc/systemd/logind.conf.d/90-win11-settings.conf"
LID_SCRIPT = (f'mkdir -p /etc/systemd/logind.conf.d && printf "[Login]\\nHandleLidSwitch=%s\\nHandleLidSwitchExternalPower=%s\\nHandleLidSwitchDocked=%s\\n" "$1" "$2" "$3" > {LID_FILE}'
              ' && { systemctl reload systemd-logind || true; }')
LOGIN = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
SESSION_MANAGER = ("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager")


def span(minutes):
    return f"{minutes} minute{'s' * (minutes != 1)}" if minutes < 60 else f"{minutes // 60} hour{'s' * (minutes != 60)}"


def lid_file(path=LID_FILE):
    """What this program wrote before about the lid."""
    try:
        with open(path, encoding="utf-8") as f:
            return dict(re.findall(r"^(HandleLidSwitch\w*)=([a-z-]+)$", f.read(), re.M))
    except (OSError, UnicodeError):
        return {}


class Power(Page):
    def build(self):
        self.battery = system.Props(system.SYSTEM, UPOWER, ROOT + "/devices/DisplayDevice", DEVICE, self)
        self.daemons = [system.Props(system.SYSTEM, name, path, name, self) for name, path in PROFILES]
        self.devices = powerdata.Devices(self)
        self.devices.changed.append(self.got_devices)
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
        self.mode.chosen.connect(self.set_mode)
        self.holds = self.expander("info", "An app is holding the power mode", "")
        self.holds.hide()
        for daemon in self.daemons:
            daemon.changed.connect(self.modes)
        self.build_sleep(s, laptop)
        self.build_buttons(s, laptop)
        self.build_screen(s)
        if laptop:
            self.build_battery(s)
        self.others_title = self.section("Batteries of other devices")
        self.others_title.hide()
        self.others = {}
        self.others_at = self.col.count()
        self.build_awake()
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
        self.timer = QTimer(self, interval=20000, timeout=self.look)
        self.modes()

    # -- power mode
    @property
    def profiles(self):
        return next((d for d in self.daemons if d.get("Profiles")), self.daemons[0])

    def modes(self):
        p = self.profiles
        have = [x.get("Profile") for x in p.get("Profiles", [])]
        self.mode.setVisible(bool(have))
        now = p.get("ActiveProfile")
        self.mode.set_choices([(k, v) for k, v in MODES.items() if k in have], now)
        why = p.get("PerformanceDegraded") or p.get("PerformanceInhibited")
        if not have:
            text = "Not available here: it needs the power-profiles-daemon or tuned service" if all(d.ready for d in self.daemons) else "Optimize your device based on power use and performance"
        elif why:
            text = f"Performance is limited at the moment {DEGRADED.get(why, f'({why})')}"
        else:
            text = "Optimize your device based on power use and performance"
        self.mode_row.set_text(text)
        holds = p.get("ActiveProfileHolds") or []
        self.holds.setVisible(bool(holds))
        shown = [(h.get("ApplicationId", ""), h.get("Profile", ""), h.get("Reason", "")) for h in holds]
        if shown != getattr(self, "held", None):
            self.held = shown
            self.holds.clear()
            for app, profile, reason in shown:
                self.holds.row(app or "An app", f"{MODES.get(profile, profile)}: {reason}" if reason else MODES.get(profile, profile))
            self.holds.set_text("Choosing a power mode yourself ends this")
        if getattr(self, "saver", None):
            self.saver.setChecked(now == "power-saver")
            self.saver.setEnabled("power-saver" in have)

    def set_mode(self, v):
        daemon = self.profiles
        daemon.set("ActiveProfile", "s", v, lambda _, e: (e and self.win.complain(e), daemon.refresh()))

    # -- screen and sleep
    def build_sleep(self, s, laptop):
        sleep = self.expander("power", "Screen, sleep & lid timeouts" if laptop else "Screen and sleep", "Choose when your device turns off the screen and goes to sleep")
        self.idle = DropButton()
        idle = G(SESSION_IDLE)
        self.bind(idle, "idle-delay", lambda v: self.times(self.idle, v), self.idle)
        self.idle.chosen.connect(lambda v: idle.set("idle-delay", v))
        sleep.row("Turn my screen off after", "", self.idle)
        self.then = []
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
            self.bind(s, what, show, d)
            self.bind(s, when, show, d)
            d.chosen.connect(choose)
            text = f"{word}make my device sleep after"
            sleep.row(text[0].upper() + text[1:], "", d)
            # Only where the PC can hibernate: what happens when that time is up.
            then = DropButton([("suspend", "Sleep"), ("hibernate", "Hibernate")])
            label = f"{word}when that time is up"
            r = sleep.row(label[0].upper() + label[1:], "", then)
            r.hide()

            def kind(_=None, then=then, what=what):
                v = s.get(what)
                then.set_value("suspend" if v == "nothing" else v)
                then.setEnabled(v != "nothing")
            self.bind(s, what, kind, then)
            then.chosen.connect(lambda v, what=what: s.set(what, v))
            self.then.append(r)
        self.switch("", "Dim the screen when inactive", "", s, "idle-dim", into=sleep)
        low = self.slider("", "Brightness while dimmed", "", s, "idle-brightness", 0, 100, 5, label=lambda v: f"{v:.0f}%", into=sleep)
        if low:
            self.bind(s, "idle-dim", lambda v: low.setEnabled(bool(v)))

    @staticmethod
    def times(button, seconds):
        list_ = [(m * 60, span(m)) for m in TIMES]
        if seconds and seconds not in dict(list_):
            list_ = sorted(list_ + [(seconds, span(max(1, round(seconds / 60))) if seconds >= 60 else f"{seconds} seconds")])
        button.set_choices(list_ + [(0, "Never")], seconds)

    # -- power button and lid
    def build_buttons(self, s, laptop):
        buttons = self.expander("lid", "Lid & power button controls" if laptop else "Power button", "Choose what your device does when you press the power button")
        self.button, self.lid, self.lid_rows, self.hibernates = None, None, {}, False
        if s.has("power-button-action"):
            self.button = DropButton()
            self.bind(s, "power-button-action", lambda v: self.button_choices(False), self.button)
            self.button.chosen.connect(lambda v: s.set("power-button-action", v))
            buttons.row("Pressing the power button will make my PC", "", self.button)
        if laptop:
            self.lid = system.Props(system.SYSTEM, *LOGIN, self)
            self.lid_written = lid_file()
            for key, title in (("HandleLidSwitch", "On battery, closing the lid will make my PC"), ("HandleLidSwitchExternalPower", "When plugged in, closing the lid will make my PC"),
                               ("HandleLidSwitchDocked", "With an external display or dock, closing the lid will make my PC")):
                d = DropButton()
                d.chosen.connect(lambda v, key=key: self.set_lid(key, v))
                self.lid_rows[key] = (buttons.row(title, "Changing this asks for the password", d), d)
                self.lid_rows[key][0].hide()
            self.lid_note = buttons.row("Closing the lid", "What happens is decided by the system.")
            self.lid.changed.connect(self.show_lid)

    def button_choices(self, _):
        if not self.button:
            return
        now = G(POWER).get("power-button-action")
        choices = [("nothing", "Do nothing"), ("suspend", "Sleep"), ("hibernate", "Hibernate"), ("interactive", "Ask to shut down")]
        self.button.set_choices([c for c in choices if c[0] != "hibernate" or self.hibernates or now == "hibernate"], now)

    def lid_values(self):
        main = self.lid.get("HandleLidSwitch") or "suspend"
        return {"HandleLidSwitch": main, "HandleLidSwitchExternalPower": self.lid.get("HandleLidSwitchExternalPower") or main,
                "HandleLidSwitchDocked": self.lid.get("HandleLidSwitchDocked") or "ignore"}

    def show_lid(self):
        there = bool(self.lid.get("HandleLidSwitch"))
        self.lid_note.setVisible(not there)
        offered = ["ignore", "suspend"] + (["hibernate"] if self.hibernates else []) + ["lock", "poweroff"]
        for key, (row, d) in self.lid_rows.items():
            row.setVisible(there)
            now = self.lid_values()[key]
            d.set_choices([(k, LID.get(k, k)) for k in offered + ([now] if now not in offered else [])], now)

    def set_lid(self, key, value):
        # logind may answer with the old values until a restart: what was written last counts for the other two
        values = dict(self.lid_values(), **self.lid_written)
        values[key] = value

        def done(_, error):
            if error:
                self.win.complain(error, "What the lid does could not be changed.")
                self.show_lid()
            else:
                self.lid_written = values
                QTimer.singleShot(800, self.lid.refresh)         # logind needs a moment to read its files again
                if not system.DRY:
                    QTimer.singleShot(2500, lambda: self.lid_values()[key] != value and self.win.tell("Settings", "Restart the PC for this to take effect."))
        system.as_admin(["sh", "-c", LID_SCRIPT, "sh", values["HandleLidSwitch"], values["HandleLidSwitchExternalPower"], values["HandleLidSwitchDocked"]], done)

    def can_hibernate(self):
        def got(value, error):
            self.hibernates = bool(value) and value[0] in ("yes", "challenge")
            for r in self.then:
                r.setVisible(self.hibernates)
            self.button_choices(None)
            if self.lid:
                self.show_lid()
        system.call(system.SYSTEM, *LOGIN, "CanHibernate", None, got)

    # -- brightness
    def build_screen(self, s):
        self.sensor = None
        if not s.has("ambient-enabled"):
            return
        self.sensor = system.Props(system.SYSTEM, "net.hadess.SensorProxy", "/net/hadess/SensorProxy", "net.hadess.SensorProxy", self)
        auto = self.switch("sun", "Change brightness automatically when lighting changes", "", s, "ambient-enabled")
        auto.hide()
        self.sensor.changed.connect(lambda: auto.setVisible(bool(self.sensor.get("HasAmbientLight"))))

    # -- battery
    def build_battery(self, s):
        self.section("Battery")
        saver = self.expander("leaf", "Energy saver", "Extend battery life by limiting some background activity", None, open_=True)
        self.switch("", "Turn energy saver on automatically when the battery is low", "", s, "power-saver-profile-on-low-battery", into=saver)
        self.saver = Switch()
        self.saver.clicked.connect(lambda v: self.set_mode("power-saver" if v else "balanced"))
        saver.row("Always use energy saver", "", self.saver)
        self.limit = Switch()
        self.limit.clicked.connect(self.set_limit)
        self.limit_row = self.row("battery", "Limit charging to protect the battery", "", self.limit)
        self.limit_row.hide()
        self.limited = None
        self.switch("battery", "Battery percentage", "Show the percentage beside the battery icon", G(INTERFACE), "show-battery-percentage")
        self.critical = self.row("warning", "When the battery is critically low", "")
        self.critical.hide()
        self.details = self.link("chip", "Battery details", "Health, capacity, maker and the charge over time", "battery")

    def show_limit(self):
        if not hasattr(self, "limit_row"):
            return
        path, p = next(((path, p) for path, p in self.devices.batteries().items() if p.get("ChargeThresholdSupported")), (None, None))
        self.limited = path
        self.limit_row.setVisible(bool(path))
        if path:
            self.limit.setChecked(bool(p.get("ChargeThresholdEnabled")))
            end = p.get("ChargeEndThreshold", 0)
            self.limit_row.set_text(f"Stops charging at {end}%, so the battery ages more slowly" if 0 < end < 100 else "Stops charging before the battery is full, so it ages more slowly")

    def set_limit(self, on):
        def done(_, error):
            if error:
                self.win.complain(error, "The charge limit could not be changed.")
            self.devices.read()
        system.call(system.SYSTEM, UPOWER, self.limited, DEVICE, "EnableChargeThreshold", GLib.Variant("(b)", (on,)), done, write=True)

    def got_devices(self):
        self.show_limit()
        peripherals = {p: v for p, v in self.devices.found.items() if powerdata.is_peripheral(v)}
        for gone in set(self.others) - set(peripherals):
            row = self.others.pop(gone)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        for path, v in peripherals.items():
            icon, kind = powerdata.KINDS.get(v.get("Type"), ("battery", "Device"))
            row = self.others.get(path)
            if not row:
                row = self.others[path] = self.row(icon, v.get("Model") or kind, "", Label("", 14, "text2"))
                self.col.insertWidget(self.others_at, row)
            row.controls[0].setText(powerdata.charge_text(v))
            row.set_text(kind + (", charging" if v.get("State") == 1 else ""))
        self.others_title.setVisible(bool(self.others))
        if self.device is None:
            path = next(iter(self.devices.batteries()), None)
            if path:
                self.device = path
                self.read_history()

    # -- what keeps the PC awake
    def build_awake(self):
        self.awake = self.expander("eye", "Apps keeping this PC awake", "")
        self.awake.hide()
        self.blocking = None

    def read_awake(self):
        def listed(value, error):
            paths = list(value[0]) if value else []
            found, left = [], [len(paths)]
            if not paths:
                self.show_awake(found)

            def one(path, flags):
                flags = flags[0] if flags else 0
                got = {}

                def part(key, v):
                    got[key] = v[0] if v else ""
                    if len(got) < 2:
                        return
                    if flags & (4 | 8):         # keeps from sleeping, or the screen from turning off
                        found.append((got["GetAppId"], got["GetReason"], flags))
                    finish()

                if not flags & (4 | 8):
                    finish()
                    return
                for method in ("GetAppId", "GetReason"):
                    system.call(system.SESSION, SESSION_MANAGER[0], path, SESSION_MANAGER[2] + ".Inhibitor", method, None, lambda v, e, method=method: part(method, v))

            def finish():
                left[0] -= 1
                if not left[0]:
                    self.show_awake(found)
            for path in paths:
                system.call(system.SESSION, SESSION_MANAGER[0], path, SESSION_MANAGER[2] + ".Inhibitor", "GetFlags", None, lambda v, e, path=path: one(path, v))
        system.call(system.SESSION, *SESSION_MANAGER, "GetInhibitors", None, listed)

    def show_awake(self, found):
        found = sorted(found)
        if found == self.blocking:
            return
        self.blocking = found
        self.awake.clear()
        for app, reason, flags in found:
            what = "Keeps the PC from sleeping" if flags & 4 else "Keeps the screen on"
            self.awake.row(app or "An app", f"{what}: {reason}" if reason else what)
        self.awake.setVisible(bool(found))
        self.awake.set_text(f"{len(found)} app{'s' * (len(found) != 1)}")

    # -- the head
    def charge(self):
        b = self.battery
        there = bool(b.get("IsPresent")) and b.get("Type") == 2
        self.head.setVisible(there)
        if not there:
            return
        p, state = b.get("Percentage", 0), b.get("State", 0)
        self.percent.setText(f"{p:.0f}%")
        self.state.setText(state_text(b.values))
        secs = b.get("TimeToFull") if state == 1 else b.get("TimeToEmpty")
        self.left.setText((f"Fully charged in {span_text(secs)}" if state == 1 else f"Estimated time remaining: {span_text(secs)}") if secs else "")
        self.left.setVisible(bool(secs))
        self.bar.set_value(p / 100, "danger" if p <= 10 and state != 1 else "caution" if p <= 20 and state != 1 else "accent")

    # -- what the battery has recorded
    def build_history(self):
        self.device = None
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
        self.history.setVisible(bool(charge))
        self.graph.set_data(charge, span_)
        self.totals.setText(summary(charge, rate))

    # -- while shown
    def look(self):
        self.devices.read()
        self.read_awake()

    def opened(self):
        for x in [self.battery, self.keys, *self.daemons] + [x for x in (self.lid, self.sensor) if x]:
            x.refresh()
        self.can_hibernate()
        if hasattr(self, "critical"):
            def got(value, error):
                self.critical.setVisible(bool(value))
                if value:
                    self.critical.set_text(f"{CRITICAL.get(value[0], value[0])}. The system decides this.")
            system.call(system.SYSTEM, UPOWER, ROOT, UPOWER, "GetCriticalAction", None, got)
        self.look()
        self.read_history()
        self.timer.start()

    def closed(self):
        self.timer.stop()
