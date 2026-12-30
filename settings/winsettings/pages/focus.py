"""System > Focus: a session with do not disturb for a chosen time, and where GNOME has them, screen breaks and screen time."""
import os
import sys
import time

from PyQt5.QtCore import QDateTime, QLocale, QTimer

from .. import focustimer, system
from ..controls import Bar, DropButton, Page, Slider
from ..system import NOTIFICATIONS, G
from ..widgets import PushButton

BREAKS = "org.gnome.desktop.break-reminders"
LIMITS = "org.gnome.desktop.screen-time-limits"
KINDS = (("eyesight", "eye", "Eye breaks", "Look away from the screen for a moment"),
         ("movement", "person", "Movement breaks", "Stand up and move around"))


def clock(when):
    return QLocale().toString(QDateTime.fromSecsSinceEpoch(int(when)).time(), QLocale.ShortFormat)


def left_text(seconds):
    h, rest = divmod(max(0, int(seconds + .999)), 3600)
    return (f"{h}:{rest // 60:02}:{rest % 60:02}" if h else f"{rest // 60}:{rest % 60:02}")


def data():
    if system.DRY and focustimer.memory is None:
        focustimer.memory = focustimer.read()      # nothing is to be written
    return focustimer.read()


def wait_elsewhere(token):
    """Starts the program that ends the session even when Settings is closed."""
    args = [sys.executable, os.path.abspath(focustimer.__file__)]

    def alone(*_):
        system.start(["setsid", "-f", *args], write=True)
    if system.tool("systemd-run"):
        system.run(["systemd-run", "--user", "--collect", "--quiet", "--description=Focus session", "--", *args], lambda _, e: e and alone(), write=True)
    else:
        alone()


def start(minutes):
    s, now = G(NOTIFICATIONS), time.time()
    token = int(now * 1000)
    # Written first: whatever goes wrong afterwards, there is a note that do not disturb must go off again.
    focustimer.save({"minutes": minutes, "token": token, "ends": now + minutes * 60, "before": bool(s.get("show-banners", True))})
    focustimer.remember_login(True)
    s.set("show-banners", False)
    wait_elsewhere(token)


def stop():
    s, now = G(NOTIFICATIONS), data()
    if focustimer.running(now):
        focustimer.finish(s.get("show-banners", True), lambda: s.set("show-banners", True), now)


def ends_at():
    """When the running session is over, or None."""
    now = data()
    return now["ends"] if focustimer.running(now) and now["ends"] > time.time() else None


class Focus(Page):
    def build(self):
        s = G(NOTIFICATIONS)
        self.meter = Bar(0, 4, width=140)
        self.go = PushButton("Start focus session", True)
        self.go.clicked.connect(self.flip)
        self.head = self.row("moon", "Focus", "", [self.meter, self.go])
        self.minutes = Slider(5, 240, self.clamp(data().get("minutes")), 5, lambda v: f"{v:.0f} min")
        self.length = self.row("clock", "Session duration", "Turns on do not disturb for this long, then puts it back as it was. It ends even when Settings is closed.", self.minutes)
        self.link("bell", "Do not disturb", "Urgent alerts still appear", "notifications")
        self.build_breaks()
        self.build_limits()
        self.tick = QTimer(self, interval=500, timeout=self.sync)
        s.changed.connect(lambda k: k == "show-banners" and self.sync())

    @staticmethod
    def clamp(v):
        return max(5, min(240, v)) if isinstance(v, int) else 30

    def build_breaks(self):
        b = G(BREAKS)
        if not b.has("selected-breaks"):
            return
        self.section("Screen breaks")
        for key, icon, title, text in KINDS:
            k = G(f"{BREAKS}.{key}")
            if not k:
                continue
            e = self.expander(icon, title, text, self.in_list(b, key))
            self.times(e, "Remind me every", k, "interval-seconds", (600, 900, 1200, 1800, 2700, 3600, 5400, 7200))
            self.times(e, "Length of a break", k, "duration-seconds", (20, 30, 60, 120, 180, 300, 600, 900))
            self.switch("", "Show a reminder", "", k, "notify", into=e)
            self.switch("", "Tell me shortly before a break", "", k, "notify-upcoming", into=e)
            self.switch("", "Tell me when a break is overdue", "", k, "notify-overdue", into=e)
            self.switch("", "Play a sound", "", k, "play-sound", into=e)
            self.switch("", "Dim the screen during a break", "", k, "fade-screen", into=e)
            self.switch("", "Lock the screen during a break", "", k, "lock-screen", into=e)

    def in_list(self, schema, name):
        from ..controls import Switch
        s = Switch()
        self.bind(schema, "selected-breaks", lambda v: s.setChecked(name in v))

        def put(on):
            rest = [x for x in schema.get("selected-breaks", []) if x != name]
            schema.set("selected-breaks", rest + [name] if on else rest)
        s.clicked.connect(put)
        return s

    def times(self, e, title, schema, key, choices):
        if not schema.has(key):
            return
        d = DropButton()

        def text(v):
            return f"{v} seconds" if v < 60 else "1 minute" if v == 60 else f"{v // 60} minutes" if v < 3600 else f"{v / 3600:g} hour{'s' * (v != 3600)}"
        self.bind(schema, key, lambda v: d.set_choices([(c, text(c)) for c in sorted({*choices, v})], v))
        d.chosen.connect(lambda v: schema.set(key, v))
        e.row(title, "", d)

    def build_limits(self):
        s = G(LIMITS)
        if not s.has("daily-limit-enabled"):
            return
        self.section("Screen time")
        e = self.expander("clock", "Daily screen time limit", "Tells you when you have used the screen for long enough", self.switch_for(s, "daily-limit-enabled"))
        if s.has("daily-limit-seconds"):
            d = DropButton()

            def show(v):
                d.set_choices([(h * 1800, f"{h / 2:g} hour{'s' * (h != 2)}") for h in range(1, 25)] + ([(v, f"{v / 3600:.1f} hours")] if v % 1800 or v > 43200 else []), v)
            self.bind(s, "daily-limit-seconds", show)
            d.chosen.connect(lambda v: s.set("daily-limit-seconds", v))
            e.row("Time allowed each day", "", d)
        self.switch("", "Show the screen in grey once the limit is reached", "", s, "grayscale", into=e)
        self.switch("", "Keep a history of screen time", "", s, "history-enabled", into=e)

    def flip(self):
        stop() if ends_at() else start(int(self.minutes.value))
        self.sync()

    def sync(self):
        now = data()
        if focustimer.running(now) and now["ends"] <= time.time():
            stop()                  # over while nobody else put it back
            now = data()
        on = focustimer.running(now)
        quiet = not G(NOTIFICATIONS).get("show-banners", True)
        self.length.setVisible(not on)
        self.meter.setVisible(on)
        self.go.setText("End session" if on else "Start focus session")
        self.go.accent = not on
        self.go.updateGeometry()
        self.go.update()
        if on:
            left, whole = now["ends"] - time.time(), max(1, now.get("minutes", 30) * 60)
            self.head.set_title(f"Focus session: {left_text(left)} left")
            self.head.set_text(f"Do not disturb is on until {clock(now['ends'])}" if quiet else "Do not disturb was turned off. The session goes on.")
            self.meter.set_value(max(0, min(1, 1 - left / whole)))
        else:
            self.head.set_title("Get ready to focus")
            self.head.set_text("Do not disturb is already on" if quiet else "Choose how long, then start a session")

    def opened(self):
        now = data()
        if focustimer.running(now) and now["ends"] > time.time():
            wait_elsewhere(now["token"])        # in case the waiting program was lost; a second one leaves at once
        self.sync()
        self.tick.start()

    def closed(self):
        self.tick.stop()
