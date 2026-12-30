"""Sharing folders: GNOME's file and media sharing, and Samba's own shares of a user. No Qt."""
import glob
import grp
import hashlib
import os
import re

from gi.repository import GLib

from . import system

USER, REALM = "guest", "Please log in as the user guest"         # as gnome-control-center and gnome-user-share have it
SYSTEM_RYGEL = "/etc/rygel.conf"
SPECIAL = {"@MUSIC@": GLib.UserDirectory.DIRECTORY_MUSIC, "@VIDEOS@": GLib.UserDirectory.DIRECTORY_VIDEOS, "@PICTURES@": GLib.UserDirectory.DIRECTORY_PICTURES}
USER_SHARE = ("/usr/libexec/gnome-user-share*", "/usr/lib/gnome-user-share*")


def user_share_there():
    return any(glob.glob(p) for p in USER_SHARE)


def config():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")


def _write(path, text, mode):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as f:
        os.fchmod(fd, mode)
        f.write(text)
    os.replace(path + ".tmp", path)


# --------------------------------------------------------------------------- the password of file sharing
def passwd_path():
    return os.path.join(config(), "user-share", "passwd")


def has_password():
    try:
        return os.path.getsize(passwd_path()) > 0
    except OSError:
        return False


def digest_line(password):
    """The line of an HTTP digest password file; the password itself is not kept."""
    return f"{USER}:{REALM}:{hashlib.md5(f'{USER}:{REALM}:{password}'.encode()).hexdigest()}"


def set_password(password):
    if system.DRY:
        system.log.append(["write", passwd_path()])
        return
    _write(passwd_path(), digest_line(password), 0o600)


# --------------------------------------------------------------------------- the folders of media sharing
def rygel_path():
    return os.path.join(config(), "rygel.conf")


def _text(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            return f.read()
    except OSError:
        return ""


def _uris(text):
    inside = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("["):
            inside = s == "[MediaExport]"
        elif inside and re.match(r"uris\s*=", s):
            return [x for x in s.split("=", 1)[1].split(";") if x]
    return None


def media_folders():
    """The entries of rygel's list, as written."""
    for path in (rygel_path(), SYSTEM_RYGEL):
        found = _uris(_text(path))
        if found is not None:
            return found
    return list(SPECIAL)


def folder_path(entry):
    """The folder an entry stands for."""
    if entry in SPECIAL:
        return GLib.get_user_special_dir(SPECIAL[entry]) or os.path.expanduser("~/" + entry.strip("@").title())
    if entry.startswith("file://"):
        try:
            return GLib.filename_from_uri(entry)[0]
        except GLib.Error:
            pass
    return entry


def with_uris(text, entries):
    """The file with the list of [MediaExport] replaced; everything else stays."""
    line = "uris=" + ";".join(entries) + "\n"
    out, inside, done = [], False, False
    for old in text.splitlines(keepends=True):
        s = old.strip()
        if s.startswith("["):
            inside = s == "[MediaExport]"
            out.append(old if old.endswith("\n") else old + "\n")
            if inside and not done and _uris(text) is None:
                out.append(line)
                done = True
            continue
        if inside and re.match(r"uris\s*=", s):
            old, done = line, True
        out.append(old)
    if not done:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out += ["[MediaExport]\n", line]
    return "".join(out)


def set_media_folders(entries):
    if any(";" in e or "\n" in e for e in entries):
        raise system.Failed("A folder whose name has “;” in it cannot be shared.")
    if system.DRY:
        system.log.append(["rygel-folders", *entries])
        return
    _write(rygel_path(), with_uris(_text(rygel_path()), entries), 0o644)


# --------------------------------------------------------------------------- Samba
def parse_usershares(text):
    """`net usershare info` -> [{name, path, writable, guests}]."""
    out = []
    for line in text.splitlines():
        m = re.fullmatch(r"\[(.*)\]", line.strip())
        if m:
            out.append({"name": m[1], "path": "", "writable": False, "guests": False})
        elif out and "=" in line:
            k, _, v = line.strip().partition("=")
            if k == "path":
                out[-1]["path"] = v
            elif k == "usershare_acl":
                out[-1]["writable"] = any(x.endswith(":F") or x.endswith(":f") for x in v.split(","))
            elif k == "guest_ok":
                out[-1]["guests"] = v.lower() == "y"
    return out


def bad_name(name, taken=()):
    """What is wrong with the name of a share, or ''."""
    if not name:
        return "Enter a name."
    if len(name) > 80:
        return "Use at most 80 characters."
    if re.search(r'[%<>*?|/\\+=;:",\x00-\x1f]', name) or name.startswith("-"):
        return 'Do not use % < > * ? | / \\ + = ; : " , and do not start with “-”.'
    if name.casefold() in ("global", "homes", "printers"):
        return "Samba keeps this name for itself."
    if name.casefold() in (t.casefold() for t in taken):
        return "A share with this name exists already."
    return ""


def share_command(name, path, writable, guests):
    return ["net", "usershare", "add", name, path, "", "Everyone:F" if writable else "Everyone:R", "guest_ok=y" if guests else "guest_ok=n"]


def outside_group(name="sambashare"):
    """True when this system has the group of those who may share folders and the user is not in it."""
    try:
        group = grp.getgrnam(name)
    except KeyError:
        return False
    return group.gr_gid not in os.getgroups()
