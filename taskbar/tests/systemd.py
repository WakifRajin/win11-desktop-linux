"""Answers GNOME Shell in the test session where systemd would: it asks for the helpers of X11
programs to be started and waits for that before it lets such a program in. Starts nothing."""
from gi.repository import Gio, GLib

NODE = Gio.DBusNodeInfo.new_for_xml("""<node><interface name="org.freedesktop.systemd1.Manager">
<method name="StartUnit"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="o" direction="out"/></method>
<method name="StopUnit"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="o" direction="out"/></method>
<method name="Subscribe"/>
<signal name="JobRemoved"><arg type="u"/><arg type="o"/><arg type="s"/><arg type="s"/></signal>
</interface></node>""")
PATH, NAME = "/org/freedesktop/systemd1", "org.freedesktop.systemd1"
jobs = 0


def call(bus, _sender, _path, interface, method, args, reply):
    global jobs
    if method == "Subscribe":
        return reply.return_value(None)
    jobs += 1
    number, job, unit = jobs, f"{PATH}/job/{jobs}", args.unpack()[0]
    reply.return_value(GLib.Variant("(o)", (job,)))
    GLib.timeout_add(100, lambda: bus.emit_signal(None, PATH, interface, "JobRemoved", GLib.Variant("(uoss)", (number, job, unit, "done"))) and False)


connection = Gio.bus_get_sync(Gio.BusType.SESSION)
connection.register_object(PATH, NODE.interfaces[0], call, None, None)
Gio.bus_own_name_on_connection(connection, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
GLib.MainLoop().run()
