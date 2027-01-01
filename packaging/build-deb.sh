#!/usr/bin/env bash
# Builds dist/win11-desktop_<version>_all.deb. Needs dpkg-deb and glib-compile-schemas; no root.
set -euo pipefail
umask 022

here="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
name=win11-desktop
url=https://github.com/WakifRajin/win11-desktop-linux
version="$(cat "$here/VERSION")"
explorer_version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$here/file-explorer/explorer/__init__.py")"
maintainer="Azwad Wakif Rajin <69780475+WakifRajin@users.noreply.github.com>"
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$here" log -1 --format=%ct 2>/dev/null || date +%s)}"

root="$(mktemp -d)"
trap 'rm -rf "${root:?}"' EXIT
chmod 755 "$root"
share="$root/usr/share"
doc="$share/doc/$name"
mkdir -p "$root/DEBIAN" "$root/usr/bin" "$doc"

# app NAME FOLDER COMMAND MODULE: a Python app in /usr/share/NAME with its command, menu entry and icon
app() {
    local to="$share/$1"
    install -Dm 755 "$here/$2/$3" "$to/$3"
    # The system's own Python has the required modules; another one earlier in PATH may not.
    sed -i '1s|.*|#!/usr/bin/python3|' "$to/$3"
    # All of it: Settings brings a small extension too, which is not Python.
    (cd "$here/$2" && find "$4" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -exec install -Dm 644 '{}' "$to/{}" \;)
    ln -s "../share/$1/$3" "$root/usr/bin/$1"
    install -Dm 644 "$here/$2/$1.desktop" "$share/applications/$1.desktop"
    install -Dm 644 "$here/$2/icon.svg" "$share/icons/hicolor/scalable/apps/$1.svg"
}
app win11-file-explorer file-explorer file-explorer explorer
app win11-task-manager task-manager task-manager taskman
app win11-settings settings settings winsettings
app win11-desktop desktop win11-desktop win11desktop
install -m 644 "$here/VERSION" "$share/$name/VERSION"
# Updates: a timer for everyone who logs in, and the one step that needs root.
install -m 755 "$here/desktop/install-update" "$share/$name/install-update"
install -m 644 "$here/desktop/release.gpg" "$share/$name/release.gpg"
install -Dm 644 "$here/desktop/io.github.wakifrajin.win11-desktop.policy" "$share/polkit-1/actions/io.github.wakifrajin.win11-desktop.policy"
units="$root/usr/lib/systemd/user"
install -Dm 644 "$here/desktop/$name-update.service" "$units/$name-update.service"
install -Dm 644 "$here/desktop/$name-update.timer" "$units/$name-update.timer"
install -d "$units/graphical-session.target.wants"
ln -s "../$name-update.timer" "$units/graphical-session.target.wants/$name-update.timer"
# Only a source for --make-default to link to: the system-wide place for it belongs to other file managers.
install -d "$share/win11-file-explorer/dbus"
printf '[D-BUS Service]\nName=org.freedesktop.FileManager1\nExec=/usr/bin/win11-file-explorer --service\n' \
    > "$share/win11-file-explorer/dbus/org.freedesktop.FileManager1.service"
printf '[D-BUS Service]\nName=org.freedesktop.impl.portal.desktop.win11explorer\nExec=/usr/bin/win11-file-explorer --service\n' \
    > "$share/win11-file-explorer/dbus/org.freedesktop.impl.portal.desktop.win11explorer.service"
install -Dm 644 "$here/file-explorer/portal/win11explorer.portal" "$share/win11-file-explorer/portal/win11explorer.portal"

for part in taskbar lockscreen; do
    extension="$share/gnome-shell/extensions/win11-$part@azwad.local"
    mkdir -p "$extension"
    cp -r "$here/$part/extension/." "$extension/"
    glib-compile-schemas --strict "$extension/schemas"
    find "$extension" -type d -exec chmod 755 {} + -o -type f -exec chmod 644 {} +
done
install -m 755 "$here/taskbar/win11-taskbar" "$root/usr/bin/win11-taskbar"

# Asks everyone once, at their next login, whether to switch it on.
install -Dm 644 "$here/desktop/win11-desktop-first-login.desktop" "$root/etc/xdg/autostart/win11-desktop-first-login.desktop"
echo /etc/xdg/autostart/win11-desktop-first-login.desktop > "$root/DEBIAN/conffiles"

cat > "$doc/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: Windows 11 Desktop for Linux
Source: $url

Files: *
Copyright: 2026 Azwad Wakif Rajin
License: GPL-3
 This program is free software: you can redistribute it and/or modify it under
 the terms of the GNU General Public License version 3 as published by the Free
 Software Foundation.
 .
 This program is distributed in the hope that it will be useful, but WITHOUT
 ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
 FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.
 .
 On Debian systems, the full text of the license is in
 /usr/share/common-licenses/GPL-3.
EOF
gzip -9n > "$doc/changelog.gz" <<EOF
$name ($version) stable; urgency=medium

  * See $url/releases

 -- $maintainer  $(date -u -R -d "@$SOURCE_DATE_EPOCH")
EOF

# It contains what the older win11-file-explorer package did, so it takes that one's place.
cat > "$root/DEBIAN/control" <<EOF
Package: $name
Version: $version
Architecture: all
Maintainer: $maintainer
Installed-Size: $(du -sk --apparent-size "$root/usr" | cut -f1)
Depends: python3 (>= 3.9), python3-gi, python3-pyqt5, python3-pyqt5.qtsvg, qtwayland5, python3-xlib, libx11-6, libxext6, xdg-utils, dconf-cli, gpgv
Recommends: gnome-shell (>= 46~), gvfs, gvfs-backends, ffmpegthumbnailer, poppler-utils, fonts-open-sans, wireplumber, pipewire-bin, network-manager, bluez, power-profiles-daemon, pkexec, packagekit-tools, update-manager, gnome-control-center, pciutils, gir1.2-gnomedesktop-4.0, gir1.2-gweather-4.0, gir1.2-ecal-2.0, evolution-data-server
Provides: win11-file-explorer (= $explorer_version)
Conflicts: win11-file-explorer
Replaces: win11-file-explorer
Section: gnome
Priority: optional
Homepage: $url
Description: Windows 11 style taskbar, File Explorer, Settings and Task Manager
 Makes the desktop look and work like Windows 11:
 .
  * a taskbar with Start, search, window previews, tray, quick settings and
    calendar, instead of the dock and the top bar (needs GNOME 46 to 51)
  * snap layouts, Alt+Tab and Task View
  * File Explorer, a file manager with tabs, Home, Gallery and This PC
  * desktop icons and the desktop right-click menu
  * Settings, for display, sound, network, personalization and more
  * Task Manager, with processes, live graphs, startup apps and services
  * tells you about new versions and installs them with one click
 .
 After installing, log out and in: a window offers to switch it all on. The
 same window, "Windows 11 Desktop" in the apps, switches each part off again.
EOF
# Compiled Python files make the apps start faster; users cannot write them to /usr themselves.
cat > "$root/DEBIAN/postinst" <<EOF
#!/bin/sh
set -e
if [ "\$1" = configure ]; then
    if command -v py3compile >/dev/null 2>&1; then
        for app in win11-file-explorer win11-task-manager win11-settings win11-desktop; do
            py3compile -p $name /usr/share/\$app
        done
    fi
    if [ -z "\$2" ]; then
        echo "Windows 11 Desktop: log out and in again, then choose Turn everything on."
    fi
fi
EOF
cat > "$root/DEBIAN/prerm" <<EOF
#!/bin/sh
set -e
if command -v py3clean >/dev/null 2>&1; then
    py3clean -p $name
else
    find /usr/share/win11-file-explorer /usr/share/win11-task-manager /usr/share/win11-settings \\
        /usr/share/win11-desktop \\
        -name '*.pyc' -delete
fi
if [ "\$1" = remove ]; then
    echo "Windows 11 Desktop: log out and in again to get the old dock and top bar back."
    echo "If the old desktop icons stay away, run: gnome-extensions enable ding@rastersoft.com"
fi
EOF
chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm"
(cd "$root" && find usr etc -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)

mkdir -p "$here/dist"
dpkg-deb --root-owner-group -Zxz --build "$root" "$here/dist/${name}_${version}_all.deb"
