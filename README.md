<div align="center">

<img src="desktop/icon.svg" width="96" alt="">

# Windows 11 Desktop for Linux

**The Windows 11 taskbar, File Explorer and Task Manager, as real Linux programs in one package.**

Install one file, log in again, click one button. One click brings your old desktop back.

[Install](#install) · [What you get](#what-you-get) · [Turn it off or remove it](#turn-it-off-or-remove-it) · [Shortcuts](#keyboard-shortcuts) · [Requirements](#requirements) · [FAQ](#faq) · [Development](#development) · [License](#license)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/desktop/hero-dark.png">
  <img src="docs/screenshots/desktop/hero-light.png" alt="Ubuntu with a Windows 11 style taskbar, File Explorer and Task Manager">
</picture>

</div>

## Install

For **Ubuntu 24.04** with its standard GNOME desktop.

1. Download `win11-desktop_1.0.0_all.deb` from the
   [latest release](https://github.com/WakifRajin/win11-desktop-linux/releases/latest).
2. Install it from the folder it was saved in:

   ```bash
   sudo apt install ./win11-desktop_1.0.0_all.deb
   ```

3. Log out and in again. GNOME only finds a new taskbar when you log in.
4. A window opens by itself. Click **Turn everything on**.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/desktop/setup-dark.png">
    <img src="docs/screenshots/desktop/setup-light.png" width="480" alt="The Windows 11 Desktop window with a switch for each part">
  </picture>
</p>

You can also switch on only the parts you want. The window stays in your apps as **Windows 11 Desktop**.
Each person who uses the computer decides for themselves; nothing changes for the others.

> [!NOTE]
> This is a new project, developed and tested on one computer with Ubuntu 24.04. See
> [what has not been tested](#not-tested-yet). If something goes wrong, please open an
> [issue](https://github.com/WakifRajin/win11-desktop-linux/issues).

## What you get

### Taskbar

One bar at the bottom instead of both the Ubuntu dock and the top bar.

- **Start** with pinned apps, all apps and search. Press the Super (Windows) key and type.
- **Your apps** in the middle: click to open, focus or minimize, hover for previews, right-click for the jump list
  and to pin, drag to reorder.
- **Quick settings** for network, sound, battery and more, with tiles you can rearrange.
- **Calendar and notifications** behind the clock, and a **tray** for app icons.

| Start | Quick settings |
|---|---|
| ![Start menu with pinned apps and search](docs/screenshots/taskbar/start-light.png) | ![Quick settings above the taskbar](docs/screenshots/taskbar/quick-dark.png) |
| **Calendar and notifications** | **Window previews** |
| ![Calendar opened from the clock](docs/screenshots/taskbar/calendar-dark.png) | ![Preview of a window above its taskbar button](docs/screenshots/taskbar/preview-light.png) |

[More about the taskbar](taskbar/README.md)

### File Explorer

A full file manager with tabs, Home, Gallery, This PC, previews, search, undo, a Recycle Bin and copy progress with a
speed graph. When it is on, folders and "Show in folder" from other apps open with it.

| Home | Right-click menu |
|---|---|
| ![File Explorer Home with Quick access and recent files](docs/screenshots/file-explorer/home-light.png) | ![Windows 11 style right-click menu](docs/screenshots/file-explorer/context-menu.png) |

[More about File Explorer](file-explorer/README.md)

### Task Manager

Processes, live graphs, app history, startup apps, users, details and services, with the real figures of your
computer. When it is on, <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Esc</kbd> opens it.

| Processes | Performance |
|---|---|
| ![Processes page with CPU, memory, disk, network and GPU use](docs/screenshots/task-manager/processes-light.png) | ![Performance page with a live CPU graph](docs/screenshots/task-manager/performance-dark.png) |

[More about Task Manager](task-manager/README.md)

Everything follows the light or dark style of your system.

## Turn it off or remove it

Open **Windows 11 Desktop** from your apps and use the switches, or use a terminal:

```bash
win11-desktop off               # everything back to how it was
win11-desktop off taskbar       # only one part: taskbar, file-explorer or task-manager
win11-desktop on                # everything on again
win11-desktop status            # what is on now
```

Off works at once. The dock, the top bar and GNOME Files are never removed, only set aside.

To uninstall:

```bash
win11-desktop off
sudo apt remove win11-desktop
```

If you forget the first line, your old desktop returns the next time you log in.

> [!TIP]
> If the desktop itself ever stops responding, press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>F3</kbd>, log in, run
> `win11-desktop off`, and go back with <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>F1</kbd> or <kbd>F2</kbd>.

## Keyboard shortcuts

| Keys | Action |
|---|---|
| <kbd>Super</kbd> | Start; type to search |
| <kbd>Super</kbd>+<kbd>X</kbd> | System tools menu |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Esc</kbd> | Task Manager |

The apps have their own: [File Explorer](file-explorer/README.md#keyboard-shortcuts),
[Task Manager](task-manager/README.md#keyboard).

## Requirements

| Part | Needs |
|---|---|
| Taskbar | GNOME Shell 46, which comes with Ubuntu 24.04, on Wayland or X11 |
| File Explorer, Task Manager | Python 3.9 or newer and PyQt5; `apt` installs these. Meant for other desktops too, but untested there |

On a computer without GNOME 46 you can still install the package and use the two apps.

### From source

No root needed for `install.sh`; it only changes your own account.

```bash
sudo apt install git python3-pyqt5 python3-pyqt5.qtsvg python3-gi python3-xlib libglib2.0-bin
git clone https://github.com/WakifRajin/win11-desktop-linux.git
cd win11-desktop-linux
./install.sh
```

Then log out and in. `./install.sh --off` installs without switching anything on, and `./install.sh --remove` undoes
it all. The two apps run from this folder, so keep it. Use either the package or this, not both: a copy from source
takes priority over the package.

## Not tested yet

- A computer other than the developer's, and other distributions
- Shutting down, restarting, suspending and logging out from the taskbar's menus
- The mobile hotspot tile, and a second monitor that is really plugged in (two virtual ones work)
- Mounting and ejecting drives, and connecting to network folders
- Task Manager actions that need an administrator's password

## FAQ

**Is this a theme?**
No. The taskbar is a GNOME extension, and File Explorer and Task Manager are desktop apps written in Python and Qt.
They work with your real windows, files and processes.

**Do I lose my settings, dock or files?**
No. Your settings from before are remembered and put back when you switch it off.

**I use Dash to Dock, Dash to Panel or another panel extension.**
Extensions that draw in the same places are paused while the taskbar is on, and return when you switch it off.

**The taskbar did not appear.**
Log out and in once after installing. After a crash GNOME switches all extensions off; `win11-desktop on` brings
the taskbar back.

**I already have the `win11-file-explorer` package.**
This package includes it and takes its place. Your File Explorer settings are kept.

**How do I update?**
Install the newer `.deb` the same way, then log out and in.

**Is this made by Microsoft?**
No. This is an independent project, not affiliated with or endorsed by Microsoft. Windows is a trademark of
Microsoft. It contains no Microsoft code, fonts or icon files.

## Development

| Folder | What is in it |
|---|---|
| [`taskbar/`](taskbar) | The GNOME Shell extension, in JavaScript |
| [`file-explorer/`](file-explorer) | File Explorer, in Python and PyQt5 |
| [`task-manager/`](task-manager) | Task Manager, in Python and PyQt5 |
| [`desktop/`](desktop) | The window and command that switch the parts on and off |
| [`packaging/`](packaging) | `build-deb.sh` builds the package into `dist/`; the version is in `VERSION` |
| [`tests/`](tests) | `package.sh` installs the package for an invented new user, switches it on, and removes it |

```bash
python3 file-explorer/tests/test_ops.py
python3 file-explorer/tests/test_ui.py
task-manager/tests/run.sh
taskbar/tests/run.sh bar start tray system settings
packaging/build-deb.sh && tests/package.sh
```

The tests use temporary folders and a private, off-screen desktop, never your own.

## License

Copyright © 2026 Azwad Wakif Rajin. Released under the [GNU General Public License v3.0](LICENSE): you may
use, change and share it, and versions you distribute must stay under the same license with their source code.
