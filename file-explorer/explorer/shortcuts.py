"""What a browser gives away when a link or a picture is dragged out of it, and the files made of that."""
import os
import re
from urllib.parse import unquote, urlsplit

from PyQt5.QtCore import QBuffer, QIODevice
from gi.repository import Gio, GLib

from . import ops

KINDS = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/svg+xml": ".svg"}
SCHEMES = ("http", "https", "ftp", "mailto")


def is_app(path):
    """The entry of an installed app, as in the app menu."""
    folder = os.path.dirname(path)
    return path.endswith(".desktop") and any(folder == os.path.join(d, "applications") or folder.startswith(os.path.join(d, "applications") + "/")
                                             for d in (GLib.get_user_data_dir(), *GLib.get_system_data_dirs()))


def address(mime):
    return next((bytes(u.toEncoded()).decode() for u in mime.urls() if u.scheme() in SCHEMES), None) if mime.hasUrls() else None


def offers(mime):
    """"picture", "link" or None. Asked at every move, so it does not fetch the picture itself."""
    if any(mime.hasFormat(k) for k in KINDS) or mime.hasFormat("application/x-qt-image"):
        return "picture"
    return "link" if address(mime) else None


def safe_name(text, fallback):
    """As the name of a file, and not too long for one."""
    text = re.sub(r"\s+", " ", re.sub(r'[/\\:*?"<>|\x00-\x1f\x7f]', " ", text)).strip(" .")
    return text.encode()[:120].decode(errors="ignore").strip(" .") or fallback


def _title(mime, url):
    """Browsers send the text of the link along, each in its own way."""
    raw = bytes(mime.data("text/x-moz-url"))
    if raw:
        lines = raw.decode("utf-16-le", "ignore").strip("\ufeff\0").splitlines()
        if len(lines) > 1 and lines[1].strip() and not lines[1].strip().startswith(("http:", "https:")):
            return lines[1]
    parts = urlsplit(url)
    return parts.netloc.removeprefix("www.") or parts.path


def fetch(mime):
    """[name, content] of the file to make. Only as it is dropped, because it is gone afterwards."""
    url = address(mime)
    if offers(mime) == "picture":
        stem = ops.split_name(unquote(os.path.basename(urlsplit(url).path)))[0] if url else ""
        for kind, ext in KINDS.items():
            data = bytes(mime.data(kind)) if mime.hasFormat(kind) else b""
            if data:
                return safe_name(stem, "Image") + ext, data
        image = mime.imageData()
        if image is not None and not image.isNull():
            out = QBuffer()
            out.open(QIODevice.WriteOnly)
            image.save(out, "PNG")
            return safe_name(stem, "Image") + ".png", bytes(out.data())
    if url:
        return safe_name(_title(mime, url), "Link") + ".url", f"[InternetShortcut]\r\nURL={url}\r\n".encode()
    return None


def save(name, content, folder):
    path = os.path.join(folder, ops.unique_name(folder, name, False, "number"))
    with open(path, "xb") as f:
        f.write(content)
    return path


def target(path):
    """The address in an Internet Shortcut; None when it is not one that a browser opens."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            found = re.search(r"^URL=(\S+)\s*$", f.read(65536), re.M | re.I)
    except OSError:
        return None
    return found.group(1) if found and urlsplit(found.group(1)).scheme.lower() in SCHEMES else None


def open_address(path):
    url = target(path)
    if not url:
        raise OSError("This Internet Shortcut has no address that can be opened.")
    Gio.AppInfo.launch_default_for_uri(url, None)


def browser_icon():
    app = Gio.AppInfo.get_default_for_uri_scheme("https")
    icon = app and app.get_icon()
    return icon.to_string() if isinstance(icon, (Gio.ThemedIcon, Gio.FileIcon)) else None
