"""Bluetooth through BlueZ, with an agent that confirms numbers and asks for codes while pairing."""
import glob
import os

from gi.repository import Gio, GLib
from PyQt5.QtCore import QObject, pyqtSignal

from . import machine, system

BLUEZ, ADAPTER, DEVICE, BATTERY = "org.bluez", "org.bluez.Adapter1", "org.bluez.Device1", "org.bluez.Battery1"
AGENT = "/org/win11settings/agent"
XML = """<node><interface name="org.bluez.Agent1">
<method name="Release"/><method name="Cancel"/>
<method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
<method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
<method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
<method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
<method name="RequestAuthorization"><arg type="o" direction="in"/></method>
<method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
ICONS = {"audio-headset": "headphones", "audio-headphones": "headphones", "audio-card": "sound", "phone": "phone", "computer": "laptop", "input-keyboard": "keyboard",
         "input-mouse": "mouse", "input-gaming": "gamepad", "input-tablet": "touchpad", "printer": "printer", "video-display": "display", "camera-photo": "camera"}
KINDS = {"audio-headset": "Headset", "audio-headphones": "Headphones", "audio-card": "Speaker or other audio device", "phone": "Phone", "computer": "Computer",
         "input-keyboard": "Keyboard", "input-mouse": "Mouse", "input-gaming": "Game controller", "input-tablet": "Drawing tablet", "printer": "Printer",
         "video-display": "Display", "camera-photo": "Camera", "camera-video": "Video camera", "multimedia-player": "Media player", "scanner": "Scanner",
         "modem": "Modem", "network-wireless": "Network device"}
OBEX_PUSH = "00001105"          # the service that takes files
RFKILL = "/sys/class/rfkill"


class Device:
    def __init__(self, tree, path, p):
        self.path, self.p = path, p
        self.name = p.get("Alias") or p.get("Name") or p.get("Address", "")
        self.own_name = p.get("Name", "")
        self.named = bool(p.get("Name"))
        self.address = p.get("Address", "")
        self.paired, self.connected = p.get("Paired", False), p.get("Connected", False)
        self.trusted = bool(p.get("Trusted"))
        self.icon = ICONS.get(p.get("Icon", ""), "bluetooth")
        self.kind = KINDS.get(p.get("Icon", ""), "Bluetooth device")
        self.battery = tree.get(path, BATTERY).get("Percentage")

    @property
    def takes_files(self):
        return any(u.startswith(OBEX_PUSH) for u in self.p.get("UUIDs", ())) or self.p.get("Icon") in ("phone", "computer")


def radio_block():
    """"hard" (a switch or key of the PC), "soft" (turned off in software), "" (not blocked) or None (there is no radio at all)."""
    found = None
    for folder in sorted(glob.glob(os.path.join(RFKILL, "*"))):
        if machine.read(folder + "/type") != "bluetooth":
            continue
        if machine.read(folder + "/hard") == "1":
            return "hard"
        found = "soft" if machine.read(folder + "/soft") == "1" else (found or "")
    return found


def can_send():
    return "bluetooth-sendto" in system.fakes or system.has("bluetooth-sendto")


def send_files(d):
    """GNOME's own window: it chooses the files and shows how far they are."""
    return system.start(["bluetooth-sendto", f"--device={d.address}", f"--name={d.name}"])


def receives_files():
    """Whether something here takes files that others send: without it, none arrive."""
    return bool(glob.glob("/usr/libexec/gnome-user-share*") or glob.glob("/usr/lib/gnome-user-share*"))


class Bluetooth(QObject):
    changed = pyqtSignal()
    question = pyqtSignal(str, str, object)      # kind, code, answer(value or None)

    def __init__(self):
        super().__init__()
        self.tree = system.Tree(system.SYSTEM, BLUEZ, "/", self)
        self.tree.changed.connect(self.changed)
        self.reg = None
        self.pairing = None          # the path of the device being paired; nobody else is let in

    def start(self):
        self.tree.start()

    @property
    def path(self):
        return next(iter(sorted(self.tree.all(ADAPTER))), None)

    adapter = property(lambda s: s.tree.get(s.path, ADAPTER) if s.path else {})
    there = property(lambda s: s.path is not None)
    on = property(lambda s: bool(s.adapter.get("Powered")))

    def devices(self):
        out = [Device(self.tree, p, d) for p, d in self.tree.all(DEVICE).items()]
        return sorted(out, key=lambda d: (not d.connected, not d.paired, d.name.casefold()))

    def device(self, path):
        p = self.tree.get(path, DEVICE)
        return Device(self.tree, path, p) if p else None

    def power(self, on, done=lambda v, e: None):
        # Through the desktop's radio switch, so that the state survives a restart; BlueZ alone when that is absent.
        from .net import airplane
        air = airplane()
        managed = air.get("BluetoothHasAirplaneMode")
        if managed:
            air.set("BluetoothAirplaneMode", "b", not on, done if not (on and self.path) else None)
        if self.path and (on or not managed):
            self.tree.put(self.path, ADAPTER, "Powered", "b", on, done)

    def discover(self, on):
        if self.path:
            self.tree.method(self.path, ADAPTER, "StartDiscovery" if on else "StopDiscovery", None, lambda v, e: None)

    def visible(self, on, done=None):
        if self.path and self.on:
            self.tree.put(self.path, ADAPTER, "Discoverable", "b", on, done)

    def rename_adapter(self, name, done):
        self.tree.put(self.path, ADAPTER, "Alias", "s", name, done)

    def set_alias(self, d, name, done):
        """An empty name brings the device's own name back."""
        self.tree.put(d.path, DEVICE, "Alias", "s", name, done)

    def set_trusted(self, d, on, done):
        self.tree.put(d.path, DEVICE, "Trusted", "b", on, done)

    def connect_to(self, d, done):
        self.tree.method(d.path, DEVICE, "Connect", None, lambda v, e: done(e), 60000)

    def disconnect_from(self, d, done):
        self.tree.method(d.path, DEVICE, "Disconnect", None, lambda v, e: done(e))

    def remove(self, d, done):
        self.tree.method(self.path, ADAPTER, "RemoveDevice", GLib.Variant("(o)", (d.path,)), lambda v, e: done(e))

    def pair(self, d, done):
        def paired(v, e):
            self.drop_agent()
            if e and "Already" not in str(e):
                done(e)
                return
            self.tree.put(d.path, DEVICE, "Trusted", "b", True)
            self.connect_to(d, lambda e: done(None))        # some, such as phones, pair without connecting
        self.pairing = d.path
        self.make_agent(lambda: self.tree.method(d.path, DEVICE, "Pair", None, paired, 90000))

    def cancel_pairing(self):
        if self.pairing:
            self.tree.method(self.pairing, DEVICE, "CancelPairing", None, lambda v, e: None)

    # -- the agent
    def make_agent(self, then):
        def ready(con):
            if con is None:
                return then()
            if not self.reg:
                iface = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
                self.reg = con.register_object(AGENT, iface, self._asked, None, None)
            system.call(system.SYSTEM, BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", GLib.Variant("(os)", (AGENT, "KeyboardDisplay")),
                        lambda v, e: system.call(system.SYSTEM, BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent", GLib.Variant("(o)", (AGENT,)),
                                                 lambda v, e: then(), write=True), write=True)
        system.bus(system.SYSTEM, ready)

    def drop_agent(self):
        self.pairing = None
        system.call(system.SYSTEM, BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", GLib.Variant("(o)", (AGENT,)), None, write=True)
        self.question.emit("over", "", None)

    def _asked(self, con, sender, path, iface, method, args, call):
        a = args.unpack()
        if method in ("Release", "Cancel"):
            self.question.emit("over", "", None)
            call.return_value(None)
        elif a and a[0] != self.pairing:
            call.return_dbus_error("org.bluez.Error.Rejected", "Rejected")
        elif method in ("DisplayPinCode", "DisplayPasskey"):
            self.question.emit("show", a[1] if method == "DisplayPinCode" else f"{a[1]:06}", None)
            call.return_value(None)
        elif method in ("RequestPinCode", "RequestPasskey", "RequestConfirmation"):
            kind = {"RequestPinCode": "pin", "RequestPasskey": "number", "RequestConfirmation": "same"}[method]

            def answer(v):
                if v is None or (method == "RequestPasskey" and not (v.isdigit() and int(v) <= 999999)):
                    call.return_dbus_error("org.bluez.Error.Rejected", "Rejected")
                elif method == "RequestPinCode":
                    call.return_value(GLib.Variant("(s)", (v,)))
                elif method == "RequestPasskey":
                    call.return_value(GLib.Variant("(u)", (int(v),)))
                else:
                    call.return_value(None)
            self.question.emit(kind, f"{a[1]:06}" if kind == "same" else "", answer)
        else:
            call.return_value(None)     # the user started this pairing


B = Bluetooth()
