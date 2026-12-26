"""Network use per process.

Linux keeps byte counters for TCP connections only, and tells an ordinary user which process a
connection belongs to only for that user's own processes. UDP (for example HTTP/3 video) is not counted.
"""
import os
import socket
import struct

NETLINK_SOCK_DIAG = 4
SOCK_DIAG_BY_FAMILY = 20
INET_DIAG_INFO = 2
LISTEN = 1 << 10
LOCAL6, LOCAL4IN6 = bytes(15) + b"\1", bytes(10) + b"\xff\xff\x7f"
BYTES_ACKED, BYTES_RECEIVED = 120, 128          # offsets in struct tcp_info


def tcp_connections():
    """-> {(inode, cookie): (uid, bytes sent, bytes received)} for every TCP connection that has an owner."""
    out = {}
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW | socket.SOCK_CLOEXEC, NETLINK_SOCK_DIAG)
    try:
        s.settimeout(1)
        for family in (socket.AF_INET, socket.AF_INET6):
            body = struct.pack("=BBBBI", family, socket.IPPROTO_TCP, 1 << (INET_DIAG_INFO - 1), 0, 0xFFF & ~LISTEN) + bytes(48)
            s.send(struct.pack("=IHHII", 16 + len(body), SOCK_DIAG_BY_FAMILY, 0x301, 1, 0) + body)
            more = True
            while more:
                data, at = s.recv(1 << 18), 0
                while at + 16 <= len(data):
                    size, kind = struct.unpack_from("=IH", data, at)
                    if kind == 3 or kind == 2 or size < 16:          # done, or refused
                        more = False
                        break
                    _message(data, at + 16, at + size, out)
                    at += (size + 3) & ~3
    finally:
        s.close()
    return out


def _message(data, at, end, out):
    # struct inet_diag_msg: 4 single bytes, 48 bytes of addresses (cookie last), then five 32-bit numbers
    cookie, to = data[at + 44:at + 52], data[at + 24:at + 40]
    if to[0] == 127 and data[at] == socket.AF_INET or to == LOCAL6 or to[:13] == LOCAL4IN6:
        return                      # programs on this computer talking to each other
    uid, inode = struct.unpack_from("=II", data, at + 64)
    at += 72
    while at + 4 <= end:
        size, kind = struct.unpack_from("=HH", data, at)
        if size < 4:
            return
        if kind == INET_DIAG_INFO and size >= 4 + BYTES_RECEIVED + 8 and inode:
            sent, = struct.unpack_from("=Q", data, at + 4 + BYTES_ACKED)
            got, = struct.unpack_from("=Q", data, at + 4 + BYTES_RECEIVED)
            out[(inode, cookie)] = (uid, sent, got)
            return
        at += (size + 3) & ~3


class Files:
    """Which process holds which socket and which graphics device. Looked up only when something new turns up."""

    def __init__(self):
        self.sockets = {}           # inode -> pid
        self.graphics = {}          # pid -> [fd, ...] open on /dev/dri
        self.readable = set()       # pids whose files we may see

    def scan(self, pids):
        sockets, graphics, readable = {}, {}, set()
        for pid in pids:
            base = f"/proc/{pid}/fd/"
            try:
                names = os.listdir(base)
            except OSError:
                continue
            readable.add(pid)
            for fd in names:
                try:
                    to = os.readlink(base + fd)
                except OSError:
                    continue
                if to.startswith("socket:["):
                    sockets.setdefault(int(to[8:-1]), pid)
                elif to.startswith("/dev/dri/"):
                    graphics.setdefault(pid, []).append(fd)
        self.sockets, self.graphics, self.readable = sockets, graphics, readable


class NetworkUse:
    def __init__(self, files, uid):
        self.files, self.uid = files, uid
        self.last = None
        self.time = None
        self.failed = False
        self.strangers = set()      # connections whose process could not be found

    def update(self, procs, now, may_scan):
        """Fills in net, net_in and net_out (bytes per second), and returns {pid: bytes since last time}."""
        try:
            conns = tcp_connections()
            self.failed = False
        except (OSError, struct.error):
            self.failed = True
            self.last = None
            for p in procs.values():
                p.net = p.net_in = p.net_out = None
            return {}
        mine = {k for k, v in conns.items() if v[0] == self.uid or self.uid == 0}
        unknown = {k for k in mine if k[0] not in self.files.sockets} - self.strangers
        if unknown and may_scan:
            self.files.scan(procs)
            self.strangers = {k for k in mine if k[0] not in self.files.sockets}
        span = now - self.time if self.time else None
        sums = {}
        if self.last is not None and span:
            for key, (_, sent, got) in conns.items():
                pid = self.files.sockets.get(key[0])
                if pid is None:
                    continue
                old = self.last.get(key, (0, 0, 0))         # a new connection: everything it moved is new
                s = sums.setdefault(pid, [0, 0])
                s[0] += max(0, sent - old[1])
                s[1] += max(0, got - old[2])
        for pid, p in procs.items():
            if pid not in self.files.readable:
                p.net = p.net_in = p.net_out = None
            else:
                s = sums.get(pid, (0, 0))
                p.net_out, p.net_in = (s[0] / span, s[1] / span) if span else (0.0, 0.0)
                p.net = p.net_out + p.net_in
        self.last, self.time = conns, now
        return sums
