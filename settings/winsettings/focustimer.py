"""Ends a focus session, also when Settings is closed: it turns do not disturb off again.

Runs by itself, started by the Focus page and, after a restart, from the autostart folder. It never turns do not
disturb on. The session is in a file; when that file names another session, or none, this program leaves.
"""
import sys

if __name__ == "__main__":
    sys.path.pop(0)         # run as a file: the modules beside it must not hide others

import fcntl
import json
import os
import subprocess
import shutil
import time

SCHEMA = "org.gnome.desktop.notifications"
memory = None               # a dict instead of the file, for trying out without changing anything


def folder():
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "win11-settings")


def autostart():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", "win11-focus-end.desktop")


def read():
    """{"minutes": last length chosen, "token", "ends", "before": banners were shown}; the last three while one runs."""
    if memory is not None:
        return dict(memory)
    try:
        with open(folder() + "/focus.json", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data):
    global memory
    if memory is not None:
        memory = dict(data)
        return
    os.makedirs(folder(), exist_ok=True)
    temp = folder() + "/focus.json.new"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(temp, folder() + "/focus.json")


def running(data):
    return bool(data.get("token")) and isinstance(data.get("ends"), (int, float))


def _quoted(text):
    """One argument of an Exec line, as the desktop entry rules want it."""
    for c in ("\\", '"', "`", "$"):
        text = text.replace(c, "\\" + c)
    return '"' + text.replace("\\", "\\\\").replace("%", "%%") + '"'


def remember_login(on):
    """While a session runs, the next sign-in starts this program again: a restart must not leave do not disturb on."""
    if memory is not None:
        return
    try:
        if not on:
            os.remove(autostart())
            return
        os.makedirs(os.path.dirname(autostart()), exist_ok=True)
        with open(autostart(), "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=End focus session\nNoDisplay=true\n"
                    f"Exec={_quoted(sys.executable)} {_quoted(os.path.abspath(__file__))}\n")
    except OSError:
        pass


def finish(banners_shown, show_banners, data):
    """Puts do not disturb back and forgets the session. banners_shown: the setting now; show_banners(): turns banners on.

    Only when they were on before and are still off: what the user changed during the session stays.
    """
    if data.get("before") and not banners_shown:
        show_banners()
    save({"minutes": data.get("minutes", 30)})
    remember_login(False)


def begin(minutes, banners_shown, hide_banners):
    """Returns the token of the new session. Somebody has to wait for its end: see wait_elsewhere."""
    now = time.time()
    token = int(now * 1000)
    # Written first: whatever goes wrong afterwards, there is a note that do not disturb must go off again.
    save({"minutes": minutes, "token": token, "ends": now + minutes * 60, "before": bool(banners_shown)})
    remember_login(True)
    hide_banners()
    return token


def command(words):
    """start MINUTES, or stop: for the calendar of the taskbar."""
    from gi.repository import Gio
    s, data = Gio.Settings.new(SCHEMA), read()
    if running(data):
        finish(s.get_boolean("show-banners"), lambda: s.set_boolean("show-banners", True), data)
    if words[0] == "start":
        begin(min(240, max(5, int(words[1]))), s.get_boolean("show-banners"), lambda: s.set_boolean("show-banners", False))
    Gio.Settings.sync()
    if words[0] == "start":
        args = [sys.executable, os.path.abspath(__file__)]
        if not shutil.which("systemd-run") or subprocess.run(["systemd-run", "--user", "--collect", "--quiet", "--description=Focus session", "--", *args],
                                                             check=False, stderr=subprocess.DEVNULL).returncode:
            subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL)


def main():
    data = read()
    if not running(data):
        remember_login(False)
        return
    token = data["token"]
    os.makedirs(folder(), exist_ok=True)
    path = f"{folder()}/focus-{int(token)}.lock"
    with open(path, "w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return          # another one is already waiting for this session
        try:
            wait_and_end(token)
        finally:
            os.remove(path)


def wait_and_end(token):
    from gi.repository import Gio
    while True:
        data = read()
        if not running(data) or data["token"] != token:
            return
        left = data["ends"] - time.time()
        if left <= 0:
            break
        # Short naps and the clock on the wall: time asleep counts, and stopping is noticed.
        time.sleep(min(5, left + .05))
    s = Gio.Settings.new(SCHEMA)
    finish(s.get_boolean("show-banners"), lambda: s.set_boolean("show-banners", True), data)
    Gio.Settings.sync()
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Focus", "Your focus session is over", f"{data.get('minutes', 30)} minutes done."], timeout=10, check=False)


if __name__ == "__main__":
    command(sys.argv[1:]) if sys.argv[1:2] in (["start"], ["stop"]) else main()
