"""Time & language > Keyboard shortcuts."""
from PyQt5.QtCore import QEvent, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFontMetrics, QPainter
from PyQt5.QtWidgets import QAbstractButton, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from .. import keys
from ..controls import Expander, Page, Row, clear_layout, keyboard_used
from ..finding import slug
from ..system import G
from ..theme import T
from ..widgets import FlatButton, FluentDialog, FluentMenu, PushButton, TextField, focus_ring, rounded

CAP, PAD, PLUS, BETWEEN = 26, 8, 14, 30


def combo_width(words, font):
    m = QFontMetrics(font)
    return sum(max(CAP, m.horizontalAdvance(w) + 2 * PAD) for w in words) + PLUS * (len(words) - 1)


def paint_combo(p, x, y, words, font, dim=False):
    m = QFontMetrics(font)
    p.setFont(font)
    for n, word in enumerate(words):
        if n:
            p.setPen(T.text3)
            p.drawText(QRectF(x, y, PLUS, CAP), Qt.AlignCenter, "+")
            x += PLUS
        w = max(CAP, m.horizontalAdvance(word) + 2 * PAD)
        rounded(p, QRectF(x, y, w, CAP), 4, T.control, T.control_border)
        rounded(p, QRectF(x + 3, y + CAP - 2, w - 6, 1), .5, T.control_border)
        p.setPen(T.text2 if dim else T.text)
        p.drawText(QRectF(x, y, w, CAP - 1), Qt.AlignCenter, word)
        x += w
    return x


class KeyCaps(QAbstractButton):
    """The combinations of one action, drawn as keys. A click changes them."""

    def __init__(self, empty="Not set", boxed=False):
        super().__init__()
        self.combos, self.dim, self.empty, self.boxed = [], False, empty, boxed
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        T.changed.connect(self.update)

    def show_keys(self, accels, dim=False):
        accels = sorted(accels, key=lambda a: (len(keys.caps(a)), "<Super>" not in a))
        self.combos, self.dim = [c for c in map(keys.caps, accels) if c], dim
        self.setAccessibleDescription(", ".join(map(keys.text, accels)) or self.empty)
        self.updateGeometry()
        self.update()

    def _width(self, n):
        font = T.font(12)
        if not self.combos:
            return QFontMetrics(font).horizontalAdvance(self.empty) + (40 if self.boxed else 12)
        return sum(combo_width(c, font) for c in self.combos[:n]) + BETWEEN * (min(n, len(self.combos)) - 1) + 12

    def sizeHint(self):
        return QSize(self._width(2), CAP + 8)

    def minimumSizeHint(self):
        return QSize(self._width(1), CAP + 8)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.boxed:
            rounded(p, self.rect(), 4, T.control_press if self.isDown() else T.control_hover if self.underMouse() else T.control, T.control_border)
        elif self.underMouse() and self.isEnabled():
            rounded(p, self.rect(), 5, T.subtle_press if self.isDown() else T.subtle_hover)
        font = T.font(12)
        if not self.combos:
            p.setFont(font)
            p.setPen(T.text if self.boxed else T.text3)
            p.drawText(self.rect().adjusted(6, 0, -6, 0), Qt.AlignVCenter | (Qt.AlignHCenter if self.boxed else Qt.AlignRight), self.empty)
        else:
            n = 2 if len(self.combos) > 1 and self.width() >= self._width(2) else 1
            x = self.width() - self._width(n) + 6
            for i, words in enumerate(self.combos[:n]):
                if i:
                    p.setFont(font)
                    p.setPen(T.text3)
                    p.drawText(QRectF(x, 4, BETWEEN, CAP), Qt.AlignCenter, "or")
                    x += BETWEEN
                x = paint_combo(p, x, 4, words, font, self.dim)
        if self.hasFocus() and keyboard_used():
            focus_ring(p, self.rect(), 5)

    def keyPressEvent(self, e):
        self.click() if e.key() in (Qt.Key_Return, Qt.Key_Enter) else super().keyPressEvent(e)


# --------------------------------------------------------------------- reading keys
SPECIAL = {Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Up: "Up", Qt.Key_Down: "Down", Qt.Key_Home: "Home", Qt.Key_End: "End",
           Qt.Key_PageUp: "Page_Up", Qt.Key_PageDown: "Page_Down", Qt.Key_Insert: "Insert", Qt.Key_Delete: "Delete", Qt.Key_Backspace: "BackSpace",
           Qt.Key_Tab: "Tab", Qt.Key_Backtab: "Tab", Qt.Key_Return: "Return", Qt.Key_Enter: "KP_Enter", Qt.Key_Space: "space", Qt.Key_Escape: "Escape",
           Qt.Key_Print: "Print", Qt.Key_SysReq: "Print", Qt.Key_Pause: "Pause", Qt.Key_Menu: "Menu",
           Qt.Key_VolumeUp: "XF86AudioRaiseVolume", Qt.Key_VolumeDown: "XF86AudioLowerVolume", Qt.Key_VolumeMute: "XF86AudioMute",
           Qt.Key_MediaPlay: "XF86AudioPlay", Qt.Key_MediaTogglePlayPause: "XF86AudioPlay", Qt.Key_MediaNext: "XF86AudioNext",
           Qt.Key_MediaPrevious: "XF86AudioPrev", Qt.Key_Calculator: "XF86Calculator"}
CHARS = {"-": "minus", "=": "equal", ",": "comma", ".": "period", "/": "slash", "\\": "backslash", ";": "semicolon", "'": "apostrophe",
         "[": "bracketleft", "]": "bracketright", "`": "grave"}
SHIFTED = dict(zip('!@#$%^&*()_+{}|:"<>?~', "1234567890-=[]\\;',./`"))
MODIFIER_KEYS = {Qt.Key_Shift: "shift", Qt.Key_Control: "control", Qt.Key_Alt: "alt", Qt.Key_Meta: "super", Qt.Key_Super_L: "super",
                 Qt.Key_Super_R: "super", Qt.Key_AltGr: ""}


def key_name(key, shift=False):
    """The name that GSettings uses for a Qt key, or ''."""
    if key in SPECIAL:
        return SPECIAL[key]
    if Qt.Key_F1 <= key <= Qt.Key_F35:
        return f"F{key - Qt.Key_F1 + 1}"
    if not 32 < key < 127:
        return ""
    c = chr(key).lower()
    if shift:
        c = SHIFTED.get(c, c)
    return CHARS.get(c, c if c.isalnum() else "")


def usable(mods, key):
    """A letter alone would be lost for typing."""
    return bool(key) and (bool(mods - {"shift"}) or key.startswith(("F", "XF86")) and len(key) > 1 or key in ("Print", "Pause", "Menu"))


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.accel = ""
        self.setFixedHeight(56)
        T.changed.connect(self.update)

    def show_accel(self, accel, mods):
        self.accel, self.mods = accel, mods
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rounded(p, self.rect(), 6, T.inset, T.card_border)
        words = keys.caps(self.accel) if self.accel else [shown for n, _, shown in keys.MODS if n in getattr(self, "mods", ())]
        if not words:
            p.setFont(T.font())
            p.setPen(T.text3)
            p.drawText(self.rect(), Qt.AlignCenter, "Press the keys")
            return
        font = T.font(14)
        paint_combo(p, (self.width() - combo_width(words, font)) / 2, (self.height() - CAP) / 2, words, font)


class Capture(FluentDialog):
    """Waits for a combination. run() gives it as GSettings writes it, or None."""
    listening = False           # events arrive while the window is still being made

    def __init__(self, win, title, action=None, now=""):
        super().__init__(title, win, width=440)
        self.action, self.mods, self.key = action, set(), ""
        self.text("Press the new combination. The system keeps some combinations with the Win key to itself: "
                  "choose Win below, then press the other key.", 12, colour="text2")
        self.preview = Preview()
        self.body.addWidget(self.preview)
        line = QHBoxLayout()
        line.setSpacing(6)
        self.chips = {}
        for name, _, shown in keys.MODS:
            chip = PushButton(shown)
            chip.setAccessibleName(f"Use the {shown} key")
            chip.clicked.connect(lambda _, n=name: self.toggle(n))
            line.addWidget(chip)
            self.chips[name] = chip
        self.body.addLayout(line)
        self.warn = self.text("", 12, colour="caution")
        self.warn.setMinimumHeight(34)
        self.again = self.button("Try again", fn=self.listen)
        self.ok = self.button("Save", accent=True, fn=lambda: self.finish(self.accel()))
        self.button("Cancel")
        if now:
            mods, _ = keys.parse(now)
            self.mods, self.key = set(mods), now.rsplit(">", 1)[-1]
        self.sync()
        QTimer.singleShot(0, self.listen)

    def accel(self):
        return keys.build(self.mods, self.key)

    def listen(self):
        if self.done_flag:
            return
        self.listening = True
        self.setFocus()
        self.grabKeyboard()
        self.sync()

    def stop(self):
        if self.listening:
            self.listening = False
            self.releaseKeyboard()

    def toggle(self, name):
        self.mods ^= {name}
        self.sync()
        self.listen() if not self.key else self.ok.setFocus()

    def sync(self):
        good = usable(self.mods, self.key)
        self.preview.show_accel(self.accel() if self.key else "", self.mods)
        for name, chip in self.chips.items():
            chip.accent = name in self.mods
            chip.update()
        self.ok.setEnabled(good)
        used = keys.users_of(self.accel(), self.action) if good else []
        self.warn.setText(f"Already used by “{used[0].name}”." if used else "Add Win, Ctrl or Alt to this key." if self.key and not good else "")

    def event(self, e):
        if self.listening and e.type() in (QEvent.KeyPress, QEvent.ShortcutOverride):
            e.accept()
            if e.type() == QEvent.KeyPress:
                self.pressed(e)
            return True
        return super().event(e)

    def pressed(self, e):
        k = e.key()
        held = {n for n, q in (("shift", Qt.ShiftModifier), ("control", Qt.ControlModifier), ("alt", Qt.AltModifier), ("super", Qt.MetaModifier)) if e.modifiers() & q}
        if k in MODIFIER_KEYS:
            if not self.key:
                if MODIFIER_KEYS[k]:
                    self.mods |= held | {MODIFIER_KEYS[k]}
                self.sync()
            elif MODIFIER_KEYS[k]:                        # a new combination begins
                self.mods, self.key = held | {MODIFIER_KEYS[k]}, ""
                self.sync()
            return
        if k == Qt.Key_Escape and not held:
            self.stop()
            self.reject()
            return
        name = key_name(k, "shift" in held)
        if not name:
            return
        # Keys chosen with the buttons stay; those held now are added.
        self.mods = held | (self.mods if not self.key else set())
        self.key = name
        self.sync()
        if usable(self.mods, self.key):
            self.stop()
            self.ok.setFocus()

    def finish(self, value):
        self.stop()
        super().finish(value)


def capture(win, action, title, now=""):
    return Capture(win, title, action, now).run()


def take_over(win, accel, action):
    """True when the combination is free, or the user lets it be taken from the others."""
    used = keys.users_of(accel, action)
    if not used:
        return True
    names = ", ".join(f"“{a.name}”" for a in used)
    if not win.ask("Replace shortcut?", f"{keys.text(accel)} is already used by {names}. It will be removed there.", yes="Replace"):
        return False
    for a in used:
        a.remove(accel)
    return True


class Line(Row):
    """One action: its name, its keys and a menu."""

    def __init__(self, page, action, inside):
        self.caps = KeyCaps()
        self.more = FlatButton("more", "", "More options", mono=True, pad=8)
        super().__init__("", action.name, "", [self.caps, self.more], inside=inside)
        if inside:
            self.lay.setContentsMargins(52, 6, 8, 6)
            self.setMinimumHeight(48)
        else:
            self.lay.setContentsMargins(16, 6, 8, 6)
            self.setMinimumHeight(52)
        self.page, self.action = page, action
        self.caps.setAccessibleName(f"Change the shortcut for {action.name}")
        self.caps.setToolTip("Change shortcut")
        self.caps.clicked.connect(lambda: page.change(self.action))
        self.more.setAccessibleName(f"More options for {action.name}")
        self.more.attach_menu(self.menu)
        for w in (self.caps, self.more):
            page.held(w, action.s, "binding" if isinstance(action, keys.Custom) else action.key)
        self.sync()

    def sync(self):
        a = self.action
        mine = a.keys()
        self.caps.show_keys(mine or a.built_in(), dim=not mine)
        custom = isinstance(a, keys.Custom)
        self.set_text(a.command if custom else "Changed" if a.changed() else "")

    def menu(self):
        a, m = self.action, FluentMenu(self)
        if isinstance(a, keys.Custom):
            m.item("Edit", lambda: self.page.edit_custom(a), icon="rename")
            m.item("Delete", lambda: self.page.delete(a), icon="delete")
        else:
            m.item("Change shortcut", lambda: self.page.change(a), icon="keyboard")
            m.item("Remove shortcut", lambda: a.set([]), icon="delete", enabled=bool(a.keys()))
            m.item("Reset to default", lambda: self.page.reset(a), icon="undo", enabled=a.changed())
        return m


class Shortcuts(Page):
    def build(self):
        self.find = TextField()
        self.find.setPlaceholderText("Search shortcuts, for example “snap” or “Win + E”")
        self.find.setAccessibleName("Search shortcuts")
        self.find.setMaximumWidth(420)
        self.add(self.find)
        self.lines, self.groups, self.results = [], [], []
        self.holder = QWidget()
        self.stack = QVBoxLayout(self.holder)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.setSpacing(4)
        self.add(self.holder)
        self.found = QWidget()
        self.flat = QVBoxLayout(self.found)
        self.flat.setContentsMargins(0, 0, 0, 0)
        self.flat.setSpacing(4)
        self.add(self.found)
        self.found.hide()
        self.typing = QTimer(self, singleShot=True, interval=120, timeout=self.search)
        self.find.textChanged.connect(lambda: self.typing.start())
        first = True
        for group, icon, found in keys.actions():
            e = self.expander_in(icon, group, f"{len(found)} actions", first)
            self.fill(e, found, first)
            first = False
        self.section("Custom shortcuts")
        add = PushButton("Add shortcut", True)
        add.clicked.connect(lambda: self.edit_custom(None))
        self.held(add, keys.schema("media"), "custom-keybindings")
        self.row("add", "Add your own shortcut", "Run a program or a command with the keys that you choose", add)
        self.custom_box = QWidget()
        self.custom = QVBoxLayout(self.custom_box)
        self.custom.setContentsMargins(0, 0, 0, 0)
        self.custom.setSpacing(4)
        self.add(self.custom_box)
        self.custom_lines = []
        self.reset_all = self.button_row("undo", "Reset all shortcuts", "Your own shortcuts are kept", "Reset all", self.reset_everything)
        self.later = QTimer(self, singleShot=True, interval=60, timeout=self.sync)
        for name in (keys.WMK, keys.SHELL, keys.MUTTERK, keys.MEDIA):
            G(name).changed.connect(lambda _: self.later.start())
        keys.schema("bar").changed.connect(lambda _: self.later.start())
        self.load_custom()

    def expander_in(self, icon, title, text, open_):
        e = Expander(icon, title, text, open_=open_)
        self.stack.addWidget(e)
        self.groups.append(e)
        return e

    def fill(self, e, found, now):
        """The lines of a closed group are made when it is first opened."""
        def make():
            if not e.lines.count():
                for a in found:
                    line = Line(self, a, True)
                    e.add(line)
                    self.lines.append(line)
        e.actions = found
        if now:
            make()
            return
        plain = e.set_open

        def set_open(on, animate=True):
            if on:
                make()
            plain(on, animate)
        e.set_open = set_open

    def opened(self):
        self.sync()

    def point_at(self, title):
        """The lines of a closed group are not there before it is opened."""
        self.find.clear()
        self.search()
        for e in self.groups:
            if any(slug(a.name) == slug(title) for a in e.actions):
                e.set_open(True, animate=False)
                break
        return super().point_at(title)

    def sync(self):
        for line in self.lines + self.results:
            line.sync()
        if [(a.path, a.name, a.command) for a in keys.customs()] != [(x.action.path, x.action.name, x.action.command) for x in self.custom_lines]:
            self.load_custom()
        else:
            for line in self.custom_lines:
                line.sync()

    def load_custom(self):
        clear_layout(self.custom)
        self.custom_lines = []
        for a in keys.customs():
            line = Line(self, a, False)
            self.custom.addWidget(line)
            self.custom_lines.append(line)
            G(keys.CUSTOM, a.path).changed.connect(self._custom_changed, Qt.UniqueConnection)
        if not self.custom_lines:
            self.custom.addWidget(Row("keyboard", "No shortcuts of your own yet"))
        if self.find.text():
            self.search()

    def _custom_changed(self, _):
        self.later.start()

    def search(self):
        words = self.find.text().casefold().replace("+", " ").split()
        clear_layout(self.flat)
        self.results = []
        self.holder.setVisible(not words)
        self.found.setVisible(bool(words))
        if not words:
            return
        for a in keys.every():
            hay = f"{a.name} {a.group} {' '.join(w for k in a.keys() + a.built_in() for w in keys.caps(k))}".casefold().split()
            if all(any(h == w if len(w) == 1 else w in h for h in hay) for w in words):
                line = Line(self, a, False)
                self.flat.addWidget(line)
                self.results.append(line)
        if not self.results:
            self.flat.addWidget(Row("search", "No shortcuts found", "Try another word or key."))

    def change(self, a):
        now = next(iter(a.keys()), "")
        accel = capture(self.win, a, a.name, now)
        if accel and take_over(self.win, accel, a):
            a.set([accel] + [k for k in a.keys() if keys.parse(k)[1].startswith("xf86")])
        self.sync()

    def reset(self, a):
        a.reset()
        for accel in a.keys():
            if not take_over(self.win, accel, a):
                a.remove(accel)
        self.sync()

    def reset_everything(self):
        if self.win.ask("Reset all shortcuts?", "Every shortcut of the system goes back to the way it was. Your own shortcuts are kept.", yes="Reset"):
            for _, _, found in keys.actions():
                for a in found:
                    a.reset()
            self.sync()

    def delete(self, a):
        if self.win.ask("Delete shortcut?", f"“{a.name}” will be deleted.", yes="Delete"):
            keys.delete_custom(a.path)
            self.load_custom()

    def edit_custom(self, a):
        d = FluentDialog("Edit shortcut" if a else "Add shortcut", self.win, width=420)
        name, command = TextField(a.name if a else ""), TextField(a.command if a else "")
        for text, field, hint in (("Name", name, "My shortcut"), ("Command", command, "For example gnome-calculator")):
            d.text(text, 12, colour="text2")
            field.setPlaceholderText(hint)
            field.setAccessibleName(text)
            d.body.addWidget(field)
        d.text("Shortcut", 12, colour="text2")
        caps = KeyCaps("Choose keys", boxed=True)
        caps.setAccessibleName("Choose the shortcut")
        chosen = [next(iter(a.keys()), "") if a else ""]
        caps.show_keys(chosen)

        def pick():
            accel = capture(d, a, "Choose keys", chosen[0])
            if accel:
                chosen[0] = accel
                caps.show_keys(chosen)
                look()
        caps.clicked.connect(pick)
        d.body.addWidget(caps, 0, Qt.AlignLeft)
        ok = d.button("Save" if a else "Add", accent=True, fn=lambda: d.finish(True))
        d.button("Cancel")

        def look():
            ok.setEnabled(bool(name.text().strip() and command.text().strip() and chosen[0]))
        name.textChanged.connect(look)
        command.textChanged.connect(look)
        for field in (name, command):
            field.returnPressed.connect(lambda: ok.isEnabled() and ok.click())
        look()
        name.setFocus()
        if not d.run() or not take_over(self.win, chosen[0], a):
            return
        if a:
            for key, value in (("name", name.text().strip()), ("command", command.text().strip()), ("binding", chosen[0])):
                a.s.set(key, value)
        else:
            keys.add_custom(name.text().strip(), command.text().strip(), chosen[0])
        self.load_custom()
