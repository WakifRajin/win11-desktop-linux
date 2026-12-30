"""The properties of one output or input."""
from .. import catalog, soundtools, system
from ..audio import A
from ..controls import DropButton, Page, Slider
from ..forms import Facts
from ..soundtools import Meter
from ..widgets import PushButton
from .sound import NO_PIPEWIRE, Volume, has_pipewire, test_sound

GONE = "This device is turned off or not connected"


class Properties(Page):
    def build(self):
        self.name, self.card_name, self.title, self.input, self.shown = None, None, "", False, False
        self.known = has_pipewire()
        if not self.known:
            self.row("sound", "Sound", NO_PIPEWIRE)
            return
        self.head = self.row("sound", "Sound device", "")
        self.gone = self.row("info", GONE, "")
        self.gone_drop = DropButton(most=360)
        self.gone.put(self.gone_drop)
        self.gone_drop.chosen.connect(self.choose_profile)

        self.body = []          # everything that needs the device
        self.default = PushButton("Set as default")
        self.default.clicked.connect(lambda: self.node() and A.set_default(self.node()))
        self.default_row = self.part(self.row("check", "Default device", "", self.default))
        self.disable = PushButton("Don’t allow")
        self.disable.clicked.connect(self.turn_off)
        self.disable_row = self.part(self.row("shield", "Audio", "Allow apps to use this device for audio", self.disable))

        self.settings_title = self.part(self.section("Output settings"))
        self.port = DropButton(most=360)
        self.port.chosen.connect(lambda i: self.node() and A.set_port(self.node(), i))
        self.port_row = self.part(self.row("plug", "Port", "The socket or speaker that is used", self.port))
        self.profile = DropButton(most=360)
        self.profile.chosen.connect(self.choose_profile)
        self.profile_row = self.part(self.row("sliders", "Configuration", "How the whole sound card is used. Other devices of the card may change with it.", self.profile))
        self.format_row = self.part(self.row("music", "Format", ""))
        self.volume = self.part(self.add(Volume("Volume", icon="sound")))
        self.balance = self.part(self.expander("mixer", "Levels", "The volume of each channel, to balance left and right", open_=True))
        self.sliders, self.channel_names = [], None
        self.test_row = self.part(self.button_row("play", "Test", "Plays a sound on the left, then on the right", "Test", lambda: test_sound(self.win, self.node())))
        self.meter = Meter()
        self.meter_row = self.part(self.row("mic", "Input level", "Speak to see how loud your microphone picks you up", self.meter))

        self.facts_title = self.part(self.section("Device information"))
        self.facts = Facts()
        self.facts.inside = False
        self.part(self.add(self.facts))
        A.changed.connect(self.sync)

    def part(self, w):
        self.body.append(w)
        return w

    def show_one(self, node):
        self.name, self.title, self.input = node.name, node.title, node.kind == "Audio/Source"
        self.card_name = node.card.name if node.card else None
        catalog.called["sound-device"] = node.title
        self.channel_names = None
        if self.known:
            self.sync()

    def node(self):
        return A.node(self.name)

    def sync(self):
        n = self.node()
        card = n.card if n else A.card(self.card_name)
        for w in self.body:
            w.setVisible(n is not None)
        self.head.setVisible(n is not None)
        self.gone.setVisible(n is None)
        if not n:
            self.meter.listen(None)
            self.gone.set_title(GONE if self.name else "No device is chosen")
            self.gone.set_text((f"Choose a configuration of “{card.title}” to use it again." if card else "Choose a device under Sound.") if A.ready else "Looking for devices")
            self.gone_drop.setVisible(card is not None)
            if card:
                self.gone_drop.set_choices(card.choices(), card.profile)
            return
        self.title = n.title
        self.head.set_title(n.title)
        self.head.set_text(n.device)
        self.head.set_icon(n.icon)
        chosen = n is (A.input if self.input else A.output)
        self.default.setEnabled(not chosen)
        self.default_row.set_text("This device is used by default" if chosen else "Apps use another device unless one is chosen for them")
        self.disable_row.setVisible(bool(card and card.off))
        self.disable_row.set_text("Turns off all of this sound card, with its other inputs and outputs" if card else "")
        self.settings_title.setText("Input settings" if self.input else "Output settings")
        self.port_row.setVisible(bool(card) and len(n.ports) > 1)
        self.port.set_choices(n.ports, n.port)
        self.profile_row.setVisible(bool(card) and len(card.choices()) > 1)
        if card:
            self.profile.set_choices(card.choices(), card.profile)
        self.format_row.setVisible(bool(n.format))
        self.format_row.set_text(n.format)
        self.volume.set_title("Input volume" if self.input else "Volume")
        self.volume.show_node(n)
        self.show_channels(n)
        self.test_row.setVisible(not self.input and soundtools.player() is not None and len(n.levels) > 1)
        self.meter_row.setVisible(self.input and system.has("pw-record"))
        self.meter.listen(n.name if self.input and self.shown else None)
        driver = n.p.get("alsa.card_name") or n.p.get("api.bluez5.codec") or ""
        pairs = [("Name", n.p.get("node.description") or n.title), ("Sound card", card.title if card else ""), ("Connection", card.connection if card else ""),
                 ("Chip", n.p.get("alsa.mixer_name", "")), ("Driver", n.p.get("alsa.driver_name", "")), ("Card name", driver), ("System name", n.name)]
        self.facts.set_pairs([(k, v) for k, v in pairs if v])

    def show_channels(self, n):
        channels = n.channels
        names = [name for name, _ in channels]
        self.balance.setVisible(len(channels) > 1)
        if names != self.channel_names:
            self.channel_names = names
            self.balance.clear()
            self.sliders = []
            for i, name in enumerate(names):
                s = Slider(0, 100, 0)
                s.moved.connect(lambda v, i=i: self.node() and A.set_channel(self.node(), i, v))
                self.balance.row(name, "", s)
                self.sliders.append(s)
        for s, (_, value) in zip(self.sliders, channels):
            s.set_value(value)

    def choose_profile(self, index):
        n = self.node()
        card = n.card if n else A.card(self.card_name)
        if card:
            A.set_profile(card, index, lambda error: error and self.win.complain(error, "The device could not be set up like this."))

    def turn_off(self):
        n = self.node()
        if not n or not n.card or not n.card.off:
            return
        card = n.card
        if self.win.ask("Turn off this device?", f"“{card.title}” will not be used for sound at all, including its other inputs and outputs.",
                        "You can turn it on again under Sound > All sound devices.", yes="Turn off"):
            A.set_profile(card, card.off["index"], lambda error: error and self.win.complain(error, "The device could not be turned off."))

    def opened(self):
        if self.known:
            self.shown = True
            A.open()
            self.sync()

    def closed(self):
        if self.known:
            self.shown = False
            self.meter.stop()
            A.close()
