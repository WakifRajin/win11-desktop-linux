"""Reproduces data-loss findings of the bug hunt (BUGS.md), in a temporary folder only. "BUG" means it is still there."""
import errno
import os
import shutil
import sys
import tempfile
import time

R = tempfile.mkdtemp(prefix="explorer-bughunt-")
for k, v in (("HOME", "home"), ("XDG_DATA_HOME", "home/data"), ("XDG_CONFIG_HOME", "home/config"), ("XDG_CACHE_HOME", "home/cache"), ("XDG_RUNTIME_DIR", "home/run")):
    os.environ[k] = os.path.join(R, v)
    os.makedirs(os.environ[k], mode=0o700, exist_ok=True)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

app = QApplication([])
from explorer import fs, ops, picker
from explorer.theme import T


def put(path, text):
    path = os.path.join(R, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def run(*args, answer="replace", **kw):
    job = ops.Job(*args, **kw)

    def ask(q):
        q["answer"] = {d: answer for _, d in q["conflicts"]} if q["type"] == "conflict" else "skip"
        q["event"].set()
    job.asked.connect(ask, Qt.DirectConnection)
    job.run()
    return job


def back(job):
    e = ops.undo_entry_for(job)
    return run(e["kind"], e.get("sources", ()), pairs=e.get("pairs"))


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(.01)


def say(ok, what):
    print(("ok   " if ok else "BUG  ") + what)


# Batch rename, then Undo with "Replace" (window.py's order of the pairs).
a, b = put("d/pic (2).jpg", "A"), put("d/zzz.jpg", "B")
pairs = [(ops.rename(p, ops.unique_name(os.path.dirname(p), f"pic ({n}).jpg", False, "number")), p) for n, p in enumerate((a, b), 1)]
run("move", pairs=pairs[::-1])        # as window.py hands them to Undo
left = sorted(open(os.path.join(R, "d", n)).read() for n in os.listdir(os.path.join(R, "d")))
say(left == ["A", "B"], f"undo of a batch rename keeps both files (contents left: {left})")

# Delete, Undo, Redo: the file must still be in the Recycle Bin with its origin.
redo = back(back(run("trash", [put("t/report.txt", "x")])))
origins = [e.extra.get("origin") for e in fs.list_trash() if e.name == "report.txt"]
say(bool(origins) and all(origins), f"redo of Delete can be restored from the Recycle Bin (origin: {origins})")

# Save As from search results must give back the file that was clicked.
put("home/notes.txt", "1"), put("home/work/notes.txt", "2")
asked = []
picker.message = lambda w, title, text, *a, **k: (asked.append(text), True)[1]
T.set_mode("light")
w = picker.PickerWindow({"mode": "save", "name": "", "folder": os.environ["HOME"]})
w.show()
pump(1)
w.go(fs.make_search("notes", os.path.join(os.environ["HOME"], "work")))
pump(2)
w.view.select_only(0)
pump(.3)
w.accept()
got = [os.path.relpath(p, R) for p in (w.answer or {}).get("paths", [])]
say(got in ([], ["home/work/notes.txt"]), f"Save As returns the clicked file (clicked home/work/notes.txt, got {got})")

# A typed name must survive a refresh of the folder.
put("home/work/other.txt", "o")
w = picker.PickerWindow({"mode": "save", "name": "other.txt", "folder": os.path.join(os.environ["HOME"], "work")})
w.show()
pump(1)
w.name.selectAll()
w.name.insert("new-report.txt")
w.typed = True
put("home/work/download.bin", "d")
pump(1.5)
say(w.name.text() == "new-report.txt", f"a typed name stays when the folder changes (now: {w.name.text()})")

# A move to another disk must not delete a source that changed after it was copied.
src, real_flush = put("usb/log.txt", "v1"), ops.flush
os.mkdir(os.path.join(R, "dst"))


def other_disk(*_):
    raise OSError(errno.EXDEV, "another disk")


def changed_meanwhile(folder):
    with open(src, "w") as f:
        f.write("v2")
    real_flush(folder)


real_rename, ops.os.rename, ops.flush = ops.os.rename, other_disk, changed_meanwhile
run("move", [src], os.path.join(R, "dst"))
ops.os.rename, ops.flush = real_rename, real_flush
say(os.path.exists(src), "a source that changed during a move is kept")

# A disk that can't save what it was given must not cost the originals.
src = put("usb/big.txt", "b")


def cannot_save(folder):
    raise OSError(errno.EIO, "Input/output error")


ops.os.rename, ops.flush = other_disk, cannot_save
run("move", [src], os.path.join(R, "dst"))
ops.os.rename, ops.flush = real_rename, real_flush
say(os.path.exists(src), "the source is kept when the other disk fails to save")

# Deleting for good must stop where another disk is connected.
put("m/own.txt", "o"), put("m/net/theirs.txt", "t")
real_mounts, ops.mount_points = ops.mount_points, lambda: {os.path.realpath(os.path.join(R, "m/net"))}
run("delete", [os.path.join(R, "m")])
ops.mount_points = real_mounts
say(os.path.exists(os.path.join(R, "m/net/theirs.txt")) and not os.path.exists(os.path.join(R, "m/own.txt")), "delete leaves a mounted folder alone")

# "Add an app" to Startup must not write over the person's own entry.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "settings"))
from winsettings import startup

mine = put("home/config/autostart/tool.desktop", "[Desktop Entry]\nType=Application\nName=Tool\nExec=tool --mine\nHidden=true\n")
startup.add(put("apps/tool.desktop", "[Desktop Entry]\nType=Application\nName=Tool\nExec=tool\n"))
text = open(mine).read()
say("--mine" in text and "Hidden" not in text, "adding a startup app keeps the person's own command and switches it on")

sys.stdout.flush()
shutil.rmtree(R, ignore_errors=True)
os._exit(0)
