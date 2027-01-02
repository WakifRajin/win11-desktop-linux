<div align="center">

<img src="desktop/icon.svg" width="96" alt="">

# Windows 11 Desktop for Linux

**The Windows 11 taskbar, window snapping, desktop icons, File Explorer, Settings and Task Manager, as real Linux programs in one package.**

Install one package, log in again, click one button. One click brings your old desktop back.

[Install](#install) · [What you get](#what-you-get) · [Updates](#updates) · [Turn it off or remove it](#turn-it-off-or-remove-it) · [Shortcuts](#keyboard-shortcuts) · [Requirements](#requirements) · [FAQ](#faq) · [Development](#development) · [License](#license)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/desktop/hero-dark.png">
  <img src="docs/screenshots/desktop/hero-light.png" alt="Ubuntu with a Windows 11 style taskbar, File Explorer and Task Manager">
</picture>

</div>

## Install

One download for every system with **GNOME 46 to 51**: Ubuntu 24.04 and 26.04, Debian 13, Fedora, Arch Linux and
[others](#requirements). It looks at your system and does what fits.

1. Get the installer and start it, without `sudo`:

   ```bash
   wget -O /tmp/win11-desktop-installer.run https://github.com/WakifRajin/win11-desktop-linux/releases/latest/download/win11-desktop-installer.run
   bash /tmp/win11-desktop-installer.run
   ```

   It asks for your password only if your system needs more packages, and shows which ones first.

2. Log out and in again. GNOME only finds a new taskbar when you log in.
3. If a part is still off, open **Windows 11 Desktop** from your apps and click **Turn everything on**.

What it does depends on the system:

| System | How it is installed |
|---|---|
| Ubuntu, Debian and their relatives | As a normal package (`.deb`) |
| Fedora, Arch Linux, openSUSE and their relatives | A copy in your home folder; your package manager adds what it needs |
| Fedora Silverblue and others that cannot be changed while they run | The same, but it tells you what to add yourself |

<details>
<summary>With apt instead, so that new versions arrive with your system updates (Ubuntu and Debian)</summary>

Add the repository, once. It is shared with the separate File Explorer, hence its name:

```bash
sudo wget -qO /usr/share/keyrings/win11-file-explorer.gpg https://wakifrajin.github.io/win11-file-explorer-linux/win11-file-explorer.gpg
echo "deb [signed-by=/usr/share/keyrings/win11-file-explorer.gpg] https://wakifrajin.github.io/win11-file-explorer-linux stable main" | sudo tee /etc/apt/sources.list.d/win11-file-explorer.list
sudo apt update && sudo apt install win11-desktop
```

Or download the `.deb` from the [latest release](https://github.com/WakifRajin/win11-desktop-linux/releases/latest) and
run `sudo apt install ./win11-desktop_*_all.deb` in the folder it was saved in.

</details>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/desktop/setup-dark.png">
    <img src="docs/screenshots/desktop/setup-light.png" width="720" alt="The Windows 11 Desktop window with a switch for each part">
  </picture>
</p>

From then on it [tells you about new versions](#updates) and installs them with one click.

You can also switch on only the parts you want. The window stays in your apps as **Windows 11 Desktop**.
Each person who uses the computer decides for themselves; nothing changes for the others.

> [!NOTE]
> This is a new project, developed on one computer with Ubuntu 24.04. The other systems were tested without a real
> screen, not in daily use. See
> [what has not been tested](#not-tested-yet). If something goes wrong, please open an
> [issue](https://github.com/WakifRajin/win11-desktop-linux/issues) and paste in what `win11-desktop doctor` prints.

## What you get

### Taskbar

One bar at the bottom instead of both the Ubuntu dock and the top bar.

- **Start** in the 2026 layout: pinned apps, recent files, and all apps below in groups, as a grid or as a list. Press the
  Super (Windows) key and type to search. With the taskbar aligned left, a click in the bottom left corner opens it.
- **Your apps** in the middle: click to open, focus or minimize, hover for previews, right-click for the jump list
  and to pin, drag to reorder.
- **Quick settings** for network, sound, battery and more, with tiles you can rearrange.
- The small **volume and brightness** display above the taskbar when you press the keys for them.
- **Calendar and notifications** behind the clock, with your events, which you can add, change, move and delete right there, clocks of other places, do not disturb and **Focus** sessions, and a **tray** for app icons.
- **Snap layouts**, **Alt+Tab** and **Task View** with desktops, described below.

| Start | Quick settings |
|---|---|
| ![Start menu with pinned apps and search](docs/screenshots/taskbar/start-light.png) | ![Quick settings above the taskbar](docs/screenshots/taskbar/quick-dark.png) |
| **Calendar and notifications** | **Window previews** |
| ![Calendar opened from the clock](docs/screenshots/taskbar/calendar-dark.png) | ![Preview of a window above its taskbar button](docs/screenshots/taskbar/preview-light.png) |

[More about the taskbar](taskbar/README.md)

### Acrylic

The taskbar, Start, quick settings, notifications, Alt+Tab, previews and the menus of File Explorer, Settings and Task
Manager are made of acrylic: the colors of what lies behind them shine through, blurred. Each takes one small picture as
it opens, so it costs nothing while it is open, and texts stay readable over anything. Switch it off under
**Settings > Personalization > Colors > Transparency effects**; with GNOME's high contrast it is off by itself.

### Snap layouts

Rest the pointer on a window's maximize button, drag a window to the top of the screen, or press
<kbd>Super</kbd>+<kbd>Z</kbd> and pick a place. After snapping, the other windows are offered for the space that is
left. Windows snapped together share their borders, and come back as a group in Alt+Tab.

![Snap layouts at the maximize button of a window](docs/screenshots/taskbar/snap-dark.png)

### Alt+Tab

A picture of every window. Hold <kbd>Alt</kbd> and press <kbd>Tab</kbd> or the arrows to choose; <kbd>Delete</kbd>
closes the chosen window. It shows the windows of the current desktop, or of all desktops if you set it so.

![Alt+Tab with three windows](docs/screenshots/taskbar/alt-tab-dark.png)

### Task View and desktops

<kbd>Super</kbd>+<kbd>Tab</kbd> or the Task View button shows all windows, with your desktops underneath. Add,
rename and close desktops there, and drag a window to another one. Desktops stay until you close them; a closed
desktop's windows move to another one.

![Task View with two desktops](docs/screenshots/taskbar/task-view-dark.png)

### Desktop icons

Icons on the desktop with the Windows 11 right-click menu: view, sort, new, display settings and personalize. Drag
them anywhere, or to and from folders, apps and the Recycle Bin.

![Icons on the desktop with the right-click menu open](docs/screenshots/desktop/desktop-icons.png)

Drag an app, a recent file or a search result from Start to the desktop to make a shortcut to it, or an app to the
taskbar to pin it. A link dragged out of a browser becomes a shortcut as well.

[More about desktop icons](file-explorer/README.md#desktop-icons)

### File Explorer

A full file manager with tabs, Home, Gallery, This PC, previews, search, undo, a Recycle Bin and copy progress with a
speed graph. When it is on, folders and "Show in folder" from other apps open with it,
and other apps ask for files with its Open and Save As windows.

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

### Settings

A Settings app laid out like the Windows 11 one, which changes the real settings of your GNOME desktop: display,
sound, Bluetooth, printers, themes, fonts, Start, keyboard shortcuts, apps, accounts, updates and more. The network pages go
down to IP addresses, VPN, hotspot, data usage and joining Wi-Fi with a QR code; there are also pages for disks, battery health,
the firewall, Remote Desktop, languages and device security. With the taskbar on, its menus open this app and Start finds its settings.

| Home | Personalization |
|---|---|
| ![The Settings home page](docs/screenshots/settings/home-dark.png) | ![The Personalization page of Settings](docs/screenshots/settings/personalization-light.png) |

[More about Settings](settings/README.md)

Everything follows the light or dark style of your system.

### Extras

These are off until you want them. Each has its own switch in the **Windows 11 Desktop** window and in Settings:

- **Clipboard history and emoji:** <kbd>Super</kbd>+<kbd>V</kbd> shows the last 25 texts and pictures you copied; click one
  to paste it, pin what should stay. <kbd>Super</kbd>+<kbd>.</kbd> has emoji, kaomoji and symbols with a search. The history
  is kept in memory only, except for pinned items, and what password managers mark as secret is left out.
- **Lock screen:** the large clock over a sharp picture, your own or that of the desktop, and the sign-in screen of Windows.
  It only changes how GNOME's lock screen looks: your password is still asked for and checked by GNOME.
- **Accent color:** one of the 48 colors of Windows, your own, or one taken from the background, in the taskbar, Start
  and all the apps.

## Updates

Once a day it looks on GitHub for a new version. If there is one, you get a notification: click it to read what is new,
or choose **Update now**. The new version is downloaded, checked against the checksum GitHub lists for it, and
installed after you enter your password. The `.deb` is installed only if it is signed with the key of this project. Then log out and in to start the new taskbar.

<p align="center">
  <img src="docs/screenshots/desktop/update-dark.png" width="480" alt="The update window with what is new and an Update now button">
</p>

To look for one yourself, or to stop the daily look, use **Settings > System Update** or a terminal:

```bash
win11-desktop update            # get the newest version
win11-desktop update --check    # only see if there is one
win11-desktop update auto off   # look only when you ask; "auto on" is the default
```

- With the repository added, new versions also arrive with your other system updates (`sudo apt update && sudo apt upgrade`).
- Looking for a version sends nothing about you or your computer. It happens only while a part is switched on.
- A copy [from source](#from-source) updates to the newest release with git. If you changed files in it, it is left alone.
- **Version 1.0.0 cannot update itself.** [Install](#install) the new package once over it; your settings are kept.

## Turn it off or remove it

Open **Windows 11 Desktop** from your apps and use the switches, or use a terminal:

```bash
win11-desktop off               # everything back to how it was
win11-desktop off taskbar       # only one part: taskbar, file-explorer, desktop-icons or task-manager
win11-desktop on                # everything on again, except the extras
win11-desktop on lock-screen    # an extra: clipboard, lock-screen or accent-color
win11-desktop status            # what is on now
```

Off works at once. The dock, the top bar and GNOME Files are never removed, only set aside.

Snap layouts, Alt+Tab and Task View belong to the taskbar and go off with it. To switch off only one of them, use
**Settings > System > Multitasking** or the taskbar settings (right-click the taskbar).

While a part is on, the extensions that do the same job are paused, and come back when you switch it off:

| While this is on | These are paused |
|---|---|
| Snap windows | Tiling Shell, Tiling Assistant |
| Desktop icons | Ubuntu's Desktop Icons NG, or another desktop icons extension |

The Settings app is not a part to switch. While the taskbar is on, it opens wherever GNOME Settings would, and Start
leaves out GNOME's Settings and Files. They stay installed; **Hide GNOME's Settings and Files in Start** in the taskbar
settings shows them again.

To uninstall, start the installer again:

```bash
bash /tmp/win11-desktop-installer.run --remove
```

On Ubuntu and Debian, `win11-desktop off` and then `sudo apt remove win11-desktop` does the same. If you forget the first
of the two, your old desktop returns the next time you log in.

Settings you changed stay as you set them. If you changed what the lid or the power button does, that choice is in
`/etc/systemd/logind.conf.d/90-win11-settings.conf`; delete that file to go back to the usual.

> [!TIP]
> If the desktop itself ever stops responding, press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>F3</kbd>, log in, run
> `win11-desktop off`, and go back with <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>F1</kbd> or <kbd>F2</kbd>.

## Keyboard shortcuts

| Keys | Action |
|---|---|
| <kbd>Super</kbd> | Start; type to search |
| <kbd>Super</kbd>+<kbd>S</kbd> or <kbd>Super</kbd>+<kbd>Q</kbd> | Search |
| <kbd>Super</kbd>+<kbd>X</kbd> | System tools menu |
| <kbd>Super</kbd>+<kbd>A</kbd> | Quick settings |
| <kbd>Super</kbd>+<kbd>N</kbd> | Notifications and the calendar |
| <kbd>Super</kbd>+<kbd>R</kbd> | Run: type a program, folder, document or address. Knows names such as `cmd`, `calc`, `taskmgr`, `%temp%` and `ms-settings:display`; <kbd>Ctrl</kbd>+<kbd>Enter</kbd> runs it in a terminal |
| <kbd>Super</kbd>+<kbd>Shift</kbd>+<kbd>S</kbd> | Take a screenshot of a part of the screen |
| <kbd>Super</kbd>+<kbd>D</kbd> | Show the desktop, and back |
| <kbd>Super</kbd>+<kbd>M</kbd> / <kbd>Super</kbd>+<kbd>Shift</kbd>+<kbd>M</kbd> | Minimize all windows / bring them back |
| <kbd>Super</kbd>+<kbd>Home</kbd> | Minimize all windows but this one; or shake it by its title bar |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Esc</kbd> | Task Manager |
| <kbd>Super</kbd>+<kbd>←</kbd> / <kbd>→</kbd> | Snap the window left or right |
| <kbd>Super</kbd>+<kbd>↑</kbd> / <kbd>↓</kbd> | Snap up or maximize; snap down or minimize |
| <kbd>Super</kbd>+<kbd>Alt</kbd>+<kbd>↑</kbd> / <kbd>↓</kbd> | Snap to the top or bottom half |
| <kbd>Super</kbd>+<kbd>Z</kbd>, then numbers | Snap layouts: first the number of a layout, then of a place in it |
| <kbd>Alt</kbd>+<kbd>Tab</kbd> | Switch windows |
| <kbd>Super</kbd>+<kbd>E</kbd> | File Explorer |
| <kbd>Super</kbd>+<kbd>I</kbd> | Settings |
| <kbd>Super</kbd>+<kbd>Tab</kbd> | Task View |
| <kbd>Super</kbd>+<kbd>Ctrl</kbd>+<kbd>D</kbd> | New desktop |
| <kbd>Super</kbd>+<kbd>Ctrl</kbd>+<kbd>F4</kbd> | Close this desktop |
| <kbd>Super</kbd>+<kbd>Ctrl</kbd>+<kbd>←</kbd> / <kbd>→</kbd> | Desktop to the left or right |

The apps have their own: [File Explorer](file-explorer/README.md#keyboard-shortcuts),
[Task Manager](task-manager/README.md#keyboard).

## Requirements

| Part | Needs |
|---|---|
| Taskbar | GNOME Shell 46 to 51, on Wayland or X11 (GNOME itself has no X11 session since 50) |
| Sharp windows and icons at 125%, 150% and 175% | A Wayland session with the taskbar switched on, and Qt 5's Wayland part, which the installer adds |
| Desktop icons | GNOME, and what File Explorer needs |
| File Explorer, Task Manager, Settings | Python 3.9 or newer and PyQt5, which the installer adds. Meant for other desktops too, but untested there |

| Tested on | GNOME | |
|---|---|---|
| Ubuntu 24.04 | 46 | Wayland and X11, in daily use |
| Debian 13 | 48 | Wayland |
| Ubuntu 26.04 | 50 | Wayland |
| Fedora 45, Arch Linux | 51 | Wayland |

Others with GNOME 46 to 51 should work as well. **Windows 11 Desktop** in your apps shows what your computer has and
whether that is supported. On a computer without GNOME you can still use File Explorer and Task Manager.

Icons that apps put in the tray need an extension that GNOME itself does not have. Ubuntu comes with it; elsewhere install
[AppIndicator Support](https://extensions.gnome.org/extension/615/appindicator-support/), and the taskbar shows them.

### From source

No root needed for `install.sh`; it only changes your own account.

The packages are named as on Ubuntu and Debian; `install.sh` tells what is missing on other systems.

```bash
sudo apt install git python3-pyqt5 python3-pyqt5.qtsvg qtwayland5 python3-gi python3-xlib xdg-utils libglib2.0-bin
git clone https://github.com/WakifRajin/win11-desktop-linux.git
cd win11-desktop-linux
./install.sh
```

Then log out and in. Run again over an older copy, it leaves the switches as they are. `./install.sh --off` installs without switching anything on, and `./install.sh --remove` undoes
it all. The apps run from this folder, so keep it. Use either the package or this, not both: a copy from source
takes priority over the package.

## Not tested yet

- A computer other than the developer's. The other systems were tested in a sandbox, without a real screen or graphics card
- openSUSE, and systems that cannot be changed while they run, such as Fedora Silverblue
- Shutting down, restarting, suspending and logging out from the taskbar's menus
- The mobile hotspot tile
- Mounting and ejecting drives, and connecting to network folders
- Pairing a real Bluetooth device, or using a real printer, from Settings
- Joining a Wi-Fi network, a VPN, a dial-up connection or a hotspot from Settings
- Swipes with three and four real fingers, which were tested with made-up ones
- Uninstalling apps, installing updates and changing or adding accounts from Settings
- HDR, color profiles, fingerprint readers, drawing tablets, Remote Desktop, firewall changes, adding a language and mounting drives from Settings, which were tested with made-up devices and services
- Plugging monitors in and out while the desktop icons are shown
- Updating the package with the real password prompt (the installation itself is tested in a sandbox)
- Task Manager actions that need an administrator's password
- Task Manager's graphics page on ARM computers, whose graphics are part of the processor's chip

## FAQ

**Is this a theme?**
No. The taskbar is a GNOME extension, and File Explorer, Settings and Task Manager are desktop apps written in Python and Qt.
They work with your real windows, files and processes.

**Do I lose my settings, dock or files?**
No. Your settings from before are remembered and put back when you switch it off.

**I use Dash to Dock, Dash to Panel, ArcMenu or another panel extension.**
Extensions that draw in the same places or take the Windows key are paused while the taskbar is on, and return when you switch it off.

**The taskbar did not appear.**
Log out and in once after installing. After a crash GNOME switches all extensions off; `win11-desktop on` brings
the taskbar back.

**Something does not work. What do I do?**
Run `win11-desktop doctor` in a terminal. It looks at your system without changing anything, and says at the end what looks
wrong. If that does not help, open an [issue](https://github.com/WakifRajin/win11-desktop-linux/issues) and paste the report
in. It has your versions, displays and extensions in it, but not your name, folders or networks.

**I already have the `win11-file-explorer` package.**
This package includes it and takes its place. Your File Explorer settings are kept.

**How do I update?**
Click **Update now** in the notification about a new version; see [Updates](#updates). `sudo apt upgrade` does it
too if you added the repository, and so does starting a newer installer.

**Is this made by Microsoft?**
No. This is an independent project, not affiliated with or endorsed by Microsoft. Windows is a trademark of
Microsoft. It contains no Microsoft code, fonts or icon files.

## Development

| Folder | What is in it |
|---|---|
| [`taskbar/`](taskbar) | The GNOME Shell extension, in JavaScript |
| [`file-explorer/`](file-explorer) | File Explorer, in Python and PyQt5 |
| [`task-manager/`](task-manager) | Task Manager, in Python and PyQt5 |
| [`settings/`](settings) | Settings, in Python and PyQt5 |
| [`desktop/`](desktop) | The window and command that switch the parts on and off, and the updater |
| [`packaging/`](packaging) | `build-deb.sh` builds the package into `dist/`, and `build-installer.sh` the installer with it inside; the version is in `VERSION` |
| [`tests/`](tests) | `package.sh` installs the package for an invented new user, switches it on, and removes it |

```bash
python3 desktop/tests/test_update.py
python3 desktop/tests/test_install.py
python3 desktop/tests/test_parts.py
python3 desktop/tests/test_doctor.py
python3 file-explorer/tests/test_ops.py
python3 file-explorer/tests/test_ui.py
python3 file-explorer/tests/test_desktop.py
dbus-run-session -- python3 file-explorer/tests/test_service.py
python3 file-explorer/tests/test_picker.py
python3 file-explorer/tests/test_frames.py
python3 desktop/tests/test_leftovers.py
settings/tests/run.sh
task-manager/tests/run.sh
taskbar/tests/run.sh bar start tray system settings snap snapmore taskview update
packaging/build-deb.sh && tests/package.sh
```

To release a version, change `VERSION`, run `packaging/build-installer.sh` and `packaging/sign.sh` with the `.deb`, and publish a
GitHub release with the tag `v` + version and three files attached, the `.deb`, its `.deb.sig` and `win11-desktop-installer.run`: the updater looks for them. Then add the same `.deb` to the apt repository with
`packaging/build-apt-repo.sh --publish FILE.deb` of
[win11-file-explorer-linux](https://github.com/WakifRajin/win11-file-explorer-linux). The text above its first "Install" heading is shown as what is new.

The tests use temporary folders and a private, off-screen desktop, never your own.
GitHub runs those of the apps and builds the package for every change ([`tests.yml`](.github/workflows/tests.yml)). It also runs
those of the taskbar, the lock screen and the apps on Ubuntu 24.04 and 26.04, Debian 13, Fedora and Arch Linux, for every change and
once a week ([`systems.yml`](.github/workflows/systems.yml)). Signing only happens on the developer's computer.

## License

Copyright © 2026 Azwad Wakif Rajin. Released under the [GNU General Public License v3.0](LICENSE): you may
use, change and share it, and versions you distribute must stay under the same license with their source code.
