"""Accessibility."""
import re

from .. import looks, system
from ..controls import DropButton, Label, Page, Slider, Switch
from ..system import INTERFACE, G
from ..theme import T
from ..widgets import PushButton

A = "org.gnome.desktop.a11y"
KEYS, MICE, APPS, LOOK, ZOOM = A + ".keyboard", A + ".mouse", A + ".applications", A + ".interface", A + ".magnifier"
MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
WM = system.WM
NAMES = {"super": "Super", "alt": "Alt", "control": "Ctrl", "primary": "Ctrl", "shift": "Shift"}


def shortcut(key, sentence="{} turns it on and off."):
    """The keys that are set now for one of the desktop's own shortcuts, or "" when there are none."""
    bound = G(MEDIA).get(key) or []
    first = next((b for b in ([bound] if isinstance(bound, str) else bound) if b), "")
    if not first:
        return ""
    keys = [NAMES.get(m.lower(), m) for m in re.findall(r"<([^>]+)>", first)]
    last = re.sub(r"<[^>]+>", "", first).replace("KP_Add", "plus").replace("KP_Subtract", "minus").replace("equal", "plus").replace("minus", "minus")
    order = ["Super", "Ctrl", "Alt", "Shift"]
    keys.sort(key=lambda k: order.index(k) if k in order else 9)
    return sentence.format(" + ".join(keys + [last.upper() if len(last) == 1 else last]))


def joined(*parts):
    return " ".join(p for p in parts if p)


class Accessibility(Page):
    def build(self):
        self.section("Vision")
        self.link("text", "Text size", "Text size that appears throughout the desktop and your apps", "text-size")
        self.link("sparkle", "Visual effects", "Scroll bars, animations", "visual-effects")
        self.link("cursor", "Mouse pointer and touch", "Mouse pointer size, find the pointer", "pointer")
        self.text_cursor()
        self.link("magnifier", "Magnifier", "Magnifier reading, zoom level", "magnifier")
        self.link("contrast", "Contrast", "Color themes for low vision, light sensitivity", "contrast")
        if system.has("orca"):
            self.link("narrator", "Screen reader", "Speaks what is on the screen", "narrator")
        self.section("Hearing")
        self.link("sound", "Audio", "Visual alerts, louder sound", "a11y-audio")
        self.section("Interaction")
        self.link("keyboard", "Keyboard", "Sticky keys, filter keys, on-screen keyboard", "a11y-keyboard")
        self.link("mouse", "Mouse", "Mouse keys, click by holding or resting", "a11y-mouse")
        self.section("More")
        self.switch("access", "Always show the accessibility menu", "In the status icons of the taskbar", G(A), "always-show-universal-access-status")

    def text_cursor(self):
        s = G(INTERFACE)
        if not s.has("cursor-blink"):
            return
        card = self.expander("rename", "Text cursor", "Blinking of the line that shows where you type")
        self.switch("", "Blink the text cursor", "", s, "cursor-blink", into=card)
        self.slider("", "One blink takes", "A shorter time blinks faster", s, "cursor-blink-time", 500, 2500, 100, label=lambda v: f"{v / 1000:.1f} s", into=card)
        self.slider("", "Stop blinking after", "Without typing", s, "cursor-blink-timeout", 1, 60, 1, label=lambda v: f"{v:.0f} s", into=card)
        self.switch("", "Always show the text cursor", "Also in text that can only be read, so you can move through it with the keyboard", G(A), "always-show-text-caret", into=card)


class TextSize(Page):
    def build(self):
        s = G(INTERFACE)
        self.section("Text size preview")
        self.sample = Label("Drag the slider until this text is easy to read, then select Apply.", 14, wrap=True)
        self.sample.setContentsMargins(4, 4, 4, 14)
        self.add(self.sample)
        self.size = Slider(100, 225, 100, 5, lambda v: f"{v:.0f}%")
        self.apply = PushButton("Apply", True)
        self.row("text", "Text size", "", [self.size, self.apply])
        self.bind(s, "text-scaling-factor", lambda v: (self.size.set_value(round(v * 100)), self.look()), self.size, self.apply)
        self.size.moved.connect(lambda v: self.look())
        self.apply.clicked.connect(lambda: (s.set("text-scaling-factor", self.size.value / 100), self.look()))
        self.section("Related settings")
        self.link("display", "Display", "Make everything bigger with Scale", "display")
        self.look()

    def look(self):
        self.sample.setFont(T.font(round(14 * self.size.value / 100)))
        self.apply.setEnabled(abs(self.size.value / 100 - G(INTERFACE).get("text-scaling-factor", 1)) > .004)


class VisualEffects(Page):
    def build(self):
        s = G(INTERFACE)
        self.switch("sliders", "Always show scrollbars", "In apps of the desktop", s, "overlay-scrolling", on=False, off=True)
        self.switch("sparkle", "Animation effects", "Windows and buttons move smoothly", s, "enable-animations")
        self.choice("rate", "Reduce motion", "Apps that know this setting move less", G(LOOK), "reduced-motion", [("no-preference", "Off"), ("reduce", "On")])
        self.switch("access", "Shapes on switches", "Show I and O on switches of the desktop's apps", G(LOOK), "show-status-shapes")
        self.section("Related settings")
        self.link("palette", "Colors", "Light and dark mode", "colors")


class Pointer(Page):
    SIZES = (24, 32, 48, 64, 96)

    def build(self):
        s = G(INTERFACE)
        size = Slider(1, len(self.SIZES), 1)
        self.bind(s, "cursor-size", lambda v: size.set_value(min(range(len(self.SIZES)), key=lambda i: abs(self.SIZES[i] - v)) + 1), size)
        size.chosen.connect(lambda v: s.set("cursor-size", self.SIZES[int(v) - 1]))
        self.section("Mouse pointer")
        self.row("cursor", "Size", "Apps that are already open may keep the old size", size)
        self.switch("search", "Find the pointer", "Press the Ctrl key to show where it is", s, "locate-pointer")
        self.section("Related settings")
        self.link("brush", "Mouse cursor theme", "Another look for the pointer", "themes")
        self.link("mouse", "Mouse", "Pointer speed, buttons, double-click speed", "mouse")


class Magnifier(Page):
    VIEWS = [("full-screen", "Full screen"), ("top-half", "Top half"), ("bottom-half", "Bottom half"), ("left-half", "Left half"), ("right-half", "Right half"), ("lens", "Lens")]
    FOLLOW = [("proportional", "In proportion to its place"), ("push", "At the edges of the view"), ("centered", "In the middle of the view"), ("none", "Never")]
    HUES = [("#ff0000", "Red"), ("#00ff00", "Green"), ("#0000ff", "Blue"), ("#ffff00", "Yellow"), ("#00ffff", "Cyan"), ("#ff00ff", "Magenta"), ("#ffffff", "White"), ("#000000", "Black")]

    def build(self):
        apps, z = G(APPS), G(ZOOM)
        keys = joined(shortcut("magnifier"), shortcut("magnifier-zoom-in", "{} zooms in."), shortcut("magnifier-zoom-out", "{} zooms out."))
        self.switch("magnifier", "Magnifier", joined("Zoom in on the screen.", keys), apps, "screen-magnifier-enabled")
        self.slider("add", "Zoom level", "", z, "mag-factor", 100, 1600, 25, 100, lambda v: f"{v:.0f}%", live=False)
        view = DropButton(self.VIEWS)

        def show(_=None):
            view.set_value("lens" if z.get("lens-mode") else z.get("screen-position"))
        self.bind(z, "lens-mode", show, view)
        self.bind(z, "screen-position", show, view)

        def choose(v):
            z.set("lens-mode", v == "lens")
            z.set("screen-position", "full-screen" if v == "lens" else v)
        view.chosen.connect(choose)
        if z.has("screen-position"):
            self.row("eye", "View", "", view)

        self.section("Follow")
        self.choice("cursor", "Have Magnifier follow my mouse", "", z, "mouse-tracking", self.FOLLOW)
        self.choice("keyboard", "Follow the keyboard focus", "The button or field you move to", z, "focus-tracking", self.FOLLOW)
        self.choice("text", "Follow the text cursor", "Where you are typing", z, "caret-tracking", self.FOLLOW)
        self.switch("snap", "Move the view past the edges of the screen", "So that the edges can be seen in the middle of the lens or view", z, "scroll-at-edges")

        self.section("Colors")
        self.switch("contrast", "Invert colors", "Dark areas become light and light areas dark", z, "invert-lightness")
        self.slider("palette", "Color intensity", "0 shows shades of gray", z, "color-saturation", 0, 100, 5, 100, lambda v: f"{v:.0f}%")
        self.three("sun", "Brightness", z, "brightness")
        self.three("contrast", "Contrast", z, "contrast")

        if z.has("show-cross-hairs"):
            self.section("Cross hairs")
            card = self.expander("add", "Cross hairs", "Lines through the pointer", self.switch_for(z, "show-cross-hairs"))
            self.switch("", "Keep the lines clear of the pointer", "", z, "cross-hairs-clip", into=card)
            self.choice("", "Color", "", z, "cross-hairs-color", self.HUES, into=card)
            self.slider("", "Thickness", "In pixels", z, "cross-hairs-thickness", 1, 100, 1, into=card)
            self.slider("", "Length", "In pixels", z, "cross-hairs-length", 20, 4096, 4, into=card)
            self.slider("", "Visibility", "", z, "cross-hairs-opacity", 5, 100, 5, 100, lambda v: f"{v:.0f}%", into=card)

    def three(self, icon, title, z, name):
        """GNOME keeps red, green and blue apart; its settings and ours move them together."""
        keys = [f"{name}-{c}" for c in ("red", "green", "blue")]
        if not all(z.has(k) for k in keys):
            return
        s = Slider(-75, 75, 0, 5, lambda v: f"{v:+.0f}%" if v else "0%")
        for key in keys:
            self.bind(z, key, lambda _: s.set_value(round(sum(z.get(k) for k in keys) / 3 * 100)), s)
        s.chosen.connect(lambda v: [z.set(k, v / 100) for k in keys])
        self.row(icon, title, "Of the magnified picture", s)


class Contrast(Page):
    def build(self):
        self.note("High contrast makes the text and controls of apps easier to see.")
        look, s = G(LOOK), G(INTERFACE)
        if look.has("high-contrast"):
            self.switch("contrast", "High contrast", "Stronger borders and colors in the desktop and its apps", look, "high-contrast")
        else:
            on = Switch()
            self.bind(s, "gtk-theme", lambda v: on.setChecked(v.startswith("HighContrast")), on)
            on.clicked.connect(lambda v: s.set("gtk-theme", "HighContrast") if v else s.reset("gtk-theme"))
            self.row("contrast", "High contrast", "", on)
        dark = Switch()
        self.bind(s, "color-scheme", lambda v: dark.setChecked(v == "prefer-dark"), dark)
        dark.clicked.connect(looks.set_dark)
        self.row("moon", "Dark mode", "Easier on the eyes in a dark room", dark)
        self.section("Related settings")
        self.link("magnifier", "Magnifier", "Invert colors, change the color intensity", "magnifier")
        self.link("moon", "Night light", "Warmer colors in the evening", "night-light")


class Reader(Page):
    def build(self):
        self.switch("narrator", "Screen reader", joined("Orca reads aloud what is on the screen.", shortcut("screenreader")), G(APPS), "screen-reader-enabled")
        self.section("Settings")
        if system.has("orca"):
            self.link("gear", "Voice, speed and braille", "Open the preferences of Orca: verbosity, key echo, speech, braille and its own shortcuts", lambda: system.start(["orca", "--setup"], write=True))
        else:
            self.note("The screen reader Orca is not installed. It comes with the package “orca”.")
        self.switch("keyboard", "Sound for Caps Lock and Num Lock", "Beep when one of them is turned on or off", G(KEYS), "togglekeys-enable")
        self.section("Related settings")
        self.link("keyboard", "Keyboard shortcuts", "Change the keys that start the screen reader", "shortcuts")


class Audio(Page):
    def build(self):
        w = G(WM)
        flash = self.expander("bell", "Flash the screen during audio notifications", "Show alerts instead of only playing a sound", self.switch_for(w, "visual-bell")) if w.has("visual-bell") else None
        if flash:
            self.choice("", "What flashes", "", w, "visual-bell-type", [("fullscreen-flash", "The entire screen"), ("frame-flash", "The title bar of the active window")], into=flash)
        self.switch("sound", "Louder than 100%", "Volume can be raised up to 150%", G("org.gnome.desktop.sound"), "allow-volume-above-100-percent")
        self.section("Related settings")
        self.link("sound", "Sound", "Volume, output and input, alert sounds", "sound")


class Keyboard(Page):
    def build(self):
        k = G(KEYS)
        sticky = self.expander("keyboard", "Sticky keys", "Press one key at a time for keyboard shortcuts", self.switch_for(k, "stickykeys-enable"))
        self.switch("", "Turn off Sticky keys when two keys are pressed at the same time", "", k, "stickykeys-two-key-off", into=sticky)
        self.switch("", "Play a sound when a shortcut key is pressed", "", k, "stickykeys-modifier-beep", into=sticky)
        slow = self.expander("clock", "Slow keys", "A key must be held down for a moment before it counts", self.switch_for(k, "slowkeys-enable"))
        self.slider("", "Hold the key for", "In milliseconds", k, "slowkeys-delay", 50, 1500, 50, into=slow)
        for key, text in (("press", "Beep when a key is pressed"), ("accept", "Beep when a key is accepted"), ("reject", "Beep when a key is ignored")):
            self.switch("", text, "", k, "slowkeys-beep-" + key, into=slow)
        fast = self.expander("rate", "Filter keys", "Ignore repeated presses of the same key", self.switch_for(k, "bouncekeys-enable"))
        self.slider("", "Ignore presses within", "In milliseconds", k, "bouncekeys-delay", 50, 1500, 50, into=fast)
        self.switch("", "Beep when a key is ignored", "", k, "bouncekeys-beep-reject", into=fast)
        self.switch("bell", "Toggle keys", "Play a sound when you press Caps Lock or Num Lock", k, "togglekeys-enable")

        self.section("On-screen keyboard, access keys")
        self.switch("keyboard", "On-screen keyboard", joined("Appears when you touch a text field on the screen.", shortcut("on-screen-keyboard")), G(APPS), "screen-keyboard-enabled")
        if k.has("enable"):
            card = self.expander("access", "Keyboard shortcuts turn these on", "Shift five times for Sticky keys, Shift held for eight seconds for Slow keys", self.switch_for(k, "enable"))
            self.switch("", "Beep when a feature is turned on or off from the keyboard", "", k, "feature-state-change-beep", into=card)
            self.switch("", "Turn them off again when the keyboard is not used", "", k, "timeout-enable", into=card)
            self.slider("", "Turn off after", "", k, "disable-timeout", 10, 900, 10, label=lambda v: f"{v:.0f} s", into=card)
        self.section("Related settings")
        self.link("rate", "Typing", "Repeat keys, keyboards", "typing")


class MouseHelp(Page):
    DIRECTIONS = [("left", "Move left"), ("right", "Move right"), ("up", "Move up"), ("down", "Move down")]

    def build(self):
        k, m = G(KEYS), G(MICE)
        keys = self.expander("mouse", "Mouse keys", "Use the numeric keypad to move the mouse pointer", self.switch_for(k, "mousekeys-enable"))
        self.slider("", "Mouse keys speed", "", k, "mousekeys-max-speed", 1, 50, 1, into=keys)
        self.slider("", "Mouse keys acceleration time", "In milliseconds", k, "mousekeys-accel-time", 100, 3000, 100, into=keys)
        self.slider("", "Wait before the pointer moves", "In milliseconds", k, "mousekeys-init-delay", 10, 2000, 10, into=keys)
        hold = self.expander("clock", "Right-click by holding", "Hold the primary button to right-click", self.switch_for(m, "secondary-click-enabled"))
        self.slider("", "Hold for", "In tenths of a second", m, "secondary-click-time", 5, 30, 1, 10, into=hold)
        rest = self.expander("cursor", "Click by resting the pointer", "A click follows when the pointer stays still", self.switch_for(m, "dwell-click-enabled"))
        self.slider("", "Wait for", "In tenths of a second", m, "dwell-time", 2, 30, 1, 10, into=rest)
        self.slider("", "Movement allowed", "In pixels", m, "dwell-threshold", 1, 30, 1, into=rest)
        self.choice("", "Choose the kind of click", "In a small window, or by moving the pointer after it rested", m, "dwell-mode", [("window", "In a window"), ("gesture", "By moving")], into=rest)
        self.switch("", "Show the window with the kinds of click", "", m, "click-type-window-visible", into=rest)
        moves = []
        for key, text in (("single", "Single click"), ("double", "Double click"), ("drag", "Drag"), ("secondary", "Right-click")):
            d = self.choice("", text, "", m, "dwell-gesture-" + key, self.DIRECTIONS, into=rest)
            moves.extend([d] if d else [])

        def fit(mode):
            for r in moves:
                r.setVisible(mode == "gesture")
        self.bind(m, "dwell-mode", fit)
        self.section("Related settings")
        self.link("mouse", "Mouse", "Buttons, pointer speed, double-click speed, scrolling", "mouse")
