"""The row of ready and saved themes, shown on Home, Personalization and Themes."""
import os

from . import looks
from .cards import Card, Cards, theme_picture
from .pictures import thumb
from .system import BACKGROUND, INTERFACE, G, work
from .theme import T

_ready = None


class ThemeCards(Cards):
    """most: how many to show. A click applies the theme."""

    def __init__(self, most=12, size=(168, 128), saved=True):
        super().__init__()
        self.most, self.size_, self.saved, self.seen, self.themes = most, size, saved, None, []
        self.done = lambda: None
        for schema in (BACKGROUND, INTERFACE):
            G(schema).changed.connect(lambda _: self.mark())
        T.changed.connect(self.mark)

    def load(self):
        global _ready
        if _ready is not None:
            self.fill()
            return
        colours = looks.accents()[0]

        def got(value, error):
            global _ready
            _ready = value or []
            try:
                self.fill()
            except RuntimeError:
                pass
        work(lambda: looks.ready_themes(colours), got)

    def fill(self):
        themes = (looks.saved_themes() if self.saved else []) + _ready
        themes = themes[:self.most]
        if themes != self.seen:
            self.seen, self.themes = themes, themes
            self.clear()
            names = {k: (n, c) for k, n, c in looks.accents()[0]}
            for theme in themes:
                pm = [None]
                accent, colour = names.get(theme.get("accent"), ("", ""))
                about = ", ".join(x for x in ("Dark" if theme.get("dark") else "Light", accent and accent + " accent") if x)
                card = self.add(Card(theme["name"], theme_picture(theme, pm, colour), self.size_, f"{theme['name']}: {about}"))
                card.clicked.connect(lambda _, t=theme: self.apply(t))
                if os.path.isfile(theme.get("picture", "")):
                    thumb(theme["picture"], (self.size_[0] - 16, self.size_[1] - 38), lambda p, pm=pm, card=card: (pm.__setitem__(0, p), card.update()))
        self.mark()
        self.done()

    def apply(self, theme):
        looks.apply_theme(theme)
        self.mark()

    def mark(self):
        now = looks.current_theme()
        ticked = False
        for card, theme in zip(self.all(), self.themes):
            on = not ticked and looks.is_current(theme, now)
            ticked = ticked or on
            card.setChecked(on)
        self.done()

    def current_name(self):
        return next((t["name"] for c, t in zip(self.all(), self.themes) if c.isChecked()), "")
