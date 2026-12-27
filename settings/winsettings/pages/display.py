"""System > Display."""
from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QPainter
from PyQt5.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from .. import displays, system, wayland
from ..controls import DropButton, InfoBar, Label, Page, Slider, keyboard_used
from ..system import COLOR, G
from ..theme import T
from ..widgets import Check, PushButton, focus_ring, rounded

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


class Display(Page):
    def build(self):
        self.state, self.selected, self.borrowed = None, None, set()
        self.trouble = self.add(InfoBar())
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
        bright = Slider(0, 100, 50)
        self.bright_row = self.row("sun", "Brightness", "Adjust the brightness of the built-in display", bright)
        self.bright_row.hide()

        def shown():
            v = self.screen.get("Brightness", -1)
            self.bright_row.setVisible(v is not None and v >= 0)
            bright.set_value(v)
        self.screen.changed.connect(shown)
        bright.moved.connect(lambda v: self.screen.set("Brightness", "i", int(v)))
        color = G(COLOR)
        if color:
            night = self.link("moon", "Night light", "Use warmer colors to help block blue light", "night-light")
            s = self.switch_for(color, "night-light-enabled")
            night.put(s)
        self.scale_title = self.section("Scale & layout")
        self.scale = DropButton()
        self.scale_row = self.row("scale", "Scale", "Change the size of text, apps, and other items", self.scale)
        self.scale.chosen.connect(lambda v: self.change(lambda s, m: s.set_scale(m, v)))
        self.size = DropButton()
        self.row("resolution", "Display resolution", "Adjust the resolution to fit your connected display", self.size)
        self.size.chosen.connect(lambda v: self.change(lambda s, m: s.set_size(m, *v)))
        self.turn = DropButton(list(displays.TURNS.items()), 0)
        self.row("rotate", "Display orientation", "", self.turn)
        self.turn.chosen.connect(lambda v: self.change(lambda s, m: s.set_turn(m, v)))
        self.rate = DropButton()
        self.row("rate", "Refresh rate", "A higher rate gives smoother motion, but also uses more power", self.rate)
        self.rate.chosen.connect(lambda v: self.change(lambda s, m: s.set_mode(m, next(x for x in m.modes if x.id == v))))
        self.multi = self.expander("displays", "Multiple displays", "Choose the presentation mode for your displays")
        self.main = Check("Make this my main display")
        self.main.clicked.connect(self._main)
        self.multi.row("Main display", "It shows the desktop icons, and the status icons of the taskbar", self.main)
        self.section("Related settings")
        self.info = self.expander("display", "Advanced display", "Display information, refresh rate")
        self.facts = self.info.row("Display information", "")
        self.link("palette", "Color profiles", "Manage the color profiles of your displays and printers", lambda: system.gnome_panel("color"))
        self.scale_row.setEnabled(False)
        system.bus(SESSION, lambda con: con and con.signal_subscribe(displays.NAME, displays.IFACE, "MonitorsChanged", displays.PATH, None, 0,
                                                                     lambda *a: QTimer.singleShot(250, self.load)))
        self.load()

    # -- reading
    def load(self):
        if system.has("xrandr"):
            system.run(["xrandr", "--verbose"], lambda text, _: setattr(self, "borrowed", displays.borrowed(text)))
        system.call(SESSION, displays.NAME, displays.PATH, displays.IFACE, "GetCurrentState", None, self._loaded)

    def _loaded(self, raw, error):
        if error or not raw:
            self.trouble.say("Your desktop does not let Settings change the displays. " + str(error or ""), "caution")
            self.arrange.hide()
            self.tools.hide()
            return
        self.trouble.say("")            # a failed reading before must not stay
        self.arrange.show()
        self.tools.show()
        keep = self.selected.connector if self.selected else None
        self.state = displays.State(raw)
        self.selected = self.state.by_connector(keep) or self._here() or next((m for m in self.state.used if m.primary), None) or (self.state.used or self.state.monitors or [None])[0]
        self.apply.hide()
        self.sync()

    def _here(self):
        """The display this window is on, so that a change is seen where it is made."""
        handle = self.win.windowHandle()
        m = self.state.by_connector(handle.screen().name()) if handle and handle.screen() else None
        return m if m and m.on else None

    def sync(self):
        s, m = self.state, self.selected
        many = len(s.monitors) > 1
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
        self.rate.set_choices([(x.id, f"{x.rate:.2f} Hz".replace(".00 ", " ")) for x in m.rates()], m.mode.id)
        self.main.setChecked(m.primary)
        self.main.setEnabled(not m.primary and m.on)
        self.facts.set_title(m.name)
        self.facts.set_text(f"{m.connector}, {m.mode.w} × {m.mode.h}, {m.mode.rate:.2f} Hz, scale {m.scale * 100:.0f}%")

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

    def _kind(self, v):
        self.change(lambda s, m: s.set_kind(v))

    def _main(self):
        self.change(lambda s, m: s.make_primary(m))

    def ask_for(self):
        """The desktop itself then asks to keep the change and takes it back after a while without an answer.
        That also works when the change made this window unusable."""
        self.apply.hide()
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

    def opened(self):
        self.screen.refresh()

    def _picked(self, m):
        self.selected = m
        self.sync()

    def _dropped(self, m):
        self.selected = m
        self.sync()
        self.apply.show()


class NightLight(Page):
    LOW, HIGH = 1700, 4700         # the warmest and the coolest that the desktop offers

    def build(self):
        s = G(COLOR)
        self.switch("moon", "Night light", "Screens emit blue light, which can keep you up at night. Night light displays warmer colors to help you sleep.", s, "night-light-enabled")
        self.section("Color")
        warm = Slider(0, 100, 50)
        self.bind(s, "night-light-temperature", lambda v: warm.set_value(round((self.HIGH - v) / (self.HIGH - self.LOW) * 100)))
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
        self.bind(s, "night-light-schedule-automatic", auto)
        self.when.chosen.connect(lambda v: s.set("night-light-schedule-automatic", v))
        for d, key in ((self.start, "night-light-schedule-from"), (self.stop, "night-light-schedule-to")):
            def show(v, d=d):
                near = round(v * 4) / 4 % 24
                d.set_value(near)
            self.bind(s, key, show)
            d.chosen.connect(lambda v, k=key: s.set(k, float(v)))


def time_text(h):
    from ..system import INTERFACE
    hour, minute = int(h), round(h % 1 * 60)
    if G(INTERFACE).get("clock-format") == "24h":
        return f"{hour:02}:{minute:02}"
    return f"{hour % 12 or 12}:{minute:02} {'AM' if hour < 12 else 'PM'}"
