"""Sound devices and playing programs, from PipeWire (pw-dump) and changed with WirePlumber (wpctl)."""
import json

from PyQt5.QtCore import QObject, QProcess, QTimer, pyqtSignal

from . import system


class Node:
    def __init__(self, id_, props, params):
        self.id, self.p = id_, props
        self.name = props.get("node.name", "")
        self.kind = props.get("media.class", "")
        now = (params.get("Props") or [{}])[0]
        levels = now.get("channelVolumes") or [1.0]
        self.volume = round(max(levels) ** (1 / 3) * 100)
        self.mute = bool(now.get("mute"))
        self.routes = []

    @property
    def title(self):
        port = next((r for r in self.routes), None)
        long = self.p.get("node.description") or self.p.get("node.nick") or self.name
        short = port or self.p.get("node.nick")
        return short if short and short != "ALSA" else long

    @property
    def device(self):
        long = self.p.get("node.description", "")
        return long if long != self.title else ""

    @property
    def icon(self):
        text = f"{self.p.get('device.icon-name', '')} {self.title} {self.p.get('api.alsa.path', '')} {self.name}".casefold()
        if "Source" in self.kind:
            return "headphones" if "headset" in text or "bluez" in text else "mic"
        return "display" if "hdmi" in text or "displayport" in text else "headphones" if "headphone" in text or "headset" in text or "bluez" in text else "sound"

    @property
    def app(self):
        return self.p.get("application.name") or self.p.get("node.description") or self.name


def understand(text):
    """(outputs, inputs, playing, default output name, default input name) from pw-dump's JSON."""
    objects = json.loads(text)
    devices, defaults, out = {}, {}, {"Audio/Sink": [], "Audio/Source": [], "Stream/Output/Audio": []}
    for o in objects:
        if o.get("type") == "PipeWire:Interface:Device":
            devices[o["id"]] = (o.get("info") or {}).get("params", {})
        elif o.get("type") == "PipeWire:Interface:Metadata" and (o.get("props") or {}).get("metadata.name") == "default":
            for m in o.get("metadata", []):
                v = m.get("value")
                if isinstance(v, dict) and "name" in v:
                    defaults[m["key"]] = v["name"]
    for o in objects:
        info = o.get("info") or {}
        props = info.get("props") or {}
        if o.get("type") != "PipeWire:Interface:Node" or props.get("media.class") not in out:
            continue
        n = Node(o["id"], props, info.get("params") or {})
        way = "Output" if n.kind == "Audio/Sink" else "Input"
        profile_device = props.get("card.profile.device")
        params = devices.get(props.get("device.id"), {})
        mine = [r for r in params.get("EnumRoute", []) if r.get("direction") == way and profile_device in r.get("devices", [])]
        if n.kind != "Stream/Output/Audio" and mine and all(r.get("available") == "no" for r in mine):
            continue            # nothing is plugged in there
        now = [r.get("description") for r in params.get("Route", []) if r.get("direction") == way and r.get("device") == profile_device]
        n.routes = [x for x in now if x]
        out[n.kind].append(n)
    return out["Audio/Sink"], out["Audio/Source"], out["Stream/Output/Audio"], defaults.get("default.audio.sink"), defaults.get("default.audio.source")


class Audio(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.outputs, self.inputs, self.playing, self.output, self.input = [], [], [], None, None
        self.ready, self.users, self.error, self.proc = False, 0, "", None
        self.later = QTimer(self, singleShot=True, interval=150, timeout=self.read)
        self.quiet = QTimer(self, singleShot=True, interval=500)       # while the user drags, old values must not come back
        self.pending = {}
        self.send = QTimer(self, singleShot=True, interval=30, timeout=self._send)

    def open(self):
        self.users += 1
        self.read()
        if self.users == 1 and system.has("pw-dump") and "pw-dump" not in system.fakes:
            self.proc = QProcess(self)
            self.proc.setProcessChannelMode(QProcess.MergedChannels)
            self.proc.readyRead.connect(lambda: (self.proc.readAll(), self.later.start()))
            self.proc.start("pw-dump", ["-m", "-N"])

    def close(self):
        self.users = max(0, self.users - 1)
        if not self.users and self.proc:
            p, self.proc = self.proc, None
            p.readyRead.disconnect()
            p.kill()
            p.waitForFinished(300)
            p.deleteLater()

    def read(self):
        def got(text, error):
            self.ready, self.error = True, str(error or "")
            if text and not self.quiet.isActive():
                try:
                    self.outputs, self.inputs, self.playing, out, in_ = understand(text)
                    self.output = next((n for n in self.outputs if n.name == out), self.outputs[0] if self.outputs else None)
                    self.input = next((n for n in self.inputs if n.name == in_), self.inputs[0] if self.inputs else None)
                except (ValueError, KeyError, TypeError) as e:
                    self.error = str(e)
            elif self.quiet.isActive():
                self.later.start(600)
            self.changed.emit()
        system.run(["pw-dump", "-N"], got)

    # -- changes
    def set_volume(self, node, percent):
        node.volume = percent
        self.quiet.start()
        self.pending[node.id] = percent
        if not self.send.isActive():
            self.send.start()

    def _send(self):
        todo, self.pending = self.pending, {}
        for id_, percent in todo.items():
            system.run(["wpctl", "set-volume", id_, f"{percent / 100:.2f}"], lambda *_: self.later.start(), write=True)

    def set_mute(self, node, on):
        node.mute = on
        system.run(["wpctl", "set-mute", node.id, "1" if on else "0"], lambda *_: self.later.start(), write=True)
        self.changed.emit()

    def set_default(self, node):
        system.run(["wpctl", "set-default", node.id], lambda *_: self.later.start(), write=True)


A = Audio()
