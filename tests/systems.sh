#!/usr/bin/env bash
# The tests on another system, in a container that is thrown away afterwards (see .github/workflows/systems.yml).
# Only for such a container: it installs packages and adds a user.
#   tests/systems.sh install|versions|taskbar|apps|pictures
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
[[ -n "${CI:-}" && "$(id -u)" = 0 ]] || { echo "Only for a container on GitHub" >&2; exit 2; }
. /etc/os-release
results=/tmp/win11-results

as_user() { runuser -u tester -- env HOME=/home/tester USER=tester LANG=C.UTF-8 CI=1 PATH="/home/tester/.local/bin:$PATH" "$@"; }

install() {
    case "$ID" in
    ubuntu|debian)
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -q
        local more=(gnome-shell-extension-appindicator)
        [[ "$ID" = ubuntu ]] && more=(ubuntu-session ubuntu-settings gnome-shell-extension-ubuntu-dock gnome-shell-extension-appindicator yaru-theme-gnome-shell yaru-theme-icon fonts-ubuntu)
        apt-get install -qy --no-install-recommends gnome-shell gnome-settings-daemon nautilus xwayland x11-xserver-utils dbus dbus-user-session xdg-dbus-proxy \
            dconf-cli dconf-service dconf-gsettings-backend libglib2.0-bin libglib2.0-dev-bin xdg-utils gtk-update-icon-cache libgl1-mesa-dri libegl-mesa0 \
            python3-gi python3-pyqt5 python3-pyqt5.qtsvg python3-xlib qtwayland5 gpg gpgv evolution-data-server gir1.2-ecal-2.0 gir1.2-gweather-4.0 \
            gir1.2-gnomedesktop-4.0 pipewire-bin wireplumber adwaita-icon-theme sound-theme-freedesktop fonts-open-sans git gpg-agent pkexec xdg-desktop-portal xdg-desktop-portal-gnome \
            gnome-control-center gnome-remote-desktop openssl openssh-server ufw hostname gjs libnotify-bin gnome-calculator gnome-text-editor \
            gnome-shell-extension-prefs gnome-terminal gnome-system-monitor procps tzdata "${more[@]}" ;;
    fedora)
        dnf upgrade -qy --exclude='*.i686'
        dnf install -qy --setopt=install_weak_deps=False --exclude='*.i686' gnome-shell gnome-settings-daemon gnome-session nautilus xorg-x11-server-Xwayland xrdb xrandr dbus-daemon xdg-dbus-proxy \
            dconf glib2 glib2-devel xdg-utils gtk-update-icon-cache mesa-dri-drivers mesa-libEGL python3-gobject python3-qt5 qt5-qtsvg qt5-qtwayland python3-xlib gnupg2 \
            evolution-data-server libgweather4 gnome-desktop4 pipewire-utils wireplumber adwaita-icon-theme open-sans-fonts sound-theme-freedesktop git-core polkit xdg-desktop-portal xdg-desktop-portal-gnome \
            gnome-control-center gnome-remote-desktop openssl openssh-server /usr/bin/gpg-agent /usr/bin/hostname gjs libnotify libadwaita gnome-calculator \
            gnome-text-editor gnome-system-monitor gnome-console gnome-backgrounds gnome-shell-extension-appindicator \
            procps-ng util-linux findutils diffutils tzdata ;;
    arch)
        pacman -Syu --noconfirm --needed gnome-shell gnome-settings-daemon gnome-session nautilus xorg-xwayland xorg-xrdb xorg-xrandr dbus xdg-dbus-proxy dconf glib2 glib2-devel \
            xdg-utils gtk-update-icon-cache mesa python-gobject python-pyqt5 qt5-svg qt5-wayland python-xlib gnupg evolution-data-server libgweather-4 gnome-desktop-4 \
            pipewire wireplumber adwaita-icon-theme ttf-opensans sound-theme-freedesktop git polkit xdg-desktop-portal xdg-desktop-portal-gnome gnome-control-center \
            gnome-remote-desktop openssl openssh inetutils gjs libnotify libadwaita gnome-calculator gnome-text-editor gnome-system-monitor gnome-console gnome-backgrounds gnome-shell-extension-appindicator procps-ng diffutils which tzdata > /tmp/pacman.log || { tail -50 /tmp/pacman.log; exit 1; } ;;
    esac
    sysctl -qw kernel.apparmor_restrict_unprivileged_userns=0 2>/dev/null || true
    mkdir -p /tmp/.X11-unix; chmod 1777 /tmp/.X11-unix
    useradd -m tester
    ln -sf /usr/share/zoneinfo/Europe/Berlin /etc/localtime; echo Europe/Berlin > /etc/timezone
    # As install.sh does: some pages are only complete with the other apps there.
    as_user mkdir -p /home/tester/.local/bin
    for app in file-explorer/file-explorer:win11-file-explorer task-manager/task-manager:win11-task-manager settings/settings:win11-settings desktop/win11-desktop:win11-desktop; do
        as_user ln -sfn "$PWD/${app%:*}" "/home/tester/.local/bin/${app#*:}"
    done
    # Apps of several kinds, so that Start has groups.
    mkdir -p /usr/local/share/applications
    local kind name
    for kind in Office:Letters,Tables,Slides,Notes,Plans Graphics:Paint,Photos,Drawing,Scanner AudioVideo:Music,Films,Radio,Recorder Network:Browser,Mail,Chat,Calls Game:Chess,Cards,Tiles,Golf; do
        for name in $(tr , ' ' <<< "${kind#*:}"); do
            printf '[Desktop Entry]\nType=Application\nName=%s\nExec=gnome-calculator\nIcon=applications-other\nCategories=%s;\n' "$name" "${kind%:*}" > "/usr/local/share/applications/test-$name.desktop"
        done
    done
    sed 's|^Exec=|Exec=/home/tester/.local/bin/|' task-manager/win11-task-manager.desktop > /usr/local/share/applications/win11-task-manager.desktop
    mkdir -p "$results"
    chown -R tester "$results" .
}

versions() { echo "$PRETTY_NAME"; as_user gnome-shell --version; /usr/bin/python3 --version; nproc; free -m | sed -n 2p; }

taskbar() { as_user WIN11_TEST_BASE="$results/taskbar" taskbar/tests/all.sh -j 3; }

apps() {
    local bad=()
    try() { echo "== $1"; as_user QT_QPA_PLATFORM=offscreen timeout 900 "${@:2}" > "$results/$1.txt" 2>&1 && tail -n 3 "$results/$1.txt" || { bad+=("$1"); grep -v ' ok$' "$results/$1.txt" | sed -n 1,250p; }; }
    for name in update install parts doctor leftovers; do try "setup-$name" python3 "desktop/tests/test_$name.py"; done
    for name in ops ui desktop picker frames; do try "explorer-$name" python3 "file-explorer/tests/test_$name.py"; done
    try task-manager task-manager/tests/run.sh
    try settings settings/tests/run.sh
    echo "${#bad[@]} failed${bad[*]:+: ${bad[*]}}"
    ((! ${#bad[@]}))
}

# Every picture at half its size: small enough to fetch and look at.
pictures() {
    /usr/bin/python3 - "$results" <<'END'
import glob, os, sys
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage
os.makedirs(sys.argv[1] + "/pictures", exist_ok=True)
for f in glob.glob(sys.argv[1] + "/taskbar/**/*.png", recursive=True):
    p, name = QImage(f), os.path.relpath(f, sys.argv[1] + "/taskbar").replace("/", "-")[:-4]
    if p.width() >= 1000 and "-home-" not in name:
        p.scaledToWidth(p.width() // 2, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32).save(f"{sys.argv[1]}/pictures/{name}.jpg", "JPG", 75)
END
}

"$1"
