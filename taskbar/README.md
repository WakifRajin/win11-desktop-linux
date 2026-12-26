# Windows 11 Taskbar

One taskbar along the bottom of the screen, in the style of Windows 11, instead
of both the Ubuntu dock and the GNOME top bar. A GNOME Shell 46 extension
(Ubuntu 24.04), and part of [Windows 11 Desktop for Linux](../README.md).

![The taskbar with Start open](../docs/screenshots/taskbar/start-dark.png)

## Use

    win11-taskbar off        back to the old dock and top bar, exactly as they were
    win11-taskbar on         the taskbar again
    win11-taskbar status     what is on now
    win11-taskbar settings   the settings window (also: right-click the taskbar)

`off` works at once, without logging out. It also works when the desktop itself
does not: press Ctrl+Alt+F3, log in, run `win11-taskbar off`, and go back with
Ctrl+Alt+F1 or F2.

After a crash GNOME switches all extensions off, so neither the taskbar nor the
old dock shows. `win11-taskbar on` or `win11-taskbar off` brings one of them back.

If `off` says that an extension is "not running yet", log out and in once.

## What is where

| Before | Now |
| --- | --- |
| Dock: pinned and running apps | Middle of the taskbar. Click to open, focus or minimize; hover for previews; right-click for the jump list and pin or unpin; drag to reorder |
| Show Applications | Start, or the Super key; type to search |
| Activities | Task view button |
| Clock, calendar, notifications | Clock at the right. The bell is filled when something is new |
| Network, sound, battery, quick settings, power | The icons left of the clock. Power is in Start too |
| Quick settings tiles | Right-click a tile for its settings or to unpin it. The pencil lets you drag, unpin and add tiles |
| Input language | Left of those icons, when more than one is set up |
| Icons of apps and other extensions | Behind the ^ arrow; choose in the settings which stay on the bar. Vitals sits at the far left |
| | Far right end: show desktop. Right-click Start, or Super+X: system tools |

## Install

See [Install](../README.md#install) in the main README. For the taskbar without the
rest: `win11-desktop on taskbar`. The first login after switching it on
shows the old desktop for a moment before the taskbar takes over.

These extensions draw or restyle the same places and are paused while the
taskbar is on: Dash to Dock, Ubuntu Dock, Hide Top Bar, Open Bar, Kiwi (and Dash
to Panel and Window List, if used). They are only added to GNOME's
`disabled-extensions` list and taken off it again by `off`; their own settings
are not touched.

The lists of extensions that were on before are kept in
`~/.local/share/win11-taskbar/before.json`.

## Tests

They run in a private, off-screen GNOME Shell with a copy of the settings and
extensions, never in the running desktop.

    tests/run.sh bar start tray system settings     on Wayland, side by side
    tests/run.sh -s 3072x1728 -x 2 bar              other screen size and scale
    tests/run.sh -m 2 bar                           two displays
    tests/run.sh calendar                           the calendar with and without notifications
    tests/run.sh quick quickmore quickedit          the quick settings panel
    tests/run.sh lock                               locking while icons come and go
    tests/x11.sh bar start plain                    in an X11 session; plain: a program without a menu entry
    tests/aftercrash.sh                             on again after GNOME switched extensions off
    tests/lifecycle.sh                              install from source, log in, off, on, uninstall

They copy the GNOME settings and extensions of whoever runs them, so what they
cover depends on the computer.

## Not tested yet

- Shutting down, restarting, suspending and logging out from the taskbar's menus
- A second monitor that is really plugged in (two virtual ones work)
- Other GNOME versions and other distributions

This project is not made by or connected to Microsoft.
