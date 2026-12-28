<div align="center">

<img src="icon.svg" width="96" alt="">

# Windows 11 File Explorer for Linux

**A native Linux file manager that looks and works like File Explorer in Windows 11.**

Tabs, Home, Gallery, This PC, the Windows 11 toolbar and right-click menu, in light and dark.

[Features](#features) · [Shortcuts](#keyboard-shortcuts) · [Differences from Windows](#how-it-differs-from-windows) · [FAQ](#faq) · [Development](#development) · [License](#license)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/screenshots/file-explorer/home-dark.png">
  <img src="../docs/screenshots/file-explorer/home-light.png" alt="Windows 11 style File Explorer running on Linux, showing Home with Quick access, Favorites and Recent files">
</picture>

</div>

If you moved from Windows to Linux and miss File Explorer, this is for you. It is a desktop app written in
Python and Qt, not a theme and not a web page: it copies, moves, searches, previews and recycles your real
files, and it can replace your default file manager.

Part of [Windows 11 Desktop for Linux](../README.md), which also has the taskbar and Task Manager.

## Install

See [Install](../README.md#install) in the main README. To open folders with File Explorer without the rest:

```bash
win11-desktop on file-explorer      # "off" goes back
```

Thumbnails for videos and PDFs appear when `ffmpegthumbnailer` and `poppler-utils` are installed.

## Features

### The Windows 11 look

Rounded windows with shadows, a title bar tinted by your wallpaper, tabs, the command bar, and the
Windows 11 context menu with its row of icons. The theme follows your system, or you can pick light or dark.

![Right-click menu in the Windows 11 style on Linux](../docs/screenshots/file-explorer/context-menu.png)

### Home, Gallery and This PC

Home collects pinned folders, favorites and recent files. Gallery shows your pictures by month. This PC
lists drives with their free space, and lets you mount and eject them.

| Gallery | This PC |
|---|---|
| ![Gallery showing pictures grouped by month](../docs/screenshots/file-explorer/gallery.png) | ![This PC showing drives and free space](../docs/screenshots/file-explorer/this-pc.png) |

### Eight views, sorting and grouping

Extra large, large, medium and small icons, list, details, tiles and content. Every folder remembers its
view. Sort and group by name, date, type or size; Downloads is grouped by date from the start.

| Icons with the details pane | Downloads grouped by date |
|---|---|
| ![Pictures folder with thumbnails and the details pane](../docs/screenshots/file-explorer/pictures-details.png) | ![Downloads folder grouped by date](../docs/screenshots/file-explorer/downloads.png) |

### Preview and search

The preview pane shows a file without opening it. Search looks through subfolders and understands
`*.pdf`, `ext:docx` and `kind:picture`.

| Preview pane | Search |
|---|---|
| ![Preview pane showing a text file](../docs/screenshots/file-explorer/preview.png) | ![Search results](../docs/screenshots/file-explorer/search.png) |

### File operations

- Progress with a speed graph, pause and cancel
- The familiar choice when names clash: replace, skip, or decide for each file
- Undo and redo for copy, move, rename, new and delete
- Rename several files at once
- Recycle Bin with restore
- Compress to ZIP, TAR or TAR.GZ, and Extract All for ZIP and TAR
- Properties, with permissions and details
- Drag and drop, and a clipboard shared with other Linux file managers

<p>
  <img src="../docs/screenshots/file-explorer/copy.png" width="49%" alt="Copy progress with speed graph">
  <img src="../docs/screenshots/file-explorer/conflict.png" width="49%" alt="Replace or Skip Files dialog">
</p>
<p align="center"><img src="../docs/screenshots/file-explorer/properties.png" width="45%" alt="Properties dialog"></p>

### Network folders

Type an address such as `smb://server/share` or `sftp://host/path` in the address bar to connect.

### Desktop icons

`win11-file-explorer --desktop-on` puts File Explorer in charge of the icons on your desktop, now and at every login.
`--desktop-off` brings your desktop's own icons back.

- Icons fill the desktop in columns, can be dragged anywhere, and keep their places for each display arrangement
- The Windows 11 right-click menu: View, Sort by, Refresh, New, Display settings, Personalize, Open in Terminal
- Drag to and from folders, the Recycle Bin, apps and File Explorer windows
- Drag an app, a recent file or a search result out of Start for a shortcut (with the taskbar of this project)
- Drag a link out of a browser for an Internet Shortcut, or a picture to save it where the browser hands over the picture
- Rename in place, type to find, <kbd>Ctrl</kbd>+wheel to resize, undo, and the other shortcuts below
- Works on several displays, and leaves room for panels and the taskbar
- *Desktop icon settings* chooses among This PC, your own folder, Network, Recycle Bin and Control Panel; it is in Settings under
  Personalization > Themes, and in the menu of these icons

App launchers show their name and icon once you allow them: open one and choose *Always allow*.
On GNOME this switches off the "Desktop Icons NG" extension, and switches it on again only if it was on before.

## Keyboard shortcuts

| Keys | Action |
|---|---|
| <kbd>Ctrl</kbd>+<kbd>T</kbd> / <kbd>Ctrl</kbd>+<kbd>W</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>T</kbd> | New tab, close tab, reopen closed tab |
| <kbd>Ctrl</kbd>+<kbd>Tab</kbd>, <kbd>Ctrl</kbd>+<kbd>1</kbd> to <kbd>9</kbd> | Switch tab |
| <kbd>Ctrl</kbd>+<kbd>N</kbd> | New window |
| <kbd>Alt</kbd>+<kbd>←</kbd> / <kbd>→</kbd> / <kbd>↑</kbd>, <kbd>Backspace</kbd> | Back, forward, up, back |
| <kbd>Ctrl</kbd>+<kbd>L</kbd>, <kbd>Alt</kbd>+<kbd>D</kbd>, <kbd>F4</kbd> | Edit the address. `cmd` opens a terminal in the folder |
| <kbd>Ctrl</kbd>+<kbd>F</kbd>, <kbd>F3</kbd> | Search |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>1</kbd> to <kbd>8</kbd>, <kbd>Ctrl</kbd>+wheel | Change the view |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>N</kbd> | New folder |
| <kbd>F2</kbd> | Rename, also several items at once |
| <kbd>Delete</kbd>, <kbd>Shift</kbd>+<kbd>Delete</kbd> | Move to Recycle Bin, delete permanently |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Y</kbd> | Undo, redo |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>C</kbd> | Copy as path |
| <kbd>Alt</kbd>+<kbd>Enter</kbd> | Properties |
| <kbd>Alt</kbd>+<kbd>P</kbd>, <kbd>Alt</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> | Preview pane, details pane |
| <kbd>Ctrl</kbd>+<kbd>H</kbd> | Show or hide hidden items |

## Command line

```bash
win11-file-explorer ~/Documents ~/Downloads     # each folder opens in its own tab
win11-file-explorer thispc:                     # also home:, gallery: and trash:
win11-file-explorer --select ~/notes.txt        # shows the file selected in its folder
win11-file-explorer --properties ~/notes.txt    # the same, and opens its Properties
win11-file-explorer --make-default              # opens folders with it; --undo-default goes back
win11-file-explorer --desktop-on                # shows the desktop icons; also --desktop-off, --desktop-status, --desktop-icon-settings
```

## How it differs from Windows

- **Font.** Segoe UI may not be redistributed. It is used if you have it installed; otherwise Open Sans is.
- **Icons** are drawn for this project in the same style.
- **Paths** are Linux paths. The system disk is "Local Disk (/)".
- **Recycle Bin** is in the navigation pane.
- **File name extensions** are shown by default. Turn them off under *View > Show*.
- **Hidden** means the name starts with a dot, so ticking *Hidden* in Properties renames the item.
- **Archives** open in your archive app. They cannot be browsed like folders.
- **Not included:** OneDrive, libraries, the classic "Show more options" menu, and snap layouts on the maximize button.

## FAQ

**Can it replace Nautilus, Nemo, Dolphin or Thunar?**
Yes. `win11-file-explorer --make-default` makes folders open with it, and `win11-file-explorer --undo-default` goes
back to your desktop's own file manager, which stays installed all along.

**Do other apps use its Open and Save As windows?**

Once it is the default app, yes: every app that asks the desktop for a file window gets it. Chrome does, and so do sandboxed apps
(Snap and Flatpak). Apps that draw a file window themselves keep their own, and no program can change that. VS Code asks for
version 4 of the portal's file window, which Ubuntu 24.04 does not have yet, so there it shows its old one. If
something goes wrong, your desktop's own file window opens instead. `--undo-default` takes it away again.

**"Show in folder" still opens GNOME Files sometimes. Why?**
Only one program can answer those requests at a time. If GNOME Files is already running when the first request
comes in, it answers. Once File Explorer has answered, it keeps the job until you log out.

**Where are my settings?**
In `~/.config/win11-file-explorer/settings.json`. Delete the file to start over.
The places of the desktop icons are in `desktop.json` next to it.

**Is this made by Microsoft?**
No. This is an independent project, not affiliated with or endorsed by Microsoft. Windows is a trademark of
Microsoft. It contains no Microsoft code, fonts or icon files.

## Development

There is nothing to build. Edit the code and run `./file-explorer`.

| File | Role |
|---|---|
| `explorer/window.py`, `tab.py`, `tabstrip.py` | Window, commands and menus; tab state; title bar |
| `explorer/itemview.py` | The file area: all views, selection, rename, drag and drop |
| `explorer/navpane.py`, `addressbar.py`, `sidepane.py`, `dialogs.py` | The parts around it |
| `explorer/ops.py`, `jobs.py` | File operations and undo; progress, conflicts and clipboard |
| `explorer/fs.py`, `thumbs.py`, `launch.py`, `settings.py` | Listing, drives, recycle bin, search; thumbnails; opening files; settings |
| `explorer/shortcuts.py` | Shortcuts to apps and web pages, and what browsers hand over |
| `explorer/desktop.py`, `desktopgrid.py`, `workarea.py`, `desktopmode.py` | Desktop icons; which cell each is in; space left by panels; switching them on and off |
| `explorer/picker.py`, `portal.py` | The Open and Save As windows for other programs; the backend of xdg-desktop-portal that shows them |
| `explorer/service.py`, `defaults.py` | "Show in folder" for other programs, over D-Bus; becoming the default app |
| `explorer/theme.py`, `icons.py`, `widgets.py`, `x11.py` | Colours, artwork, controls, window shadow |

Run the tests with:

```bash
python3 tests/test_ops.py
python3 tests/test_ui.py
python3 tests/test_desktop.py
```

They use temporary folders and their own recycle bin, so your files are never touched.

## License

Copyright © 2026 Azwad Wakif Rajin. Released under the [GNU General Public License v3.0](../LICENSE): you may
use, change and share it, and versions you distribute must stay under the same license with their source code.
