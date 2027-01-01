# Windows 11 Settings for Linux

A Settings app that looks and works like the one in Windows 11 and changes the real settings of your GNOME desktop.
Written in Python and Qt, in the same style as the [File Explorer](../file-explorer/README.md) and the
[Task Manager](../task-manager/README.md). Light and dark follow the system. Part of
[Windows 11 Desktop for Linux](../README.md).

Made for GNOME 46 to 51. To try it from this folder, run `./settings`.

## Open a page directly

```bash
win11-settings display
```

Links such as `ms-settings:bluetooth` work too. `win11-settings display#scale` opens a page at one setting. If Settings is already open, its window switches to that page.

Some of the pages: `home`, `display`, `color-profiles`, `sound`, `notifications`, `focus`, `power`, `battery`, `storage`, `disks`,
`multitasking`, `clipboard`, `remote-desktop`, `developers`, `about`, `bluetooth`, `printers`, `mouse`, `touchpad`, `pen`, `network`, `wifi`,
`ethernet`, `vpn`, `dialup`, `hotspot`, `proxy`, `personalization`, `background`, `colors`, `themes`, `lockscreen`, `start`, `taskbar`, `fonts`,
`apps`, `installed-apps`, `default-apps`, `startup`, `accounts`, `sign-in`, `email-accounts`, `time`, `language`, `typing`,
`accessibility`, `privacy`, `firewall`, `device-security`, `update`. The full list is in [catalog.py](winsettings/catalog.py).

Every page and most single settings are also found by the search in the app and by Start.

## What is in it

| Category | What you can change |
|---|---|
| System | Displays (arrangement, scale, resolution, refresh rate, HDR, variable refresh rate, color mode, RGB range, privacy screen, orientation, brightness, night light, color profiles), graphics card for each app, sound devices with balance and tests, volume mixer, notifications for each app, focus sessions, power, lid and buttons, battery level over time and battery health, storage and temporary files, disks and volumes, multitasking, title bars and how windows come to the front, nearby sharing, troubleshooting, recovery, Remote Desktop, SSH, about |
| Bluetooth & devices | Pair, connect and remove devices, add printers and see their queue, scanners, cameras and their picture, USB devices, mouse, touchpad with swipes of three and four fingers, pen and touch, AutoPlay |
| Network & internet | Wi-Fi with joining in place, hidden and enterprise networks and QR codes, known networks, Ethernet, IP and DNS addresses, VPN, dial-up (PPPoE), mobile hotspot, cellular, airplane mode, proxy, data usage, adapters and their details, network reset |
| Personalization | Background, light and dark mode, accent color, ready and saved themes, lock screen, Start, taskbar, fonts and how text is drawn |
| Apps | Installed apps with search, sorting and uninstall, options and permissions of each app, default apps by kind, file type or app, startup apps and commands |
| Accounts | Your picture and name, password, fingerprint, automatic sign-in, email and online accounts, other users |
| Time & language | Clock, time zone, clocks of other places, display language and adding one, regional formats, keyboards and special keys, keyboard shortcuts |
| Accessibility | Text size, contrast, pointer, text cursor, magnifier, screen reader, audio, keyboard and mouse help |
| Privacy & security | Screen lock, firewall with its rules, device security (secure boot, TPM, encryption), location, camera, microphone and other permissions, diagnostics, file history, search and its index |
| System Update | Available updates, history, automatic updates, firmware, pausing Snap apps |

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
- **Lock screen:** a picture of its own needs the Windows 11 lock screen, which has a switch on that page. GNOME's own always shows your
  desktop background, blurred.
- **Accent color** is used by the apps of the desktop. With "Use it everywhere", also by the Windows 11 taskbar and its apps.
- **Camera and microphone** switches apply to sandboxed apps that ask first. Linux cannot hold back other apps.
- **Updates** are installed by the updater of your system, and it asks for your password.
- **Uninstalling** shows what would be removed first. It refuses when parts the desktop needs would go too.
- **Sound** needs PipeWire, which Ubuntu uses.
- **Adding an online account** opens the window of GNOME, because only that one can show the sign-in pages of Google and others.
- **Device security** only shows what the computer reports. Secure boot and drive encryption cannot be changed from a running system.
- **Remote Desktop** uses the one of GNOME (`gnome-remote-desktop`), with a user name and password of its own.

What your computer does not have is hidden or explained.

A setting that an administrator has locked (with the locks of `dconf`) is grey, and the page says "Some of these settings are managed by your
organization", as on Windows.

## Optional programs

Nothing else has to be installed. When these are there, the pages for them work: `cups` (printers), `bluez` (Bluetooth), `colord` (color
profiles), `udisks2` (disks), `fprintd` (fingerprint), `vnstat` (data usage of the last days), `ufw` or `firewalld` (firewall),
`gnome-remote-desktop`, `openssh-server`, `fwupd` (firmware security level), `flatpak` and `snap` (permissions of their apps),
`switcheroo-control` (graphics card for an app), `gnome-user-share`, `rygel` and `samba` (sharing), `localsearch` or `tracker` (search index),
`unattended-upgrades` or `dnf-automatic` (automatic updates).

## Files it writes

Almost everything is kept where GNOME keeps it. These files are its own, or are changed only when you change the setting:

- `~/.config/autostart/win11-focus-end.desktop`, only during a focus session, so that Do not disturb ends even after a restart
- `/etc/systemd/logind.conf.d/90-win11-settings.conf`, once you change what the lid or the power button does. It asks for your password.
- `/etc/apt/apt.conf.d/20auto-upgrades` and `52win11-settings`, for automatic updates. It asks for your password.
- A copy of an app's entry in `~/.local/share/applications`, when you choose the graphics card for that app
- `~/.config/rygel.conf` and `~/.config/user-share/passwd`, for the folders and the password of sharing
- `~/.config/win11-settings/gestures.json` and a link in `~/.local/share/gnome-shell/extensions`, once you change what a swipe with three or four fingers does.
  A small extension (`winsettings/shell`) does that, because GNOME has no settings for it. It needs Wayland, and starts when you sign in again.

## Tests

```bash
tests/run.sh
```

They run without a screen, keep settings in memory and only note down the commands that would change something. Networks, printers,
Bluetooth devices, accounts and other services are made-up ones.

To run something on a real desktop that nobody sees, with pictures of its screen in a folder:

```bash
tests/session.sh wayland /tmp/pictures python3 "$PWD/tests/test_network.py"
```

After adding a setting, write the index of the search anew. A test fails when something on a page is not in it:

```bash
python3 tests/make_index.py
```

The swipes are tried in a private GNOME Shell:

```bash
tests/gestures.sh
```

`native` is Wayland with fractional scaling, `x11` is an X11 session.
