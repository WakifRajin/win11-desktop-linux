"""The controls are those of Task Manager."""
import os
import sys

from . import parts

for folder in ("win11-task-manager", "task-manager"):
    if os.path.isdir(parts.ROOT / folder / "taskman"):
        sys.path.append(str(parts.ROOT / folder))
        break

from taskman import screens, wayland  # noqa: E402, F401
from taskman.screens import FollowScale  # noqa: E402, F401
from taskman.theme import T  # noqa: E402, F401
from taskman.widgets import (Card, FluentDialog, FluentWindow, FluentScrollBar, LinkButton, Switch, app_stylesheet,  # noqa: E402, F401
                             rounded)
