"""Settings that an administrator has locked (with dconf): what changes them is grey, and the page says why, as on Windows."""
from functools import partial

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget

from .tip import Tip

ONE = "This setting is managed by your organization."
SOME = "Some of these settings are managed by your organization."


def _set_enabled(widget, on):
    """In the place of a control's own setEnabled: what the page wants counts again once the lock is gone."""
    widget._wanted = bool(on)
    QWidget.setEnabled(widget, widget._wanted and not widget._locked)


def grey(widget, locked):
    if not hasattr(widget, "_wanted"):
        if not locked:
            return
        widget._locked = True
        widget._wanted = not widget.testAttribute(Qt.WA_ForceDisabled)      # its own state, whatever it is in
        widget.setEnabled = partial(_set_enabled, widget)
    widget._locked = locked
    widget.setEnabled(widget._wanted)
    if locked and not widget.toolTip():
        widget.setToolTip(ONE)
        Tip.watch(widget)
    elif not locked and widget.toolTip() == ONE:
        widget.setToolTip("")
