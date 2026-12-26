"""System > Sound, and its volume mixer."""
import glob
import os
import tempfile

from PyQt5.QtCore import QProcess, QTimer
from PyQt5.QtGui import QIcon

from .. import system
from ..audio import A
from ..controls import DropButton, InfoBar, Page, Row, Slider
from ..system import G
from ..widgets import FlatButton, PushButton, Radio

SOUND = "org.gnome.desktop.sound"
THEMES = "/usr/share/sounds"


def test_sound():
    found = glob.glob(THEMES + "/freedesktop/stereo/audio-test-signal.oga") or glob.glob(THEMES + "/freedesktop/stereo/complete.oga") or glob.glob(THEMES + "/*/stereo/*.oga")
    if found:
        system.start(["pw-play", found[0]])


class Volume(Row):
    """A mute button and a slider for one device or program."""

    def __init__(self, title, text="", inside=False, **kw):
        self.node = None
        self.quiet = FlatButton("mic" if kw.get("icon") == "mic" else "sound", "", "Mute", height=32, mono=True, pad=8)
        self.level = Slider(0, 100, 0)
        super().__init__(kw.pop("icon", ""), title, text, [self.quiet, self.level], inside=inside, **kw)
        self.lay.setSpacing(4)
        self.quiet.clicked.connect(lambda: self.node and A.set_mute(self.node, not self.node.mute))
        self.level.moved.connect(self._moved)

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


class Devices:
    """The list of outputs or inputs to choose from, inside an expander."""

    def __init__(self, page, card, inputs):
        self.page, self.card, self.inputs, self.seen = page, card, inputs, None

    def sync(self):
        nodes, now = (A.inputs, A.input) if self.inputs else (A.outputs, A.output)
        seen = [(n.id, n.title) for n in nodes] + [now and now.id]
        self.card.set_text((now.title if now else "No device was found") if A.ready else "Looking for devices")
        if seen == self.seen:
            return
        self.seen = seen
        self.card.clear()
        radios = []

        def choose(n):
            for other, b in radios:      # a second click must not leave the chosen device unmarked, nor two marked
                b.setChecked(other is n)
            A.set_default(n)
        for n in nodes:
            r = Row("", n.title, n.device, inside=True)
            b = Radio("")
            b.setAccessibleName(n.title)
            b.setChecked(n is now)
            b.setAutoExclusive(False)
            b.clicked.connect(lambda _, n=n: choose(n))
            radios.append((n, b))
            b.setFixedWidth(24)
            r.lay.insertWidget(0, b)
            r.lay.setContentsMargins(16, 8, 16, 8)
            r.mouseReleaseEvent = lambda e, n=n: choose(n)
            self.card.add(r)
        if not nodes:
            self.card.row("No input devices found" if self.inputs else "No output devices found", "Connect a device, or pair one under Bluetooth & devices.")


class Sound(Page):
    def build(self):
        if not system.has("wpctl") or not system.has("pw-dump"):
            self.add(InfoBar("The sound of this computer is not managed by PipeWire, so Settings cannot change it here.", "caution"))
            self.link("sound", "More sound settings", "Open the sound settings of GNOME", lambda: system.gnome_panel("sound"))
            self.known = False
            return
        self.known = True
        self.section("Output")
        self.out = Devices(self, self.expander("sound", "Choose where to play sound", "", open_=True), False)
        self.volume = self.add(Volume("Volume", icon="sound"))
        self.loud = self.switch("speed", "Louder than 100%", "Volume can be raised up to 150%. Sound may get distorted.", G(SOUND), "allow-volume-above-100-percent")
        self.test_row = self.button_row("play", "Test your speakers", "Plays a short sound on the chosen device", "Test", test_sound)
        self.section("Input")
        self.inp = Devices(self, self.expander("mic", "Choose a device for speaking or recording", "", open_=True), True)
        self.gain = self.add(Volume("Input volume", icon="mic"))
        self.probe = PushButton("Start test")
        self.probe.clicked.connect(self.test_mic)
        self.probe_row = self.row("person", "Test your microphone", "Records for five seconds, then plays it back. Nothing is kept.", self.probe)
        self.section("Advanced")
        self.link("mixer", "Volume mixer", "Volume of each app that is playing sound", "volume-mixer")
        self.switch("bell", "Alert sounds", "Play a sound for alerts and events", G(SOUND), "event-sounds")
        self.alert()
        self.link("sound", "More sound settings", "Balance and output test, in GNOME Settings", lambda: system.gnome_panel("sound"))
        A.changed.connect(self.sync)
        G(SOUND).changed.connect(lambda k: self.sync())
        self.sync()

    def alert(self):
        """Themes of event sounds that are installed."""
        names = []
        for d in (THEMES, os.path.expanduser("~/.local/share/sounds")):
            names += [os.path.basename(os.path.dirname(p)) for p in glob.glob(d + "/*/index.theme")]
        names = sorted(set(names) - {"__custom"})
        if len(names) > 1:
            self.choice("music", "Sound scheme", "The set of sounds for alerts and events", G(SOUND), "theme-name", [(n, "Default" if n == "freedesktop" else n) for n in names])

    def sync(self):
        if self.known:
            self.out.sync()
            self.inp.sync()
            self.volume.show_node(A.output)
            self.gain.show_node(A.input)
            self.test_row.setEnabled(A.output is not None)
            self.probe_row.setEnabled(A.input is not None)

    def opened(self):
        if self.known:
            A.open()

    def closed(self):
        if self.known:
            A.close()

    # -- microphone test
    def test_mic(self):
        handle, self.clip = tempfile.mkstemp(suffix=".wav", prefix="win11-settings-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        os.close(handle)
        self.probe.setEnabled(False)
        self.probe_row.set_text("Recording. Say something.")
        self.rec = QProcess(self)
        self.rec.start("pw-record", [self.clip])
        QTimer.singleShot(5000, self._play)

    def _play(self):
        self.rec.finished.connect(self._playing)
        self.rec.terminate()
        QTimer.singleShot(1500, lambda: self.rec.state() and self.rec.kill())

    def _playing(self, *_):
        self.probe_row.set_text("Playing what was recorded.")
        self.out_test = QProcess(self)
        self.out_test.finished.connect(self._over)
        self.out_test.errorOccurred.connect(self._over)
        self.out_test.start("pw-play", [self.clip])

    def _over(self, *_):
        try:
            os.remove(self.clip)
        except OSError:
            pass
        self.probe.setEnabled(True)
        self.probe_row.set_text("Records for five seconds, then plays it back. Nothing is kept.")


class Mixer(Page):
    def build(self):
        self.section("System")
        self.main = self.add(Volume("Volume", icon="sound"))
        self.device = DropButton(most=320)
        self.row("sound", "Output device", "Where apps play their sound", self.device)
        self.device.chosen.connect(lambda i: A.set_default(next(n for n in A.outputs if n.id == i)))
        self.section("Apps")
        self.rows, self.empty = {}, self.row("music", "No app is playing sound", "Apps appear here while they play something.")
        A.changed.connect(self.sync)

    def sync(self):
        self.main.show_node(A.output)
        self.device.set_choices([(n.id, n.title) for n in A.outputs], A.output.id if A.output else None)
        have = {n.id: n for n in A.playing}
        for gone in set(self.rows) - set(have):
            r = self.rows.pop(gone)
            r.hide()
            r.deleteLater()
        for i, n in have.items():
            if i not in self.rows:
                name = n.p.get("application.icon-name") or n.p.get("application.process.binary") or ""
                r = Volume(n.app, n.p.get("media.name", ""), picture=lambda size, dpr, name=name: QIcon.fromTheme(name, QIcon.fromTheme("audio-x-generic")).pixmap(24, 24))
                self.col.insertWidget(self.col.indexOf(self.empty), r)
                self.rows[i] = r
            self.rows[i].show_node(n)
            self.rows[i].set_text(n.p.get("media.name", ""))
        self.empty.setVisible(not have)

    def opened(self):
        A.open()

    def closed(self):
        A.close()
