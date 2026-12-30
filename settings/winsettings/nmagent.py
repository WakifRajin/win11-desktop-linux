"""Hears from NetworkManager when a key was wrong, instead of leaving that to the desktop's password window.

Only for networks this window is joining right now. Everything else goes on to the next agent, GNOME Shell.
"""
from gi.repository import Gio, GLib

from . import system

PATH = "/org/freedesktop/NetworkManager/SecretAgent"
NAME = "org.freedesktop.NetworkManager"
XML = """<node><interface name="org.freedesktop.NetworkManager.SecretAgent">
<method name="GetSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
<arg type="u" direction="in"/><arg type="a{sa{sv}}" direction="out"/></method>
<method name="CancelGetSecrets"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="SaveSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/></method>
<method name="DeleteSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/></method>
</interface></node>"""
ASK_AGAIN = 2


class Agent:
    def __init__(self, wanted):
        """wanted(connection path) is true for a network that is being joined here."""
        self.wanted, self.wrong, self.reg = wanted, set(), None

    def start(self):
        def ready(con):
            if con is None or self.reg:
                return
            self.reg = con.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], self._asked, None, None)
            self._sign_up()
            con.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", "/org/freedesktop/DBus", NAME, Gio.DBusSignalFlags.NONE,
                                 lambda c, s, p, i, n, a: a.unpack()[2] and self._sign_up())
        if not system.DRY:
            system.bus(system.SYSTEM, ready)

    def _sign_up(self):
        system.call(system.SYSTEM, NAME, "/org/freedesktop/NetworkManager/AgentManager", NAME + ".AgentManager", "Register",
                    GLib.Variant("(s)", ("io.github.win11desktop.settings",)), None, write=True)

    def _asked(self, con, sender, path, iface, method, args, call):
        error = NAME + ".SecretAgent."
        if method == "GetSecrets":
            _, connection, _, _, flags = args.unpack()
            if self.wanted(connection) and flags & ASK_AGAIN:
                self.wrong.add(connection)
                call.return_dbus_error(error + "UserCanceled", "The key was wrong.")
            else:
                call.return_dbus_error(error + "NoSecrets", "Not known here.")
        elif method == "CancelGetSecrets":
            call.return_value(None)
        else:
            call.return_dbus_error(error + "Failed", "Nothing is kept here.")      # so that the next agent is asked to keep it
