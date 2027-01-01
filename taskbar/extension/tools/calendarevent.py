"""Adds an event to the user's default calendar, or takes the one just added out again. For the calendar of the taskbar.

A program of its own, so that a slow calendar never holds up the desktop. One request as JSON on standard input, so that
what is in it does not show in the list of processes, and one answer as JSON on standard output:

    {"do": "look"}                                                         {"calendar": its name}
    {"do": "add", "title", "start", "end", "all_day"}                      {"calendar", "source", "uid"}
    {"do": "remove", "source", "uid"}                                      {}

Times are those on the wall here: "2027-01-31T09:00". An event for all day ends on the day after its last one.
What goes wrong: {"error": "missing", "hidden", "readonly" or "failed", "calendar" or "text"}
"""
import json
import signal
import sys
from datetime import datetime

CONNECT, GIVE_UP = 10, 25           # seconds


class Problem(Exception):
    def __init__(self, kind, **more):
        super().__init__(kind)
        self.answer = {"error": kind, **more}


def load():
    """The libraries of Evolution Data Server, which not every computer has."""
    global ECal, EDataServer, GLib, ICalGLib
    try:
        import gi
        gi.require_version("ECal", "2.0")
        gi.require_version("EDataServer", "1.2")
        gi.require_version("ICalGLib", "3.0")
        from gi.repository import ECal, EDataServer, GLib, ICalGLib
    except (ImportError, ValueError) as e:
        raise Problem("missing", text=str(e)) from e


def registry():
    try:
        return EDataServer.SourceRegistry.new_sync(None)
    except GLib.Error as e:
        # The libraries without the service.
        gone = "ServiceUnknown" in e.message or "NameHasNoOwner" in e.message
        raise Problem("missing" if gone else "failed", text=e.message) from e


def default():
    known = registry()
    source = known.ref_default_calendar()
    if not source:
        raise Problem("missing", text="There is no calendar")
    shown = source.get_extension(EDataServer.SOURCE_EXTENSION_CALENDAR).get_selected()
    if not shown or not known.check_enabled(source):       # the event would never be seen
        raise Problem("hidden", calendar=source.get_display_name())
    client = ECal.Client.connect_sync(source, ECal.ClientSourceType.EVENTS, CONNECT, None)
    if client.is_readonly():
        raise Problem("readonly", calendar=source.get_display_name())
    return source, client


def moment(text, all_day, zone):
    at, time = datetime.fromisoformat(text), ICalGLib.Time.new_null_time()
    time.set_date(at.year, at.month, at.day)
    time.set_is_date(all_day)
    if not all_day:
        time.set_time(at.hour, at.minute, 0)
        time.set_timezone(zone)
    return time


def add(title, start, end, all_day=False):
    source, client = default()
    zone = ECal.util_get_system_timezone() or ICalGLib.Timezone.get_utc_timezone()
    event = ECal.Component.new()
    event.set_new_vtype(ECal.ComponentVType.EVENT)
    event.set_uid(EDataServer.util_generate_uid() if hasattr(EDataServer, "util_generate_uid") else GLib.uuid_string_random())
    event.set_summary(ECal.ComponentText.new(title, None))
    name = None if all_day else zone.get_tzid()
    event.set_dtstart(ECal.ComponentDateTime.new(moment(start, all_day, zone), name))
    event.set_dtend(ECal.ComponentDateTime.new(moment(end, all_day, zone), name))
    event.set_transparency(ECal.ComponentTransparency.TRANSPARENT if all_day else ECal.ComponentTransparency.OPAQUE)
    event.commit_sequence()
    if not all_day:
        client.add_timezone_sync(zone, None)
    _, uid = client.create_object_sync(event.get_icalcomponent(), ECal.OperationFlags.NONE, None)
    return {"calendar": source.get_display_name(), "source": source.get_uid(), "uid": uid}


def remove(source, uid):
    found = registry().ref_source(source)
    if not found:
        raise Problem("failed", text="That calendar is gone")
    client = ECal.Client.connect_sync(found, ECal.ClientSourceType.EVENTS, CONNECT, None)
    client.remove_object_sync(uid, None, ECal.ObjModType.ALL, ECal.OperationFlags.NONE, None)
    return {}


def answer(request):
    load()
    try:
        what = request.pop("do")
        if what == "look":
            return {"calendar": default()[0].get_display_name()}
        return {"add": add, "remove": remove}[what](**request)
    except GLib.Error as e:
        raise Problem("failed", text=e.message) from e


if __name__ == "__main__":
    signal.alarm(GIVE_UP)           # a calendar that never answers ends this program
    try:
        said = answer(json.load(sys.stdin))
    except Problem as e:
        said = e.answer
    print(json.dumps(said))
