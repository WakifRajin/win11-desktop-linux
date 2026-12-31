"""Autostart entries: the .desktop files in ~/.config/autostart and /etc/xdg/autostart. No Qt in here.

Turning an entry off writes Hidden=true, which the autostart standard defines for it. A system entry is never
changed; a copy in the user's own folder overrides it, and turning it on again removes that copy.
"""
import os
import re
import shutil

from .packages import parse_entry, split_command, program_of


def user_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")


def system_dirs():
    return [os.path.join(d, "autostart") for d in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d]


def desktops():
    return [d for d in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":") if d]


class Item:
    __slots__ = ("file", "path", "system_path", "name", "comment", "icon", "command", "program", "enabled", "hidden", "reason", "delay")

    @property
    def source(self):
        return "System" if self.system_path else "User"

    @property
    def status(self):
        return "Disabled" if not self.enabled else "Not used here" if self.reason else "Enabled"


def switched_on(d):
    return d.get("Hidden", "").lower() != "true" and d.get("X-GNOME-Autostart-enabled", "").lower() != "false"


def why_not(d):
    """Why this desktop would skip an entry that is switched on, or ''."""
    here = set(desktops())
    only, never = (set(filter(None, d.get(k, "").split(";"))) for k in ("OnlyShowIn", "NotShowIn"))
    if only and not only & here:
        return "Starts only on " + ", ".join(sorted(only))
    if never & here:
        return "Does not start on " + ", ".join(sorted(never & here))
    test = d.get("TryExec")
    if test and not (os.access(test, os.X_OK) if test.startswith("/") else shutil.which(test)):
        return "The program is not installed"
    program = program_of(split_command(d.get("Exec", "")))
    if program and not (os.access(program, os.X_OK) if program.startswith("/") else shutil.which(program)):
        return "The program was not found"
    return ""


def items():
    out = {}
    own = user_dir()
    for d in [own] + system_dirs():
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            path = os.path.join(d, n)
            if not n.endswith(".desktop") or not os.path.isfile(path):
                continue
            if n in out:
                if out[n].system_path is None and d != own:
                    out[n].system_path = path
                continue
            try:
                e = parse_entry(path)
            except OSError:
                continue
            i = out[n] = Item()
            i.file, i.path, i.system_path = n, path, None if d == own else path
            i.enabled = switched_on(e)
            i.name, i.comment, i.icon, i.command = e.get("Name", n[:-8]), e.get("Comment", ""), e.get("Icon", ""), e.get("Exec", "")
            i.program = program_of(split_command(i.command))
            i.delay = int(e.get("X-GNOME-Autostart-Delay", "0")) if e.get("X-GNOME-Autostart-Delay", "0").isdigit() else 0
            i.hidden = e.get("NoDisplay") == "true" and d != own
            i.reason = why_not(e) if e.get("Exec") else ""
    for i in out.values():      # an override of a hidden system entry is as hidden as the original
        if i.system_path and i.path != i.system_path:
            try:
                i.hidden = parse_entry(i.system_path).get("NoDisplay") == "true"
                i.name = i.name if i.name != i.file[:-8] else parse_entry(i.system_path).get("Name", i.name)
            except OSError:
                pass
    return sorted(out.values(), key=lambda i: i.name.casefold())


def with_keys(text, changes):
    """The file's text with keys of [Desktop Entry] set, or removed when the value is None. The rest stays as it is."""
    out, inside, at, left = [], False, None, dict(changes)
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s.startswith("["):
            inside = s == "[Desktop Entry]"
            out.append(line)
            if inside:
                at = len(out)
            continue
        m = re.match(r"([A-Za-z0-9-]+)\s*=", s)
        if inside and m and m.group(1) in changes:
            v = left.pop(m.group(1), None)
            if v is None:
                continue
            line = f"{m.group(1)}={v}\n"
        out.append(line)
        if inside and s:
            at = len(out)
    if at is None:
        raise ValueError("This is not a valid autostart entry.")
    if out and not out[at - 1].endswith("\n"):
        out[at - 1] += "\n"
    out[at:at] = [f"{k}={v}\n" for k, v in left.items() if v is not None]
    return "".join(out)


def set_enabled(item, on):
    """Switches an entry on or off. Raises OSError or ValueError."""
    own = os.path.join(user_dir(), item.file)
    source = own if os.path.exists(own) else item.system_path
    with open(source, encoding="utf-8", errors="surrogateescape", newline="") as f:
        text = f.read()
    has = parse_entry(source)
    if on:
        changes = {"Hidden": None}
        if "X-GNOME-Autostart-enabled" in has:
            changes["X-GNOME-Autostart-enabled"] = "true"
    else:
        changes = {"Hidden": "true"}
        if "X-GNOME-Autostart-enabled" in has:
            changes["X-GNOME-Autostart-enabled"] = "false"
    text = with_keys(text, changes)
    if on and item.system_path and source == own and switched_on(parse_entry(item.system_path)):
        with open(item.system_path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            original = f.read()
        if text == original or text == with_keys(original, {"Hidden": None}):
            os.remove(own)          # nothing left but a copy of the system's entry
            return
    _write(own, text)


def _write(own, text):
    os.makedirs(user_dir(), exist_ok=True)
    tmp = own + ".tmp"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)
    if os.path.exists(own):
        shutil.copymode(own, tmp)
    os.replace(tmp, own)


def add(path):
    """Starts the app of this .desktop file with the session."""
    name = os.path.basename(path)
    if os.path.exists(os.path.join(user_dir(), name)):     # the person's own entry is only switched on, never written over
        item = next((i for i in items() if i.file == name), None)
        if item:
            set_enabled(item, True)
        return
    with open(path, encoding="utf-8", errors="surrogateescape") as f:
        text = with_keys(f.read(), {"Hidden": None, "X-GNOME-Autostart-enabled": None, "NoDisplay": None})
    os.makedirs(user_dir(), exist_ok=True)
    with open(os.path.join(user_dir(), name), "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)


def set_delay(item, seconds):
    """Seconds that the session waits before it starts the entry. Raises OSError or ValueError."""
    own = os.path.join(user_dir(), item.file)
    source = own if os.path.exists(own) else item.system_path
    with open(source, encoding="utf-8", errors="surrogateescape", newline="") as f:
        text = f.read()
    _write(own, with_keys(text, {"X-GNOME-Autostart-Delay": str(int(seconds)) if seconds else None}))


def honors_delay(path="/usr/share/gnome/gnome-version.xml"):
    """GNOME 49 hands autostart to systemd, which does not wait."""
    try:
        with open(path, encoding="utf-8") as f:
            m = re.search(r"<platform>(\d+)</platform>", f.read())
    except OSError:
        return "GNOME" in desktops()
    return bool(m) and int(m.group(1)) < 49


def set_for_app(file, entry, on):
    """The switch in an app's options: its own desktop file starts it, or no longer does."""
    item = next((i for i in items() if i.file == file), None)
    if item is None:
        if on:
            add(entry)
    elif on or item.system_path:
        set_enabled(item, on)
    else:
        remove(item)


def remove(item):
    """Only for entries that the person added: the system's own are only switched off."""
    if item.system_path:
        raise ValueError("This entry belongs to the system.")
    os.remove(os.path.join(user_dir(), item.file))


def bad_command(command):
    """What is wrong with a command line, or ''."""
    if "\n" in command or "\r" in command:
        return "The command must be one line."
    program = program_of(split_command(command))
    if not program:
        return "Enter a program."
    if not (os.access(program, os.X_OK) if program.startswith("/") else shutil.which(program)):
        return "This program was not found."
    return ""


def add_command(name, command):
    name = " ".join(name.split())
    stem = "win11-" + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "command")
    file, n = stem + ".desktop", 2
    while os.path.exists(os.path.join(user_dir(), file)):
        file, n = f"{stem}-{n}.desktop", n + 1
    # A single % would be read as a field code.
    command = command.strip().replace("%", "%%")
    _write(os.path.join(user_dir(), file), f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\n")
