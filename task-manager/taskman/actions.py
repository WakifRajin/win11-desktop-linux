"""Things done to processes, and starting new ones. No Qt in here. Every action names a process by PID and start time,
so a number that has passed to another process in the meantime is never touched."""
import os
import re
import shlex
import shutil
import signal
import subprocess
import time

from .procfs import ME, start_of

# Ending one of these ends the session or the system, so Windows would ask in its strongest words.
CRITICAL = {"systemd", "init", "gnome-shell", "Xorg", "Xwayland", "gdm", "gdm3", "gdm-session-worker", "gdm-x-session", "gdm-wayland-session", "gnome-session-binary",
            "gnome-session-b", "dbus-daemon", "dbus-broker", "dbus-broker-launch", "systemd-logind", "systemd-journald", "systemd-udevd", "systemd-resolved", "NetworkManager",
            "polkitd", "sddm", "lightdm", "kwin_x11", "kwin_wayland", "plasmashell", "mutter", "login", "sshd", "(sd-pam)"}
# Windows' names for the Linux "nice" value.
PRIORITIES = (("Realtime", -20), ("High", -10), ("Above normal", -5), ("Normal", 0), ("Below normal", 5), ("Low", 15))


class Denied(Exception):
    """Needs administrator rights."""


class Gone(Exception):
    """The process has already ended."""


def is_critical(p):
    return p.pid == 1 or p.kernel or p.name in CRITICAL or p.comm in CRITICAL


def priority_name(nice, realtime=False):
    if realtime:
        return "Realtime"
    return ("Realtime" if nice <= -16 else "High" if nice <= -8 else "Above normal" if nice < 0 else "Normal" if nice == 0 else "Below normal" if nice < 11 else "Low")


def _open(key):
    """A handle to exactly this process."""
    pid, start = key
    try:
        fd = os.pidfd_open(pid)
    except ProcessLookupError:
        raise Gone from None
    if start_of(pid) != start:
        os.close(fd)
        raise Gone
    return fd


def send(key, sig):
    """Sends a signal. Raises Gone or Denied."""
    fd = _open(key)
    try:
        signal.pidfd_send_signal(fd, sig)
    except ProcessLookupError:
        raise Gone from None
    except PermissionError:
        raise Denied from None
    finally:
        os.close(fd)


def alive(key):
    if start_of(key[0]) != key[1]:
        return False
    try:
        with open(f"/proc/{key[0]}/stat") as f:
            return f.read().rpartition(")")[2].split()[0] not in "ZX"
    except (OSError, IndexError):
        return False


def end(keys, grace=3.0, as_root=False):
    """Asks each process to close, and ends the ones that have not after `grace` seconds.
    -> (keys that need administrator rights, keys still there)"""
    keys, denied = list(keys), []
    if as_root:
        root_end(keys, grace)       # one step for both signals, so the password is asked for once
    else:
        for k in keys:
            try:
                send(k, signal.SIGTERM)
                send(k, signal.SIGCONT)         # a suspended process would never see the request
            except Gone:
                pass
            except Denied:
                denied.append(k)
    left = [k for k in keys if k not in denied]
    until = time.monotonic() + (0 if as_root else grace)
    while left and time.monotonic() < until:
        time.sleep(.05)
        left = [k for k in left if alive(k)]
    for k in left if not as_root else ():
        try:
            send(k, signal.SIGKILL)
        except Gone:
            pass
        except Denied:
            denied.append(k)
    until = time.monotonic() + 1.5
    left = [k for k in left if k not in denied]
    while left and time.monotonic() < until:
        time.sleep(.05)
        left = [k for k in left if alive(k)]
    return denied, left


ROOT_END = r'''tenths=$1; shift
same() {        # the process is still the same one, and has not ended
  have=$(sed 's/^.*) //' "/proc/${1%%:*}/stat" 2>/dev/null | cut -d' ' -f1,20)
  case $have in [ZX]\ *) return 1;; *" ${1##*:}") return 0;; esac; return 1
}
for k in "$@"; do same "$k" && kill -s TERM "${k%%:*}" && kill -s CONT "${k%%:*}"; done
while [ "$tenths" -gt 0 ]; do
  left=; for k in "$@"; do same "$k" && left=1; done
  [ "$left" ] || exit 0
  sleep .1; tenths=$((tenths - 1))
done
for k in "$@"; do same "$k" && kill -s KILL "${k%%:*}"; done; exit 0'''
ROOT_NICE = r'''have=$(sed 's/^.*) //' "/proc/$2/stat" 2>/dev/null | cut -d' ' -f20)
[ "$have" = "$3" ] || exit 3
exec renice -n "$1" -p "$2"'''


def _pkexec(*args):
    """Runs a command after the system has asked for an administrator's password."""
    if not shutil.which("pkexec"):
        raise Denied
    r = subprocess.run(["pkexec", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode in (126, 127):          # dismissed or not allowed
        raise Denied
    return r.returncode


def root_end(keys, grace):
    _pkexec("/bin/sh", "-c", ROOT_END, "sh", str(round(grace * 10)), *(f"{p}:{s}" for p, s in keys))


def set_priority(key, nice, as_root=False):
    """Raises Gone or Denied. Linux lets a user lower a priority, but only an administrator raise it."""
    fd = _open(key)             # held so that the number cannot be handed out again meanwhile
    try:
        if as_root:
            if _pkexec("/bin/sh", "-c", ROOT_NICE, "sh", str(nice), str(key[0]), str(key[1])) == 3:
                raise Gone
            return
        try:
            # All threads, as renice of a process means on Linux only its first one.
            for t in os.listdir(f"/proc/{key[0]}/task"):
                os.setpriority(os.PRIO_PROCESS, int(t), nice)
        except (ProcessLookupError, FileNotFoundError):
            if not alive(key):
                raise Gone from None
        except PermissionError:
            raise Denied from None
    finally:
        os.close(fd)


def tree(procs, pid):
    """A process and everything it started, children first."""
    kids = {}
    for p in procs.values():
        kids.setdefault(p.ppid, []).append(p.pid)
    out, todo = [], [pid]
    while todo:
        x = todo.pop()
        if x in procs and x not in out:
            out.append(x)
            todo += kids.get(x, [])
    return [procs[x] for x in reversed(out)]


# ------------------------------------------------------------------------ starting
def _spawn(cmd, cwd=None):
    subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def launch(words, cwd=None):
    """Starts a program on its own, not as a child of Task Manager."""
    cwd = cwd or os.path.expanduser("~")
    if shutil.which("systemd-run") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        name = re.sub(r"[^A-Za-z0-9_.]", "_", os.path.basename(words[0]))[:60]
        words = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--slice=app.slice", f"--unit=app-{name}-{os.getpid()}{time.monotonic_ns() % 10**9}", "--", *words]
    _spawn(["setsid", "--fork", *words], cwd)


def run(text, admin=False):
    """What the Run dialog does with its text: a program with arguments, a file, a folder or a web address.
    Raises OSError with a message to show."""
    text = text.strip()
    if not text:
        raise OSError("Type the name of something to open.")
    if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]+://|mailto:", text):
        return _spawn(["xdg-open", text])
    whole = os.path.expanduser(text)
    if whole.startswith("/") and os.path.exists(whole):
        words = [whole]
    else:
        try:
            words = shlex.split(text)
        except ValueError:
            raise OSError("The quotation marks do not match.") from None
        words[0] = os.path.expanduser(words[0])
    first = words[0]
    if first.startswith("/") and (os.path.isdir(first) or os.path.isfile(first) and not os.access(first, os.X_OK)):
        return _spawn(["xdg-open", first])
    program = shutil.which(first)
    if not program:
        raise OSError(f"Linux cannot find '{first}'. Make sure you typed the name correctly, and then try again.")
    if admin:
        env = [f"{k}={os.environ[k]}" for k in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR") if os.environ.get(k)]
        return _spawn(["pkexec", "env", *env, program, *words[1:]])
    launch([program, *words[1:]])


def show_file(path):
    """Points out a file in the user's file manager."""
    from gi.repository import Gio, GLib
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1", "ShowItems",
                      GLib.Variant("(ass)", ([Gio.File.new_for_path(path).get_uri()], "")), None, 0, 8000, None)
    except GLib.Error:
        _spawn(["xdg-open", os.path.dirname(path)])


def mine(p):
    return p.uid == ME or ME == 0
