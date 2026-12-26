"""Small versions of pictures, made in the background."""
import os
from urllib.parse import unquote, urlparse

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QImageReader, QPixmap

from .system import work

_done, _asked = {}, {}


def path_of(uri):
    return unquote(urlparse(uri).path) if uri else ""


def thumb(path, size, then):
    """then(pixmap) now or later; nothing happens for a file that is not a picture."""
    try:
        key = (path, size, os.stat(path).st_mtime)
    except OSError:
        return
    if key in _done:
        then(_done[key])
        return
    _asked.setdefault(key, []).append(then)
    if len(_asked[key]) > 1:
        return

    def load():
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        have = reader.size()
        if have.isValid():
            reader.setScaledSize(have.scaled(QSize(*size) * 2, Qt.KeepAspectRatioByExpanding))
        return reader.read()

    def ready(image, error):
        waiting = _asked.pop(key, [])
        if error or image.isNull():
            return
        _done[key] = QPixmap.fromImage(image)
        for fn in waiting:
            try:
                fn(_done[key])
            except RuntimeError:
                pass        # its tile is gone
    work(load, ready)


def wallpaper():
    """(path, solid colour or None) of the desktop's background now."""
    from .system import BACKGROUND, G
    from .theme import T
    s = G(BACKGROUND)
    if s.get("picture-options") == "none" or not s.get("picture-uri"):
        return "", s.get("primary-color", "#000000")
    uri = s.get("picture-uri-dark") if T.dark and s.get("picture-uri-dark") else s.get("picture-uri")
    path = path_of(uri)
    if path.endswith(".xml"):       # a slide show: its first picture stands for it
        import re
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                m = re.search(r"<file>\s*(?:<size[^>]*>)?\s*([^<\s][^<]*)", f.read())
            path = m.group(1).strip() if m else path
        except OSError:
            pass
    return path, None
