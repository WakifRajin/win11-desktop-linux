"""Time & language: the clock, the language and the regional format, keyboards."""
import xml.etree.ElementTree as X

import gi
from gi.repository import Gio, GLib
from PyQt5.QtCore import QDate, QDateTime, QLocale, QTime, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from .. import keys, locales, system, user, worldclocks, xkb
from ..controls import DropButton, Label, Page, PickDialog, Slider, Spinner, Switch
from ..locales import name as locale_name
from ..machine import size_text
from ..packages import output
from ..system import INTERFACE, KEYBOARD, G
from ..widgets import FlatButton, FluentDialog, FluentMenu, PushButton
from ..common import Panel

INPUT, DATE, REGION, CALENDAR = "org.gnome.desktop.input-sources", "org.gnome.desktop.datetime", "org.gnome.system.locale", "org.gnome.desktop.calendar"
CLOCK = (system.SYSTEM, "org.freedesktop.timedate1", "/org/freedesktop/timedate1", "org.freedesktop.timedate1")
LOCALE = (system.SYSTEM, "org.freedesktop.locale1", "/org/freedesktop/locale1", "org.freedesktop.locale1")
SYNC = (system.SYSTEM, "org.freedesktop.timesync1", "/org/freedesktop/timesync1", "org.freedesktop.timesync1.Manager")
FORMATS = ("LC_NUMERIC", "LC_TIME", "LC_MONETARY", "LC_PAPER", "LC_MEASUREMENT", "LC_NAME", "LC_ADDRESS", "LC_TELEPHONE", "LC_IDENTIFICATION")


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


class ChangeTime(FluentDialog):
    """Windows’ “Change date and time”: lists for each part. run() gives a QDateTime or None."""

    def __init__(self, win, now):
        super().__init__("Change date and time", win, width=420)
        d, t = now.date(), now.time()
        months = [(m, QLocale().standaloneMonthName(m)) for m in range(1, 13)]
        self.month = DropButton(months, d.month())
        self.day = DropButton([(n, str(n)) for n in range(1, 32)], d.day())
        self.year = DropButton([(n, str(n)) for n in range(min(2000, d.year()), max(2051, d.year() + 1))], d.year())
        self.hour = DropButton([(n, f"{n:02}") for n in range(24)], t.hour())
        self.minute = DropButton([(n, f"{n:02}") for n in range(60)], t.minute())
        for title, parts in (("Date", ((self.month, "Month"), (self.day, "Day"), (self.year, "Year"))), ("Time (24-hour)", ((self.hour, "Hour"), (self.minute, "Minute")))):
            self.text(title, 12, colour="text2")
            line = QHBoxLayout()
            line.setSpacing(8)
            for box, part in parts:
                box.setAccessibleName(part)
                box.chosen.connect(lambda _: self.check())
                line.addWidget(box)
            line.addStretch(1)
            self.body.addLayout(line)
        self.ok = self.button("Change", accent=True, fn=lambda: self.finish(self.value()))
        self.button("Cancel")
        self.check()

    def value(self):
        return QDateTime(QDate(self.year.value, self.month.value, self.day.value), QTime(self.hour.value, self.minute.value))

    def check(self):
        days = QDate(self.year.value, self.month.value, 1).daysInMonth()
        if self.day.value > days:
            self.day.set_value(days)
        self.day.set_choices([(n, str(n)) for n in range(1, days + 1)], self.day.value)


class DateTime(Page):
    def build(self):
        self.clock = system.Props(*CLOCK, self)
        self.add(ClockCard())
        auto_zone = Switch()
        d = G(DATE)
        self.zone_auto = self.row("location", "Set time zone automatically", "Needs location services, which find out where you are", auto_zone)
        self.zone_auto.setVisible(d.has("automatic-timezone"))
        self.bind(d, "automatic-timezone", lambda v: (auto_zone.setChecked(v), self.sync()), auto_zone)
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
        self.server = self.row("globe", "Time server", "")
        self.server.hide()
        self.section("Clock on the taskbar")
        s = G(INTERFACE)
        self.choice("clock", "Time format", "", s, "clock-format", [("12h", "12-hour (1:30 PM)"), ("24h", "24-hour (13:30)")])
        self.switch("calendar", "Show the date in the clock", "", s, "clock-show-date")
        self.switch("clock", "Show seconds in the clock", "Uses more power", s, "clock-show-seconds")
        self.switch("calendar", "Show the weekday", "", s, "clock-show-weekday")
        self.switch("calendar", "Show week numbers in the calendar", "", G(CALENDAR), "show-weekdate")
        self.clocks = None
        if worldclocks.available():
            self.section("Additional clocks")
            # GNOME's own calendar has no switch for them.
            shown = self.switch_for(system.taskbar(), "calendar-clocks") if worldclocks.ours() else None
            self.clocks = self.expander("globe", "Clocks for other places", "Shown in the calendar by the clock", shown, open_=True)
            self.fill_clocks()
        self.section("Related settings")
        self.link("globe", "Language & region", "Date and number formats", "language")
        self.clock.changed.connect(self.sync)
        self.sync()

    def opened(self):
        def got(values, error):
            name = values.get("ServerName")
            self.server.setVisible(bool(name))
            self.server.set_text(name or "")
        system.get_all(*SYNC, got)

    def sync(self):
        if not hasattr(self, "change_row"):
            return
        ntp = bool(self.clock.get("NTP"))
        self.auto.setChecked(ntp)
        self.auto.setEnabled(self.clock.get("CanNTP", False))
        self.auto_row.set_text("Your clock is synchronized with the internet" if self.clock.get("NTPSynchronized") else
                               "" if self.clock.get("CanNTP", True) else "No time synchronization service is installed")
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
        when = ChangeTime(self.win, QDateTime.currentDateTime()).run()
        if when and when.isValid():
            self._call("SetTime", GLib.Variant("(xbb)", (when.toMSecsSinceEpoch() * 1000, False, True)))

    # -- clocks for other places
    def fill_clocks(self):
        self.clocks.clear()
        places = worldclocks.saved()
        for place in places:
            city, zone = worldclocks.name_of(place)
            b = PushButton("Remove")
            b.setAccessibleName(f"Remove {city}")
            b.clicked.connect(lambda _, p=place: self.remove_clock(p))
            self.clocks.row(city, zone_name(zone) if zone else "", b)
        add = PushButton("Add")
        add.setAccessibleName("Add a clock")
        add.clicked.connect(self.add_clock)
        self.clocks.row("Add a clock", "", add)

    def remove_clock(self, place):
        """By what it is, not where it was in the list: GNOME Clocks may have changed the list meanwhile."""
        places = worldclocks.saved()
        at = next((i for i, p in enumerate(places) if p.equal(place)), None)
        if at is not None:
            del places[at]
        self.keep_clocks(places)

    def keep_clocks(self, places):
        worldclocks.save(places)
        self.fill_clocks()

    def add_clock(self):
        found = worldclocks.cities()
        chosen = PickDialog(self.win, "Add a clock", [(n, city, more) for n, (_, city, more) in enumerate(found)], ok="Add").run()
        if chosen is not None:
            self.keep_clocks([*worldclocks.saved(), found[chosen][0]])
            if worldclocks.ours():      # nobody adds a clock to keep it out of sight
                system.taskbar().set("calendar-clocks", True)


class Language(Page):
    def build(self):
        self.props = system.Props(*LOCALE, self)
        self.have, self.busy = [], False
        self.section("Language")
        self.display = DropButton()
        self.display.chosen.connect(self.set_display)
        self.lang = self.row("globe", "Windows display language", "Apps and the system use it after you sign in again", self.display)
        self.add_row = self.button_row("add", "Add a language", "Install translations, spelling and fonts for another language", "Add a language", self.add_language)
        self.add_row.setVisible(bool(locales.system_kind()))
        if system.has("gnome-language-selector"):
            self.link("download", "Language support", "The system’s own tool for languages and input methods", lambda: system.start(["gnome-language-selector"]))
        self.progress = self.row("download", "Installing", "", Spinner(18))
        self.progress.hide()
        self.section("Region")
        region = PushButton("Change")
        region.clicked.connect(self.pick_region)
        self.region = self.expander("calendar", "Regional format", "", region, open_=True)
        self.lines = {k: self.region.row(k) for k in ("Short date", "Long date", "Short time", "Long time", "First day of week", "Numbers", "Currency", "Measurement")}
        same = PushButton("Reset")
        same.clicked.connect(lambda: (G(REGION).reset("region"), self.sync()))
        self.same = self.region.row("Use the format of the display language", "", same)
        for w in (region, same):
            self.held(w, G(REGION), "region")
        self.section("Administrative language settings")
        copy = PushButton("Copy")
        copy.clicked.connect(self.copy_to_system)
        self.whole = self.row("key", "Sign-in screen, system accounts and new users", "", copy)
        self.section("Related settings")
        self.link("clock", "Date & time", "Time zone, 24-hour clock", "time")
        self.link("keyboard", "Typing", "Keyboards", "typing")
        self.props.changed.connect(self.sync)
        user.watch(self.sync)
        G(REGION).changed.connect(lambda _: self.sync())
        self.sync()

    def opened(self):
        def have(codes, error):
            self.have = codes or []
            self.sync()
        system.work(locales.installed, have)

    def system_locale(self):
        return next((x.split("=", 1)[1] for x in self.props.get("Locale", []) if x.startswith("LANG=")), "") or "en_US.UTF-8"

    def mine(self):
        """The language of this account; without a choice it is the system's."""
        return locales.plain(user.props().get("Language") or "") or self.system_locale()

    def sync(self):
        if not hasattr(self, "whole"):
            return
        now = self.mine()
        match = next((c for c in self.have if c == now), next((c for c in self.have if c.split(".")[0].split("_")[0] == now.split(".")[0]), now))
        self.display.set_choices([(c, locale_name(c)) for c in (self.have if match in self.have else [match, *self.have])], match)
        code = G(REGION).get("region") or self.mine()
        own = bool(G(REGION).get("region"))
        self.region.set_text(locale_name(code) + ("" if own else ", as the display language"))
        self.same.setVisible(own)
        q, at = QLocale(code.split(".")[0]), QDateTime.currentDateTime()
        metric = q.measurementSystem() == QLocale.MetricSystem
        for k, v in (("Short date", q.toString(at.date(), QLocale.ShortFormat)), ("Long date", q.toString(at.date(), QLocale.LongFormat)),
                     ("Short time", q.toString(at.time(), QLocale.ShortFormat)), ("Long time", at.time().toString("h:mm:ss AP" if "a" in q.timeFormat(QLocale.ShortFormat).lower() else "HH:mm:ss")),
                     ("First day of week", q.dayName(q.firstDayOfWeek())), ("Numbers", q.toString(1234567.89, "f", 2)), ("Currency", q.toCurrencyString(1234.5)),
                     ("Measurement", "Metric" if metric else "US" if q.measurementSystem() == QLocale.ImperialUSSystem else "Imperial")):
            self.lines[k].set_text(v)
        formats = next((x.split("=", 1)[1] for x in self.props.get("Locale", []) if x.startswith("LC_TIME=")), "")
        self.whole.set_text(f"Language: {locale_name(self.system_locale())}. Formats: {locale_name(formats or self.system_locale())}. Copying yours asks for an administrator.")

    def signed_out_note(self):
        self.win.ask("Sign out to finish", "The change takes effect after you sign in again.", yes="Got it")

    def set_display(self, code):
        def done(error):
            self.win.complain(error, "The language was not changed.")
            user.props().refresh()
            self.sync()
            if not error:
                self.signed_out_note()
        if user.props().ready and "Language" in user.props().values:
            user.set_language(user.props().where[2], code, done)
        else:       # no accounts service: there is only the system's language
            values = [x for x in self.props.get("Locale", []) if not x.startswith(("LANG=", "LANGUAGE="))] + ["LANG=" + code]
            system.call(*LOCALE, "SetLocale", GLib.Variant("(asb)", (values, True)), lambda _, e: (self.props.refresh(), done(e)), write=True, timeout=120000)

    def pick_region(self):
        now = G(REGION).get("region") or self.mine()
        items = [(c, locale_name(c), c.split(".")[0]) for c in self.have]
        code = PickDialog(self.win, "Regional format", items, next((c for c in self.have if c.split(".")[0] == now.split(".")[0]), None)).run()
        if code:
            G(REGION).set("region", code)
            self.sync()
            self.signed_out_note()

    def copy_to_system(self):
        if not self.win.ask("Copy your language settings?", "Your display language and regional format are then used on the sign-in screen, by system accounts and by new users.", yes="Copy"):
            return
        region = G(REGION).get("region") or self.mine()
        values = ["LANG=" + self.mine()] + [f"{k}={region}" for k in FORMATS]

        def done(_, error):
            self.win.complain(error, "The system settings were not changed.")
            self.props.refresh()
        system.call(*LOCALE, "SetLocale", GLib.Variant("(asb)", (values, True)), done, write=True, timeout=120000)

    # -- adding one
    def add_language(self):
        def have(codes, error):
            left = [c for c in codes or [] if c not in self.have]
            if not left:
                self.win.tell("Add a language", "No list of further languages could be read on this system.")
                return
            code = PickDialog(self.win, "Add a language", [(c, locale_name(c), f"{locales.native(c)}  |  {c.split('.')[0]}") for c in left], ok="Next").run()
            if code:
                self.working("Checking what has to be downloaded")
                system.work(lambda: locales.plan(code), lambda plan, e: self.confirm(code, plan, e))
        system.work(locales.available, have)

    def working(self, text):
        self.busy = bool(text)
        self.progress.setVisible(bool(text))
        self.progress.set_text(text)
        self.add_row.button.setEnabled(not text)

    def confirm(self, code, plan, error):
        self.working("")
        if error or plan is None:
            self.win.tell("Add a language", "This system cannot add a language from here.", str(error or ""))
            return
        if plan.packages:
            what = "These packages will be downloaded and installed" + (f" ({size_text(plan.size)})" if plan.size else "") + ":\n" + ", ".join(plan.packages[:40]) + \
                (f" and {len(plan.packages) - 40} more" if len(plan.packages) > 40 else "")
        else:
            what = "Nothing needs to be downloaded."
        if plan.step:
            what += f"\n\n{plan.step}. An administrator’s password is needed."
        if not self.win.ask(f"Add {locale_name(code)}?", what, yes="Install"):
            return
        self.working(f"Installing {locale_name(code)}. This can take some minutes.")

        def done(_, error):
            self.working("")
            self.win.complain(error, "The language was not installed.")
            self.opened()
            if error is None:
                system.work(locales.installed, check)

        def check(codes, _):
            if codes and code not in codes:
                self.win.tell("Add a language", f"{locale_name(code)} was not added.", f"The system did not generate the formats of {code}.")
        system.as_admin(plan.command, done)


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


def view_command(layout):
    """The program that draws a keyboard layout, or None."""
    if system.has("tecla"):
        return ["tecla", layout]
    if system.has("gkbd-keyboard-display"):
        return ["gkbd-keyboard-display", "-l", layout.replace("+", "\t")]
    return None


def engine_setup(engine):
    """The settings window that an input method brings, or None."""
    try:
        return Gio.DesktopAppInfo.new(f"ibus-setup-{engine.split(':')[0]}.desktop")
    except TypeError:
        return None


class Typing(Page):
    def build(self):
        self.names = {}
        self.section("Keyboards")
        b = PushButton("Add a keyboard", True)
        b.clicked.connect(self.add_layout)
        self.card = self.expander("keyboard", "Installed keyboards", "The first one is used when you sign in", b, open_=True)
        s = G(INPUT)
        self.held(b, s, "sources")
        s.changed.connect(self.changed_input)
        self.switch("windows", "Let me use a different input method for each app window", "", s, "per-window")
        wm = G("org.gnome.desktop.wm.keybindings")
        if wm.has("switch-input-source"):
            self.switching = self.link("keyboard", "Switch input method", "", "shortcuts")
            self.bind(wm, "switch-input-source", lambda v: self.switching.set_text(" or ".join(keys.text(x) for x in v if not x.startswith("XF86")) or "No key combination"))
        login = PushButton("Copy")
        login.clicked.connect(self.copy_to_login)
        self.button_login = self.row("key", "Use these keyboards on the sign-in screen", "Asks for an administrator", login)
        self.section("Special characters")
        self.picks = {}
        if s.has("xkb-options"):
            for group, icon, title, text in (("alternate", "text", "Alternate characters key", "Hold it to type more characters, such as € or é"),
                                             ("compose", "text", "Compose key", "Press it, then two characters that are combined into one"),
                                             ("caps", "keyboard", "Caps Lock key", "What the key does")):
                d = DropButton(xkb.GROUPS[group][0], "")
                d.chosen.connect(lambda v, g=group: s.set("xkb-options", xkb.choose(s.get("xkb-options", []), g, v)))
                self.picks[group] = self.held(d, s, "xkb-options")
                self.row(icon, title, text, d)
        self.options = {}
        if s.has("xkb-options"):
            card = self.expander("gear", "More keyboard options", "")
            for option, title, text in xkb.SWITCHES:
                w = Switch()
                w.clicked.connect(lambda v, o=option: s.set("xkb-options", xkb.toggle(s.get("xkb-options", []), o, v)))
                self.options[option] = self.held(w, s, "xkb-options")
                card.row(title, text, w)
        self.section("Keys")
        k = G(KEYBOARD)
        hold = self.expander("rate", "Repeat keys", "Keep typing a character while its key is held down", self.switch_for(k, "repeat"), open_=True)
        self.slider("", "Delay before repeating", "In milliseconds", k, "delay", 150, 1000, 50, into=hold)
        # The setting is the time between two characters; people think of speed.
        rate = Slider(5, 60, 30)
        self.bind(k, "repeat-interval", lambda v: rate.set_value(round(1000 / max(1, v))), rate)
        rate.moved.connect(lambda v: k.set("repeat-interval", round(1000 / v)))
        hold.row("Repeat rate", "Characters per second", rate)
        self.switch("keyboard", "Remember Num Lock", "Num Lock is as you left it after the next sign-in", k, "remember-numlock-state")
        self.switch("cursor", "Blinking cursor", "", G(INTERFACE), "cursor-blink")
        self.switch("mouse", "Paste with the middle mouse button", "Inserts the text that was marked last", G(INTERFACE), "gtk-enable-primary-paste")
        self.section("Related settings")
        self.link("access", "Accessibility keyboard", "Sticky keys, filter keys, on-screen keyboard", "a11y-keyboard")
        self.link("key", "Keyboard shortcuts", "See and change the key combinations", "shortcuts")
        self.sync()
        system.work(layouts, lambda v, e: (self.names.update(v or {}), self.sync()))

    def changed_input(self, key):
        if key in ("sources", "xkb-options"):
            self.sync()

    def sources(self):
        return [tuple(x) for x in G(INPUT).get("sources", [])]

    def sync(self):
        have = self.sources()
        self.card.clear()
        for n, key in enumerate(have):
            more = FlatButton("more", "", "More options", mono=True, pad=8)
            more.setAccessibleName(f"More options for {self.names.get(key, key[1])}")
            more.attach_menu(lambda n=n: self.menu(n))
            self.card.row(self.names.get(key, key[1]), "Input method" if key[0] == "ibus" else "Keyboard layout", more)
        if not have:
            self.card.row("English (US)", "Chosen by the system")
        options = G(INPUT).get("xkb-options", [])
        for group, d in getattr(self, "picks", {}).items():
            now, choices = xkb.chosen(options, group), xkb.GROUPS[group][0]
            d.set_choices(choices if now in dict(choices) else choices + [(now, f"Custom ({now})")], now)
        for option, w in getattr(self, "options", {}).items():
            w.setChecked(option in options)

    def menu(self, n):
        have = self.sources()
        kind, code = have[n]
        m = FluentMenu(self)

        def move(by):
            have.insert(n + by, have.pop(n))
            self.put(have)
        m.item("Move up", lambda: move(-1), icon="chev_up", enabled=n > 0)
        m.item("Move down", lambda: move(1), icon="chev_down", enabled=n < len(have) - 1)
        if kind == "xkb" and view_command(code):
            m.item("View layout", lambda: system.start(view_command(code)), icon="eye")
        if kind == "ibus" and engine_setup(code):
            m.item("Keyboard options", lambda: system.start(["gtk-launch", engine_setup(code).get_id()]), icon="gear")
        m.item("Remove", lambda: (have.pop(n), self.put(have)), icon="delete", enabled=len(have) > 1)
        return m

    @staticmethod
    def put(have):
        s = G(INPUT)
        s.set("sources", have)
        if s.get("current", 0) >= len(have):
            s.set("current", 0)

    def add_layout(self):
        have = self.sources()
        items = sorted(((k, v, "Input method" if k[0] == "ibus" else k[1]) for k, v in self.names.items() if k not in have and v), key=lambda x: x[1])
        key = PickDialog(self.win, "Add a keyboard", items, ok="Add").run()
        if key:
            self.put(have + [key])

    def copy_to_login(self):
        layouts_ = [code for kind, code in self.sources() if kind == "xkb"]
        if not layouts_:
            self.win.tell("Sign-in screen", "Add a keyboard layout first. Input methods cannot be used there.")
            return
        if not self.win.ask("Use these keyboards on the sign-in screen?", "The keyboard layouts and options are copied to the whole system.", yes="Copy"):
            return
        parts = [c.partition("+") for c in layouts_]
        args = (",".join(p[0] for p in parts), G(INPUT).get("xkb-model", "") or "pc105", ",".join(p[2] for p in parts),
                ",".join(G(INPUT).get("xkb-options", [])), True, True)
        system.call(*LOCALE, "SetX11Keyboard", GLib.Variant("(ssssbb)", args), lambda _, e: self.win.complain(e, "The sign-in screen was not changed."),
                    write=True, timeout=120000)
