"""The fonts of this computer: listing, installing into your own folder, removing from it. No Qt."""
import filecmp
import os
import shutil
import subprocess

from gi.repository import Gio, GLib

from . import system

KINDS = (".ttf", ".otf", ".ttc", ".otc")


def folder():
    """Where fonts are installed."""
    return os.path.join(GLib.get_user_data_dir(), "fonts")


def own(path):
    """Whether this file is in your own font folders and may be removed."""
    path = os.path.abspath(path)
    return any(path.startswith(os.path.abspath(d) + os.sep) for d in (folder(), os.path.join(GLib.get_home_dir(), ".fonts")))


def _read(args):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace", timeout=60).stdout


def understand(text):
    """{family: {"styles": {style: file}, "files": every file of the family, "mono": bool}} from fc-list's lines."""
    out = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) != 4 or not parts[0] or parts[0].startswith("."):
            continue
        family, style, path, spacing = parts
        entry = out.setdefault(family, {"styles": {}, "files": set(), "mono": False})
        entry["styles"].setdefault(style or "Regular", path)
        entry["files"].add(path)
        entry["mono"] = entry["mono"] or spacing == "100"
    return dict(sorted(out.items(), key=lambda x: x[0].casefold()))


def listing():
    """For a thread."""
    return understand(_read(["fc-list", "--format", "%{family[0]}\t%{style[0]}\t%{file}\t%{spacing}\n"]))


def _refresh(where):
    subprocess.run(["fc-cache", "-f", where], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


def install(paths):
    """Copies font files into your folder. Returns (installed files, [(file name, why not)]). For a thread."""
    done, bad = [], []
    for source in paths:
        name = os.path.basename(source)
        if not name.lower().endswith(KINDS) or not os.path.isfile(source):
            bad.append((name, "not a font file"))
            continue
        try:
            if not _read(["fc-scan", "--format", "%{family[0]}\n", source]).strip():
                bad.append((name, "the file is damaged or not a font"))
                continue
            stem, ext = os.path.splitext(name)
            target, n = os.path.join(folder(), name), 1
            while os.path.exists(target) and not filecmp.cmp(source, target, shallow=False):
                n += 1
                target = os.path.join(folder(), f"{stem}-{n}{ext}")
            if os.path.exists(target):
                bad.append((name, "already installed"))
                continue
            if system.DRY:
                system.log.append(["install-font", source, target])
            else:
                os.makedirs(folder(), exist_ok=True)
                shutil.copyfile(source, target)
            done.append(target)
        except (OSError, subprocess.SubprocessError) as e:
            bad.append((name, str(e)))
    if done and not system.DRY:
        _refresh(folder())
    return done, bad


def remove(files):
    """Removes your own font files, to the trash where that works. For a thread."""
    mine = [f for f in files if own(f)]
    if system.DRY:
        system.log.append(["remove-font", *mine])
        return mine
    for path in mine:
        try:
            Gio.File.new_for_path(path).trash(None)
        except GLib.Error:
            os.remove(path)
    _refresh(folder())
    return mine
