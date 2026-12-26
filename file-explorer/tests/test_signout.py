"""Signing out must not be stopped by our programs. Needs an X display of its own, for example:
DISPLAY=:83 dbus-run-session -- python3 test_signout.py PROGRAM [ARGUMENT...]

A small session manager (libSM) asks the program to get ready, as GNOME does after "Sign out"."""
import ctypes as C
import os
import select
import subprocess
import sys
import tempfile
import time

SM, ICE, LIBC = C.CDLL("libSM.so.6"), C.CDLL("libICE.so.6"), C.CDLL(None)
P, I = C.c_void_p, C.c_int
seen = []
keep = []


def fn(result, *args):
    def wrap(f):
        f = C.CFUNCTYPE(result, *args)(f)
        keep.append(f)
        return f
    return wrap


for name, result, args in (("SmsClientHostName", P, [P]), ("SmsGenerateClientID", P, [P]), ("SmsRegisterClientReply", I, [P, P]),
                           ("SmsSaveYourself", None, [P, I, I, I, I]), ("SmsInteract", None, [P]), ("SmsSaveComplete", None, [P]),
                           ("SmsReturnProperties", None, [P, I, P]), ("SmsDie", None, [P])):
    getattr(SM, name).restype, getattr(SM, name).argtypes = result, args
for name, result, args in (("IceGetListenConnectionNumber", I, [P]), ("IceAcceptConnection", P, [P, P]), ("IceConnectionNumber", I, [P]),
                           ("IceProcessMessages", I, [P, P, P]), ("IceComposeNetworkIdList", C.c_char_p, [I, P])):
    getattr(ICE, name).restype, getattr(ICE, name).argtypes = result, args
client = {}


@fn(I, P, P, P)
def register(conn, _data, previous):
    client["conn"] = conn
    if previous:
        return 0
    SM.SmsRegisterClientReply(conn, SM.SmsGenerateClientID(conn))
    SM.SmsSaveYourself(conn, 1, 0, 0, 0)        # a new client is always asked once
    return 1


@fn(None, P, P, I)
def interact_request(conn, _data, _kind):
    seen.append("asks to talk")
    SM.SmsInteract(conn)


@fn(None, P, P, I)
def interact_done(_conn, _data, cancel):
    seen.append("CANCELS" if cancel else "may go on")


@fn(None, P, P, I, I, I, I, I)
def save_request(*_):
    pass


@fn(None, P, P)
def phase2(*_):
    pass


@fn(None, P, P, I)
def save_done(conn, _data, good):
    seen.append("ready" if good else "NOT READY")
    if len(seen) == 1:
        SM.SmsSaveComplete(conn)


@fn(None, P, P, I, P)
def close(_conn, _data, _count, _reasons):
    client["gone"] = True


@fn(None, P, P, I, P)
def properties(*_):
    pass


@fn(None, P, P)
def get_properties(conn, _data):
    SM.SmsReturnProperties(conn, 0, None)


@fn(I, P, P, P, P, P)
def new_client(_conn, _data, mask, callbacks, _failure):
    C.cast(mask, C.POINTER(C.c_ulong))[0] = (1 << 10) - 1
    table = C.cast(callbacks, C.POINTER(P))
    for i, f in enumerate((register, interact_request, interact_done, save_request, phase2, save_done, close, properties, properties, get_properties)):
        table[2 * i], table[2 * i + 1] = C.cast(f, P), None
    return 1


@fn(I, C.c_char_p)
def anybody(_host):
    return 1


@fn(None, P)
def io_error(_conn):
    client["gone"] = True


home = tempfile.mkdtemp()
os.chmod(home, 0o700)
error = C.create_string_buffer(256)
assert SM.SmsInitialize(b"test", b"1", new_client, None, anybody, 256, error), error.value
ICE.IceSetIOErrorHandler(io_error)
count, listeners = I(), P()
assert ICE.IceListenForConnections(C.byref(count), C.byref(listeners), 256, error), error.value
address = ICE.IceComposeNetworkIdList(count, listeners).decode()
sockets = [C.cast(listeners, C.POINTER(P))[i] for i in range(count.value)]
for s in sockets:
    ICE.IceSetHostBasedAuthProc.argtypes = [P, P]
    ICE.IceSetHostBasedAuthProc(s, C.cast(anybody, P))
env = dict(os.environ, SESSION_MANAGER=address, ICEAUTHORITY=home + "/none", HOME=home, QT_QPA_PLATFORM="xcb",
           XDG_CONFIG_HOME=home + "/config", XDG_DATA_HOME=home + "/data", XDG_CACHE_HOME=home + "/cache", XDG_RUNTIME_DIR=home)
env.pop("WAYLAND_DISPLAY", None)
program = subprocess.Popen(sys.argv[1:], env=env)
connections = []


def serve(seconds, until=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not until():
        fds = {ICE.IceGetListenConnectionNumber(s): s for s in sockets}
        fds.update({ICE.IceConnectionNumber(c): None for c in connections})
        for fd in select.select(list(fds), [], [], 0.1)[0]:
            if fds[fd]:
                conn = ICE.IceAcceptConnection(fds[fd], C.byref(I()))
                if conn:
                    connections.append(conn)
            else:
                conn = next(c for c in connections if ICE.IceConnectionNumber(c) == fd)
                if ICE.IceProcessMessages(conn, None, None) != 0 or client.get("gone"):
                    connections.remove(conn)


serve(15, lambda: seen)
assert "conn" in client, "the program does not talk to the session"
serve(3)        # its window comes up
del seen[:]
seen.append("asked")
SM.SmsSaveYourself(client["conn"], 2, 1, 2, 0)      # save all, going down, may interact
serve(5, lambda: "ready" in seen or "NOT READY" in seen)
serve(1)
alive = program.poll() is None
print(seen, "still open:", alive)
good = "ready" in seen and "CANCELS" not in seen
if "--desktop" in sys.argv:
    good = good and alive       # the icons stay: the user may still say no
if alive and not client.get("gone"):
    SM.SmsDie(client["conn"])
    serve(5, lambda: program.poll() is not None)
print("goes when told to:", program.poll() is not None)
good = good and program.poll() is not None
program.poll() is None and program.kill()
print("OK" if good else "FAILED")
sys.exit(not good)
