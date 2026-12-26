"""Time & language: clock, regional formats, keyboards."""
import xml.etree.ElementTree as X

import gi
from gi.repository import GLib
from PyQt5.QtCore import QDate, QDateTime, QLocale, QTime, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import system
from ..controls import Label, Page, PickDialog, Slider, Switch
from ..packages import output
from ..system import INTERFACE, KEYBOARD, G
from ..widgets import FlatButton, FluentDialog, FluentMenu, PushButton, TextField
from .personalization import Panel

INPUT, DATE, REGION, CALENDAR = "org.gnome.desktop.input-sources", "org.gnome.desktop.datetime", "org.gnome.system.locale", "org.gnome.desktop.calendar"
CLOCK = (system.SYSTEM, "org.freedesktop.timedate1", "/org/freedesktop/timedate1", "org.freedesktop.timedate1")
LOCALE = (system.SYSTEM, "org.freedesktop.locale1", "/org/freedesktop/locale1", "org.freedesktop.locale1")


def zone_name(zone):
    city = zone.split("/")[-1].replace("_", " ")
    now = GLib.DateTime.new_now(GLib.TimeZone.new_identifier(zone) or GLib.TimeZone.new_utc())
    off = now.get_utc_offset() // 60000000
    return f"(UTC{'+' if off >= 0 else '-'}{abs(off) // 60:02}:{abs(off) % 60:02}) {city}"


class TimeLanguage(Page):
    def build(self):
        self.add(ClockCard())
        self.link("clock", "Date & time", "Time zones, automatic clock settings, calendar display", "time")
        self.link("globe", "Language & region", "Display language and regional format based on your region", "language")
        self.link("keyboard", "Typing", "Keyboards, repeat rate, special characters", "typing")


class ClockCard(Panel):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 14, 20, 14)
        words = QVBoxLayout()
        words.setSpacing(0)
        self.time, self.date = Label("", 40, weight=QFont.DemiBold), Label("", 14, "text2")
        words.addWidget(self.time)
        words.addWidget(self.date)
        lay.addLayout(words, 1)
        self.tick = QTimer(self, interval=500, timeout=self.show_now)
        G(INTERFACE).changed.connect(lambda _: self.show_now())
        self.show_now()

    def showEvent(self, _):
        self.tick.start()
        self.show_now()

    def hideEvent(self, _):
        self.tick.stop()

    def show_now(self):
        now = QDateTime.currentDateTime()
        self.time.setText(now.toString("HH:mm" if G(INTERFACE).get("clock-format") == "24h" else "h:mm AP"))
        self.date.setText(QLocale().toString(now, "dddd, MMMM d, yyyy"))


class DateTime(Page):
    def build(self):
        self.clock = system.Props(*CLOCK, self)
        self.add(ClockCard())
        auto_zone = Switch()
        d = G(DATE)
        self.zone_auto = self.row("location", "Set time zone automatically", "Location services find out where you are", auto_zone)
        self.zone_auto.setVisible(d.has("automatic-timezone"))
        self.bind(d, "automatic-timezone", lambda v: (auto_zone.setChecked(v), self.sync()))
        auto_zone.clicked.connect(lambda v: d.set("automatic-timezone", v))
        self.zone_button = PushButton("Change")
        self.zone_button.clicked.connect(self.pick_zone)
        self.zone = self.row("globe", "Time zone", "", self.zone_button)
        self.auto = Switch()
        self.auto.clicked.connect(self.set_auto)
        self.auto_row = self.row("update", "Set time automatically", "", self.auto)
        self.change = PushButton("Change")
        self.change.clicked.connect(self.set_time)
        self.change_row = self.row("clock", "Set the date and time manually", "", self.change)
        self.section("Clock on the taskbar")
        s = G(INTERFACE)
        self.choice("clock", "Time format", "", s, "clock-format", [("12h", "12-hour (1:30 PM)"), ("24h", "24-hour (13:30)")])
        self.switch("clock", "Show seconds in the clock", "Uses more power", s, "clock-show-seconds")
        self.switch("calendar", "Show the weekday", "", s, "clock-show-weekday")
        self.switch("calendar", "Show week numbers in the calendar", "", G(CALENDAR), "show-weekdate")
        self.section("Related settings")
        self.link("globe", "Language & region", "Date and number formats", "language")
        self.clock.changed.connect(self.sync)
        self.sync()

    def sync(self):
        if not hasattr(self, "change_row"):
            return
        ntp = bool(self.clock.get("NTP"))
        self.auto.setChecked(ntp)
        self.auto.setEnabled(self.clock.get("CanNTP", False))
        self.auto_row.set_text("Your clock is synchronized with the internet" if self.clock.get("NTPSynchronized") else "")
        self.change_row.setEnabled(not ntp and self.clock.ready)
        self.change_row.set_text("Turn off “Set time automatically” first" if ntp else "")
        zone = self.clock.get("Timezone")
        self.zone.set_text(zone_name(zone) if zone else "")
        self.zone_button.setEnabled(not G(DATE).get("automatic-timezone", False))

    def _call(self, method, args):
        system.call(*CLOCK, method, args, lambda _, e: (self.win.complain(e), self.clock.refresh()), write=True, timeout=120000)

    def set_auto(self, on):
        self.auto.setChecked(not on)
        self._call("SetNTP", GLib.Variant("(bb)", (on, True)))

    def pick_zone(self):
        def have(zones, error):
            if error or not zones:
                self.win.tell("Time zone", "The list of time zones could not be read.")
                return
            zone = PickDialog(self.win, "Time zone", zones, self.clock.get("Timezone")).run()
            if zone:
                self._call("SetTimezone", GLib.Variant("(sb)", (zone, True)))
        system.work(lambda: sorted(((z, zone_name(z), z.replace("_", " ")) for z in output(["timedatectl", "list-timezones"]).split()),
                                   key=lambda x: (float(x[1][4:10].replace(":", ".")), x[1])), have)

    def set_time(self):
        d = FluentDialog("Change date and time", self.win, width=360)
        now = QDateTime.currentDateTime()
        date, time = TextField(now.toString("yyyy-MM-dd")), TextField(now.toString("HH:mm"))
        for text, f in (("Date (year-month-day)", date), ("Time (24-hour)", time)):
            d.text(text, 12, colour="text2")
            f.setAccessibleName(text)
            d.body.addWidget(f)
        ok = d.button("Change", accent=True, fn=lambda: d.finish(True))
        d.button("Cancel")

        def read():
            return QDateTime(QDate.fromString(date.text().strip(), "yyyy-MM-dd"), QTime.fromString(time.text().strip(), "H:mm"))
        for f in (date, time):
            f.textChanged.connect(lambda: ok.setEnabled(read().isValid()))
        if d.run() and read().isValid():
            self._call("SetTime", GLib.Variant("(xbb)", (read().toMSecsSinceEpoch() * 1000, False, True)))


def locale_name(code):
    """'en_GB.UTF-8' -> 'English (United Kingdom)'"""
    q = QLocale(code.split(".")[0])
    if q.language() == QLocale.C:
        return code
    return f"{QLocale.languageToString(q.language())} ({QLocale.countryToString(q.country())})"


class Language(Page):
    def build(self):
        self.props = system.Props(*LOCALE, self)
        lang = PushButton("Change")
        lang.clicked.connect(self.pick_language)
        self.section("Language")
        self.lang = self.row("globe", "System language", "", lang)
        if system.has("gnome-language-selector"):
            self.link("download", "Add a language", "Install translations and fonts for more languages", lambda: system.start(["gnome-language-selector"]))
        self.section("Region")
        region = PushButton("Change")
        region.clicked.connect(self.pick_region)
        self.region = self.expander("calendar", "Regional format", "", region, open_=True)
        self.lines = {k: self.region.row(k) for k in ("Short date", "Long date", "Time", "Numbers", "Currency", "First day of week")}
        self.section("Related settings")
        self.link("clock", "Date & time", "Time zone, 24-hour clock", "time")
        self.link("keyboard", "Typing", "Keyboards", "typing")
        self.props.changed.connect(self.sync)
        G(REGION).changed.connect(lambda _: self.sync())
        self.sync()

    def locale(self):
        return next((x.split("=", 1)[1] for x in self.props.get("Locale", []) if x.startswith("LANG=")), "") or "en_US.UTF-8"

    def sync(self):
        self.lang.set_text(locale_name(self.locale()))
        code = G(REGION).get("region") or self.locale()
        self.region.set_text(locale_name(code) + ("" if G(REGION).get("region") else ", as the system language"))
        q, now = QLocale(code.split(".")[0]), QDateTime.currentDateTime()
        for k, v in (("Short date", q.toString(now.date(), QLocale.ShortFormat)), ("Long date", q.toString(now.date(), QLocale.LongFormat)), ("Time", q.toString(now.time(), QLocale.ShortFormat)),
                     ("Numbers", q.toString(1234567.89, "f", 2)), ("Currency", q.toCurrencyString(1234.5)), ("First day of week", q.dayName(q.firstDayOfWeek()))):
            self.lines[k].set_text(v)

    def _pick(self, title, now, then):
        def have(codes, error):
            items = sorted(((c, locale_name(c), c.split(".")[0]) for c in codes or [] if "_" in c), key=lambda x: x[1])
            seen, unique = set(), []
            for i in items:
                if i[2] not in seen:
                    seen.add(i[2])
                    unique.append(i)
            code = PickDialog(self.win, title, unique, next((i[0] for i in unique if i[2] == now.split(".")[0]), None)).run()
            if code:
                then(code.replace(".utf8", ".UTF-8"))
        system.work(lambda: output(["localectl", "list-locales"]).split(), have)

    def pick_region(self):
        def put(code):
            G(REGION).set("region", code)
            self.win.ask("Sign out to finish", "Apps use the new regional format after you sign in again.", yes="Got it")
        self._pick("Regional format", G(REGION).get("region") or self.locale(), put)

    def pick_language(self):
        def put(code):
            def done(_, error):
                self.win.complain(error, "The language was not changed.")
                self.props.refresh()
                if not error:
                    self.win.ask("Sign out to finish", "The language of the system changes after you sign in again.", yes="Got it")
            values = [x for x in self.props.get("Locale", []) if not x.startswith(("LANG=", "LANGUAGE="))] + ["LANG=" + code]
            system.call(*LOCALE, "SetLocale", GLib.Variant("(asb)", (values, True)), done, write=True, timeout=120000)
        self._pick("System language", self.locale(), put)


def layouts():
    """{(kind, id): name}: what the desktop can type with."""
    out = {}
    try:
        gi.require_version("GnomeDesktop", "4.0")
        from gi.repository import GnomeDesktop
        info = GnomeDesktop.XkbInfo()
        for code in info.get_all_layouts():
            ok, name = info.get_layout_info(code)[:2]
            if ok:
                out["xkb", code] = name
    except (ValueError, ImportError):
        try:
            for lay in X.parse("/usr/share/X11/xkb/rules/evdev.xml").iter("layout"):
                code, name = lay.findtext("configItem/name"), lay.findtext("configItem/description")
                out["xkb", code] = name
                for v in lay.iter("variant"):
                    out["xkb", f"{code}+{v.findtext('configItem/name')}"] = v.findtext("configItem/description")
        except (OSError, X.ParseError):
            pass
    for line in output(["ibus", "list-engine"]).splitlines() if system.has("ibus") else []:
        code, sep, name = line.strip().partition(" - ")
        if sep and not code.startswith("xkb:"):
            out["ibus", code] = name
    return out


class Typing(Page):
    def build(self):
        self.names = {}
        self.section("Keyboards")
        b = PushButton("Add a keyboard", True)
        b.clicked.connect(self.add_layout)
        self.card = self.expander("keyboard", "Installed keyboards", "The first one is used when you sign in", b, open_=True)
        s = G(INPUT)
        s.changed.connect(lambda k: self.sync() if k == "sources" else None)
        self.switch("windows", "Let me use a different input method for each app window", "", s, "per-window")
        self.section("Keys")
        k = G(KEYBOARD)
        hold = self.expander("rate", "Repeat keys", "Keep typing a character while its key is held down", self.switch_for(k, "repeat"), open_=True)
        self.slider("", "Delay before repeating", "In milliseconds", k, "delay", 150, 1000, 50, into=hold)
        # The setting is the time between two characters; people think of speed.
        rate = Slider(5, 60, 30)
        self.bind(k, "repeat-interval", lambda v: rate.set_value(round(1000 / max(1, v))))
        rate.moved.connect(lambda v: k.set("repeat-interval", round(1000 / v)))
        hold.row("Repeat rate", "Characters per second", rate)
        self.switch("cursor", "Blinking cursor", "", G(INTERFACE), "cursor-blink")
        self.switch("mouse", "Paste with the middle mouse button", "Inserts the text that was marked last", G(INTERFACE), "gtk-enable-primary-paste")
        self.section("Related settings")
        self.link("access", "Accessibility keyboard", "Sticky keys, filter keys, on-screen keyboard", "a11y-keyboard")
        self.link("key", "Keyboard shortcuts", "See and change the key combinations", "shortcuts")
        self.sync()
        system.work(layouts, lambda v, e: (self.names.update(v or {}), self.sync()))

    def sync(self):
        have = [tuple(x) for x in G(INPUT).get("sources", [])]
        self.card.clear()
        for n, key in enumerate(have):
            more = FlatButton("more", "", "More options", mono=True, pad=8)
            more.attach_menu(lambda n=n: self.menu(n))
            self.card.row(self.names.get(key, key[1]), "Input method" if key[0] == "ibus" else "Keyboard layout", more)
        if not have:
            self.card.row("English (US)", "Chosen by the system")

    def menu(self, n):
        have = [tuple(x) for x in G(INPUT).get("sources", [])]
        m = FluentMenu(self)

        def move(by):
            have.insert(n + by, have.pop(n))
            self.put(have)
        m.item("Move up", lambda: move(-1), icon="chev_up", enabled=n > 0)
        m.item("Move down", lambda: move(1), icon="chev_down", enabled=n < len(have) - 1)
        m.item("Remove", lambda: (have.pop(n), self.put(have)), icon="delete", enabled=len(have) > 1)
        return m

    @staticmethod
    def put(have):
        s = G(INPUT)
        s.set("sources", have)
        if s.get("current", 0) >= len(have):
            s.set("current", 0)

    def add_layout(self):
        have = [tuple(x) for x in G(INPUT).get("sources", [])]
        items = sorted(((k, v, "Input method" if k[0] == "ibus" else k[1]) for k, v in self.names.items() if k not in have and v), key=lambda x: x[1])
        key = PickDialog(self.win, "Add a keyboard", items, ok="Add").run()
        if key:
            self.put(have + [key])

