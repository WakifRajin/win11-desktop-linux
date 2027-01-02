"""The Open and Save windows of other programs: a backend for xdg-desktop-portal, run by service.py.

Every request opens picker.py as a separate program. If that cannot do it, the desktop's own file window answers,
so nobody is ever left without one. Only GLib here, as the service stays small.
"""
import configparser
import json
import os
import shutil
import subprocess
import sys

from gi.repository import Gio, GLib

NAME, PATH = "org.freedesktop.impl.portal.desktop.win11explorer", "/org/freedesktop/portal/desktop"
CHOOSER, REQUEST = "org.freedesktop.impl.portal.FileChooser", "org.freedesktop.impl.portal.Request"
METHODS = ("OpenFile", "SaveFile", "SaveFiles")
XML = f"<node><interface name='{CHOOSER}'><property name='version' type='u' access='read'/>" + "".join(
    f"<method name='{m}'><arg type='o' name='handle' direction='in'/><arg type='s' name='app_id' direction='in'/><arg type='s' name='parent_window' direction='in'/>"
    "<arg type='s' name='title' direction='in'/><arg type='a{sv}' name='options' direction='in'/><arg type='u' name='response' direction='out'/>"
    "<arg type='a{sv}' name='results' direction='out'/></method>" for m in METHODS) + "</interface></node>"
REQUEST_XML = f"<node><interface name='{REQUEST}'><method name='Close'/></interface></node>"
DONE, CANCELLED, FAILED = 0, 1, 2
LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "file-explorer")
ENTRY = os.path.join(os.path.dirname(LAUNCHER), "portal", "win11explorer.portal")
PACKAGED = os.path.join(os.path.dirname(LAUNCHER), "dbus", NAME + ".service")     # of the Debian package, see defaults.py
SYSTEM = "/usr/share/xdg-desktop-portal"
# Up to version 1.18 the portal does not go by the order of the names in a preference, but by the alphabet.
SHORT = "a-win11-explorer"


def folder():
    return os.path.join(GLib.get_user_data_dir(), "win11-file-explorer/portals")


def drop_in():
    return os.path.join(GLib.get_user_config_dir(), "systemd/user/xdg-desktop-portal.service.d/win11-file-explorer.conf")


def starter():
    """Lets the session bus start the service when it does not run."""
    return os.path.join(GLib.get_user_data_dir(), "dbus-1/services", NAME + ".service")


# -- answering -------------------------------------------------------------------------
def text(value):
    """Paths come as bytes that end with a zero."""
    return os.fsdecode(bytes(value).rstrip(b"\0"))


def to_ask(method, app, parent, title, o):
    """The request in the words of picker.py."""
    mode = {"OpenFile": "folder" if o.get("directory") else "open", "SaveFile": "save", "SaveFiles": "files"}[method]
    name, where = o.get("current_name", ""), text(o["current_folder"]) if o.get("current_folder") else None
    if o.get("current_file"):
        where, name = os.path.split(text(o["current_file"]))
    return {"mode": mode, "app": app, "parent": parent, "title": title, "accept": o.get("accept_label", ""), "multiple": o.get("multiple", False),
            "name": name, "folder": where, "files": [text(f) for f in o.get("files", [])], "filters": o.get("filters", []), "filter": o.get("current_filter"),
            "choices": o.get("choices", [])}


def to_results(ask, answer):
    out = {"uris": GLib.Variant("as", [GLib.filename_to_uri(p, None) if isinstance(p, str) else p for p in answer["paths"]])}
    if ask["choices"]:
        out["choices"] = GLib.Variant("a(ss)", list(answer["choices"].items()))
    if ask["filters"] and answer["filter"] >= 0:
        out["current_filter"] = GLib.Variant("(sa(us))", ask["filters"][answer["filter"]])
    if ask["mode"] in ("open", "folder"):
        out["writable"] = GLib.Variant("b", True)
    return out


class Request:
    """One window for one program, which may also ask to close it again."""
    IFACE = Gio.DBusNodeInfo.new_for_xml(REQUEST_XML).interfaces[0]

    def __init__(self, conn, method, params, call):
        self.conn, self.method, self.params, self.call, self.closed = conn, method, params, call, False
        handle, app, parent, title, options = params.unpack()
        self.ask, self.cancel = to_ask(method, app, parent, title, options), Gio.Cancellable()
        try:
            self.exported = conn.register_object(handle, self.IFACE, self._close, None, None)
        except GLib.Error:
            self.exported = 0
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        for name in ("DBUS_STARTER_ADDRESS", "DBUS_STARTER_BUS_TYPE"):
            launcher.unsetenv(name)
        launcher.set_cwd(os.path.expanduser("~"))
        try:
            self.child = launcher.spawnv([sys.executable, LAUNCHER, "--pick"])
        except GLib.Error:
            return self._other()
        self.child.communicate_utf8_async(json.dumps(self.ask), None, self._answered)

    def _close(self, _conn, _sender, _path, _iface, _method, _params, call):
        self.closed = True
        self.cancel.cancel()
        if self.child:
            self.child.force_exit()
        call.return_value(None)

    def _finish(self, response, results):
        if self.exported:
            self.conn.unregister_object(self.exported)
        self.call.return_value(GLib.Variant("(ua{sv})", (response, results)))

    def _answered(self, child, result):
        try:
            answer = json.loads(child.communicate_utf8_finish(result)[1] or "null")
            if answer:
                return self._finish(CANCELLED, {}) if answer.get("cancelled") else self._finish(DONE, to_results(self.ask, answer))
        except (GLib.Error, ValueError, KeyError, TypeError) as exc:
            print("The file window did not answer:", exc, file=sys.stderr)
        if self.closed:
            return self._finish(FAILED, {})
        return self._other()

    def _other(self):
        """Ours did not work: the desktop's own window, or the next best."""
        self.child = None
        others = [n for n in backends() if n != NAME]

        def next_one(*_):
            if not others:
                return self._finish(FAILED, {})
            self.conn.call(others.pop(0), PATH, CHOOSER, self.method, self.params, None, Gio.DBusCallFlags.NONE, GLib.MAXINT, self.cancel, answered)

        def answered(conn, result):
            try:
                value = conn.call_finish(result)
            except GLib.Error:
                return self._finish(FAILED, {}) if self.closed else next_one()
            if self.exported:
                self.conn.unregister_object(self.exported)
            self.call.return_value(value)
        next_one()


def serve(conn):
    """Answer on this connection from now on."""
    def handle(conn, _sender, _path, _iface, method, params, call):
        if not os.path.exists(LAUNCHER):
            call.return_dbus_error("org.freedesktop.DBus.Error.ServiceUnknown", "File Explorer is no longer installed.")
        else:
            Request(conn, method, params, call)
    conn.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], handle, lambda *_: GLib.Variant("u", 4), None)
    Gio.bus_own_name_on_connection(conn, NAME, Gio.BusNameOwnerFlags.NONE, None, None)


# -- being asked -----------------------------------------------------------------------
def read_entry(path):
    kf = configparser.ConfigParser(strict=False, interpolation=None)
    kf.optionxform = str
    try:
        kf.read(path, encoding="utf-8")
        return dict(kf["portal"])
    except (KeyError, configparser.Error, OSError, UnicodeDecodeError):
        return {}


def entries():
    try:
        return sorted(f for f in os.listdir(os.path.join(SYSTEM, "portals")) if f.endswith(".portal"))
    except OSError:
        return []


def backends():
    """The bus names of all that have a file window; the desktop's own one first."""
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    found = [read_entry(os.path.join(SYSTEM, "portals", f)) for f in entries()]
    found = [e for e in found if CHOOSER in e.get("Interfaces", "") and e.get("DBusName")]
    found.sort(key=lambda e: (not any(d in desktops for d in e.get("UseIn", "").lower().split(";")), e["DBusName"].endswith(".gtk")))
    return [e["DBusName"] for e in found]


def preferences():
    """What decides now which desktop uses which backend: {file name: lines}. A file of the user goes before one of the system."""
    homes = [GLib.get_user_config_dir(), *GLib.get_system_config_dirs(), "/etc", GLib.get_user_data_dir(), *GLib.get_system_data_dirs()]
    out = {}
    for home in homes:
        place = os.path.join(home, "xdg-desktop-portal")
        try:
            names = sorted(f for f in os.listdir(place) if f.endswith("portals.conf"))
        except OSError:
            continue
        for name in names:
            try:
                with open(os.path.join(place, name), encoding="utf-8") as f:
                    out.setdefault(name, f.read())
            except (OSError, UnicodeDecodeError):
                pass
        if "portals.conf" in names:
            break       # nothing after this one is looked at
    out.setdefault("portals.conf", "[preferred]\ndefault=*\n")
    return out


def with_ours(conf):
    """The same, but the file window is ours, and what it was before if ours is gone."""
    kf = configparser.ConfigParser(strict=False, interpolation=None, delimiters=("=",))
    kf.optionxform = str
    kf.read_string(conf)
    if not kf.has_section("preferred"):
        kf.add_section("preferred")
    now = kf["preferred"].get(CHOOSER) or kf["preferred"].get("default") or "*"
    kf["preferred"][CHOOSER] = ";".join([SHORT, *(n for n in now.split(";") if n and n != SHORT)]) + ";"
    return "[preferred]\n" + "".join(f"{k}={v}\n" for k, v in kf["preferred"].items())


def write(path, content):
    """Returns whether that changed anything."""
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == content:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = f"{path}.new{os.getpid()}"        # another File Explorer may be doing the same
    with open(new, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(new, path)
    return True


def set_up(command=None):
    """A folder of our own with links to all backends and ours, as the portal looks for them only in the system's.
    Returns whether the portal has to start again to see it."""
    place, changed = folder(), False
    if not entries() or not os.path.exists(ENTRY):
        return take_down()          # no portal here to be a part of
    os.makedirs(place, exist_ok=True)
    links = {f: os.path.join(SYSTEM, "portals", f) for f in entries()}
    links[SHORT + ".portal"] = ENTRY
    try:
        files = {name: with_ours(conf) for name, conf in preferences().items()}
    except configparser.Error:
        return take_down()
    for name in os.listdir(place):
        path = os.path.join(place, name)
        if name in links and os.path.islink(path) and os.readlink(path) == links[name] or name in files:
            continue
        os.unlink(path)
        changed = True
    for name, target in links.items():
        if not os.path.lexists(os.path.join(place, name)):
            os.symlink(target, os.path.join(place, name))
            changed = True
    for name, content in files.items():
        changed |= write(os.path.join(place, name), content)
    command = command or (None if os.path.lexists(starter()) else shutil.which("win11-file-explorer"))
    if os.path.exists(PACKAGED):
        if not os.path.lexists(starter()):
            os.makedirs(os.path.dirname(starter()), exist_ok=True)
            os.symlink(PACKAGED, starter())
    elif command:
        if os.path.islink(starter()):
            os.unlink(starter())
        write(starter(), f"[D-BUS Service]\nName={NAME}\nExec={command} --service\n")
    return write(drop_in(), f"# File Explorer shows the Open and Save windows of other programs. --undo-default takes this away.\n[Service]\nEnvironment=\"XDG_DESKTOP_PORTAL_DIR={place}\"\n") or changed


def take_down():
    gone = False
    if os.path.lexists(starter()):
        os.unlink(starter())
    if os.path.exists(drop_in()):
        os.unlink(drop_in())
        gone = True
        try:
            os.rmdir(os.path.dirname(drop_in()))
        except OSError:
            pass
    for _ in range(3):      # a File Explorer that is just starting may still put something there
        if not os.path.isdir(folder()):
            break
        shutil.rmtree(folder(), ignore_errors=True)
    return gone


def restart():
    """Have the portal read its settings anew."""
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    for words in (["daemon-reload"], ["try-restart", "xdg-desktop-portal.service"]):
        try:
            subprocess.run(["systemctl", "--user", *words], timeout=20, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return
