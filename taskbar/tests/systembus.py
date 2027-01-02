"""What GNOME Shell asks for on the system bus, for a container that has no services: a login manager, without which there
is no lock screen, and a battery. Only on the private bus of the test."""
from gi.repository import Gio, GLib

NODES = Gio.DBusNodeInfo.new_for_xml("""<node>
<interface name="org.gnome.DisplayManager.Manager"><property name="Version" type="s" access="read"/></interface>
<interface name="org.freedesktop.UPower">
<method name="EnumerateDevices"><arg type="ao" direction="out"/></method>
<method name="GetDisplayDevice"><arg type="o" direction="out"/></method>
<method name="GetCriticalAction"><arg type="s" direction="out"/></method>
<property name="DaemonVersion" type="s" access="read"/><property name="OnBattery" type="b" access="read"/>
<property name="LidIsPresent" type="b" access="read"/><property name="LidIsClosed" type="b" access="read"/></interface>
<interface name="org.freedesktop.UPower.Device">
<property name="Type" type="u" access="read"/><property name="State" type="u" access="read"/><property name="Percentage" type="d" access="read"/>
<property name="TimeToEmpty" type="x" access="read"/><property name="TimeToFull" type="x" access="read"/><property name="IsPresent" type="b" access="read"/>
<property name="IconName" type="s" access="read"/><property name="PowerSupply" type="b" access="read"/><property name="WarningLevel" type="u" access="read"/>
<property name="BatteryLevel" type="u" access="read"/><property name="ChargeThresholdSupported" type="b" access="read"/><property name="ChargeThresholdEnabled" type="b" access="read"/></interface>
</node>""")
BATTERY = "/org/freedesktop/UPower/devices/DisplayDevice"
VALUES = {"Version": ("s", "46.0"), "DaemonVersion": ("s", "1.90"), "OnBattery": ("b", True), "LidIsPresent": ("b", False), "LidIsClosed": ("b", False),
          "Type": ("u", 2), "State": ("u", 2), "Percentage": ("d", 76.0), "TimeToEmpty": ("x", 9000), "TimeToFull": ("x", 0), "IsPresent": ("b", True),
          "IconName": ("s", "battery-level-80-symbolic"), "PowerSupply": ("b", True), "WarningLevel": ("u", 1), "BatteryLevel": ("u", 1),
          "ChargeThresholdSupported": ("b", False), "ChargeThresholdEnabled": ("b", False)}


def call(_bus, _sender, _path, _interface, method, _args, reply):
    reply.return_value({"EnumerateDevices": GLib.Variant("(ao)", ([],)), "GetDisplayDevice": GLib.Variant("(o)", (BATTERY,)),
                        "GetCriticalAction": GLib.Variant("(s)", ("PowerOff",))}[method])


def read(_bus, _sender, _path, _interface, name):
    return GLib.Variant(*VALUES[name])


bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
manager, upower, device = NODES.interfaces
bus.register_object("/org/gnome/DisplayManager/Manager", manager, call, read, None)
bus.register_object("/org/freedesktop/UPower", upower, call, read, None)
bus.register_object(BATTERY, device, call, read, None)
for name in ("org.gnome.DisplayManager", "org.freedesktop.UPower"):
    Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
GLib.MainLoop().run()
