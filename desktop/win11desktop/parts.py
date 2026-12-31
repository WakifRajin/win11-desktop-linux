"""The parts of the Windows 11 Desktop, and switching each on and off for the current user."""
import functools
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from gi.repository import Gio, GLib

from . import leftovers

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                  # the project folder, or /usr/share
PACKAGED = ROOT == Path("/usr/share")


def command(name, folder):
    """The command of a part: the one in PATH, or the file in the project folder."""
    found = shutil.which(name) or shutil.which(name, path=f"{Path.home()}/.local/bin:/usr/bin")
    return found or str(ROOT / folder)


def run(*args):
    done = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    text = "\n".join(t for t in (done.stdout.strip(), done.stderr.strip()) if t)
    return done.returncode == 0, text


def desktops():
    return [d for d in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if d]


@functools.lru_cache(maxsize=None)
def gnome_release():
    """The version of GNOME Shell as it is, such as 46.2, or None when this is not a GNOME desktop."""
    if "GNOME" not in [d.upper() for d in desktops()]:
        return None
    try:
        found = re.search(r"\d+(\.\w+)*", run("gnome-shell", "--version")[1])
    except OSError:
        return None
    return found.group() if found else None


def gnome_version():
    """The major version of it."""
    release = gnome_release()
    return int(release.split(".")[0]) if release else None


TESTED = {("ubuntu", "24.04"), ("ubuntu", "26.04"), ("debian", "13"), ("fedora", "45"), ("arch", "")}      # what all is tested on


def span(versions):
    """46, 47, 48 as “46 to 48”."""
    found = sorted((v for v in versions if v.isdigit()), key=int)
    return " to ".join(dict.fromkeys((found[0], found[-1]))) if found else ""


def computer():
    """What this runs on and how well that is supported: (name, what it is, good or not, more about it)."""
    try:
        system = dict(line.rstrip().split("=", 1) for line in open("/etc/os-release", encoding="utf-8") if "=" in line)
    except OSError:
        system = {}
    system = {k: v.strip("\"'") for k, v in system.items()}
    tested = (system.get("ID"), "" if system.get("ID") == "arch" else system.get("VERSION_ID", "")) in TESTED
    made_for = PARTS[0].made_for()
    needs = f"GNOME {span(made_for)}".strip()
    release, version = gnome_release(), gnome_version()
    fits = bool(version) and (str(version) in made_for or not made_for)
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    return (
        ("System", system.get("PRETTY_NAME", "Linux"), tested, "Tested" if tested else "Not tested, but it should work"),
        ("Desktop", f"GNOME {release}" if release else next(iter(desktops()), "Unknown"), fits, "Supported" if fits else f"The taskbar needs {needs}"),
        ("Session", {"x11": "X11", "wayland": "Wayland"}.get(session, "Unknown"), session in ("x11", "wayland"),
         {"wayland": "Supported", "x11": "Supported, but sharper on Wayland at 125–175%"}.get(session, "Needs Wayland or X11")),
    )


def supports():
    made_for = PARTS[0].made_for()
    return (f"The taskbar needs GNOME {span(made_for) or '46 or newer'}, on Wayland or X11. Tested on Ubuntu 24.04 and 26.04, Debian 13, Fedora 45 and Arch Linux. "
            "File Explorer and Task Manager are meant for other desktops too, but untested there.")


class Part:
    needs_login = False

    def missing(self):
        """Why this part cannot be used here, or an empty text."""
        return ""

    def left_behind(self):
        """Something of it is still in place although it is off."""
        return False


class Taskbar(Part):
    id, title, icon = "taskbar", "Taskbar", "win11-desktop"
    text = "Start, apps, quick settings and calendar in one bar, plus snap layouts. Replaces the dock and top bar"

    def _extension(self):
        for base in (GLib.get_user_data_dir(), "/usr/share"):
            path = Path(base, "gnome-shell/extensions", leftovers.TASKBAR, "metadata.json")
            if path.exists():
                return json.loads(path.read_text())
        return None

    def made_for(self):
        return (self._extension() or {}).get("shell-version", [])

    def missing(self):
        version = gnome_version()
        if version is None:
            return "Needs the GNOME desktop, for example Ubuntu"
        extension = self._extension()
        if not extension:
            return "Not installed"
        if str(version) not in extension["shell-version"]:
            return f"Made for GNOME {span(extension['shell-version'])}. This computer has GNOME {version}"
        return ""

    def is_on(self):
        shell = leftovers.settings("org.gnome.shell")
        return bool(shell) and leftovers.TASKBAR in shell.get_strv("enabled-extensions") \
            and leftovers.TASKBAR not in shell.get_strv("disabled-extensions")

    @property
    def needs_login(self):
        """GNOME finds new extensions only when it starts."""
        if not self.is_on() or self.missing():
            return False
        try:
            info = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
                "org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell.Extensions", "GetExtensionInfo",
                GLib.Variant("(s)", (leftovers.TASKBAR,)), None, Gio.DBusCallFlags.NO_AUTO_START, 3000).unpack()[0]
        except GLib.Error:
            return True
        return "state" not in info

    def _tool(self, what):
        return run(command("win11-taskbar", "taskbar/win11-taskbar"), what)

    def on(self):
        return self._tool("on")

    def off(self):
        return self._tool("off")


class Explorer(Part):
    id, title, icon = "file-explorer", "File Explorer", "win11-file-explorer"
    text = "Opens your folders, and “Show in folder”, Open and Save As windows of other apps"

    # Only the file managers that desktops pin by themselves make way.
    REPLACES = ("org.gnome.Nautilus.desktop", "nemo.desktop")

    def is_on(self):
        info = Gio.AppInfo.get_default_for_type("inode/directory", False)
        return bool(info) and info.get_id() == leftovers.EXPLORER

    def _tool(self, what):
        return run(command("win11-file-explorer", "file-explorer/file-explorer"), what)

    def on(self):
        good, text = self._tool("--make-default")
        shell = leftovers.settings("org.gnome.shell")
        if good and shell:
            pins = shell.get_strv("favorite-apps")
            old = next((p for p in pins if p in self.REPLACES), None)
            if old and leftovers.EXPLORER not in pins:
                leftovers.save(pin_replaced=old)
                shell.set_strv("favorite-apps", [leftovers.EXPLORER if p == old else p for p in pins])
                Gio.Settings.sync()
        return good, text

    def left_behind(self):
        # “Show in folder” and the Open and Save windows stay when another program later takes the folders.
        ours = (leftovers.EXPLORER_SERVICE, leftovers.PICKER_SERVICE, leftovers.PICKER_FOLDER, leftovers.PICKER_DROP_IN)
        return any(os.path.lexists(path) for path in ours)

    def off(self):
        leftovers.unpin_explorer()
        return self._tool("--undo-default")


class DesktopIcons(Part):
    id, title, icon = "desktop-icons", "Desktop", "win11-file-explorer"
    text = "Windows 11 style icons and right-click menu"

    def missing(self):
        return "" if gnome_version() else "Needs the GNOME desktop, for example Ubuntu"

    def is_on(self):
        # What File Explorer's --desktop-status looks at, without starting it.
        return leftovers.ICONS_AUTOSTART.exists()

    def _tool(self, what):
        return run(command("win11-file-explorer", "file-explorer/file-explorer"), what)

    def on(self):
        return self._tool("--desktop-on")

    def off(self):
        return self._tool("--desktop-off")


class TaskManager(Part):
    id, title, icon = "task-manager", "Task Manager", "win11-task-manager"
    text = "Processes, performance and startup apps. Ctrl+Shift+Esc"

    def missing(self):
        return "" if leftovers.settings(leftovers.KEYS) else "Is in your apps. The shortcut Ctrl+Shift+Esc needs GNOME"

    def is_on(self):
        return leftovers.shortcut_is_on()

    def on(self):
        mine = Gio.Settings.new_with_path(leftovers.KEYS + ".custom-keybinding", leftovers.SLOT)
        mine.set_string("name", "Task Manager")
        mine.set_string("command", command("win11-task-manager", "task-manager/task-manager"))
        mine.set_string("binding", "<Control><Shift>Escape")
        keys = leftovers.settings(leftovers.KEYS)
        have = keys.get_strv("custom-keybindings")
        if leftovers.SLOT not in have:
            keys.set_strv("custom-keybindings", have + [leftovers.SLOT])
        Gio.Settings.sync()
        return True, "Ctrl+Shift+Esc opens Task Manager."

    def off(self):
        leftovers.drop_shortcut()
        return True, "Ctrl+Shift+Esc no longer opens Task Manager."


PARTS = (Taskbar(), Explorer(), DesktopIcons(), TaskManager())


def by_id(name):
    return next(p for p in PARTS if p.id == name)


def keep_way_back(forget=True):
    """See leftovers.py. install.sh --remove does the same itself, so only the package needs this.
    With forget off, a way back that is there is only renewed, never taken away: an update may bring a better one."""
    if not PACKAGED:
        return
    if any(p.is_on() or p.left_behind() for p in PARTS) or not forget and leftovers.COPY.exists():
        leftovers.FOLDER.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / "leftovers.py", leftovers.COPY)
        leftovers.AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        # The path is quoted twice: for the desktop entry and for the string it is in.
        path = str(leftovers.COPY)
        for char in '\\"`$':
            path = path.replace(char, "\\" + char)
        path = path.replace("\\", "\\\\").replace("%", "%%")
        leftovers.AUTOSTART.write_text(
            "[Desktop Entry]\nType=Application\nName=Windows 11 Desktop clean-up\n"
            "Comment=Brings the old dock back if the Windows 11 Desktop was uninstalled\n"
            f'Exec=/usr/bin/python3 "{path}"\nNoDisplay=true\n')
    elif forget:
        leftovers.AUTOSTART.unlink(missing_ok=True)
        leftovers.COPY.unlink(missing_ok=True)


def switch(part, on):
    """Returns whether it worked and what to tell the user."""
    why = part.missing()
    if on and why:
        return False, f"{part.title}: {why}."
    good, text = part.on() if on else part.off()
    leftovers.save(asked=True)
    keep_way_back()
    return good, text
