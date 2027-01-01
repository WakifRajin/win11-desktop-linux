# Windows 11 Task Manager for Linux

A desktop app that looks and works like Task Manager in Windows 11 and shows what is really going on in your Linux
computer. Written in Python and Qt, in the same style as the
[File Explorer](../file-explorer/README.md). Light and dark follow the system. Part of
[Windows 11 Desktop for Linux](../README.md).

![Performance page with a live CPU graph](../docs/screenshots/task-manager/performance-light.png)

## Install

See [Install](../README.md#install) in the main README. For Task Manager and its shortcut without the rest:

```bash
win11-desktop on task-manager       # "off" goes back
```

To try it from this folder, run `./task-manager`. NVIDIA figures come from the driver's own library.

## Pages

| Page | What it does |
|---|---|
| Processes | Apps with open windows, background and system processes in groups, with CPU, memory, disk, network and GPU use, shading, sorting and End task |
| Performance | Live graphs of CPU (overall or per logical processor), memory, disks, network adapters and graphics cards |
| App history | Processor time, disk and network use per app |
| Startup apps | What starts when you sign in, with Enable and Disable |
| Users | Use per logged-in user |
| Details | All processes; right-click to end one or its tree, set its priority, find its file or copy. Right-click the header for more columns |
| Services | systemd services of the system and of you, with Start, Stop and Restart. Properties, a double click or Enter shows more about one, with its log |
| Settings | Start page, update speed, always on top, theme |

## Keyboard

| Keys | |
|---|---|
| Ctrl+Tab, Ctrl+Shift+Tab, Ctrl+1 … Ctrl+8 | Switch page |
| Alt+N | Run new task |
| Alt+E or Delete | End task |
| Ctrl+F | Search |
| F5 | Refresh now |
| Arrows, Home, End, letters | Move in a list. Right and Left open and close a row |
| Shift+F10 or the Menu key | Right-click menu |
| Ctrl+C | Copy the row |
| Enter or Alt+Enter on a service | Its properties and log |
| Hold Ctrl | Pause updates |

## What Linux does not show

Values that cannot be read are shown as "—" or "Not available", never as a guess.

- **Network per program counts TCP only.** Linux keeps no such figures for UDP (HTTP/3 video, most calls). Traffic
  between programs on this computer is left out. The adapter graphs count everything.
- **Disk, network and GPU use of other users' and system programs** is hidden from normal users.
- **Intel GPU use** is the sum of your own programs' use, for the same reason.
- **Power of AMD processors with graphics** is that of the whole chip, so it is called "Power, with CPU".
- **Graphics in the chip of ARM computers** (Mali, Adreno, VideoCore and others) are shown with what their driver
  tells. Mali drivers report the use only after an administrator switches that on, and the page says so. This was
  tested with made-up drivers only, and has not been tried on such a computer yet.
- **CPU temperature** is shown where the computer has a sensor for it. **CPU power** needs administrator rights on most
  computers.
- **Compressed memory**, "In use (Compressed)", is shown when zram or zswap is in use. It counts the room that the
  compressed memory takes; point at "In use" in the bar to see what it holds.
- **The log of a system service** can be read by administrators, which the first user of Ubuntu is. Properties shows
  the last 200 entries.
- **App history** counts while Task Manager is open. For programs that were already running, processor time and disk
  use since they started are included. Programs that ran only while it was closed are missing.
- **Memory speed and slots** need administrator rights. **Startup impact** and **publisher** do not exist on Linux.
- **Raising a priority**, even back to Normal, needs an administrator. Lowering it does not.
- **Efficiency mode** and memory dumps are not included.

"Memory" is what a program uses by itself, without what it shares with others. In Details, the *Working set* column
gives the total, the same as RSS in `ps`.

## How ending works

End task asks a program to close (SIGTERM) and ends it after three seconds if it has not (SIGKILL). A process is
identified by its number and start time, so a number that has passed to another program is never touched. Details,
system-critical processes and critical services ask first. Processes of other users need an administrator's password,
which the system asks for, not this app.

Disabling a startup app writes `Hidden=true` to its entry. For an entry that belongs to the system, a copy in
`~/.config/autostart` overrides it; the original is never changed, and Enable removes the copy.

## Development

`tests/run.sh` runs all tests in a few seconds. They use temporary folders, processes they start themselves and one
throwaway user service.

Settings are in `~/.config/win11-task-manager`, the app history in `~/.local/state/win11-task-manager`.

## License

[GPL-3.0](../LICENSE). Not made by or connected with Microsoft.
