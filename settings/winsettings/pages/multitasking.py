"""System > Multitasking."""
from .. import system
from ..controls import DropButton, InfoBar, Page
from ..system import MUTTER, WM, G
from ..widgets import Check

SWITCHER = "org.gnome.shell.window-switcher"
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
        elif G(SWITCHER):
            self.scope(None, G(SWITCHER), "current-workspace-only", False, True)
            keys = G(KEYS)
            if keys:
                d = DropButton([("windows", "Single windows"), ("apps", "Apps, with their windows together")])
                self.bind(keys, "switch-windows", lambda v: d.set_value("windows" if "<Alt>Tab" in v else "apps"))

                def choose(v):
                    # The combination moves from one action to the other; both keep their further keys.
                    for name, on in (("switch-windows", v == "windows"), ("switch-applications", v == "apps")):
                        rest = [k for k in keys.get(name) if k != "<Alt>Tab"]
                        keys.set(name, rest + ["<Alt>Tab"] if on else rest)
                d.chosen.connect(choose)
                self.row("apps", "Pressing Alt + Tab switches between", "", d)
        if ours and t.has("task-view"):
            self.switch("taskbar", "Task View", "Windows and desktops at a glance with Super + Tab, as on Windows", t, "task-view")
        self.section("Desktops")
        e = self.expander("displays", "Desktops", "Show or hide windows from other desktops", open_=True)
        if t.has("isolate-workspaces") and system.taskbar_on():
            d = DropButton([(False, "On all desktops"), (True, "Only on the desktop I'm using")])
            self.bind(t, "isolate-workspaces", d.set_value)
            d.chosen.connect(lambda v: t.set("isolate-workspaces", v))
            e.row("On the taskbar, show all the open windows", "", d)
        if m.has("dynamic-workspaces"):
            many = DropButton([(True, "Made and removed as needed"), (False, "A fixed number")])
            self.bind(m, "dynamic-workspaces", many.set_value)
            many.chosen.connect(lambda v: m.set("dynamic-workspaces", v))
            e.row("Number of desktops", "", many)
            count = DropButton([(n, str(n)) for n in range(1, 13)])
            r = e.row("Fixed number", "", count)
            self.bind(G(WM), "num-workspaces", count.set_value)
            count.chosen.connect(lambda v: G(WM).set("num-workspaces", v))
            self.bind(m, "dynamic-workspaces", lambda v: r.setEnabled(not v))
        self.switch("", "Desktops only on the main display", "Windows on other displays stay when you switch desktops", m, "workspaces-only-on-primary", into=e)
        self.section("More")
        if system.taskbar_on() and t.has("shake-to-minimize"):
            self.switch("windows", "Title bar window shake", "When I grab a window's title bar and shake it, minimize all other windows", t, "shake-to-minimize")
        if system.taskbar_on() and t.has("windows-keys"):
            self.switch("keyboard", "Windows keyboard shortcuts", "Super + A for quick settings, N for notifications, S to search, and more", t, "windows-keys")
        self.switch("cursor", "Hot corner", "Open the overview by moving the pointer to the top left corner", G(system.INTERFACE), "enable-hot-corners")

    def check(self, e, text, schema, key):
        c = Check("")
        c.setFixedWidth(28)
        self.bind(schema, key, lambda v: c.setChecked(bool(v)))
        c.clicked.connect(lambda v: schema.set(key, v))
        r = e.row(text)
        r.lay.insertWidget(0, c)
        c.setAccessibleName(text)
        r.controls.append(c)
        r.mouseReleaseEvent = lambda ev: c.isEnabled() and c.click()
        self.switches.append(r)

    def scope(self, e, schema, key, every, one):
        if not schema.has(key):
            return
        d = DropButton([(every, "Windows of all desktops"), (one, "Only the desktop I'm using")])
        self.bind(schema, key, d.set_value)
        d.chosen.connect(lambda v: schema.set(key, v))
        if e:
            e.row("Pressing Alt + Tab shows", "", d)
        else:
            self.row("windows", "Alt + Tab", "Choose which windows are shown", d)
