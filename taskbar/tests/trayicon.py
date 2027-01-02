"""A program with a tray icon and a menu, for the test shell: trayicon.py [ID [HOW MANY ENTRIES]]"""
import os
import sys
from gi.repository import Gio, GLib

ITEM = """<node><interface name="org.kde.StatusNotifierItem">
<property name="Id" type="s" access="read"/><property name="Title" type="s" access="read"/>
<property name="Category" type="s" access="read"/><property name="Status" type="s" access="read"/>
<property name="IconName" type="s" access="read"/><property name="Menu" type="o" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/>
<signal name="NewIcon"/></interface></node>"""
MENU = """<node><interface name="com.canonical.dbusmenu">
<property name="Version" type="u" access="read"/><property name="Status" type="s" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
 <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
 <arg type="a(ia{sv})" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
</interface></node>"""
S = lambda text: GLib.Variant("s", text)
ITEM_VALUES = {"Id": S(sys.argv[1] if len(sys.argv) > 1 else "win11-test-app"), "Title": S("Test app"), "Category": S("ApplicationStatus"), "Status": S("Active"),
               "IconName": S("mail-unread-symbolic"), "Menu": GLib.Variant("o", "/Menu"), "ItemIsMenu": GLib.Variant("b", True)}
MENU_VALUES = {"Version": GLib.Variant("u", 3), "Status": S("normal")}
ENTRY = {"label": S("Quit the test app"), "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)}
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 1
ENTRIES = {n: {**ENTRY, "label": S(f"Entry {n}")} for n in range(2, COUNT + 1)} | {1: ENTRY}       # Quit comes last
loop = GLib.MainLoop()


def on_menu_call(_bus, _sender, _path, _iface, method, args, call):
    if method == "GetLayout":
        children = [GLib.Variant("(ia{sv}av)", (n, entry, [])) for n, entry in ENTRIES.items()]
        call.return_value(GLib.Variant("(u(ia{sv}av))", (1, (0, {"children-display": S("submenu")}, children))))
    elif method == "GetGroupProperties":
        call.return_value(GLib.Variant("(a(ia{sv}))", ([*ENTRIES.items()],)))
    elif method == "AboutToShow":
        call.return_value(GLib.Variant("(b)", (False,)))
    else:
        call.return_value(None)
        if args[0] == 1 and args[1] == "clicked":
            loop.quit()


bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.register_object("/StatusNotifierItem", Gio.DBusNodeInfo.new_for_xml(ITEM).interfaces[0], None,
                    lambda *a: ITEM_VALUES[a[4]], None)
bus.register_object("/Menu", Gio.DBusNodeInfo.new_for_xml(MENU).interfaces[0], on_menu_call, lambda *a: MENU_VALUES[a[4]], None)
name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
Gio.bus_own_name_on_connection(bus, name, 0, None, None)
bus.call_sync("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher",
              "RegisterStatusNotifierItem", GLib.Variant("(s)", (name,)), None, 0, 5000)
GLib.timeout_add_seconds(60, loop.quit)
loop.run()
