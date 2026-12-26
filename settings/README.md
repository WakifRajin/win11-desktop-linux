# Windows 11 Settings for Linux

A Settings app that looks and works like the one in Windows 11 and changes the real settings of your GNOME desktop.
Written in Python and Qt, in the same style as the [File Explorer](../file-explorer/README.md) and the
[Task Manager](../task-manager/README.md). Light and dark follow the system. Part of
[Windows 11 Desktop for Linux](../README.md).

Made for Ubuntu 24.04 with GNOME 46. To try it from this folder, run `./settings`.

## Open a page directly

```bash
win11-settings display
```

Links such as `ms-settings:bluetooth` work too. If Settings is already open, its window switches to that page.

Pages: `home`, `display`, `sound`, `notifications`, `power`, `storage`, `multitasking`, `about`, `bluetooth`, `network`,
`wifi`, `personalization`, `background`, `colors`, `themes`, `lockscreen`, `start`, `taskbar`, `fonts`, `apps`, `installed-apps`, `default-apps`,
`startup`, `accounts`, `time`, `language`, `accessibility`, `privacy`, `update`. The full list is in
[catalog.py](winsettings/catalog.py).

## What is in it

| Category | What you can change |
|---|---|
| System | Displays (arrangement, scale, resolution, refresh rate, orientation, brightness, night light), sound and volume mixer, notifications, power, battery level over time and battery health, storage and temporary files, multitasking, about |
| Bluetooth & devices | Pair, connect and remove devices, printers and scanners with their queue, mouse, touchpad, tablet, AutoPlay |
| Network & internet | Wi-Fi, known networks, Ethernet, VPN, mobile hotspot, airplane mode, proxy |
| Personalization | Background, light and dark mode, accent color, ready and saved themes, lock screen, Start, taskbar, fonts |
| Apps | Installed apps with search, sorting and uninstall, default apps, startup apps |
| Accounts | Your picture and name, sign-in options, other users |
| Time & language | Clock, time zone, language and region, keyboards, keyboard shortcuts |
| Accessibility | Text size, contrast, pointer, magnifier, screen reader, keyboard and mouse help |
| Privacy & security | Screen lock, firewall, location, camera, microphone, file history |
| System Update | Available updates, history |

Changes made elsewhere, such as in GNOME Settings or on the taskbar, show up here at once, and the other way round.

## Keyboard

| Keys | |
|---|---|
| Ctrl+F or Ctrl+E | Find a setting |
| Alt+Left | Back |
| Tab, Shift+Tab | Next and previous control |
| Enter or Space | Press |
| Arrows | Move a slider or choose from a list |

## What is different from Windows

- **Display changes:** GNOME itself asks "Keep these display settings?" and goes back after 20 seconds without an answer.
- **Lock screen:** GNOME always shows your desktop background, blurred. A separate picture is not possible.
- **Accent color** is used by the apps of the desktop. The Windows 11 taskbar and its apps keep the blue of Windows.
- **Camera and microphone** switches apply to sandboxed apps that ask first. Linux cannot hold back other apps.
- **Updates** are installed by the updater of your system, and it asks for your password.
- **Uninstalling** shows what would be removed first. It refuses when parts the desktop needs would go too.
- **Sound** needs PipeWire, which Ubuntu uses.
- Changing your own password, adding a printer and a few rare settings open the matching panel of GNOME Settings.

What your computer does not have is hidden or explained.

## Tests

```bash
tests/run.sh
```

They run without a screen, keep settings in memory and only note down the commands that would change something.
