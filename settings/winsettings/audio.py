"""Sound devices and playing programs, from PipeWire (pw-dump) and changed with WirePlumber (wpctl)."""
import json

from PyQt5.QtCore import QObject, QProcess, QTimer, pyqtSignal

from . import system


SYSTEM_SOUNDS = "restore.stream.Output/Audio.media.role:Notification"      # where the volume of alerts is kept
MONO = "node.features.audio.mono"                                            # a setting of WirePlumber 0.5
SIDES = {"FL": "Left", "FR": "Right", "FC": "Center", "LFE": "Subwoofer", "RL": "Rear left", "RR": "Rear right", "SL": "Side left", "SR": "Side right", "MONO": "Mono"}


def shown_volume(linear):
    """PipeWire counts amplitude; sliders are cubic, as everywhere on Linux."""
    return max(0.0, linear) ** (1 / 3) * 100


def linear_volume(percent):
    return round((percent / 100) ** 3, 6)


class Card:
    """A sound card, with what it can be set up as."""

    def __init__(self, id_, props, params):
        self.id, self.p, self.params = id_, props, params
        self.name = props.get("device.name", "")
        self.title = props.get("device.description") or props.get("device.nick") or self.name
        self.profiles = sorted(params.get("EnumProfile") or [], key=lambda p: (p.get("name") == "off", -p.get("priority", 0)))
        self.profile = ((params.get("Profile") or [{}])[0]).get("index")

    @property
    def off(self):
        return next((p for p in self.profiles if p.get("name") == "off"), None)

    @property
    def is_off(self):
        return bool(self.off) and self.profile == self.off.get("index")

    def choices(self):
        """(index, text) of the profiles that can be chosen now."""
        return [(p["index"], p.get("description") or p.get("name", "")) for p in self.profiles if p.get("available") != "no" or p.get("index") == self.profile]

    @property
    def connection(self):
        bus = self.p.get("device.bus", "")
        if self.p.get("device.api") == "bluez5":
            return "Bluetooth"
        return {"usb": "USB", "pci": "Built in (PCI)", "bluetooth": "Bluetooth", "firewire": "FireWire"}.get(bus, "")


class Node:
    def __init__(self, id_, props, params):
        self.id, self.p = id_, props
        self.name = props.get("node.name", "")
        self.kind = props.get("media.class", "")
        now = (params.get("Props") or [{}])[0]
        self.levels = [shown_volume(v) for v in now.get("channelVolumes") or [1.0]]        # one for each channel
        self.volume = round(max(self.levels))
        self.map = now.get("channelMap") or []
        self.mute = bool(now.get("mute"))
        self.routes = []
        self.card, self.profile_device = None, props.get("card.profile.device")
        self.ports, self.port = [], None          # the sockets or speakers of the card that this node can use
        self.serial = props.get("object.serial", id_)
        self.params = params

    @property
    def channels(self):
        """(name, percent) for each channel."""
        names = [SIDES.get(c, c) for c in self.map] if len(self.map) == len(self.levels) else []
        if not names:
            names = ["Left", "Right"] if len(self.levels) == 2 else [f"Channel {i + 1}" for i in range(len(self.levels))]
        return list(zip(names, (round(v) for v in self.levels)))

    @property
    def balanced(self):
        return max(self.levels) - min(self.levels) < 1

    @property
    def format(self):
        """What the device is running at, or else what it starts with."""
        now = next((f for f in self.params.get("Format") or [] if f.get("format")), None) or next((f for f in self.params.get("EnumFormat") or [] if f.get("format")), None)
        if not now:
            return ""
        def one(v):
            return v.get("default") if isinstance(v, dict) else v
        sample, rate, channels = str(one(now.get("format")) or ""), one(now.get("rate")), one(now.get("channels"))
        bits = next((b for b in ("8", "16", "24", "32", "64") if sample[1:].startswith(b)), "")
        kind = f"{bits} bit" + (" floating point" if sample.startswith("F") else "") if bits else sample
        parts = [f"{channels} channel" + ("s" if channels != 1 else "") if channels else "", kind, f"{rate} Hz" if rate else ""]
        return ", ".join(x for x in parts if x)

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
    """(outputs, inputs, playing, default output name, default input name) from pw-dump's JSON, or what was read from it."""
    objects = json.loads(text) if isinstance(text, str) else text
    devices, defaults, out = {}, {}, {"Audio/Sink": [], "Audio/Source": [], "Stream/Output/Audio": []}
    cards = {}
    for o in objects:
        if o.get("type") == "PipeWire:Interface:Device":
            info = o.get("info") or {}
            devices[o["id"]] = info.get("params", {})
            cards[o["id"]] = Card(o["id"], info.get("props") or {}, devices[o["id"]])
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
        n.card = cards.get(props.get("device.id"))
        params = devices.get(props.get("device.id"), {})
        mine = [r for r in params.get("EnumRoute", []) if r.get("direction") == way and profile_device in r.get("devices", [])]
        if n.kind != "Stream/Output/Audio" and mine and all(r.get("available") == "no" for r in mine):
            continue            # nothing is plugged in there
        current = [r for r in params.get("Route", []) if r.get("direction") == way and r.get("device") == profile_device]
        n.routes = [r["description"] for r in current if r.get("description")]
        if n.kind != "Stream/Output/Audio":
            n.port = current[0].get("index") if current else None
            n.ports = [(r["index"], r.get("description") or r.get("name", "")) for r in mine if "index" in r and (r.get("available") != "no" or r["index"] == n.port)]
        out[n.kind].append(n)
    return out["Audio/Sink"], out["Audio/Source"], out["Stream/Output/Audio"], defaults.get("default.audio.sink"), defaults.get("default.audio.source")


def read_rest(objects):
    """What is not a node: the sound cards, where each program was sent, the volume of alerts and the mono setting (None where there is none)."""
    cards, targets, alerts, mono = [], {}, None, None
    for o in objects:
        if o.get("type") == "PipeWire:Interface:Device":
            info = o.get("info") or {}
            if (info.get("props") or {}).get("media.class") == "Audio/Device":
                cards.append(Card(o["id"], info["props"], info.get("params") or {}))
        elif o.get("type") == "PipeWire:Interface:Metadata":
            name = (o.get("props") or {}).get("metadata.name")
            entries = o.get("metadata") or []
            if name == "default":
                for m in entries:
                    if m.get("key") == "target.object" and str(m.get("value")) != "-1":
                        targets[m.get("subject")] = str(m.get("value"))
            elif name == "route-settings":
                value = next((m.get("value") for m in entries if m.get("key") == SYSTEM_SOUNDS), None)
                alerts = value if isinstance(value, dict) else {}
            elif name == "sm-settings":
                value = next((m.get("value") for m in entries if m.get("key") == MONO), None)
                if value is not None:
                    mono = str(value).casefold() == "true"
    return cards, targets, alerts, mono


class Audio(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.outputs, self.inputs, self.playing, self.output, self.input = [], [], [], None, None
        self.cards, self.targets, self.alerts, self.mono = [], {}, None, None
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
                    objects = json.loads(text)
                    self.outputs, self.inputs, self.playing, out, in_ = understand(objects)
                    self.cards, self.targets, self.alerts, self.mono = read_rest(objects)
                    self.output = next((n for n in self.outputs if n.name == out), self.outputs[0] if self.outputs else None)
                    self.input = next((n for n in self.inputs if n.name == in_), self.inputs[0] if self.inputs else None)
                except (ValueError, KeyError, TypeError) as e:
                    self.error = str(e)
            elif self.quiet.isActive():
                self.later.start(600)
            self.changed.emit()
        system.run(["pw-dump", "-N"], got)

    # -- finding
    def node(self, name):
        return next((n for n in self.outputs + self.inputs if n.name == name), None)

    def card(self, name):
        return next((c for c in self.cards if c.name == name), None)

    # -- changes
    def _soon(self, *_):
        self.later.start()

    def set_volume(self, node, percent):
        """All channels together; a balance between them stays."""
        even, top = node.balanced, max(node.levels)
        node.levels = [percent if even or not top else v / top * percent for v in node.levels]
        node.volume = percent
        self._queue(node.id, ("all", percent) if even else ("each", node, list(node.levels)))

    def set_channel(self, node, index, percent):
        node.levels[index] = percent
        node.volume = round(max(node.levels))
        self._queue(node.id, ("each", node, list(node.levels)))

    def _queue(self, key, what):
        self.quiet.start()
        self.pending[key] = what
        if not self.send.isActive():
            self.send.start()

    def _send(self):
        todo, self.pending = self.pending, {}
        for id_, what in todo.items():
            if what[0] == "all":
                system.run(["wpctl", "set-volume", id_, f"{what[1] / 100:.2f}"], self._soon, write=True)
                continue
            _, node, levels = what
            volumes = [linear_volume(v) for v in levels]
            # A device of a card keeps its volume with the port in use, everything else with the node itself.
            if node.card and node.port is not None and node.profile_device is not None:
                value = {"index": node.port, "device": node.profile_device, "props": {"channelVolumes": volumes}, "save": True}
                system.run(["pw-cli", "set-param", node.card.id, "Route", json.dumps(value)], self._soon, write=True)
            else:
                system.run(["pw-cli", "set-param", node.id, "Props", json.dumps({"channelVolumes": volumes})], self._soon, write=True)

    def set_mute(self, node, on):
        node.mute = on
        system.run(["wpctl", "set-mute", node.id, "1" if on else "0"], self._soon, write=True)
        self.changed.emit()

    def set_default(self, node):
        system.run(["wpctl", "set-default", node.id], self._soon, write=True)

    def set_profile(self, card, index, done=None):
        def over(_, error):
            self.later.start()
            done and done(error)
        system.run(["wpctl", "set-profile", card.id, index], over, write=True)

    def set_port(self, node, index):
        node.port = index
        value = {"index": index, "device": node.profile_device, "save": True}
        system.run(["pw-cli", "set-param", node.card.id, "Route", json.dumps(value)], self._soon, write=True)

    def set_target(self, stream, sink):
        """Where one program plays. sink: None for wherever the default is."""
        if sink is None:
            self.targets.pop(stream.id, None)
        else:
            self.targets[stream.id] = str(sink.serial)
        system.run(["pw-metadata", stream.id, "target.object", "-1" if sink is None else sink.serial, "Spa:Id"], self._soon, write=True)

    def target_of(self, stream):
        """The output a program was sent to, or None."""
        want = self.targets.get(stream.id)
        return next((n for n in self.outputs if want in (str(n.serial), n.name)), None)

    @property
    def alert_volume(self):
        levels = (self.alerts or {}).get("channelVolumes")
        return round(shown_volume(max(levels))) if levels else round(shown_volume((self.alerts or {}).get("volume", 1.0)))

    def set_alert_volume(self, percent):
        v = linear_volume(percent)
        old = self.alerts or {}
        channels = old.get("channelMap") or ["FL", "FR"]
        self.alerts = {"volume": 1.0, "mute": False, **old, "channelVolumes": [v] * len(channels), "channelMap": channels}
        self.quiet.start()
        system.run(["pw-metadata", "-n", "route-settings", "0", SYSTEM_SOUNDS, json.dumps(self.alerts), "Spa:String:JSON"], self._soon, write=True)

    def set_mono(self, on):
        self.mono = on
        system.run(["wpctl", "settings", "--save", MONO, "true" if on else "false"], self._soon, write=True)


A = Audio()
