"""System > Multitasking."""
from .. import system
from ..controls import DropButton, InfoBar, Page, Slider
from ..system import MUTTER, WM, G
from ..widgets import Check

SWITCHER = "org.gnome.shell.window-switcher"
APPS = "org.gnome.shell.app-switcher"
KEYS = "org.gnome.desktop.wm.keybindings"


class Multitasking(Page):
    def build(self):
        t, m = system.taskbar(), G(MUTTER)
        ours = system.taskbar_on() and t.has("snap-windows")
        self.switches = []
        if t.has("snap-windows") and not system.taskbar_on():
            self.add(InfoBar("The Windows 11 taskbar is turned off. Snap layouts, Alt + Tab and Task View work once it is turned on.", "info"))
        if ours:
            main = self.switch_for(t, "snap-windows")
            e = self.expander("snap", "Snap windows", "Snap windows to automatically resize and arrange them into layouts", main, open_=True)
            for key, text in (("snap-suggest", "When I snap a window, suggest what I can snap next to it"),
                              ("snap-hover-maximize", "Show snap layouts when I hover over a window's maximize button"),
                              ("snap-drag-top", "Show snap layouts when I drag a window to the top of my screen")):
                if t.has(key):
                    self.check(e, text, t, key)
            self.bind(t, "snap-windows", lambda v: [c.setEnabled(bool(v)) for c in self.switches])
        else:
            self.switch("snap", "Snap windows", "Drag a window to the edge of the screen to resize it", m, "edge-tiling")
        self.section("Task switching")
        if ours and t.has("alt-tab"):
            e = self.expander("windows", "Alt + Tab", "Switch between windows with pictures of them", self.switch_for(t, "alt-tab"))
            self.scope(e, t, "alt-tab-all-desktops", True, False)
            # With the Windows style off, GNOME's own switcher and its choices apply.
            for r in self.gnome_switching():
                self.bind(t, "alt-tab", lambda v, r=r: r.setVisible(not v and r.wanted()))
        else:
            self.gnome_switching()
        if ours and t.has("task-view"):
            self.switch("taskbar", "Task View", "Windows and desktops at a glance with Super + Tab, as on Windows", t, "task-view")
        self.section("Desktops")
        e = self.expander("displays", "Desktops", "Show or hide windows from other desktops", open_=True)
        if t.has("isolate-workspaces") and system.taskbar_on():
            d = DropButton([(False, "On all desktops"), (True, "Only on the desktop I'm using")])
            self.bind(t, "isolate-workspaces", d.set_value, d)
            d.chosen.connect(lambda v: t.set("isolate-workspaces", v))
            e.row("On the taskbar, show all the open windows", "", d)
        # Task View keeps desktops until they are closed; while it is on, the taskbar sets their number and displays itself.
        kept = ours and t.has("task-view") and t.get("task-view")
        self.kept = []
        if ours and t.has("task-view"):
            r = e.row("Desktops stay until you close them", "Task View is on: make and close desktops there, with Super + Tab. They are shown on all displays.")
            r.setVisible(bool(kept))
            self.bind(t, "task-view", lambda v, r=r: (r.setVisible(bool(v)), [w.setVisible(not v) for w in self.kept]))
        if m.has("dynamic-workspaces"):
            many = DropButton([(True, "Made and removed as needed"), (False, "A fixed number")])
            self.bind(m, "dynamic-workspaces", many.set_value, many)
            many.chosen.connect(lambda v: m.set("dynamic-workspaces", v))
            self.kept.append(e.row("Number of desktops", "", many))
            count = DropButton([(n, str(n)) for n in range(1, 37)])
            r = e.row("Fixed number", "", count)
            self.bind(G(WM), "num-workspaces", count.set_value, count)
            count.chosen.connect(lambda v: G(WM).set("num-workspaces", v))
            self.bind(m, "dynamic-workspaces", lambda v: r.setEnabled(not v))
            self.kept.append(r)
        only = self.switch("", "Desktops only on the main display", "Windows on other displays stay when you switch desktops", m, "workspaces-only-on-primary", into=e)
        if only:
            self.kept.append(only)
        for w in self.kept:
            w.setVisible(not kept)
        self.window_ways(m)
        self.section("More")
        if system.taskbar_on() and t.has("shake-to-minimize"):
            self.switch("windows", "Title bar window shake", "When I grab a window's title bar and shake it, minimize all other windows", t, "shake-to-minimize")
        if system.taskbar_on() and t.has("windows-keys"):
            self.switch("keyboard", "Windows keyboard shortcuts", "Super + A for quick settings, N for notifications, S to search, and more", t, "windows-keys")
        self.switch("cursor", "Hot corner", "Open the overview by moving the pointer to the top left corner", G(system.INTERFACE), "enable-hot-corners")

    def window_ways(self, m):
        """Title bars, and how a window comes to the front."""
        w = G(WM)
        self.section("Windows and title bars")
        bars = self.expander("windows", "Title bars", "What clicks on the bar at the top of a window do")
        clicks = [("toggle-maximize", "Maximize or restore"), ("toggle-maximize-vertically", "Maximize the height"), ("toggle-maximize-horizontally", "Maximize the width"),
                  ("minimize", "Minimize"), ("lower", "Send behind other windows"), ("menu", "Open the window menu"), ("none", "Nothing")]
        for key, title in (("double", "Double-click"), ("middle", "Click with the middle button"), ("right", "Right-click")):
            self.choice("", title, "", w, f"action-{key}-click-titlebar", clicks, into=bars)
        if not system.taskbar_on():         # the taskbar puts them on the right, as on Windows
            self.buttons(w, bars)
        self.choice("", "Hold this key to move a window from anywhere in it", "Drag with the mouse while it is held", w, "mouse-button-modifier",
                    [("<Super>", "Windows key"), ("<Alt>", "Alt"), ("", "Off")], into=bars)
        self.switch("", "Resize with that key and the right button", "Off: the middle button resizes", w, "resize-with-right-button", into=bars)
        front = self.expander("cursor", "Choosing a window", "How a window becomes the one you type in")
        self.choice("", "A window becomes active", "", w, "focus-mode", [("click", "When I click it"), ("sloppy", "When I point at it"), ("mouse", "Only while I point at it")], into=front)
        lift = self.switch("", "Bring it to the front when I point at it", "", w, "auto-raise", into=front)
        delay = Slider(0, 2000, 500, 100, lambda v: f"{v / 1000:.1f} s")
        self.bind(w, "auto-raise-delay", delay.set_value, delay)
        delay.chosen.connect(lambda v: w.set("auto-raise-delay", int(v)))
        wait = front.row("Wait before that", "", delay)
        self.switch("", "Bring it to the front when I click inside it", "Off: only a click on its title bar does", w, "raise-on-click", into=front)
        self.choice("", "New windows", "", w, "focus-new-windows", [("smart", "Become active"), ("strict", "Stay in the back when a terminal opened them")], into=front)

        def fits(*_):
            points = w.get("focus-mode") != "click"
            lift and lift.setEnabled(points)
            wait.setEnabled(points and bool(w.get("auto-raise")))
        w.changed.connect(fits)
        fits()
        self.switch("scale", "Open new windows in the middle", "Off: where there is the most room", m, "center-new-windows")
        self.switch("scale", "Maximize large new windows", "When a new window is nearly as large as the screen", m, "auto-maximize")
        self.switch("windows", "Attach dialogs to their window", "Messages of an app move together with its window", m, "attach-modal-dialogs")
        self.choice("clock", "Say that an app does not respond", "How long to wait for it", m, "check-alive-timeout", [(5000, "After 5 seconds"), (10000, "After 10 seconds"), (30000, "After 30 seconds"), (60000, "After 1 minute"), (0, "Never")])

    def buttons(self, w, card):
        """The same buttons can be written in several ways, so what is shown comes from what the text means."""
        ways = {"all": ":minimize,maximize,close", "close": ":close", "left": "close,minimize,maximize:"}

        def kind(text):
            left, _, right = text.partition(":")
            names = [{x for x in part.split(",") if x in ("minimize", "maximize", "close")} for part in (left, right)]
            return "left" if len(names[0]) == 3 else "all" if len(names[1]) == 3 else "close" if names == [set(), {"close"}] else "other"
        d = DropButton()
        listed = [("all", "Minimize, maximize and close"), ("close", "Only close"), ("left", "All of them, on the left")]

        def show(text):
            k = kind(text)
            d.set_choices(listed + ([("other", "Set by you")] if k == "other" else []), k)
        card.row("Buttons", "", d)
        self.bind(w, "button-layout", show, d)
        d.chosen.connect(lambda k: k in ways and w.set("button-layout", ways[k]))

    def check(self, e, text, schema, key):
        c = Check("")
        c.setFixedWidth(28)
        self.bind(schema, key, lambda v: c.setChecked(bool(v)), c)
        c.clicked.connect(lambda v: schema.set(key, v))
        r = e.row(text)
        r.lay.insertWidget(0, c)
        c.setAccessibleName(text)
        r.controls.append(c)
        r.mouseReleaseEvent = lambda ev: c.isEnabled() and c.click()
        self.switches.append(r)

    def gnome_switching(self):
        """GNOME's Alt + Tab: what it goes through, and of which desktops. Returns the rows."""
        keys, windows, apps = G(KEYS), G(SWITCHER), G(APPS)
        rows = []

        def mode():
            return "windows" if "<Alt>Tab" in keys.get("switch-windows", []) else "apps"
        if keys.has("switch-windows"):
            d = DropButton([("windows", "Single windows"), ("apps", "Apps, with their windows together")])
            self.bind(keys, "switch-windows", lambda v: d.set_value(mode()), d)
            self.held(d, keys, "switch-applications")

            def choose(v):
                # The combination moves from one action to the other; both keep their further keys.
                for name, on in (("switch-windows", v == "windows"), ("switch-applications", v == "apps")):
                    rest = [k for k in keys.get(name) if k != "<Alt>Tab"]
                    keys.set(name, rest + ["<Alt>Tab"] if on else rest)
            d.chosen.connect(choose)
            r = self.row("apps", "Pressing Alt + Tab switches between", "", d)
            r.wanted = lambda: True
            rows.append(r)
        for schema, kind in ((windows, "windows"), (apps, "apps")):
            r = self.scope(None, schema, "current-workspace-only", False, True)
            if not r:
                continue
            r.wanted = lambda kind=kind: not keys.has("switch-windows") or mode() == kind
            r.setVisible(r.wanted())
            keys.changed.connect(lambda _, r=r: r.setVisible(r.wanted() and not (system.taskbar_on() and system.taskbar().get("alt-tab"))))
            rows.append(r)
        return rows

    def scope(self, e, schema, key, every, one):
        if not schema.has(key):
            return
        d = DropButton([(every, "Windows of all desktops"), (one, "Only the desktop I'm using")])
        self.bind(schema, key, d.set_value, d)
        d.chosen.connect(lambda v: schema.set(key, v))
        if e:
            return e.row("Pressing Alt + Tab shows", "", d)
        return self.row("windows", "Alt + Tab", "Choose which windows are shown", d)
