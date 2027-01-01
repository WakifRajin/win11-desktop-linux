"""The additional clocks of the calendar by the clock: those of GNOME's Clocks, which the shell and our taskbar show there."""
import gi
from gi.repository import Gio, GLib

from .system import G, taskbar, taskbar_on

CLOCKS, SHELL = "org.gnome.clocks", "org.gnome.shell.world-clocks"


def weather():
    try:
        gi.require_version("GWeather", "4.0")
        from gi.repository import GWeather
        return GWeather
    except (ValueError, ImportError):
        return None


def available():
    """Our taskbar shows them by itself; GNOME's calendar only where the Clocks app is installed."""
    try:
        there = ours() or Gio.DesktopAppInfo.new("org.gnome.clocks.desktop") is not None
    except TypeError:
        there = False
    return there and weather() is not None and G(SHELL).has("locations")


def ours():
    """Whether our taskbar is there with its switch for them."""
    return taskbar_on() and taskbar().has("calendar-clocks")


def saved():
    """The serialized places."""
    clocks, shell = G(CLOCKS), G(SHELL)
    if clocks.has("world-clocks"):
        value = clocks.s.get_value("world-clocks")
        found = [value.get_child_value(i).lookup_value("location", None) for i in range(value.n_children())]
        if any(found):
            return [x for x in found if x]
    value = shell.s.get_value("locations")
    return [value.get_child_value(i).get_variant() for i in range(value.n_children())]


def name_of(place):
    found = weather().Location.get_world().deserialize(place)
    if not found:
        return "Unknown place", ""
    return found.get_name(), found.get_timezone_str() or ""


def save(places):
    clocks, shell = G(CLOCKS), G(SHELL)
    if clocks.has("world-clocks"):
        clocks.s.set_value("world-clocks", GLib.Variant("aa{sv}", [{"location": p} for p in places]))
    shell.s.set_value("locations", GLib.Variant("av", places))


def cities():
    """[(serialized place, city, "country")] of the whole world."""
    w = weather()
    out = []

    def walk(at, country):
        child = at.next_child(None)
        while child:
            if child.get_level() == w.LocationLevel.CITY:
                # Without the zone's name: a search for Tokyo must not find every town of Japan.
                if child.get_timezone_str():
                    out.append((child.serialize(), child.get_name(), country))
            else:
                walk(child, child.get_name() if child.get_level() == w.LocationLevel.COUNTRY else country)
            child = at.next_child(child)
    walk(w.Location.get_world(), "")
    return sorted(out, key=lambda x: x[1].casefold())
