"""The keyboard shortcuts of the desktop, as GSettings keeps them. No widgets in here."""
from . import system
from .system import G

WMK, SHELL, MUTTERK = "org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings"
MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = MEDIA + ".custom-keybinding"
CUSTOM_DIR = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"

# Group -> (source, key, name). Sources: wm, shell, mutter, media, bar (the taskbar extension).
GROUPS = (
    ("Windows and snapping", "windows", (
        ("bar", "snap-left", "Snap window to the left"), ("bar", "snap-right", "Snap window to the right"),
        ("bar", "snap-up", "Snap window up or maximize"), ("bar", "snap-down", "Snap window down, restore or minimize"),
        ("bar", "snap-top-half", "Snap window to the top half"), ("bar", "snap-bottom-half", "Snap window to the bottom half"),
        ("bar", "snap-layouts", "Show snap layouts"), ("mutter", "toggle-tiled-left", "Tile window to the left"),
        ("mutter", "toggle-tiled-right", "Tile window to the right"), ("wm", "close", "Close window"), ("wm", "minimize", "Minimize window"),
        ("wm", "toggle-maximized", "Maximize or restore window"), ("wm", "maximize", "Maximize window"), ("wm", "unmaximize", "Restore window"),
        ("wm", "toggle-fullscreen", "Full screen"), ("wm", "show-desktop", "Show the desktop"), ("wm", "begin-move", "Move window"),
        ("wm", "begin-resize", "Resize window"), ("wm", "activate-window-menu", "Open the window menu"),
        ("wm", "move-to-monitor-left", "Move window to the display on the left"), ("wm", "move-to-monitor-right", "Move window to the display on the right"),
        ("wm", "move-to-monitor-up", "Move window to the display above"), ("wm", "move-to-monitor-down", "Move window to the display below"),
        ("wm", "switch-windows", "Switch between windows"), ("wm", "switch-windows-backward", "Switch between windows, backwards"),
        ("wm", "switch-applications", "Switch between apps"), ("wm", "switch-applications-backward", "Switch between apps, backwards"),
        ("wm", "switch-group", "Switch between windows of one app"), ("wm", "cycle-windows", "Go through windows in order"),
        ("wm", "switch-group-backward", "Switch between windows of one app, backwards"), ("wm", "cycle-windows-backward", "Go through windows in order, backwards"),
        ("wm", "cycle-group", "Go through the windows of one app in order"), ("wm", "cycle-group-backward", "Go through the windows of one app in order, backwards"),
        ("wm", "maximize-vertically", "Maximize the height of the window"), ("wm", "maximize-horizontally", "Maximize the width of the window"),
        ("wm", "always-on-top", "Keep window on top"), ("wm", "toggle-above", "Turn “always on top” on or off"), ("wm", "raise", "Bring window to the front"),
        ("wm", "lower", "Send window behind the others"), ("wm", "raise-or-lower", "Bring window to the front, or behind when it is there"),
        ("wm", "move-to-center", "Move window to the middle"), ("wm", "move-to-side-n", "Move window to the top edge"),
        ("wm", "move-to-side-s", "Move window to the bottom edge"), ("wm", "move-to-side-w", "Move window to the left edge"),
        ("wm", "move-to-side-e", "Move window to the right edge"), ("wm", "move-to-corner-nw", "Move window to the top left corner"),
        ("wm", "move-to-corner-ne", "Move window to the top right corner"), ("wm", "move-to-corner-sw", "Move window to the bottom left corner"),
        ("wm", "move-to-corner-se", "Move window to the bottom right corner"))),
    ("Desktops", "displays", (
        ("bar", "desktop-new", "New desktop"), ("bar", "desktop-close", "Close desktop"),
        ("bar", "desktop-left", "Previous desktop"), ("bar", "desktop-right", "Next desktop"),
        ("wm", "switch-to-workspace-left", "Go to the desktop on the left"), ("wm", "switch-to-workspace-right", "Go to the desktop on the right"),
        ("wm", "switch-to-workspace-1", "Go to desktop 1"), ("wm", "switch-to-workspace-2", "Go to desktop 2"),
        ("wm", "switch-to-workspace-3", "Go to desktop 3"), ("wm", "switch-to-workspace-4", "Go to desktop 4"),
        ("wm", "switch-to-workspace-last", "Go to the last desktop"),
        ("wm", "move-to-workspace-left", "Move window to the desktop on the left"), ("wm", "move-to-workspace-right", "Move window to the desktop on the right"),
        ("wm", "move-to-workspace-1", "Move window to desktop 1"), ("wm", "move-to-workspace-2", "Move window to desktop 2"),
        ("wm", "move-to-workspace-last", "Move window to the last desktop"), ("shell", "toggle-overview", "Show all windows and desktops"),
        ("wm", "switch-to-workspace-up", "Go to the desktop above"), ("wm", "switch-to-workspace-down", "Go to the desktop below"),
        ("wm", "move-to-workspace-up", "Move window to the desktop above"), ("wm", "move-to-workspace-down", "Move window to the desktop below"),
        ("wm", "toggle-on-all-workspaces", "Show window on all desktops"),
        ("shell", "shift-overview-up", "From desktops to windows, then to all apps"), ("shell", "shift-overview-down", "From all apps to windows, then to desktops"),
        *(("wm", f"switch-to-workspace-{n}", f"Go to desktop {n}") for n in range(5, 13)),
        *(("wm", f"move-to-workspace-{n}", f"Move window to desktop {n}") for n in range(3, 13)))),
    ("Start and taskbar", "taskbar", (
        ("bar", "open-settings", "Open Settings"), ("bar", "open-file-explorer", "Open File Explorer"),
        ("shell", "toggle-application-view", "Show all apps"), ("shell", "toggle-quick-settings", "Open quick settings"),
        ("shell", "toggle-message-tray", "Open notifications and calendar"), ("shell", "focus-active-notification", "Go to the newest notification"),
        ("wm", "panel-run-dialog", "Run a command"),
        *(("shell", f"switch-to-application-{n}", f"Open app {n} on the taskbar") for n in range(1, 10)),
        *(("shell", f"open-new-window-application-{n}", f"New window of app {n} on the taskbar") for n in range(1, 10)))),
    ("Screenshots", "camera", (
        ("shell", "show-screenshot-ui", "Take a screenshot or record"), ("shell", "screenshot", "Screenshot of the whole screen"),
        ("shell", "screenshot-window", "Screenshot of the window"), ("shell", "show-screen-recording-ui", "Record the screen"))),
    ("Sound and media", "sound", (
        ("media", "volume-up", "Volume up"), ("media", "volume-down", "Volume down"), ("media", "volume-mute", "Mute"),
        ("media", "mic-mute", "Mute the microphone"), ("media", "play", "Play or pause"), ("media", "pause", "Pause"), ("media", "stop", "Stop"),
        ("media", "next", "Next track"), ("media", "previous", "Previous track"), ("media", "media", "Open the music player"),
        ("media", "volume-up-quiet", "Volume up without a sound"), ("media", "volume-down-quiet", "Volume down without a sound"), ("media", "volume-mute-quiet", "Mute without a sound"),
        ("media", "volume-up-precise", "Volume up in small steps"), ("media", "volume-down-precise", "Volume down in small steps"),
        ("media", "playback-rewind", "Rewind"), ("media", "playback-forward", "Fast forward"), ("media", "playback-repeat", "Repeat"), ("media", "playback-random", "Shuffle"),
        ("media", "eject", "Eject a disc"))),
    ("Apps and system", "apps", (
        ("media", "terminal", "Open Terminal"), ("media", "home", "Open the home folder"), ("media", "www", "Open the web browser"),
        ("media", "email", "Open email"), ("media", "calculator", "Open Calculator"), ("media", "control-center", "Open the system settings"),
        ("media", "search", "Search"), ("media", "screensaver", "Lock this PC"), ("media", "logout", "Sign out"), ("media", "help", "Open help"),
        ("media", "reboot", "Restart"), ("media", "shutdown", "Shut down"), ("media", "suspend", "Sleep"), ("media", "hibernate", "Hibernate"), ("media", "power", "Power button"), ("media", "battery-status", "Show the battery level"),
        ("media", "rfkill", "Airplane mode"), ("media", "rfkill-bluetooth", "Turn Bluetooth on or off"), ("wayland", "restore-shortcuts", "Take shortcuts back from an app that holds them"))),
    ("Typing and displays", "keyboard", (
        ("wm", "switch-input-source", "Next keyboard layout"), ("wm", "switch-input-source-backward", "Previous keyboard layout"),
        ("mutter", "switch-monitor", "Project to another display"),
        ("mutter", "rotate-monitor", "Rotate the display"), ("media", "rotate-video-lock", "Lock the rotation"),
        ("media", "screen-brightness-up", "Brighter"), ("media", "screen-brightness-down", "Darker"), ("media", "screen-brightness-cycle", "Next brightness"),
        ("media", "keyboard-brightness-up", "Keyboard light brighter"), ("media", "keyboard-brightness-down", "Keyboard light darker"),
        ("media", "keyboard-brightness-toggle", "Keyboard light on or off"), ("media", "touchpad-toggle", "Touchpad on or off"),
        ("media", "touchpad-on", "Turn the touchpad on"), ("media", "touchpad-off", "Turn the touchpad off"))),
    ("Accessibility", "access", (
        ("media", "screenreader", "Turn the screen reader on or off"), ("media", "magnifier", "Turn the magnifier on or off"),
        ("media", "magnifier-zoom-in", "Magnifier: zoom in"), ("media", "magnifier-zoom-out", "Magnifier: zoom out"),
        ("media", "on-screen-keyboard", "On-screen keyboard"), ("media", "toggle-contrast", "High contrast"),
        ("media", "increase-text-size", "Larger text"), ("media", "decrease-text-size", "Smaller text"))),
)

# ------------------------------------------------------------------- combinations
MODS = (("super", "<Super>", "Win"), ("control", "<Control>", "Ctrl"), ("alt", "<Alt>", "Alt"), ("shift", "<Shift>", "Shift"))
ALIASES = {"super": "super", "meta": "super", "control": "control", "ctrl": "control", "primary": "control", "ctl": "control", "alt": "alt", "mod1": "alt",
           "mod4": "super", "shift": "shift", "shft": "shift", "hyper": "hyper"}
NAMES = {"left": "Left arrow", "right": "Right arrow", "up": "Up arrow", "down": "Down arrow", "page_up": "Page Up", "page_down": "Page Down",
         "prior": "Page Up", "next": "Page Down", "escape": "Esc", "return": "Enter", "space": "Space", "print": "PrtScn", "delete": "Delete",
         "backspace": "Backspace", "above_tab": "` (above Tab)", "minus": "-", "equal": "=", "plus": "+", "comma": ",", "period": ".", "slash": "/",
         "backslash": "\\", "semicolon": ";", "apostrophe": "'", "bracketleft": "[", "bracketright": "]", "grave": "`", "tab": "Tab",
         "xf86audioraisevolume": "Volume up key", "xf86audiolowervolume": "Volume down key", "xf86audiomute": "Mute key", "xf86audiomicmute": "Mic mute key",
         "xf86audioplay": "Play key", "xf86audiopause": "Pause key", "xf86audiostop": "Stop key", "xf86audionext": "Next key", "xf86audioprev": "Previous key",
         "xf86audiomedia": "Media key", "xf86calculator": "Calculator key", "xf86mail": "Mail key", "xf86www": "Web key", "xf86explorer": "Files key",
         "xf86search": "Search key", "xf86tools": "Tools key", "xf86screensaver": "Lock key", "xf86display": "Display key", "xf86keyboard": "Language key"}


def parse(accel):
    """'<Primary><Super>d' -> (frozenset of modifiers, 'd'), for comparing."""
    mods, rest = set(), accel or ""
    while rest.startswith("<") and ">" in rest:
        name, _, rest = rest[1:].partition(">")
        mods.add(ALIASES.get(name.casefold(), name.casefold()))
    return frozenset(mods), rest.casefold()


def build(mods, key):
    return "".join(text for name, text, _ in MODS if name in mods) + key


def caps(accel):
    """The words on the key caps: ['Win', 'Shift', 'S']."""
    mods, key = parse(accel)
    if not key:
        return []
    out = [shown for name, _, shown in MODS if name in mods]
    word = NAMES.get(key)
    if not word:
        raw = accel.rsplit(">", 1)[-1]
        word = raw.upper() if len(raw) == 1 else raw[4:] + " key" if key.startswith("xf86") else raw.replace("_", " ")
    return out + [word]


def text(accel):
    return " + ".join(caps(accel))


# ------------------------------------------------------------------------ settings
def schema(source):
    if source == "bar":
        return system.taskbar()
    return G({"wm": WMK, "shell": SHELL, "mutter": MUTTERK, "wayland": "org.gnome.mutter.wayland.keybindings", "media": MEDIA}[source])


class Action:
    """One thing that can have a shortcut."""

    def __init__(self, source, key, name, group):
        self.source, self.key, self.name, self.group = source, key, name, group

    @property
    def s(self):
        return schema(self.source)

    def keys(self):
        return [k for k in self.s.get(self.key, []) if k]

    def built_in(self):
        """Keys that a keyboard has for it, which cannot be changed."""
        return [k for k in self.s.get(self.key + "-static", []) if k] if self.source == "media" else []

    def changed(self):
        return self.s.has(self.key) and self.s.s.get_user_value(self.key) is not None

    def set(self, keys):
        self.s.set(self.key, keys)

    def reset(self):
        self.s.reset(self.key)

    def remove(self, accel):
        self.set([k for k in self.keys() if parse(k) != parse(accel)])


class Custom(Action):
    """A shortcut of the user's own: a name, a command and one combination."""

    def __init__(self, path):
        super().__init__("custom", path, "", "Custom shortcuts")
        self.path = path
        self.name = self.s.get("name", "") or "Unnamed shortcut"

    @property
    def s(self):
        return G(CUSTOM, self.path)

    command = property(lambda self: self.s.get("command", ""))

    def keys(self):
        return [k for k in [self.s.get("binding", "")] if k]

    def built_in(self):
        return []

    def changed(self):
        return False

    def set(self, keys):
        self.s.set("binding", keys[0] if keys else "")

    def reset(self):
        pass


def customs():
    return [Custom(p) for p in G(MEDIA).get("custom-keybindings", [])] if G(CUSTOM, CUSTOM_DIR + "custom0/") else []


def add_custom(name, command, accel):
    have = list(G(MEDIA).get("custom-keybindings", []))
    path = next(p for p in (f"{CUSTOM_DIR}custom{n}/" for n in range(len(have) + 1)) if p not in have)
    s = G(CUSTOM, path)
    for key, value in (("name", name), ("command", command), ("binding", accel)):
        s.set(key, value)
    G(MEDIA).set("custom-keybindings", have + [path])


def delete_custom(path):
    G(MEDIA).set("custom-keybindings", [p for p in G(MEDIA).get("custom-keybindings", []) if p != path])
    for key in ("name", "command", "binding"):
        G(CUSTOM, path).reset(key)


def actions():
    """[(group, icon, [Action])] of what this computer has."""
    ours = system.taskbar_on()
    bar = system.taskbar()
    out = []
    for group, icon, lines in GROUPS:
        found = []
        for source, key, name in lines:
            if (source == "bar" and not ours) or (source == "mutter" and key.startswith("toggle-tiled") and ours and bar.has("snap-left")):
                continue
            if not schema(source).has(key):
                continue
            if ours and bar.get("task-view") and key.startswith("switch-applications"):
                name = "Task View" + (", backwards" if key.endswith("backward") else "")
            found.append(Action(source, key, name, group))
        if found:
            out.append((group, icon, found))
    return out


def lacking():
    """Names of shortcuts that this version of GNOME does not have."""
    lines = [x for _, _, lines in GROUPS for x in lines if x[0] != "bar"]
    return {name for source, key, name in lines if not schema(source).has(key)} - {name for source, key, name in lines if schema(source).has(key)}


def every():
    return [a for _, _, found in actions() for a in found] + customs()


def users_of(accel, but=None):
    """Actions that already use this combination."""
    want = parse(accel)
    return [a for a in every() if (a.source, a.key) != (but and (but.source, but.key)) and any(parse(k) == want for k in a.keys())]
