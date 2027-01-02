# Windows 11 Taskbar

One taskbar along the bottom of the screen, in the style of Windows 11, instead
of both the Ubuntu dock and the GNOME top bar. An extension for
GNOME Shell 46 to 51, and part of [Windows 11 Desktop for Linux](../README.md).

![The taskbar with Start open](../docs/screenshots/taskbar/start-dark.png)

## Acrylic

`lib/acrylic.js` gives the bar and every menu a blurred, tinted picture of what is behind it, taken once as it opens
(the bar uses the wallpaper). `lib/appGlass.js` does the same for the menus of the other programs in this package. The
switch is **Transparency effects**. If it fails on a computer, menus go back to solid backgrounds by themselves.

## Snapping, Alt+Tab and Task View

**Snap layouts** open when the pointer rests on a window's maximize button, when a window is dragged to the top of
the screen, and with Super+Z (then the number of a layout and of a place in it). Super+arrows snap the focused window;
Super+Alt+Up and Down snap it to the top or bottom half. After a snap the other windows are offered for the free
space. Snapped windows share their borders and form a group in Alt+Tab.

**Alt+Tab** shows a picture of every window, on the display you are working on. Arrows move, Delete closes, Escape
cancels.

**Shaking** a window by its title bar minimizes all others, and once
more brings them back; Super+Home does the same.

**Task View** (Super+Tab or its button) shows the windows and the desktops. Desktops stay until closed. Super+Ctrl+D
makes one, Super+Ctrl+F4 closes it, Super+Ctrl+Left and Right move between them.

![Snap layouts at the maximize button of a window](../docs/screenshots/taskbar/snap-dark.png)

## Calendar

Days with events have a dot, and a click on a day lists its events below the month. **+** adds one: a title, and all day
or a start and an end (type `9`, `930` or `2:15 pm`, or use the arrow keys or the wheel). A click on an event opens it in
the same form: change it, click another day above to move it there, or delete it (<kbd>Delete</kbd> on an event does that
too). Undo takes each of these back. Of an event that repeats only that one day changes, and deleting it asks first, as it
has no Undo. Events with guests and calendars that cannot be written to say so, and with a calendar app **Open** goes there.
Events come from and go to the calendars of Evolution Data Server, which
GNOME Calendar, Evolution and online accounts use; new ones go to the default calendar. Writing needs its library for
Python (`gir1.2-ecal-2.0` on Ubuntu and Debian); without it the calendar says so.

Clocks for other places show above the month once they are switched on in Settings > Time & language > Date & time,
where cities are added and removed. They are those of GNOME Clocks, which does not have to be installed. Without our
Settings, the switch is in the taskbar settings too.

## Settings

In the taskbar settings, or in Settings > System > Multitasking:

| Setting | Default |
| --- | --- |
| Snap windows | on |
| Show snap layouts when I hover over a window's maximize button | on |
| Show snap layouts when I drag a window to the top of my screen | on |
| When I snap a window, suggest what I can snap next to it | on |
| Windows 11 style Alt+Tab | on |
| Show windows from all desktops in Alt+Tab | off |
| Windows 11 style Task view | on |

In Settings > Time & language > Date & time: **Clocks for other places**, off.

The keys are in the [schema](extension/schemas/org.gnome.shell.extensions.win11-taskbar.gschema.xml).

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
| Activities | Task View button, or Super+Tab |
| Clock, calendar, notifications | Clock at the right. The bell is filled when something is new. Notifications and the calendar are two panels; events and clocks of other places are in the second; the arrow folds the calendar, and Focus starts a session without notifications (needs our Settings) |
| Network, sound, battery, quick settings, power | The icons left of the clock. Power is in Start too |
| Quick settings tiles | Right-click a tile for its settings or to unpin it. The pencil lets you drag, unpin and add tiles |
| Input language | Left of those icons, when more than one is set up |
| Icons of apps and other extensions | Behind the ^ arrow; choose in the settings which stay on the bar. Vitals sits at the far left |
| | Far right end: show desktop. Right-click Start, or Super+X: system tools |

## Install

See [Install](../README.md#install) in the main README. For the taskbar without the
rest: `win11-desktop on taskbar`. The first login after switching it on
shows the old desktop for a moment before the taskbar takes over.

These extensions draw or restyle the same places, or open a menu of their own
with the Windows key, and are paused while the taskbar is on: Dash to Dock,
Ubuntu Dock, Hide Top Bar, Open Bar, Kiwi (and Dash to Panel, Window List and
ArcMenu, if used). They are only added to GNOME's
`disabled-extensions` list and taken off it again by `off`; their own settings
are not touched.

While **Snap windows** is on, Tiling Shell and Tiling Assistant are paused too, and GNOME's own edge tiling is off.
They come back when it is switched off.

The lists of extensions that were on before are kept in
`~/.local/share/win11-taskbar/before.json`.

## Tests

They run in a private, off-screen GNOME Shell with a copy of the settings and
extensions, never in the running desktop.

    tests/all.sh                                    all that works on any computer, as someone new has it
    tests/run.sh bar start tray system settings     on Wayland, side by side
    tests/run.sh -s 3072x1728 -x 2 bar              other screen size and scale
    tests/run.sh -s 1600x900 -x 1.25 calendar       a scale between two whole ones
    tests/run.sh -m 2 bar                           two displays
    tests/run.sh calendar                           the calendar with and without notifications
    tests/run.sh calendarevents                     seeing, adding and undoing events, in a calendar service with a folder of its own
    tests/run.sh calendarchange                     changing, moving and deleting events, also one day of several
    tests/run.sh worldclocks                        clocks of other places in the calendar
    tests/run.sh wifi                               the Wi-Fi list, with the networks around you; nothing connects
    tests/run.sh calendarback                      the calendar after locking and after switching off
    tests/run.sh quick quickmore quickedit          the quick settings panel
    tests/run.sh lock                               locking while icons come and go
    tests/run.sh lockscreen lockscreen2 lockscreen3 the Windows 11 lock screen (in ../lockscreen)
    tests/run.sh accent clipboard                   the accent color; clipboard history, emoji and symbols
    tests/run.sh oldtrayicons                      locking with old-style tray icons
    tests/run.sh glassclean signs                  no panel shows another one through its glass; recording and sharing
    tests/run.sh specks                            nothing but the shadow around flyouts
    tests/run.sh osd                               the small window for volume and brightness
    tests/run.sh snap snapmore                      snapping, snap layouts, snap groups
    tests/run.sh taskview                           Alt+Tab, Task View and desktops
    tests/run.sh desktopicons settingsapp           with the desktop icons, and the Settings app
    tests/run.sh -m 2 -s 1920x1080 touches secondmenu   shaking, Windows keys, Alt+Tab and menus on both displays
    tests/run.sh -m 2 -s 1920x1080 native           our own programs as Wayland programs, on two displays
    tests/run.sh -s 1536x864 scrolling              scrolling them with two fingers and with the wheel
    tests/x11.sh bar start plain                    in an X11 session; plain: a program without a menu entry
    SIZE=3072x1728 SCALE=2 tests/x11.sh edges       clicking and dragging at the edges of a window
    tests/aftercrash.sh                             on again after GNOME switched extensions off
    tests/volumekeys.sh                             the volume keys make no sound (with a made-up sound card)
    tests/lifecycle.sh                              install from source, log in, off, on, uninstall

They copy the GNOME settings and extensions of whoever runs them, so what they
cover depends on the computer.

## Not tested yet

- Shutting down, restarting, suspending and logging out from the taskbar's menus
- A second monitor that is really plugged in (two virtual ones work)
- Other GNOME versions and other distributions

This project is not made by or connected to Microsoft.
