"""New versions of the Windows 11 Desktop itself. Its own program finds and installs them; this only shows them."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # the project folder, or /usr/share
for folder in ("win11-desktop", "desktop"):
    if (ROOT / folder / "win11desktop").is_dir():
        sys.path.append(str(ROOT / folder))
        break
try:
    from win11desktop import update
except ImportError:         # Settings was installed on its own
    update = None
