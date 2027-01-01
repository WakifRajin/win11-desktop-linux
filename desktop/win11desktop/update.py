"""New versions of the Windows 11 Desktop: looking for them, telling the user, and installing them.

They are the releases on GitHub. Looking sends nothing but the request itself. What was downloaded is
installed only if it is, byte for byte, the file that GitHub lists for the release. A package must also be
signed with the project's key, which install-update checks.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from gi.repository import Gio, GLib

from . import parts

REPO = "https://github.com/WakifRajin/win11-desktop-linux"
RELEASES = REPO + "/releases"
# The tests use a server of their own.
API = os.environ.get("WIN11_UPDATE_API") or "https://api.github.com/repos/WakifRajin/win11-desktop-linux/releases/latest"
GIT = os.environ.get("WIN11_UPDATE_GIT") or REPO + ".git"
FILES = os.environ.get("WIN11_UPDATE_FILES") or RELEASES + "/download/"

HELPER = "/usr/share/win11-desktop/install-update"
NOTES = Path(GLib.get_user_config_dir()) / "win11-desktop/update.json"
FOLDER = Path(GLib.get_user_cache_dir()) / "win11-desktop"
# Holds the version that a git copy has fetched but not installed yet. install.sh removes it.
PENDING = NOTES.parent / "install-pending"
INSTALLER = "win11-desktop-installer.run"
MOST = 200 * 1024 * 1024
DAY = 24 * 3600


class Trouble(Exception):
    """Something to tell the user, in their words."""


# -- what is known ----------------------------------------------------------------
def load():
    try:
        found = json.loads(NOTES.read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**new):
    data = {**load(), **new}
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=NOTES.parent, prefix=".update-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(name, NOTES)


def automatic():
    return load().get("automatic", True) is not False


def version():
    """The installed one. It is read each time, as an update changes it."""
    for path in (parts.HERE.parent / "VERSION", parts.ROOT / "VERSION"):
        if path.exists():
            return path.read_text(encoding="ascii").strip()
    return "unknown"


def numbers(text):
    """1.10.0 is newer than 1.9: compared as numbers. None when it is not a version."""
    found = re.fullmatch(r"v?(\d{1,6}(?:\.\d{1,6}){0,3})", text or "")
    if not found:
        return None
    got = [int(n) for n in found.group(1).split(".")]
    return tuple(got + [0] * (4 - len(got)))


def newer(a, b):
    a, b = numbers(a), numbers(b)
    return bool(a and b and a > b)


def offered():
    """The release to update to, from the last look, or None."""
    latest = load().get("latest")
    if not isinstance(latest, dict):
        return None
    return latest if newer(latest.get("version"), version()) or unfinished(latest.get("version")) else None


def unfinished(release):
    """Whether this git copy has that version's files, but its installation did not get to the end."""
    try:
        return PENDING.read_text(encoding="ascii").strip() == release == version() and kind() == "folder"
    except (OSError, ValueError):
        return False


def kind():
    """How this copy was installed, which decides how it is updated."""
    if parts.PACKAGED:
        return "package"
    if (parts.ROOT / "BUNDLE").exists():
        return "bundle"
    return "folder" if (parts.ROOT / ".git").exists() and shutil.which("git") else "copy"


def file_of(release):
    """What this copy is updated with: url, size and sha256, or nothing."""
    return {"package": release, "bundle": release.get("installer") or {}}.get(kind(), {})


# -- looking ------------------------------------------------------------------------
def _open(url, seconds=20):
    ask = urllib.request.Request(url, headers={"User-Agent": "win11-desktop", "Accept": "application/vnd.github+json, */*"})
    try:
        return urllib.request.urlopen(ask, timeout=seconds)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Trouble("GitHub is busy. Try again in an hour.") from e
        raise Trouble(f"GitHub answered with an error ({e.code}). Try again later.") from e
    except (OSError, ValueError) as e:
        raise Trouble("GitHub could not be reached. Check your internet connection.") from e


def understand(data):
    """What matters of GitHub's answer."""
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str) or not numbers(tag) or data.get("draft") or data.get("prerelease"):
        raise Trouble("GitHub's answer was not understood. Try again later.")
    found = {"version": tag.lstrip("v"), "tag": tag, "notes": str(data.get("body") or "")[:20000]}
    for a in data.get("assets") or []:
        digest, url = str(a.get("digest") or ""), str(a.get("browser_download_url") or "")
        if not (re.fullmatch(r"sha256:[0-9a-f]{64}", digest) and url.startswith(FILES) and 0 < int(a.get("size") or 0) <= MOST):
            continue
        file = {"url": url, "size": int(a["size"]), "sha256": digest[7:]}
        if a.get("name") == f"win11-desktop_{found['version']}_all.deb":
            found.update(file)
        elif a.get("name") == f"win11-desktop_{found['version']}_all.deb.sig" and file["size"] <= 65536:
            found["signature"] = file
        elif a.get("name") == INSTALLER:
            found["installer"] = file
    return found


def look():
    """Asks GitHub for the newest release. Returns it if it is newer than this one, else None."""
    with _open(API) as answer:
        try:
            latest = understand(json.loads(answer.read(4 * 1024 * 1024)))
        except (ValueError, TypeError, AttributeError) as e:
            raise Trouble("GitHub's answer was not understood. Try again later.") from e
        except OSError as e:
            raise Trouble("The connection to GitHub broke off. Try again.") from e
    save(latest=latest, looked=int(time.time()))
    return offered()


# -- installing ---------------------------------------------------------------------
def download(release, progress=lambda part: None, stopped=lambda: False):
    """Returns the path of the package or the installer, once it is proven to be the right one."""
    version, bundle, release = release["version"], kind() == "bundle", file_of(release)
    if not release.get("url") or not bundle and not release.get("signature"):
        raise Trouble("This release has no package to install by itself. Install it from its page on GitHub.")
    FOLDER.mkdir(parents=True, exist_ok=True)
    clean()
    path = FOLDER / f"win11-desktop_{version}{'.run' if bundle else '_all.deb'}"
    try:
        _fetch(release, path, progress, stopped)
        if not bundle:
            _fetch(release["signature"], signature_of(path), stopped=stopped)
    except Trouble:
        clean()
        raise
    return path


def signature_of(path):
    return Path(str(path) + ".sig")


def _fetch(release, path, progress=lambda part: None, stopped=lambda: False):
    part, seen, total = Path(str(path) + ".part"), hashlib.sha256(), 0
    try:
        with _open(release["url"], 30) as answer, open(part, "wb") as f:
            while True:
                block = answer.read(65536)
                if not block:
                    break
                if stopped():
                    raise Trouble("")
                total += len(block)
                if total > release["size"]:
                    break
                seen.update(block)
                f.write(block)
                progress(total / release["size"])
        if total != release["size"] or seen.hexdigest() != release["sha256"]:
            raise Trouble("The download was damaged on its way, so nothing was installed. Try again.")
        os.replace(part, path)
    except OSError as e:
        raise Trouble("Your disk is full." if getattr(e, "errno", 0) == 28 else "The download broke off. Try again.") from e
    finally:
        part.unlink(missing_ok=True)


def clean():
    for old in FOLDER.glob("win11-desktop_*"):
        old.unlink(missing_ok=True)


def _run(args, **more):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8"}
    try:
        done = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env, **more)
    except OSError as e:
        return 1, str(e)
    return done.returncode, (done.stderr.strip() or done.stdout.strip())


def install_package(path):
    if not shutil.which("pkexec"):
        raise Trouble(f"To install it, run this in a terminal:\nsudo apt install '{path}'")
    code, text = _run(["pkexec", HELPER, str(path), str(signature_of(path))])
    if code in (126, 127) and not text.startswith("install-update:"):
        raise Trouble("" if "dismissed" in text else "It needs the password of an administrator. Nothing was changed.")
    if code:
        last = [line for line in text.splitlines() if line.startswith(("install-update:", "E:"))]
        raise Trouble("The update was not installed.\n" + "\n".join(last[-3:] or text.splitlines()[-3:]).replace("install-update: ", ""))
    clean()


def install_bundle(path):
    """The copy in the home folder that the installer made. It needs no password."""
    code, text = _run(["bash", str(path), "--update"])
    if code:
        raise Trouble("The update was not installed.\n" + "\n".join(text.splitlines()[-3:]))
    clean()


def install_folder(release):
    """A copy of the project made with git. Changes of one's own in it are never touched."""
    git = ["git", "-C", str(parts.ROOT)]
    code, text = _run(git + ["status", "--porcelain", "--untracked-files=no"])
    if code:
        raise Trouble(f"Git could not read {parts.ROOT}.\n{text}")
    if text:
        raise Trouble(f"Files in {parts.ROOT} were changed, and an update would mix with that. Commit or undo your changes first.")
    tag = f"refs/tags/{release['tag']}"
    code, text = _run(git + ["fetch", "--quiet", "--no-tags", GIT, f"{tag}:{tag}"])
    if code:
        raise Trouble("The new version could not be fetched.\n" + text)
    code, text = _run(git + ["merge", "--quiet", "--ff-only", tag])
    if code:
        raise Trouble(f"{parts.ROOT} has commits of its own, so it was left as it is. Update it yourself with git.\n{text[-300:]}")
    # The files are new from here on, so the version alone would no longer offer it after a failure.
    PENDING.parent.mkdir(parents=True, exist_ok=True)
    PENDING.write_text(release["version"] + "\n", encoding="ascii")
    code, text = _run([str(parts.ROOT / "install.sh"), "--off"])
    if code:
        raise Trouble("The new version was fetched, but its installation failed. Run ./install.sh to see why.\n" + text[-400:])
    PENDING.unlink(missing_ok=True)


def install(release, progress=lambda part: None, stopped=lambda: False, ready=lambda: None):
    """Everything from the download on. ready() is called once it can no longer be stopped."""
    how = kind()
    if how == "copy":
        raise Trouble(f"This copy was not made with git or a package. Get the new version from {RELEASES}/latest")
    if how == "package":
        path = download(release, progress, stopped)
        ready()
        install_package(path)
    elif how == "bundle":
        path = download(release, progress, stopped)
        ready()
        install_bundle(path)
    else:
        ready()
        install_folder(release)
    if numbers(version()) != numbers(release["version"]):
        raise Trouble("The update did not arrive. Try again, or install it from GitHub.")
    save(told={})
    try:
        parts.keep_way_back(forget=False)       # copies the clean-up as the new version has it
    except OSError as exc:
        print(exc, file=sys.stderr)
    # The new version starts its own desktop icons; the taskbar follows at the next login.
    _run([parts.command("win11-file-explorer", "file-explorer/file-explorer"), "--desktop-restart"])


# -- telling the user ---------------------------------------------------------------
def window_command(*more):
    return [parts.command("win11-desktop", "desktop/win11-desktop"), "--update", *more]


def open_window(*more):
    """Not as a part of the background service, whose end would close it."""
    args = window_command(*more)
    if shutil.which("systemd-run") and os.path.exists(os.path.join(GLib.get_user_runtime_dir(), "systemd/private")):
        args = ["systemd-run", "--user", "--scope", "--quiet", "--collect", *args]
    subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL)


def due(now, data, new):
    """Once for each version, and again the next day, or three days after Later."""
    told = data.get("told") or {}
    if told.get("version") != new["version"]:
        return True
    return not 0 <= now - told.get("when", 0) < (3 if told.get("later") else 1) * DAY


def tell(new):
    """Shows the notification and waits for the answer. Returns what was chosen, or None."""
    bus, loop, chosen = Gio.bus_get_sync(Gio.BusType.SESSION), GLib.MainLoop(), []
    where = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications")
    mine = [None]

    def heard(_bus, _sender, _path, _iface, signal, args):
        ident, what = args.unpack()
        if ident == mine[0]:
            if signal == "ActionInvoked":
                chosen.append(what)
            GLib.timeout_add(100, loop.quit)
    bus.signal_subscribe(where[0], where[2], None, where[1], None, Gio.DBusSignalFlags.NONE, heard)
    text = f"Windows 11 Desktop {new['version']} is ready to install. You have {version()}."
    hints = {"desktop-entry": GLib.Variant("s", "win11-desktop"), "urgency": GLib.Variant("y", 1)}
    mine[0] = bus.call_sync(*where, "Notify", GLib.Variant("(susssasa{sv}i)", (
        "Windows 11 Desktop", 0, "win11-desktop", "Update available", text,
        ["default", "Open", "install", "Update now", "later", "Later"], hints, -1)), None, Gio.DBusCallFlags.NONE, 10000, None).unpack()[0]
    GLib.timeout_add_seconds(12 * 3600, loop.quit)
    loop.run()
    return chosen[0] if chosen else None


def background():
    """Run by the timer every few hours. Looks once a day and tells about a version once."""
    if not automatic() or not any(p.is_on() for p in parts.PARTS):
        return 0
    data, now = load(), time.time()
    if not 0 <= now - data.get("looked", 0) < 20 * 3600:
        try:
            look()
        except Trouble as e:
            print(e, file=sys.stderr)       # the next run tries again
    new = offered()
    if not new or not due(now, load(), new):
        return 0
    save(told={"version": new["version"], "when": int(now)})
    try:
        answer = tell(new)
    except GLib.Error as e:
        print(e.message, file=sys.stderr)
        return 0
    if answer == "later":
        save(told={"version": new["version"], "when": int(time.time()), "later": True})
    elif answer:
        open_window(*(["--now"] if answer == "install" else []))
    return 0


# -- in a terminal ------------------------------------------------------------------
def terminal(args):
    if args == ["auto", "on"] or args == ["auto", "off"]:
        save(automatic=args[1] == "on")
        print("New versions are looked for once a day." if automatic() else "New versions are looked for only when you ask.")
        return 0
    if args not in ([], ["--check"]):
        print("Usage: win11-desktop update [--check | auto on | auto off]", file=sys.stderr)
        return 2
    try:
        new = look()
        if not new:
            print(f"Windows 11 Desktop {version()} is the newest version.")
            return 0
        print(f"Version {new['version']} is available. You have {version()}.\n{RELEASES}/tag/{new['tag']}")
        if args:
            return 0
        print("Installing it…", flush=True)
        install(new)
        print(f"Version {version()} is installed. Log out and in again to start the new taskbar.")
        return 0
    except Trouble as e:
        print(str(e) or "Nothing was changed.", file=sys.stderr)
        return 1
