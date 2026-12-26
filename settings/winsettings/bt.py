"""Bluetooth through BlueZ, with an agent that confirms numbers and asks for codes while pairing."""
from gi.repository import Gio, GLib
from PyQt5.QtCore import QObject, pyqtSignal

from . import system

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


class Device:
    def __init__(self, tree, path, p):
        self.path, self.p = path, p
        self.name = p.get("Alias") or p.get("Name") or p.get("Address", "")
        self.named = bool(p.get("Name"))
        self.paired, self.connected = p.get("Paired", False), p.get("Connected", False)
        self.icon = ICONS.get(p.get("Icon", ""), "bluetooth")
        self.battery = tree.get(path, BATTERY).get("Percentage")


class Bluetooth(QObject):
    changed = pyqtSignal()
    question = pyqtSignal(str, str, object)      # kind, code, answer(value or None)

    def __init__(self):
        super().__init__()
        self.tree = system.Tree(system.SYSTEM, BLUEZ, "/", self)
        self.tree.changed.connect(self.changed)
        self.reg = None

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

    def power(self, on, done=lambda v, e: None):
        # Through the desktop's radio switch, so that the state survives a restart; BlueZ alone when that is absent.
        from .net import airplane
        air = airplane()
        if air.get("BluetoothHasAirplaneMode"):
            air.set("BluetoothAirplaneMode", "b", not on)
        if on or not air.get("BluetoothHasAirplaneMode"):
            self.tree.put(self.path, ADAPTER, "Powered", "b", on, done)

    def discover(self, on):
        if self.path:
            self.tree.method(self.path, ADAPTER, "StartDiscovery" if on else "StopDiscovery", None, lambda v, e: None)

    def visible(self, on):
        if self.path and self.on:
            self.tree.put(self.path, ADAPTER, "Discoverable", "b", on)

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
        self.make_agent(lambda: self.tree.method(d.path, DEVICE, "Pair", None, paired, 90000))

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
        system.call(system.SYSTEM, BLUEZ, "/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent", GLib.Variant("(o)", (AGENT,)), None, write=True)
        self.question.emit("over", "", None)

    def _asked(self, con, sender, path, iface, method, args, call):
        a = args.unpack()
        if method in ("Release", "Cancel"):
            self.question.emit("over", "", None)
            call.return_value(None)
        elif method in ("DisplayPinCode", "DisplayPasskey"):
            self.question.emit("show", a[1] if method == "DisplayPinCode" else f"{a[1]:06}", None)
            call.return_value(None)
        elif method in ("RequestPinCode", "RequestPasskey", "RequestConfirmation"):
            kind = {"RequestPinCode": "pin", "RequestPasskey": "pin", "RequestConfirmation": "same"}[method]

            def answer(v):
                if v is None:
                    call.return_dbus_error("org.bluez.Error.Rejected", "Rejected")
                elif method == "RequestPinCode":
                    call.return_value(GLib.Variant("(s)", (v,)))
                elif method == "RequestPasskey":
                    call.return_value(GLib.Variant("(u)", (int(v) if v.isdigit() else 0,)))
                else:
                    call.return_value(None)
            self.question.emit(kind, f"{a[1]:06}" if kind == "same" else "", answer)
        else:
            call.return_value(None)     # the user started this pairing


B = Bluetooth()
