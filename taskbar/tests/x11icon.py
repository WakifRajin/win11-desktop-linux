"""An app with a tray icon the old way, an X11 window. With a number: gone and back every so many milliseconds."""
import os
import sys

import gi
os.environ["GDK_BACKEND"] = "x11"        # in a Wayland session too
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

icon = Gtk.StatusIcon.new_from_icon_name("mail-unread-symbolic")
if len(sys.argv) > 1:
    GLib.timeout_add(int(sys.argv[1]), lambda: icon.set_visible(not icon.get_visible()) or True)
GLib.timeout_add_seconds(100, Gtk.main_quit)
Gtk.main()
