"""Privacy & security > Other permissions: the remaining choices kept by the portals."""
from .. import permstore
from ..controls import Page, Switch
from ..widgets import PushButton
from .notifications import app_icon

# key, icon, title, what it is, table, entry (None: every entry of the table), a switch or only removing
KINDS = [
    ("background", "apps", "Background apps", "Apps that may keep running without a window", "background", "background", True),
    ("notifications", "bell", "Notifications of sandboxed apps", "Apps that may show notifications", "notifications", "notification", True),
    ("screenshot", "picture", "Screenshots", "Apps that may take pictures of the screen without asking each time", "screenshot", "screenshot", True),
    ("wallpaper", "wallpaper", "Wallpaper", "Apps that may change your desktop background", "wallpaper", "wallpaper", True),
    ("speakers", "sound", "Speakers", "Apps that may play sound", "devices", "speakers", True),
    ("screencast", "display", "Screen recording", "Apps that were allowed to see the screen again without asking", "screencast", None, False),
    ("remote-desktop", "remote", "Remote control", "Apps that were allowed to control the screen again without asking", "remote-desktop", None, False),
    ("usb", "plug", "USB devices", "Apps that were allowed to use a USB device", "usb", None, True),
]


class Others(Page):
    def build(self):
        self.note("These choices belong to sandboxed apps, such as Snap and Flatpak apps. Removing one makes the app ask again. Other desktop apps do not ask and cannot be held back here.")
        self.cards, self.found, self.turns = {}, {}, {}
        for key, icon, title, text, table, entry, switches in KINDS:
            clear = PushButton("Remove all choices")
            clear.clicked.connect(lambda _=False, k=key: self.remove_all(k))
            card = self.expander(icon, title, text, clear)
            card.clear_button = clear
            clear.hide()
            self.cards[key] = card

    def opened(self):
        for kind in KINDS:
            self.load(kind)

    def load(self, kind):
        key, table, entry = kind[0], kind[4], kind[5]
        turn = self.turns[key] = self.turns.get(key, 0) + 1
        ids = []

        def have(found):
            if turn != self.turns[key]:
                return          # an older answer
            self.show_kind(kind, found)

        def each(names):
            ids[:] = names
            if not names:
                return have([])
            got = {}
            for name in names:
                permstore.lookup(table, name, lambda apps, name=name: (got.__setitem__(name, apps), len(got) == len(ids) and have(
                    [(n, a, r) for n in ids for a, r in sorted(got[n].items()) if a])))
        if entry:
            permstore.lookup(table, entry, lambda apps: have([(entry, a, r) for a, r in sorted(apps.items()) if a]))
        else:
            permstore.entries(table, each)

    def show_kind(self, kind, found):
        key, switches = kind[0], kind[6]
        if self.found.get(key) == found:
            return
        self.found[key] = found
        card = self.cards[key]
        card.clear()
        card.clear_button.setVisible(bool(found))
        if not found:
            card.row("No app has asked for this yet")
        for entry, app, rights in found:
            name, icon = permstore.app_name(app)
            text = entry if key == "usb" else ""
            if switches:
                s = Switch(permstore.allowed(rights))
                s.clicked.connect(lambda v, k=kind, e=entry, a=app: self.put(k, e, a, v))
                card.row(name, text, s, picture=app_icon(icon))
            else:
                b = PushButton("Remove")
                b.clicked.connect(lambda _=False, k=kind, e=entry, a=app: self.remove(k, e, a))
                card.row(name, text, b, picture=app_icon(icon))

    def done(self, kind):
        def finished(error):
            self.win.complain(error, "The permission was not changed.")
            self.found.pop(kind[0], None)       # show what is true now
            self.load(kind)
        return finished

    def put(self, kind, entry, app, on):
        permstore.put(kind[4], entry, app, ["yes" if on else "no"], lambda e: e and self.done(kind)(e))

    def remove(self, kind, entry, app):
        permstore.forget_app(kind[4], entry, app, self.done(kind))

    def remove_all(self, key):
        kind = next(k for k in KINDS if k[0] == key)
        if not self.win.ask(f"Remove all choices for “{kind[2]}”?", "The apps will ask again the next time they need it.", yes="Remove"):
            return
        for entry in dict.fromkeys(e for e, _, _ in self.found.get(key, [])):
            permstore.forget_entry(kind[4], entry, self.done(kind))
