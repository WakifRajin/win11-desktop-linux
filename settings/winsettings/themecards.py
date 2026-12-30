"""The row of ready and saved themes, shown on Home, Personalization and Themes."""
import os

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from . import looks
from .cards import Card, Cards, theme_picture
from .common import Panel, ScreenPicture
from .controls import Label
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


class ThemePanel(Panel):
    """The desktop as it is, and beside it two lines of three themes that end where the picture ends."""
    SIDE, GAP, TITLE, LEAST = 20, 28, 30, 104

    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(self.SIDE, self.SIDE, self.SIDE, self.SIDE)
        lay.setSpacing(self.GAP)
        self.picture = ScreenPicture(290, 180, desktop=True)
        lay.addWidget(self.picture, 0, Qt.AlignTop)
        side = QVBoxLayout()
        side.setSpacing(0)              # else it takes over the wide gap from the line it is in
        title = Label("Select a theme to apply", 14, weight=QFont.DemiBold)
        title.setFixedHeight(self.TITLE)
        title.setAlignment(Qt.AlignTop)
        side.addWidget(title)
        self.themes = ThemeCards(most=6, size=(200, 140))
        self.themes.done = self.arrange
        side.addWidget(self.themes)
        side.addStretch(1)
        lay.addLayout(side, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange()

    def arrange(self):
        """A picture of 16:10 is as high as the title and two lines of cards, whose own pictures are 16:9."""
        room, gap = self.width() - 2 * self.SIDE, self.themes.flow.gap
        high = self.TITLE + gap + 2 * (38 - 9)
        wide = int((room - self.GAP - 2 * gap - 1.6 * high) / 4.8)
        beside = wide >= self.LEAST
        if not beside:                  # no room for the picture: the cards take all of the line
            across = max(1, min(3, (room + gap) // (self.LEAST + gap)))
            wide = max(self.LEAST, (room + gap) // across - gap)
        size = wide, round((wide - 16) * .5625) + 38
        self.picture.setVisible(beside)
        for card in self.themes.all():
            if (card.width(), card.height()) != size:
                card.setFixedSize(*size)
        if beside:
            tall = self.TITLE + gap + 2 * size[1]
            across = room - self.GAP - 3 * wide - 2 * gap
            if (self.picture.width(), self.picture.height()) != (across, tall):
                self.picture.setFixedSize(across, tall)
                self.picture.load()
