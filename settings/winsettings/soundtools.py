"""Playing a test sound, the alert sounds of GNOME, and showing how loud a microphone is."""
import array
import configparser
import glob
import math
import os
import tempfile
import wave

from PyQt5.QtCore import QProcess, QRectF, QSize
from PyQt5.QtGui import QPainter
from PyQt5.QtWidgets import QSizePolicy, QWidget

from . import system
from .system import G
from .theme import T
from .widgets import rounded

SOUND = "org.gnome.desktop.sound"
SOUNDS = "/usr/share/sounds"
ALERTS = SOUNDS + "/gnome/default/alerts"       # where GNOME has the sounds its own Settings offers
ALERT_NAMES = (("click", "Click"), ("string", "String"), ("swing", "Swing"), ("hum", "Hum"))
CUSTOM = "__custom"                             # the sound theme that GNOME Settings makes for a chosen alert


def player():
    return next((p for p in ("pw-play", "paplay", "canberra-gtk-play") if system.has(p)), None)


def play(path, node=None, done=None):
    """Plays a sound file, on the given device where the player can choose one."""
    program = player()
    if not program:
        done and done("", system.Failed("No program to play sounds was found. Install pipewire-bin or pulseaudio-utils."))
        return
    args = {"pw-play": ["pw-play"] + (["--target", node] if node else []) + [path],
            "paplay": ["paplay"] + ([f"--device={node}"] if node else []) + [path],
            "canberra-gtk-play": ["canberra-gtk-play", "-f", path]}[program]
    system.run(args, done, write=True)


# ------------------------------------------------------------------- left, then right
def _voice(path):
    """(rate, samples) of a spoken word, or None."""
    try:
        with wave.open(path) as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                return None
            return w.getframerate(), array.array("h", w.readframes(w.getnframes()))
    except (OSError, EOFError, wave.Error):
        return None


def _tone(rate, pitch):
    n = int(rate * .7)
    fade = rate // 50
    return array.array("h", (int(9000 * min(1, i / fade, (n - i) / fade) * math.sin(2 * math.pi * pitch * i / rate)) for i in range(n)))


def stereo_test(path):
    """Writes a file that sounds on the left only and then on the right only, with the system's words for it where there are any."""
    words = _voice(SOUNDS + "/alsa/Front_Left.wav"), _voice(SOUNDS + "/alsa/Front_Right.wav")
    if all(words) and words[0][0] == words[1][0]:
        rate, left, right = words[0][0], words[0][1], words[1][1]
    else:
        rate, left, right = 48000, _tone(48000, 440), _tone(48000, 660)
    pause = rate // 4
    frames = array.array("h", bytes(4 * (len(left) + pause + len(right))))
    frames[0:2 * len(left):2] = left
    frames[2 * (len(left) + pause) + 1::2] = right
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames.tobytes())


def temporary(suffix=".wav"):
    handle, path = tempfile.mkstemp(suffix=suffix, prefix="win11-settings-", dir=os.environ.get("XDG_RUNTIME_DIR"))
    os.close(handle)
    return path


def remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def test_speakers(node=None, done=None):
    path = temporary()
    stereo_test(path)

    def over(_, error):
        remove(path)
        done and done(error)
    play(path, node, over)


# ------------------------------------------------------------------------ alert sounds
def _custom_dir():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "sounds", CUSTOM)


def schemes():
    """Installed sound themes."""
    found = []
    for base in (SOUNDS, os.path.dirname(_custom_dir())):
        found += [os.path.basename(os.path.dirname(p)) for p in glob.glob(base + "/*/index.theme")]
    return sorted(set(found) - {CUSTOM})


def alert_sounds():
    return [(n, text) for n, text in ALERT_NAMES if os.path.exists(f"{ALERTS}/{n}.ogg")]


def _inherits():
    c = configparser.ConfigParser(interpolation=None)
    try:
        c.read(_custom_dir() + "/index.theme")
        return c.get("Sound Theme", "Inherits", fallback="freedesktop")
    except (configparser.Error, UnicodeDecodeError):
        return "freedesktop"


def scheme():
    name = G(SOUND).get("theme-name", "freedesktop")
    return _inherits() if name == CUSTOM else name


def alert():
    """The chosen alert sound, or "" for the one of the sound scheme."""
    if G(SOUND).get("theme-name") != CUSTOM:
        return ""
    target = os.path.realpath(_custom_dir() + "/bell-window-system.ogg")
    return next((n for n, _ in ALERT_NAMES if os.path.basename(target) == n + ".ogg"), "")


def _write_theme(name, parent):
    """The theme as GNOME Settings writes it: it takes everything from another one, except the two bells."""
    folder = _custom_dir()
    os.makedirs(folder, exist_ok=True)
    if name:
        for bell in ("bell-terminal", "bell-window-system"):
            for old in glob.glob(f"{folder}/{bell}.*"):
                os.remove(old)
            os.symlink(f"{ALERTS}/{name}.ogg", f"{folder}/{bell}.ogg")
    with open(folder + "/index.theme", "w") as f:
        f.write(f"[Sound Theme]\nName=Custom\nInherits={parent}\nDirectories=.\n")
    os.utime(os.path.dirname(folder))       # libcanberra looks again when this folder is newer than what it remembers


def set_alert(name):
    """name: one of ALERT_NAMES, or "" for the sound of the scheme. Gives what went wrong, or ""."""
    s, parent = G(SOUND), scheme()
    if not name:
        s.set("theme-name", parent)
        return ""
    if system.DRY:
        system.log.append(["alert sound", name])
    else:
        try:
            _write_theme(name, parent)
        except OSError as e:
            return str(e)
    s.set("theme-name", "freedesktop")          # programs read the theme again only when the name changes
    s.set("theme-name", CUSTOM)
    s.set("event-sounds", True)
    return ""


def set_scheme(name):
    s = G(SOUND)
    if s.get("theme-name") != CUSTOM:
        s.set("theme-name", name)
    elif system.DRY:
        system.log.append(["sound scheme", name])
    else:
        try:
            _write_theme("", name)
        except OSError:
            return
        s.set("theme-name", name)
        s.set("theme-name", CUSTOM)


# --------------------------------------------------------------------- how loud it is
class Meter(QWidget):
    """A bar that follows a microphone while it is listening."""

    def __init__(self):
        super().__init__()
        self.level, self.proc, self.node, self.rest = 0.0, None, None, b""
        self.setMinimumWidth(140)
        self.setMaximumWidth(280)
        self.setFixedHeight(20)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setAccessibleName("Input level")
        T.changed.connect(self.update)

    def sizeHint(self):
        return QSize(240, 20)

    def listen(self, node):
        """node: the name of an input, or None to stop."""
        if node == self.node:
            return
        self.stop()
        self.node = node
        if not node or system.DRY or "pw-record" in system.fakes or not system.has("pw-record"):
            return
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(lambda: self.feed(bytes(self.proc.readAllStandardOutput())) if self.proc else None)
        # "-" gives the bare samples; nothing is written to disk.
        self.proc.start("pw-record", ["--target", node, "--format=s16", "--rate=8000", "--channels=1", "--latency=80ms", "-"])

    def stop(self):
        self.node, self.rest = None, b""
        if self.proc:
            p, self.proc = self.proc, None
            p.kill()
            p.waitForFinished(300)
            p.deleteLater()
        self.level = 0.0
        self.update()

    def feed(self, data):
        data = self.rest + data
        cut = len(data) // 2 * 2
        data, self.rest = data[:cut], data[cut:]
        if not data:
            return
        samples = array.array("h", data)
        peak = max(max(samples), -min(samples)) / 32768
        now = max(0.0, 1 + 20 * math.log10(peak) / 60) if peak > 0 else 0.0        # 60 dB from empty to full
        self.level = max(now, self.level * .8)          # falls slowly enough to be seen
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        y = (self.height() - 6) / 2
        rounded(p, QRectF(0, y, self.width(), 6), 3, T.bar_track)
        if self.level > .01:
            rounded(p, QRectF(0, y, max(6, self.width() * min(1, self.level)), 6), 3, T.accent)
