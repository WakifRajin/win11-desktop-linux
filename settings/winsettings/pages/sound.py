"""System > Sound, and its volume mixer."""
from PyQt5.QtCore import QProcess, QTimer
from PyQt5.QtGui import QIcon

from .. import soundtools, system
from ..audio import A
from ..controls import DropButton, Expander, InfoBar, Page, Row, Slider, Switch
from ..soundtools import SOUND, Meter
from ..system import G
from ..widgets import FlatButton, PushButton, Radio

NO_PIPEWIRE = "The sound of this computer is not managed by PipeWire, so Settings cannot change it here."


def has_pipewire():
    return system.has("wpctl") and system.has("pw-dump")


def test_sound(win, node=None):
    """Left, then right, on the given output."""
    node = node or A.output
    if node:
        soundtools.test_speakers(node.name, lambda error: error and win.complain(error, "The test sound could not be played."))


def open_properties(win, node):
    """The page of one output or input."""
    page = win.make("sound-device")
    page.show_one(node)
    win.go("sound-device")


class Levels:
    """A mute button and a slider for one device or program."""

    def controls(self, mic=False):
        self.node = None
        self.quiet = FlatButton("mic" if mic else "sound", "", "Mute", height=32, mono=True, pad=8)
        self.level = Slider(0, 100, 0)
        self.quiet.clicked.connect(lambda: self.node and A.set_mute(self.node, not self.node.mute))
        self.level.moved.connect(self._moved)
        return [self.quiet, self.level]

    def _moved(self, v):
        if self.node:
            A.set_volume(self.node, v)
            if self.node.mute and v:
                A.set_mute(self.node, False)

    def show_node(self, node):
        self.node = node
        self.setEnabled(node is not None)
        loud = G(SOUND).get("allow-volume-above-100-percent", False) and node is not None and node.kind == "Audio/Sink"
        self.level.high = 150 if loud else 100
        if node is None:
            return
        self.level.set_value(node.volume)
        self.level.update()
        mic = node.kind == "Audio/Source"
        self.quiet.set_glyph("mute" if node.mute else "mic" if mic else "sound")
        self.quiet.setToolTip("Unmute" if node.mute else "Mute")


class Volume(Row, Levels):
    def __init__(self, title, text="", inside=False, **kw):
        parts = self.controls(kw.get("icon") == "mic")
        super().__init__(kw.pop("icon", ""), title, text, parts, inside=inside, **kw)
        self.lay.setSpacing(4)


class AppVolume(Expander, Levels):
    """One program: its volume, and below it where it plays."""

    def __init__(self, node, picture):
        parts = self.controls()
        super().__init__("", node.app, "", parts, picture=picture)
        self.head.lay.setSpacing(4)
        self.output = DropButton(most=320)
        self.row("Output device", "Where this app plays its sound", self.output)
        self.output.chosen.connect(lambda name: self.node and A.set_target(self.node, A.node(name)))

    def show_node(self, node):
        Levels.show_node(self, node)
        self.set_text(node.p.get("media.name", ""))
        to = A.target_of(node)
        self.output.set_choices([("", "Default")] + [(n.name, n.title) for n in A.outputs], to.name if to else "")


class Devices:
    """The list of outputs or inputs to choose from, inside an expander."""

    def __init__(self, page, card, inputs):
        self.page, self.card, self.inputs, self.seen = page, card, inputs, None

    def sync(self):
        nodes, now = (A.inputs, A.input) if self.inputs else (A.outputs, A.output)
        seen = [(n.name, n.title) for n in nodes] + [now and now.name]
        self.card.set_text((now.title if now else "No device was found") if A.ready else "Looking for devices")
        if seen == self.seen:
            return
        self.seen = seen
        self.card.clear()
        radios = []

        def choose(name):
            node = A.node(name)         # the list is kept while the numbers of the devices change
            if not node:
                return
            for other, b in radios:      # a second click must not leave the chosen device unmarked, nor two marked
                b.setChecked(other == name)
            A.set_default(node)
        for n in nodes:
            open_ = FlatButton("chev_right", "", f"Properties of {n.title}", size=12, height=32, mono=True, pad=10)
            open_.clicked.connect(lambda _, name=n.name: A.node(name) and open_properties(self.page.win, A.node(name)))
            r = Row("", n.title, n.device, open_, inside=True)
            b = Radio("")
            b.setAccessibleName(n.title)
            b.setChecked(n is now)
            b.setAutoExclusive(False)
            b.clicked.connect(lambda _, name=n.name: choose(name))
            radios.append((n.name, b))
            b.setFixedWidth(24)
            r.lay.insertWidget(0, b)
            r.lay.setContentsMargins(16, 8, 8, 8)
            r.mouseReleaseEvent = lambda e, name=n.name: choose(name)
            r.properties = open_
            self.card.add(r)
        if not nodes:
            self.card.row("No input devices found" if self.inputs else "No output devices found", "Connect a device, or pair one under Bluetooth & devices.")


class CardList:
    """Every sound card with what it is set up as. A card that was turned off is only found here."""

    def __init__(self, page, expander):
        self.page, self.card, self.seen, self.drops = page, expander, None, {}

    def sync(self):
        seen = [(c.name, c.title, c.choices()) for c in A.cards]
        if seen != self.seen:
            self.seen = seen
            self.card.clear()
            self.drops = {}
            for c in A.cards:
                d = self.drops[c.name] = DropButton(most=360)
                d.setAccessibleName(f"Configuration of {c.title}")
                d.chosen.connect(lambda i, name=c.name: self.choose(name, i))
                self.card.row(c.title, c.connection, d)
            if not A.cards:
                self.card.row("No sound devices found", "")
        for c in A.cards:
            self.drops[c.name].set_choices(c.choices(), c.profile)

    def choose(self, name, index):
        c = A.card(name)
        if c:
            A.set_profile(c, index, lambda error: error and self.page.win.complain(error, "The device could not be set up like this."))


class Sound(Page):
    MIC_TEXT = "Records for five seconds, then plays it back. Nothing is kept."

    def build(self):
        self.known = has_pipewire()
        if not self.known:
            self.add(InfoBar(NO_PIPEWIRE, "caution"))
            return
        sound = G(SOUND)
        self.section("Output")
        self.out = Devices(self, self.expander("sound", "Choose where to play sound", "", open_=True), False)
        self.link("bluetooth", "Add a new output device", "Pair speakers or headphones with Bluetooth", "bluetooth")
        self.volume = self.add(Volume("Volume", icon="sound"))
        self.switch("speed", "Louder than 100%", "Volume can be raised up to 150%. Sound may get distorted.", sound, "allow-volume-above-100-percent")
        self.test_row = self.button_row("play", "Test your speakers", "Plays a sound on the left, then on the right, of the chosen device", "Test", lambda: test_sound(self.win))
        self.mono = self.switch_row_mono()
        self.section("Input")
        self.inp = Devices(self, self.expander("mic", "Choose a device for speaking or recording", "", open_=True), True)
        self.gain = self.add(Volume("Input volume", icon="mic"))
        self.meter = Meter()
        self.meter_row = self.row("mixer", "Input level", "Speak to see how loud your microphone picks you up", self.meter)
        self.meter_row.setVisible(system.has("pw-record"))
        self.probe = PushButton("Start test")
        self.probe.clicked.connect(self.test_mic)
        self.probe_row = self.row("person", "Test your microphone", self.MIC_TEXT, self.probe)
        self.probe_row.setVisible(system.has("pw-record") and soundtools.player() is not None)
        self.shown = False
        self.section("Advanced")
        self.cards = CardList(self, self.expander("plug", "All sound devices", "Turn devices on or off, and choose how each one is set up"))
        self.link("mixer", "Volume mixer", "Volume of each app that is playing sound", "volume-mixer")
        self.section("Alerts")
        self.switch("bell", "Alert sounds", "Play a sound for alerts and events", sound, "event-sounds")
        self.switch("bell", "System beep", "For example when Backspace has nothing left to delete", G(system.WM), "audible-bell")
        self.slider("keyboard", "Step of the volume keys", "How much one press changes the volume", G("org.gnome.settings-daemon.plugins.media-keys"), "volume-step", 1, 20, label=lambda v: f"{v:.0f}%")
        self.alerts()
        A.changed.connect(self.sync)
        sound.changed.connect(lambda k: self.sync())
        self.sync()

    def switch_row_mono(self):
        s = Switch()
        s.clicked.connect(A.set_mono)
        r = self.row("headphones", "Mono audio", "Play the same sound on the left and on the right", s)
        r.sw = s
        r.hide()
        return r

    def alerts(self):
        sound = G(SOUND)
        self.alert = self.alert_row = self.scheme = None
        self.alert_level = Slider(0, 100, 100)
        self.alert_level.moved.connect(A.set_alert_volume)
        self.alert_level_row = self.row("sound", "Alert volume", "How loud alerts and system sounds are", self.alert_level)
        self.alert_level_row.hide()
        if not sound.has("theme-name"):
            return
        sounds = soundtools.alert_sounds()
        if sounds:
            self.alert = DropButton([("", "Default")] + sounds, "")
            self.alert_row = self.row("bell", "Alert sound", "The sound of a warning or of a key that does nothing", self.alert)
            self.alert.chosen.connect(self.choose_alert)
            self.held(self.alert, G(soundtools.SOUND), "theme-name")
        names = soundtools.schemes()
        if len(names) > 1:
            self.scheme = DropButton()
            self.row("music", "Sound scheme", "The set of sounds for alerts and events", self.scheme)
            self.scheme.chosen.connect(soundtools.set_scheme)
            self.held(self.scheme, G(soundtools.SOUND), "theme-name")
            self.scheme_names = [(n, "Default" if n == "freedesktop" else n) for n in names]

    def choose_alert(self, name):
        wrong = soundtools.set_alert(name)
        if wrong:
            self.win.tell("Sound", "The alert sound could not be changed.", wrong)
        elif name:
            soundtools.play(f"{soundtools.ALERTS}/{name}.ogg")
        self.sync()

    def sync(self):
        if not self.known:
            return
        self.out.sync()
        self.inp.sync()
        self.cards.sync()
        self.volume.show_node(A.output)
        self.gain.show_node(A.input)
        self.test_row.setEnabled(A.output is not None and soundtools.player() is not None)
        self.probe_row.setEnabled(A.input is not None)
        self.meter_row.setEnabled(A.input is not None)
        self.mono.setVisible(A.mono is not None)
        self.mono.sw.setChecked(bool(A.mono))
        self.alert_level_row.setVisible(A.alerts is not None)
        self.alert_level.set_value(A.alert_volume)
        if self.alert:
            self.alert.set_value(soundtools.alert())
        if self.scheme:
            now = soundtools.scheme()
            extra = [] if any(n == now for n, _ in self.scheme_names) else [(now, now)]
            self.scheme.set_choices(self.scheme_names + extra, now)
        self.listen()

    def listen(self):
        self.meter.listen(A.input.name if self.shown and A.input else None)

    def opened(self):
        if self.known:
            self.shown = True
            A.open()
            self.listen()

    def closed(self):
        if self.known:
            self.shown = False
            self.meter.stop()       # the microphone is only listened to while the page is open
            A.close()

    # -- microphone test
    def test_mic(self):
        if system.DRY:
            system.log.append(["pw-record", "test"])
            return
        node = A.input
        self.clip = soundtools.temporary()
        self.probe.setEnabled(False)
        self.probe_row.set_text("Recording. Say something.")
        self.rec = rec = QProcess(self)
        # Connected first: the recording may end by itself, as when the microphone is unplugged.
        rec.finished.connect(self._playing)
        rec.errorOccurred.connect(lambda e: e == QProcess.FailedToStart and self._playing())
        rec.start("pw-record", (["--target", node.name] if node else []) + [self.clip])
        QTimer.singleShot(5000, lambda: self._stop(rec))

    def _stop(self, rec):
        if rec.state():
            rec.terminate()
            QTimer.singleShot(1500, lambda: rec.state() and rec.kill())

    def _playing(self, *_):
        self.probe_row.set_text("Playing what was recorded.")
        soundtools.play(self.clip, A.output.name if A.output else None, self._over)

    def _over(self, *_):
        soundtools.remove(self.clip)
        self.probe.setEnabled(True)
        self.probe_row.set_text(self.MIC_TEXT)


class Mixer(Page):
    def build(self):
        if not has_pipewire():
            self.known = False
            self.add(InfoBar(NO_PIPEWIRE, "caution"))
            return
        self.known = True
        self.section("System")
        self.main = self.add(Volume("Volume", icon="sound"))
        self.alert_level = Slider(0, 100, 100)
        self.alert_level.moved.connect(A.set_alert_volume)
        self.alert_row = self.row("bell", "System sounds", "Alerts and other sounds of the system", self.alert_level)
        self.alert_row.hide()
        self.device = DropButton(most=320)
        self.row("sound", "Output device", "Where apps play their sound", self.device)
        self.device.chosen.connect(lambda name: A.node(name) and A.set_default(A.node(name)))
        self.section("Apps")
        self.rows, self.empty = {}, self.row("music", "No app is playing sound", "Apps appear here while they play something.")
        A.changed.connect(self.sync)

    def sync(self):
        self.main.show_node(A.output)
        self.alert_row.setVisible(A.alerts is not None)
        self.alert_level.set_value(A.alert_volume)
        self.device.set_choices([(n.name, n.title) for n in A.outputs], A.output.name if A.output else None)
        have = {n.id: n for n in A.playing}
        for gone in set(self.rows) - set(have):
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for i, n in have.items():
            if i not in self.rows:
                name = n.p.get("application.icon-name") or n.p.get("application.process.binary") or ""
                r = AppVolume(n, lambda size, dpr, name=name: QIcon.fromTheme(name, QIcon.fromTheme("audio-x-generic")).pixmap(24, 24))
                self.col.insertWidget(self.col.indexOf(self.empty), r)
                self.rows[i] = r
            self.rows[i].show_node(n)
        self.empty.setVisible(not have)

    def opened(self):
        if self.known:
            A.open()

    def closed(self):
        if self.known:
            A.close()
