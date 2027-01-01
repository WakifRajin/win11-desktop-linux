"""System > Display."""
from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QPainter
from PyQt5.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from .. import displays, system, wayland
from ..common import Panel
from ..controls import DropButton, InfoBar, Label, Page, Slider, Switch, keyboard_used
from ..forms import Facts
from ..system import COLOR, MUTTER, G
from ..theme import T
from ..widgets import Check, PushButton, focus_ring, rounded

NO_NIGHT = "This display or graphics driver doesn’t support Night light"

SESSION = system.SESSION
SCREEN = (SESSION, "org.gnome.SettingsDaemon.Power", "/org/gnome/SettingsDaemon/Power", "org.gnome.SettingsDaemon.Power.Screen")


class Arrangement(QWidget):
    """The displays as numbered rectangles that can be dragged."""
    picked = pyqtSignal(object)
    dropped = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.state, self.selected, self.drag, self.names = None, None, None, {}
        self.setFixedHeight(232)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName("Arrange your displays")
        T.changed.connect(self.update)

    def show_state(self, state, selected):
        self.state, self.selected = state, selected
        self.names = {m.connector: n + 1 for n, m in enumerate(state.monitors)}
        self.drag = None
        self.update()

    def _view(self):
        rects = self.state.rects()
        x0, y0 = min(r[1] for r in rects), min(r[2] for r in rects)
        w, h = max(r[1] + r[3] for r in rects) - x0, max(r[2] + r[4] for r in rects) - y0
        k = min((self.width() - 60) / w, (self.height() - 56) / h, 150 / max(min(r[4], r[3]) for r in rects))
        return k, (self.width() - w * k) / 2 - x0 * k, (self.height() - h * k) / 2 - y0 * k

    def _boxes(self):
        if not self.state or not self.state.used:
            return []
        k, dx, dy = self._view()
        return [(g, QRectF(x * k + dx, y * k + dy, w * k, h * k)) for g, x, y, w, h in self.state.rects()]

    def paintEvent(self, _):
        p = QPainter(self)
        rounded(p, self.rect(), 5, T.card, T.card_border)
        boxes = self._boxes()
        if self.drag:
            boxes = [(g, self.drag[2] if g is self.drag[0] or g[0] in self.drag[0] else r) for g, r in boxes]
            boxes.sort(key=lambda b: b[1] is self.drag[2])
        for g, r in boxes:
            on = self.selected in g
            box = r.adjusted(2, 2, -2, -2)
            rounded(p, box, 5, T.accent if on else T.screen, None if on else T.control_border)
            text = " | ".join(str(self.names[m.connector]) for m in g)
            p.setFont(T.font(max(16, min(34, int(r.height() / 3))), QFont.DemiBold))
            p.setPen(T.on_accent if on else T.screen_text)
            if len(boxes) > 1 and box.height() > 70:        # each has its own scale
                p.drawText(box.adjusted(0, 0, 0, -16), Qt.AlignCenter, text)
                p.setFont(T.font(12))
                p.drawText(box.adjusted(0, 0, 0, -10), Qt.AlignHCenter | Qt.AlignBottom, displays.percent(g[0].scale))
            else:
                p.drawText(box, Qt.AlignCenter, text)
            if on and self.hasFocus() and keyboard_used():
                focus_ring(p, r, 6)

    def _at(self, pos):
        return next(((g, r) for g, r in self._boxes() if r.contains(QPointF(pos))), None)

    def mousePressEvent(self, e):
        hit = self._at(e.pos())
        if hit and e.button() == Qt.LeftButton:
            self.selected = hit[0][0]
            self.picked.emit(self.selected)
            if len(self.state.groups()) > 1:
                self.drag = [hit[0], QPointF(e.pos()) - hit[1].topLeft(), QRectF(hit[1]), False]
            self.update()

    def mouseMoveEvent(self, e):
        if self.drag:
            to = QPointF(e.pos()) - self.drag[1]
            self.drag[3] = self.drag[3] or (to - self.drag[2].topLeft()).manhattanLength() > 4
            to.setX(max(4, min(self.width() - self.drag[2].width() - 4, to.x())))
            to.setY(max(4, min(self.height() - self.drag[2].height() - 4, to.y())))
            self.drag[2].moveTo(to)
            self.update()
        else:
            many = self.state and len(self.state.groups()) > 1
            self.setCursor(Qt.SizeAllCursor if many and self._at(e.pos()) else Qt.ArrowCursor)

    def mouseReleaseEvent(self, _):
        if not self.drag:
            return
        group, _, box, moved = self.drag
        k, dx, dy = self._view()
        self.drag = None
        if moved:
            for m in group:
                m.x, m.y = round((box.x() - dx) / k), round((box.y() - dy) / k)
            self.state.tidy(group)
            self.dropped.emit(group[0])
        self.update()

    def keyPressEvent(self, e):
        groups = self.state.groups() if self.state else []
        moves = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if e.key() not in moves or len(groups) < 2:
            super().keyPressEvent(e)
            return
        group = next((g for g in groups if self.selected in g), groups[0])
        dx, dy = moves[e.key()]
        if e.modifiers() & Qt.ControlModifier:      # Ctrl moves it to that side of the others
            w, h = self.state.size(group[0])
            others = [r for r in self.state.rects() if r[0] is not group and r[0][0] not in group]
            for m in group:
                m.x = (min(r[1] for r in others) - w if dx < 0 else max(r[1] + r[3] for r in others)) if dx else others[0][1]
                m.y = (min(r[2] for r in others) - h if dy < 0 else max(r[2] + r[4] for r in others)) if dy else others[0][2]
            self.state.tidy(group)
            self.dropped.emit(group[0])
        else:
            n = groups.index(group)
            self.selected = groups[(n + (dx or dy)) % len(groups)][0]
            self.picked.emit(self.selected)
        self.update()


class Badge(QAbstractButton):
    """The number shown on each display by Identify."""

    def __init__(self, number, screen):
        super().__init__(None)
        self.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setText(str(number))
        self.resize(150, 150)
        g = screen.geometry()
        self.move(g.left() + 40, g.bottom() - 250)

    def paintEvent(self, _):
        p = QPainter(self)
        rounded(p, self.rect(), 8, T.flyout, T.flyout_border)
        p.setFont(T.font(76, QFont.DemiBold))
        p.setPen(T.text)
        p.drawText(self.rect(), Qt.AlignCenter, self.text())


class Screens(Page):
    """What Display and Advanced display share: reading the displays, the chosen one, and asking for a change."""
    chosen = None           # the connector of the display chosen last, on either page

    def start(self):
        self.state, self.selected, self.borrowed, self.mm = None, None, set(), {}
        self.trouble = self.add(InfoBar())

    def follow(self):
        """Reads the displays, now and whenever they change."""
        system.bus(SESSION, lambda con: con and con.signal_subscribe(displays.NAME, displays.IFACE, "MonitorsChanged", displays.PATH, None, 0,
                                                                     lambda *a: QTimer.singleShot(250, self.load)))
        self.load()

    def usable(self, yes):
        """Whether the desktop lets Settings change the displays."""

    def choose(self, m):
        self.selected, Screens.chosen = m, m.connector
        self.sync()

    def again(self):
        """Opened again: the other page may have chosen another display."""
        m = self.state and self.state.by_connector(Screens.chosen)
        if m and m is not self.selected:
            self.selected = m
            self.sync()

    # -- reading
    def load(self):
        if system.has("xrandr"):
            system.run(["xrandr", "--verbose"], self._from_xrandr)
        system.call(SESSION, displays.NAME, displays.PATH, displays.IFACE, "GetCurrentState", None, self._loaded)

    def _loaded(self, raw, error):
        if error or not raw:
            self.trouble.say("Your desktop does not let Settings change the displays. " + str(error or ""), "caution")
            self.usable(False)
            return
        self.trouble.say("")            # a failed reading before must not stay
        self.usable(True)
        keep = Screens.chosen or (self.selected and self.selected.connector)
        self.state = displays.State(raw)
        self.selected = self.state.by_connector(keep) or self._here() or next((m for m in self.state.used if m.primary), None) or (self.state.used or self.state.monitors or [None])[0]
        self.sync()

    def _from_xrandr(self, text, _):
        self.borrowed, self.mm = displays.borrowed(text), displays.sizes(text)
        if self.state and self.selected:
            self.sync()

    def _here(self):
        """The display this window is on, so that a change is seen where it is made."""
        handle = self.win.windowHandle()
        m = self.state.by_connector(handle.screen().name()) if handle and handle.screen() else None
        return m if m and m.on else None

    # -- changing
    def change(self, how):
        if not self.state or not self.selected:
            return
        try:
            how(self.state, self.selected)
        except ValueError as e:
            self.win.tell("Display", str(e))
            self.load()
            return
        self.ask_for()

    def ask_for(self):
        """The desktop itself then asks to keep the change and takes it back after a while without an answer.
        That also works when the change made this window unusable."""
        bad = self.state.zoomed(self.borrowed)
        if bad:
            self.win.tell("Display", f"This scale does not work together with {bad.name}.",
                          "That display is connected to the second graphics chip of this computer. X11 cannot scale its picture, so it would "
                          "be zoomed in. Use 100% on every display while it is connected. Different scales need a Wayland session, which "
                          "can be chosen when you sign in.")
            self.load()
            return

        def done(_, error):
            if error:
                self.win.tell("Display", "This display setting cannot be used.", str(error))
            self.load()
        system.call(SESSION, displays.NAME, displays.PATH, displays.IFACE, "ApplyMonitorsConfig", self.state.request(displays.PERSISTENT), done, write=True)


class Display(Screens):
    def build(self):
        self.start()
        self.arrange = self.add(Arrangement())
        self.arrange.picked.connect(self._picked)
        self.arrange.dropped.connect(self._dropped)
        self.tools = self.add(QWidget())
        t = QHBoxLayout(self.tools)
        t.setContentsMargins(16, 8, 16, 8)
        self.hint = Label("Select a display to change its settings. Drag displays to rearrange them.", 12, "text2", wrap=True)
        t.addWidget(self.hint, 1)
        identify = PushButton("Identify")
        identify.clicked.connect(self.identify)
        self.kind = DropButton(most=340)
        self.kind.setAccessibleName("Multiple displays mode")
        self.kind.chosen.connect(self._kind)
        self.apply = PushButton("Apply", True)
        self.apply.clicked.connect(self.ask_for)
        self.apply.hide()
        for w in (self.apply, identify, self.kind):
            t.addWidget(w)
        self.section("Brightness & color")
        self.screen = system.Props(*SCREEN, self)
        self.config = system.Props(SESSION, displays.NAME, displays.PATH, displays.IFACE, self)
        self.bright = Slider(0, 100, 50)
        self.bright_row = self.row("sun", "Brightness", "Adjust the brightness of the built-in display", self.bright)
        self.bright_row.hide()
        self.screen.changed.connect(self.show_brightness)
        self.config.changed.connect(self.show_brightness)
        self.config.changed.connect(self.show_night)
        self.bright.moved.connect(self.set_brightness)
        color = G(COLOR)
        self.night = None
        if color:
            self.night = self.link("moon", "Night light", "Use warmer colors to help block blue light", "night-light")
            self.night.put(self.switch_for(color, "night-light-enabled"))
        self.hdr = Switch()
        self.hdr_row = self.row("palette", "Use HDR", "Brighter and more vivid colors in videos and games that support it", self.hdr)
        self.hdr.clicked.connect(lambda v: self.change(lambda s, m: s.set_hdr(m, v)))
        self.scale_title = self.section("Scale & layout")
        self.scale = DropButton()
        self.scale_row = self.row("scale", "Scale", "Change the size of text, apps, and other items", self.scale)
        self.scale.chosen.connect(lambda v: self.change(lambda s, m: s.set_scale(m, v)))
        self.fraction = Switch()
        self.fraction_row = self.row("scale", "Fractional scaling", "Offer sizes such as 125% and 150%. Some apps may look less sharp.", self.fraction)
        self.fraction.clicked.connect(self.set_fraction)
        self.held(self.fraction, G(MUTTER), "experimental-features")
        G(MUTTER).changed.connect(lambda k: k == "experimental-features" and self.features_changed())
        self.size = DropButton()
        self.row("resolution", "Display resolution", "Adjust the resolution to fit your connected display", self.size)
        self.size.chosen.connect(lambda v: self.change(lambda s, m: s.set_size(m, *v)))
        self.turn = DropButton(list(displays.TURNS.items()), 0)
        self.row("rotate", "Display orientation", "", self.turn)
        self.turn.chosen.connect(lambda v: self.change(lambda s, m: s.set_turn(m, v)))
        self.multi = self.expander("displays", "Multiple displays", "Choose the presentation mode for your displays")
        self.main = Check("Make this my main display")
        self.main.clicked.connect(self._main)
        self.multi.row("Main display", "It shows the desktop icons, and the status icons of the taskbar", self.main)
        self.section("Related settings")
        self.link("display", "Advanced display", "Display information, refresh rate", "advanced-display")
        self.link("chip", "Graphics", "Graphics cards, and which one an app uses", "graphics")
        self.link("palette", "Color profiles", "Manage the color profiles of your displays and printers", "color-profiles")
        for w in (self.hdr_row, self.fraction_row):
            w.hide()
        self.scale_row.setEnabled(False)
        self.follow()

    def usable(self, yes):
        self.arrange.setVisible(yes)
        self.tools.setVisible(yes)

    def ask_for(self):
        self.apply.hide()
        super().ask_for()

    def sync(self):
        s, m = self.state, self.selected
        many = len(s.monitors) > 1
        self.apply.hide()
        self.arrange.show_state(s, m)
        number = s.monitors.index(m) + 1 if m else 0
        self.hint.setText(f"Display {number} is selected: {m.name}. Select another one to change its settings, or drag them to rearrange." if many and m
                          else m.name if m else "No display was found")
        self.scale_title.setText(f"Scale & layout of display {number}" if many and m else "Scale & layout")
        self.kind.setVisible(many)
        self.multi.setVisible(many)
        if many:
            names = {x.connector: n + 1 for n, x in enumerate(s.monitors)}
            self.kind.set_choices([("duplicate", "Duplicate these displays"), ("extend", "Extend these displays")] +
                                  [("only:" + x.connector, f"Show only on {names[x.connector]}") for x in s.monitors], s.kind())
        if not m:
            return
        sizes = [(z, f"{z[0]} × {z[1]}" + (" (Recommended)" if m.best and z == (m.best.w, m.best.h) else "")) for z in m.resolutions()]
        self.size.set_choices(sizes, (m.mode.w, m.mode.h))
        choices = displays.scale_choices(m.mode)
        self.scale.set_choices(choices, min((c for c, _ in choices), key=lambda c: abs(c - m.scale)))
        self.scale_row.setEnabled(len(choices) > 1)
        self.scale_row.set_text("Change the size of text, apps, and other items" if len(choices) > 1 else "This resolution only fits a scale of 100%")
        self.turn.set_value(m.turn % 4)
        self.main.setChecked(m.primary)
        self.main.setEnabled(not m.primary and m.on)
        self.hdr_row.setVisible(m.on and m.can_hdr)
        self.hdr.setChecked(m.color_mode == displays.HDR)
        self.show_fraction()
        self.show_brightness()

    # -- brightness, night light, fractional scaling
    def backlight(self):
        """(serial, what the window manager says about the light of the chosen display), where it controls that itself (GNOME 49 on)."""
        try:
            serial, items = self.config.get("Backlight")
            name = self.selected.connector
            found = next(d for d in items if d.get("connector") == name and d.get("value", -1) >= 0 and d.get("max", 0) > d.get("min", 0))
            return serial, found
        except (TypeError, ValueError, AttributeError, StopIteration):
            return None

    def show_brightness(self):
        light = self.backlight()
        if light:
            d = light[1]
            value = round((d["value"] - d.get("min", 0)) / (d["max"] - d.get("min", 0)) * 100)
            builtin = self.selected.builtin
        else:       # the settings daemon knows the light of the built-in display only
            value, builtin = self.screen.get("Brightness", -1), True
        self.bright_row.setVisible(value is not None and value >= 0)
        self.bright_row.set_text("Adjust the brightness of the built-in display" if builtin else "Adjust the brightness of the selected display")
        self.bright.set_value(value)

    def set_brightness(self, percent):
        light = self.backlight()
        if not light:
            self.screen.set("Brightness", "i", int(percent))
            return
        serial, d = light
        d["value"] = round(d.get("min", 0) + percent / 100 * (d["max"] - d.get("min", 0)))
        from gi.repository import GLib
        system.call(SESSION, displays.NAME, displays.PATH, displays.IFACE, "SetBacklight", GLib.Variant("(usi)", (serial, self.selected.connector, d["value"])), write=True)

    def show_night(self):
        if self.night and self.config.get("NightLightSupported") is False:
            self.night.set_text(NO_NIGHT)
            self.night.controls[0].setEnabled(False)

    def show_fraction(self):
        mutter = G(MUTTER)
        name = displays.fraction_feature(displays.on_x11(self.state)) if self.state else ""
        on = name in mutter.get("experimental-features", [])
        self.fraction_row.setVisible(bool(name))
        self.fraction.setChecked(on)

    def set_fraction(self, on):
        """Only this one word of the list is changed; the others may be somebody's."""
        mutter = G(MUTTER)
        name = displays.fraction_feature(displays.on_x11(self.state))
        have = [x for x in mutter.get("experimental-features", []) if x != name]
        mutter.set("experimental-features", have + [name] if on else have)

    def features_changed(self):
        if self.state:
            self.show_fraction()
            QTimer.singleShot(400, self.load)       # the window manager offers other sizes now

    def _kind(self, v):
        self.change(lambda s, m: s.set_kind(v))

    def _main(self):
        self.change(lambda s, m: s.make_primary(m))

    def identify(self):
        from PyQt5.QtGui import QGuiApplication
        if not self.state:
            return
        if wayland.native():
            from gi.repository import GLib
            wayland.ask("Identify", GLib.Variant("(a{ss})", ({m.connector: str(i + 1) for i, m in enumerate(self.state.monitors)},)))
            return
        self.badges = []
        for screen in QGuiApplication.screens():
            n = next((i + 1 for i, m in enumerate(self.state.monitors) if m.connector == screen.name()), None)
            if n is None:
                n = QGuiApplication.screens().index(screen) + 1
            b = Badge(n, screen)
            b.show()
            self.badges.append(b)
        QTimer.singleShot(3000, lambda: [b.close() for b in self.badges])

    def resizeEvent(self, e):
        """In a narrow window the words go above the buttons instead of into a thin column beside them."""
        super().resizeEvent(e)
        lay = self.tools.layout()
        lay.setDirection(QHBoxLayout.TopToBottom if self.width() < 560 else QHBoxLayout.LeftToRight)

    def opened(self):
        self.screen.refresh()
        self.config.refresh()
        self.again()

    def _picked(self, m):
        self.choose(m)

    def _dropped(self, m):
        self.choose(m)
        self.apply.show()


def rate_text(rate):
    return f"{rate:.2f} Hz".replace(".00 ", " ")


class AdvancedDisplay(Screens):
    def build(self):
        self.start()
        self.which = DropButton(most=340)
        self.which.chosen.connect(lambda c: self.choose(self.state.by_connector(c)))
        self.which_row = self.row("displays", "Select a display to view or change its settings", "", self.which)
        self.section("Display information")
        self.facts = Facts()
        card = self.add(Panel())
        lay = QHBoxLayout(card)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.facts)
        self.link("chip", "Display adapter properties", "Graphics cards, and which one an app uses", "graphics")
        self.section("Refresh rate")
        self.rate = DropButton()
        self.rate_row = self.row("rate", "Choose a refresh rate", "A higher rate gives smoother motion, but also uses more power", self.rate)
        self.rate.chosen.connect(lambda v: self.change(lambda s, m: s.set_mode(m, next(x for x in m.modes if x.id == v))))
        self.vary = Switch()
        self.vary_row = self.row("rate", "Variable refresh rate", "The display follows the pace of what is shown, which makes games and videos smoother", self.vary)
        self.vary.clicked.connect(lambda v: self.change(lambda s, m: s.set_variable(m, v)))
        self.colors_title = self.section("Color")
        self.colors = DropButton()
        self.colors_row = self.row("palette", "Color mode", "How many colors apps can use on this display", self.colors)
        self.colors.chosen.connect(lambda v: self.change(lambda s, m: s.set_colors(m, v)))
        self.range = DropButton(list(displays.RANGES.items()))
        self.range_row = self.row("sliders", "RGB range", "Choose another one if black looks gray, or if dark parts are all black", self.range)
        self.range.chosen.connect(lambda v: self.change(lambda s, m: s.set_range(m, v)))
        self.link("palette", "Color profiles", "Manage the color profile of this display", "color-profiles")
        self.other_title = self.section("Picture")
        self.under = Switch()
        self.under_row = self.row("display", "Underscanning", "Shrinks the picture for a TV that cuts off its edges", self.under)
        self.under.clicked.connect(lambda v: self.change(lambda s, m: s.set_underscan(m, v)))
        privacy = G("org.gnome.desktop.privacy")
        self.privacy = self.switch_for(privacy, "privacy-screen") if privacy and privacy.has("privacy-screen") else None
        self.privacy_row = self.row("lock", "Privacy screen", "People beside you cannot read what is on the display", self.privacy) if self.privacy else None
        for w in self.optional():
            w.hide()
        self.follow()

    def optional(self):
        """What only some displays and desktops offer."""
        return [w for w in (self.which_row, self.vary_row, self.colors_row, self.range_row, self.other_title, self.under_row, self.privacy_row) if w]

    def usable(self, yes):
        self.rate_row.setEnabled(yes)

    def opened(self):
        self.again()

    def sync(self):
        s, m = self.state, self.selected
        self.which_row.setVisible(len(s.monitors) > 1)
        self.which.set_choices([(x.connector, f"Display {n + 1}: {x.name}") for n, x in enumerate(s.monitors)], m and m.connector)
        self.rate_row.setEnabled(bool(m and m.on))
        if not m:
            return
        rates = [(x.id, rate_text(x.rate)) for x in m.rates()]
        self.rate.set_choices(rates, m.mode.id)
        self.rate_row.set_text("A higher rate gives smoother motion, but also uses more power" if len(rates) > 1 else "This display has only one refresh rate at this resolution")
        self.vary_row.setVisible(m.on and m.can_vary())
        self.vary.setChecked(m.mode.variable)
        names = {displays.SDR: "Standard", displays.HDR: "High dynamic range (HDR)", displays.NATIVE: "All colors of the display"}
        modes = [(v, names[v]) for v in m.color_modes if v in names]
        self.colors_row.setVisible(m.on and len(modes) > 1)
        self.colors.set_choices(modes, m.color_mode)
        self.range_row.setVisible(m.on and m.rgb_range in displays.RANGES)
        self.range.set_value(m.rgb_range)
        self.under_row.setVisible(m.on and m.underscan is not None)
        self.under.setChecked(bool(m.underscan))
        if self.privacy_row:
            self.privacy_row.setVisible(m.on and m.privacy is not None)
            self.privacy_row.setEnabled(not (m.privacy and m.privacy[1]))
        self.other_title.setVisible(any(w and not w.isHidden() for w in (self.under_row, self.privacy_row)))
        self.show_facts()

    def show_facts(self):
        m = self.selected
        mm = m.mm if all(m.mm) else self.mm.get(m.connector, (0, 0))
        kind = displays.connection(m.connector)
        rate = rate_text(m.mode.rate)
        pairs = [("Display name", m.name), ("Connection", f"{kind} ({m.connector})" if kind else m.connector)]
        pairs += [(k, v) for k, v in (("Manufacturer", m.vendor), ("Model", m.product)) if v and v != "unknown"]
        if m.serial and m.serial.strip("0x") and m.serial != "unknown":
            pairs.append(("Serial number", m.serial))
        if displays.inches(mm):
            pairs.append(("Screen size", f"{displays.inches(mm)} ({mm[0]} × {mm[1]} mm)"))
        if m.on:
            pairs += [("Desktop mode", f"{m.mode.w} × {m.mode.h}, {rate}"), ("Refresh rate", (f"Variable, {m.slowest} to {rate}" if m.slowest else f"Variable, up to {rate}") if m.mode.variable else rate),
                      ("Scale", displays.percent(m.scale))]
        else:
            pairs.append(("Desktop mode", "This display is not used"))
        if m.best:
            pairs.append(("Recommended resolution", f"{m.best.w} × {m.best.h}"))
        if m.color_mode is not None:
            pairs.append(("Color space", "High dynamic range (HDR)" if m.color_mode == displays.HDR else "Standard dynamic range (SDR)"))
        self.facts.set_pairs(pairs)


class NightLight(Page):
    LOW, HIGH = 1700, 4700         # the warmest and the coolest that the desktop offers

    def build(self):
        s = G(COLOR)
        self.switch("moon", "Night light", "Screens emit blue light, which can keep you up at night. Night light displays warmer colors to help you sleep.", s, "night-light-enabled")
        config = system.Props(SESSION, displays.NAME, displays.PATH, displays.IFACE, self)
        missing = self.add(InfoBar())
        config.changed.connect(lambda: missing.say(NO_NIGHT + "." if config.get("NightLightSupported") is False else "", "caution"))
        self.section("Color")
        warm = Slider(0, 100, 50)
        self.bind(s, "night-light-temperature", lambda v: warm.set_value(round((self.HIGH - v) / (self.HIGH - self.LOW) * 100)), warm)
        warm.moved.connect(lambda v: s.set("night-light-temperature", int(self.HIGH - v / 100 * (self.HIGH - self.LOW))))
        self.row("sliders", "Strength", "Move to the right for warmer colors", warm)
        self.section("Schedule")
        self.when = DropButton([(True, "Sunset to sunrise"), (False, "Set hours")])
        e = self.expander("clock", "Schedule night light", "", self.when, open_=True)
        hours = [(h / 4, time_text(h / 4)) for h in range(96)]
        self.start, self.stop = DropButton(hours), DropButton(hours)
        rows = [e.row("Turn on", "", self.start), e.row("Turn off", "", self.stop)]
        where = e.row("Location services find out when the sun sets where you are", "They are turned on under Privacy & security > Location")

        def auto(v):
            self.when.set_value(v)
            for r in rows:
                r.setVisible(not v)
            where.setVisible(v)
            e._fit()
        self.bind(s, "night-light-schedule-automatic", auto, self.when)
        self.when.chosen.connect(lambda v: s.set("night-light-schedule-automatic", v))
        for d, key in ((self.start, "night-light-schedule-from"), (self.stop, "night-light-schedule-to")):
            def show(v, d=d):
                near = round(v * 4) / 4 % 24
                d.set_value(near)
            self.bind(s, key, show, d)
            d.chosen.connect(lambda v, k=key: s.set(k, float(v)))


def time_text(h):
    from ..system import INTERFACE
    hour, minute = int(h), round(h % 1 * 60)
    if G(INTERFACE).get("clock-format") == "24h":
        return f"{hour:02}:{minute:02}"
    return f"{hour % 12 or 12}:{minute:02} {'AM' if hour < 12 else 'PM'}"
