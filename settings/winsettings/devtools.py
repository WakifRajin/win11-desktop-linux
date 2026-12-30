"""What "For developers" reads and writes: the SSH server, File Explorer's view settings, the default terminal. No Qt."""
import glob
import json
import os
import re

from . import packages, system

UNITS = ("ssh.service", "sshd.service", "ssh.socket", "sshd.socket")
KEY_FOLDER = "/etc/ssh"


def config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")


def units(text):
    """{unit: how it is set up} out of "systemctl list-unit-files"; other names of a unit are left out."""
    out = {}
    for line in (text or "").splitlines():
        part = line.split()
        if len(part) >= 2 and part[0] in UNITS and part[1] not in ("alias", "masked"):
            out[part[0]] = part[1]
    return out


def unit_to_start(found):
    """The socket where the system starts the server that way, else the service."""
    socket = next((u for u, how in found.items() if u.endswith(".socket") and how == "enabled"), None)
    return socket or next((u for u in found if u.endswith(".service")), next(iter(found), "ssh.service"))


def host_keys(done):
    """done([(kind, fingerprint)]) from the public halves of the server's keys."""
    paths = sorted(glob.glob(os.path.join(KEY_FOLDER, "ssh_host_*_key.pub")), key=lambda p: ("ed25519" not in p, p))
    found = []

    def step(left):
        if not left:
            return done(found)

        def got(text, error):
            m = re.match(r"\d+ (\S+) .*\((\w+)\)\s*$", (text or "").strip())
            if m:
                found.append((m.group(2), m.group(1)))
            step(left[1:])
        system.run(["ssh-keygen", "-lf", left[0]], got)
    step(paths)


# ------------------------------------------------------------------- File Explorer
def explorer_file():
    return os.path.join(config_home(), "win11-file-explorer", "settings.json")


def explorer_there():
    return os.path.exists(explorer_file()) or system.has("win11-file-explorer")


def explorer_get(key, default):
    try:
        with open(explorer_file(), encoding="utf-8") as f:
            return bool(json.load(f).get(key, default))
    except (OSError, ValueError, AttributeError):
        return default


def explorer_set(key, value):
    """Changes one value and keeps all others; raises OSError or ValueError."""
    path = explorer_file()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("The settings file of File Explorer is not in the expected form.")
    data[key] = value
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(path + ".tmp", path)


# ------------------------------------------------------------------------ terminal
def terminals():
    """[(desktop file, name)] of the installed terminal apps."""
    return sorted(((a.get_id(), a.get_display_name()) for a in packages.terminals()[0]), key=lambda t: t[1].casefold())


def default_terminal():
    return packages.terminals()[1] or ""


terminal_list, set_default_terminal = packages.terminal_list, packages.set_terminal
