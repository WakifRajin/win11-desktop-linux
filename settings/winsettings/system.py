"""The only way this program reads or changes the computer: GSettings, D-Bus, commands and background work.

Everything here is asynchronous. With WIN11_SETTINGS_DRY=1 nothing is changed: what would have been done is
only added to `log`. The tests rely on that.
"""
import os
import shutil
import threading

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from gi.repository import Gio, GLib

SESSION, SYSTEM = Gio.BusType.SESSION, Gio.BusType.SYSTEM
DRY = bool(os.environ.get("WIN11_SETTINGS_DRY"))
log = []
fakes = {}          # tests: first word of a command, or a D-Bus method -> function giving the result


class Failed(Exception):
    """Something the user can be told as it is."""


def has(program):
    return shutil.which(program) is not None


def tool(program):
    """The path of a program that some systems keep in folders for administrators, or None."""
    return shutil.which(program) or shutil.which(program, path="/usr/sbin:/sbin:/usr/local/sbin")


# ---------------------------------------------------------------------- background work
class _Relay(QObject):
    done = pyqtSignal(object, object, object)

    def __init__(self):
        super().__init__()
        self.done.connect(lambda fn, value, error: fn(value, error))


_relay = None


def work(job, done):
    """Runs job() in a thread, then done(value, error) in this one."""
    global _relay
    _relay = _relay or _Relay()
    relay = _relay

    def go():
        try:
            value, error = job(), None
        except Exception as e:
            value, error = None, e
        try:
            relay.done.emit(done, value, error)
        except RuntimeError:
            pass            # the program is ending
    threading.Thread(target=go, daemon=True).start()


# --------------------------------------------------------------------------- commands
def _clean(text):
    lines = [x for x in (text or "").strip().splitlines() if x.strip()]
    return lines[-1] if lines else ""


def run(args, done=None, write=False, stdin=None):
    """Runs a command; done(text, error). write: it changes something."""
    args = [str(a) for a in args]
    if args[0] in fakes or (write and DRY):
        if write:
            log.append(args)
        value = fakes[args[0]](args) if args[0] in fakes else ""
        if done:
            QTimer.singleShot(0, lambda: done(value, None))
        return None
    try:
        flags = Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
        if stdin is not None:
            flags |= Gio.SubprocessFlags.STDIN_PIPE
        launcher = Gio.SubprocessLauncher.new(flags)
        launcher.setenv("LC_ALL", "C.UTF-8", True)
        p = launcher.spawnv(args)
    except GLib.Error as e:
        if done:
            message = e.message
            QTimer.singleShot(0, lambda: done("", Failed(message)))
        return None

    def ready(proc, res):
        try:
            _, out, err = proc.communicate_utf8_finish(res)
        except GLib.Error as e:
            if done:
                done("", Failed(e.message))
            return
        good = proc.get_if_exited() and proc.get_exit_status() == 0
        if done:
            done(out or "", None if good else Failed(_clean(err) or _clean(out) or "That did not work."))
    p.communicate_utf8_async(stdin, None, ready)
    return p


def start(args, write=False):
    """Opens another program and leaves it running."""
    if DRY:
        log.append([str(a) for a in args])
        return True
    try:
        Gio.Subprocess.new([str(a) for a in args], Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
        return True
    except GLib.Error:
        return False


UNDER_WAY = set()       # what runs as administrator; it must not lose the program that reads what it says
when_done = [None]


def as_admin(args, done=None):
    """pkexec shows the system's own password window."""
    def finished(text, error):
        UNDER_WAY.discard(finished)
        if not UNDER_WAY and callable(when_done[0]):
            QTimer.singleShot(0, when_done[0])
        if error and ("dismissed" in str(error) or "Not authorized" in str(error)):
            error = Failed("")      # cancelled: nothing to say
        if done:
            done(text, error)
    UNDER_WAY.add(finished)
    return run(["pkexec"] + list(args), finished, write=True)


def open_uri(uri):
    if DRY:
        log.append(["open", uri])
        return
    Gio.AppInfo.launch_default_for_uri_async(uri, None, None, lambda s, r: None)


def open_path(path):
    open_uri(Gio.File.new_for_path(path).get_uri())


def gnome_panel(*name):
    return start(["env", "XDG_CURRENT_DESKTOP=GNOME", "gnome-control-center", *name])


# ------------------------------------------------------------------------------- D-Bus
_buses, _waiting = {}, {}


def bus(kind, then):
    """Calls then(connection or None)."""
    if kind in _buses:
        then(_buses[kind])
        return
    _waiting.setdefault(kind, []).append(then)
    if len(_waiting[kind]) > 1:
        return

    def ready(_, res):
        try:
            _buses[kind] = Gio.bus_get_finish(res)
            _buses[kind].set_exit_on_close(False)
        except GLib.Error:
            _buses[kind] = None
        for fn in _waiting.pop(kind):
            fn(_buses[kind])
    Gio.bus_get(kind, None, ready)


def error_text(e):
    text = e.message if isinstance(e, GLib.Error) else str(e)
    if text.startswith("GDBus.Error:"):
        text = text.split(": ", 1)[-1]
    return text


def call(kind, name, path, iface, method, args=None, done=None, write=False, timeout=25000, raw=False):
    """One D-Bus call; done(result tuple, error). raw: the result keeps its D-Bus types."""
    key = f"{iface}.{method}"
    if key in fakes or (write and DRY):
        if write:
            log.append([key, path, args.unpack() if args else None])
        value = fakes[key](args.unpack() if args else None) if key in fakes else ()
        if done:
            QTimer.singleShot(0, lambda: done(value, None))
        return

    def ready(con, res):
        try:
            value, error = con.call_finish(res), None
            value = value if raw else value.unpack()
        except GLib.Error as e:
            stopped = any(w in e.message for w in ("Dismissed", "Error.Cancelled", "Not authorized"))      # the password window was closed
            value, error = None, Failed("" if stopped else error_text(e))
        if done:
            done(value, error)

    def go(con):
        if con is None:
            if done:
                done(None, Failed("The system service is not available."))
            return
        con.call(name, path, iface, method, args, None, Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION if write else Gio.DBusCallFlags.NONE,
                 timeout, None, ready)
    bus(kind, go)


def get_all(kind, name, path, iface, done):
    call(kind, name, path, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (iface,)),
         lambda v, e: done(v[0] if v else {}, e))


def set_prop(kind, name, path, iface, prop, value, done=None):
    call(kind, name, path, "org.freedesktop.DBus.Properties", "Set", GLib.Variant("(ssv)", (iface, prop, value)), done, write=True)


class Props(QObject):
    """The live properties of one D-Bus object."""
    changed = pyqtSignal()

    def __init__(self, kind, name, path, iface, parent=None):
        super().__init__(parent)
        self.where = (kind, name, path, iface)
        self.values, self.ready = {}, False

        def signal(con, sender, p, i, s, params):
            who, new, gone = params.unpack()
            if who == iface:
                self.values.update(new)
                if gone:
                    self.refresh()
                self._tell()
        bus(kind, lambda con: con and con.signal_subscribe(name, "org.freedesktop.DBus.Properties", "PropertiesChanged", path, None,
                                                           Gio.DBusSignalFlags.NONE, signal))
        self.refresh()

    def refresh(self):
        def got(values, error):
            self.ready = True
            self.values.update(values or {})
            self._tell()
        get_all(*self.where, got)

    def _tell(self):
        try:
            self.changed.emit()
        except RuntimeError:
            pass

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, kind, value, done=None):
        self.values[key] = value
        set_prop(*self.where, key, GLib.Variant(kind, value), done)


class Tree(QObject):
    """All objects of a service that has an ObjectManager, such as NetworkManager and BlueZ, kept up to date."""
    changed = pyqtSignal()
    LAG = 120

    def __init__(self, kind, name, root, parent=None):
        super().__init__(parent)
        self.kind, self.name, self.root = kind, name, root
        self.objects, self.ready, self.watching = {}, False, False
        self._later = QTimer(self, singleShot=True, interval=self.LAG, timeout=self.changed.emit)

    def start(self):
        if self.watching:
            return
        self.watching = True

        def props(con, sender, path, iface, signal, params):
            who, new, gone = params.unpack()
            self.objects.setdefault(path, {}).setdefault(who, {}).update(new)
            for k in gone:
                self.objects[path][who].pop(k, None)
            self._later.isActive() or self._later.start()

        def added(con, sender, path, iface, signal, params):
            where, what = params.unpack()[:2]
            if signal == "InterfacesAdded":
                self.objects.setdefault(where, {}).update(what)
            else:
                for i in what:
                    self.objects.get(where, {}).pop(i, None)
                if not self.objects.get(where):
                    self.objects.pop(where, None)
            self._later.isActive() or self._later.start()

        def go(con):
            if con:
                n = Gio.DBusSignalFlags.NONE
                con.signal_subscribe(self.name, "org.freedesktop.DBus.Properties", "PropertiesChanged", None, None, n, props)
                con.signal_subscribe(self.name, "org.freedesktop.DBus.ObjectManager", None, None, None, n, added)
            self.refresh()
        bus(self.kind, go)

    def refresh(self):
        def got(value, error):
            self.ready = True
            if value:
                self.objects = {p: dict(v) for p, v in value[0].items()}
            self.changed.emit()
        call(self.kind, self.name, self.root, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None, got)

    def all(self, iface):
        return {p: o[iface] for p, o in self.objects.items() if iface in o}

    def get(self, path, iface):
        return self.objects.get(path, {}).get(iface, {})

    def method(self, path, iface, method, args=None, done=None, timeout=25000, raw=False):
        call(self.kind, self.name, path, iface, method, args, done, write=True, timeout=timeout, raw=raw)

    def on(self, iface, signal, fn):
        """fn(path, values) for a signal of any object of the service."""
        bus(self.kind, lambda con: con and con.signal_subscribe(self.name, iface, signal, None, None, Gio.DBusSignalFlags.NONE,
                                                                lambda c, sender, path, i, s, params: fn(path, params.unpack())))

    def put(self, path, iface, prop, kind, value, done=None):
        set_prop(self.kind, self.name, path, iface, prop, GLib.Variant(kind, value), done)


# --------------------------------------------------------------------------- GSettings
class Schema(QObject):
    """A GSettings schema whose missing keys, or complete absence, do no harm."""
    changed = pyqtSignal(str)
    lock_changed = pyqtSignal(str)

    def __init__(self, schema, path=None, source=None):
        super().__init__()
        self.id, self.s, self.keys = schema, None, ()
        source = source or Gio.SettingsSchemaSource.get_default()
        found = source.lookup(schema, True) if source else None
        if found:
            self.s = Gio.Settings.new_full(found, None, path)
            self.keys = tuple(found.list_keys())
            self.s.connect("changed", lambda _, key: self.changed.emit(key))
            self.s.connect("writable-changed", lambda _, key: self.lock_changed.emit(key))

    def __bool__(self):
        return self.s is not None

    def has(self, key):
        return key in self.keys

    def get(self, key, default=None):
        return self.s.get_value(key).unpack() if key in self.keys else default

    def set(self, key, value):
        if key not in self.keys or self.get(key) == value or self._refused(key):
            return
        kind = self.s.get_value(key).get_type_string()
        self.s.set_value(key, GLib.Variant(kind, value))

    def reset(self, key):
        if key in self.keys and not self._refused(key):
            self.s.reset(key)

    def locked(self, key):
        """Whether an administrator has fixed it."""
        return key in self.keys and not self.s.is_writable(key)

    def _refused(self, key):
        """A locked one stays as it is. What shows it goes back to the real value, and the page tells why."""
        if not self.locked(key):
            return False
        QTimer.singleShot(0, lambda: self.changed.emit(key))
        if callable(when_refused[0]):
            when_refused[0]()
        return True


_schemas = {}
when_refused = [None]       # called when something tried to change a locked setting


def G(schema, path=None):
    if (schema, path) not in _schemas:
        _schemas[schema, path] = Schema(schema, path)
    return _schemas[schema, path]


TASKBAR = "win11-taskbar@azwad.local"
LOCK = "win11-lockscreen@azwad.local"


def taskbar():
    """The settings of the taskbar extension, which brings its own schema."""
    return own("org.gnome.shell.extensions.win11-taskbar", TASKBAR)


def lock_screen():
    return own("org.gnome.shell.extensions.win11-lockscreen", LOCK)


def own(schema, uuid):
    key = schema, None
    if key not in _schemas:
        source = None
        for base in (GLib.get_user_data_dir(), "/usr/local/share", "/usr/share"):
            folder = os.path.join(base, "gnome-shell/extensions", uuid, "schemas")
            if os.path.exists(folder + "/gschemas.compiled"):
                try:
                    source = Gio.SettingsSchemaSource.new_from_directory(folder, Gio.SettingsSchemaSource.get_default(), False)
                    break
                except GLib.Error:
                    pass
        _schemas[key] = Schema(key[0], None, source)
    return _schemas[key]


def taskbar_on(uuid=TASKBAR):
    shell = G("org.gnome.shell")
    return uuid in shell.get("enabled-extensions", []) and uuid not in shell.get("disabled-extensions", [])


def switch_part(name, on, done=None):
    """Has “Windows 11 Desktop” switch one of its parts, as it knows what must make way."""
    beside = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../../desktop/win11-desktop")
    run([beside if os.path.exists(beside) else shutil.which("win11-desktop") or "win11-desktop", "on" if on else "off", name], done, write=True)


INTERFACE = "org.gnome.desktop.interface"
BACKGROUND = "org.gnome.desktop.background"
SCREENSAVER = "org.gnome.desktop.screensaver"
SESSION_IDLE = "org.gnome.desktop.session"
NOTIFICATIONS = "org.gnome.desktop.notifications"
PRIVACY = "org.gnome.desktop.privacy"
POWER = "org.gnome.settings-daemon.plugins.power"
COLOR = "org.gnome.settings-daemon.plugins.color"
MOUSE = "org.gnome.desktop.peripherals.mouse"
TOUCHPAD = "org.gnome.desktop.peripherals.touchpad"
KEYBOARD = "org.gnome.desktop.peripherals.keyboard"
A11Y = "org.gnome.desktop.a11y"
WM = "org.gnome.desktop.wm.preferences"
MUTTER = "org.gnome.mutter"
