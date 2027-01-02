"""Adds an event to the user's default calendar, and changes or deletes events of all calendars. For the calendar of the taskbar.

A program of its own, so that a slow calendar never holds up the desktop. One request as JSON on standard input, so that
what is in it does not show in the list of processes, and one answer as JSON on standard output:

    {"do": "look"}                                                         {"calendar": its name}
    {"do": "add", "title", "start", "end", "all_day"}                      {"calendar", "source", "uid"}
    {"do": "read", "source", "uid", "rid"}                                 {"calendar", "title", "start", "end", "all_day", "repeats"}
    {"do": "change", "source", "uid", "rid", "title"}                      {"calendar", "event": how it was, for "restore", unless it repeats}
           and "start", "end", "all_day" when they are others
    {"do": "remove", "source", "uid", "rid"}                               {"event": what "restore" needs, unless it repeats}
    {"do": "restore", "source", "event"}                                   {}

rid names one day of an event that repeats; then only that day is changed or deleted. Without it, all of them are.
Times are those on the wall here: "2027-01-31T09:00". An event for all day ends on the day after its last one.
What goes wrong: {"error": "missing", "hidden", "readonly", "meeting", "series" or "failed", "calendar" or "text"}
"""
import json
import signal
import sys
from datetime import datetime, timedelta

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
        from gi.repository import ECal, EDataServer, GLib
        from gi.repository import ICalGLib      # the one ECal was made with: 3.0, or 4.0 since 2026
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
    zone = zone_here()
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


def connect(source):
    found = registry().ref_source(source)
    if not found:
        raise Problem("failed", text="That calendar is gone")
    client = ECal.Client.connect_sync(found, ECal.ClientSourceType.EVENTS, CONNECT, None)
    if client.is_readonly():
        raise Problem("readonly", calendar=found.get_display_name())
    return found, client


def fetch(client, source, uid, rid):
    """An event, or one day of one that repeats, as an event of its own."""
    _, found = client.get_objects_for_uid_sync(uid, None)
    if not found:
        raise Problem("failed", text="That event is gone")
    event = next((e for e in found if (e.get_recurid_as_string() or "") == rid), None)
    if not event:       # a day like all the others
        event = one_day(client, next((e for e in found if not e.get_recurid_as_string()), found[0]), rid)
    elif event.has_recurrences():       # never all days by accident
        raise Problem("series", calendar=source.get_display_name())
    if event.has_attendees():       # others were invited, and have to be told of a change: that is for a calendar app
        raise Problem("meeting", calendar=source.get_display_name())
    return event


def one_day(client, series, rid):
    start, name = series.get_dtstart(), series.get_dtstart().get_tzid()
    day = given = ICalGLib.Time.new_from_string(rid)
    _, whole = here(client, start, zone_here())
    if day.is_utc() and name:       # newer systems name the day in UTC, whatever the event is in
        day = day.convert_to_zone(zone_of(client, name))
    event = ECal.Component.new_from_string(series.get_as_string())
    first, last, _ = span(client, series)
    for clear in (event.set_rrules, event.set_rdates, event.set_exrules, event.set_exdates):
        clear(None)
    event.set_recurid(ECal.ComponentRange.new(ECal.ComponentRangeKind.SINGLE, ECal.ComponentDateTime.new(given, "UTC" if given.is_utc() else name)))
    event.set_dtstart(ECal.ComponentDateTime.new(day, name))
    end = day.clone()
    end.adjust((last - first).days if whole else 0, 0, 0, 0 if whole else int((last - first).total_seconds()))
    event.set_dtend(ECal.ComponentDateTime.new(end, name))
    event.commit_sequence()
    return event


def zone_here():
    return ECal.util_get_system_timezone() or ICalGLib.Timezone.get_utc_timezone()


def zone_of(client, name):
    return ICalGLib.Timezone.get_builtin_timezone_from_tzid(name) or ICalGLib.Timezone.get_builtin_timezone(name) or client.get_timezone_sync(name, None)[1]


def here(client, at, zone):
    """When something of an event is, on the wall here: (datetime, whether it is a whole day)."""
    time = at.get_value().clone()
    if time.is_date():
        return datetime(time.get_year(), time.get_month(), time.get_day()), True
    name = at.get_tzid()
    if time.is_utc():
        theirs = ICalGLib.Timezone.get_utc_timezone()
    elif name:
        theirs = zone_of(client, name)
    else:
        theirs = zone           # the same hour everywhere
    time.set_timezone(theirs)
    time = time.convert_to_zone(zone)
    return datetime(time.get_year(), time.get_month(), time.get_day(), time.get_hour(), time.get_minute()), False


def span(client, event):
    zone = zone_here()
    start, whole = here(client, event.get_dtstart(), zone)
    last = event.get_dtend()
    if last and last.get_value() and not last.get_value().is_null_time():
        end = here(client, last, zone)[0]
    else:
        end = start + timedelta(days=1) if whole else start
    return start, max(end, start + timedelta(days=1)) if whole else end, whole


def read(source, uid, rid=""):
    found, client = connect(source)
    event = fetch(client, found, uid, rid)
    start, end, whole = span(client, event)
    title = event.get_summary()
    return {"calendar": found.get_display_name(), "title": title.get_value() or "" if title else "", "start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes"),
            "all_day": whole, "repeats": bool(rid)}


def change(source, uid, title, rid="", start=None, end=None, all_day=False):
    found, client = connect(source)
    event = fetch(client, found, uid, rid)
    before = event.get_as_string()
    event.set_summary(ECal.ComponentText.new(title, None))
    if start:
        zone = zone_here()
        name = None if all_day else zone.get_tzid()
        event.set_dtstart(ECal.ComponentDateTime.new(moment(start, all_day, zone), name))
        event.set_dtend(ECal.ComponentDateTime.new(moment(end, all_day, zone), name))
        if not all_day:
            client.add_timezone_sync(zone, None)
    event.commit_sequence()
    client.modify_object_sync(event.get_icalcomponent(), ECal.ObjModType.THIS if rid else ECal.ObjModType.ALL, ECal.OperationFlags.NONE, None)
    return {"calendar": found.get_display_name()} if rid else {"calendar": found.get_display_name(), "event": before}


def remove(source, uid, rid=""):
    found, client = connect(source)
    event = fetch(client, found, uid, rid)
    client.remove_object_sync(uid, rid or None, ECal.ObjModType.THIS if rid else ECal.ObjModType.ALL, ECal.OperationFlags.NONE, None)
    return {} if rid else {"event": event.get_as_string()}


def restore(source, event):
    client, old = connect(source)[1], ICalGLib.Component.new_from_string(event)
    try:
        there = client.get_object_sync(old.get_uid(), None, None)[0]
    except GLib.Error:
        there = False
    if there:
        client.modify_object_sync(old, ECal.ObjModType.ALL, ECal.OperationFlags.NONE, None)
    else:
        client.create_object_sync(old, ECal.OperationFlags.NONE, None)
    return {}


def answer(request):
    load()
    try:
        what = request.pop("do")
        if what == "look":
            return {"calendar": default()[0].get_display_name()}
        return {"add": add, "read": read, "change": change, "remove": remove, "restore": restore}[what](**request)
    except GLib.Error as e:
        raise Problem("failed", text=e.message) from e


if __name__ == "__main__":
    signal.alarm(GIVE_UP)           # a calendar that never answers ends this program
    try:
        said = answer(json.load(sys.stdin))
    except Problem as e:
        said = e.answer
    print(json.dumps(said))
