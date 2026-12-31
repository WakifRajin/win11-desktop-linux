#!/usr/bin/env bash
# Installs the Windows 11 Desktop from this folder for the current user. No root needed.
# The installer from the releases is easier: see README.md.
#   ./install.sh            install everything and switch it on; over an older one, the switches stay as they are
#   ./install.sh --off      install everything, and switch nothing on yet
#   ./install.sh --remove   go back to the desktop from before and remove it
# File Explorer, Task Manager and Settings run from this folder, so keep it. The taskbar is copied.
set -euo pipefail

here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
data="${XDG_DATA_HOME:-${HOME:?}/.local/share}"
bin="${HOME:?}/.local/bin"
# A HOME made up for a test, with the real XDG_DATA_HOME left over, would overwrite your own menu entries.
account="$(getent passwd "$(id -u)" | cut -d: -f6 || true)"
if [[ "$HOME" != "$account" && "$(realpath -m "$data")/" != "$(realpath -m "$HOME")/"* ]]; then
    echo "HOME is not your home folder, but XDG_DATA_HOME is outside it. Nothing was changed." >&2
    exit 1
fi
uuid=win11-taskbar@azwad.local
extension="${data:?}/gnome-shell/extensions/${uuid:?}"
lockscreen="${data:?}/gnome-shell/extensions/win11-lockscreen@azwad.local"
# name, and its command in this folder. They are started through links, because some desktop tools
# cannot start a command with a space in its path.
apps=("win11-file-explorer file-explorer/file-explorer" "win11-task-manager task-manager/task-manager" "win11-settings settings/settings" "win11-desktop desktop/win11-desktop")

# Looks for new versions once a day. Only the real user has a systemd to tell about it, not a test's HOME.
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
timer=win11-desktop-update
user_systemd() { [[ "$HOME" == "$account" ]] && systemctl --user "$@" 2>/dev/null || true; }

refresh() {
    update-desktop-database "$data/applications" 2>/dev/null || true
    gtk-update-icon-cache -q -t "$data/icons/hicolor" 2>/dev/null || true
}

case "${1:-}" in
--remove)
    "$here/desktop/win11-desktop" off
    [[ ! -e "$extension" ]] || "$here/taskbar/win11-taskbar" uninstall
    # Made by Settings once a touchpad gesture was changed.
    gestures="$data/gnome-shell/extensions/win11-gestures@azwad.local"
    [[ ! -L "$gestures" ]] || { gnome-extensions disable win11-gestures@azwad.local 2>/dev/null || true; unlink "$gestures"; }
    (cd "$here/desktop" && /usr/bin/python3 -c 'from win11desktop import leftovers; leftovers.drop_focus(); leftovers.drop_lock_screen(); leftovers.drop_kept()') || true
    rm -rf "${lockscreen:?}"
    for app in "${apps[@]}"; do
        name="${app%% *}"
        rm -f "${data:?}/applications/${name:?}.desktop" "${data:?}/icons/hicolor/scalable/apps/${name:?}.svg"
        [[ ! -L "$bin/$name" ]] || unlink "${bin:?}/${name:?}"
    done
    user_systemd stop "$timer.timer"
    rm -f "${units:?}/$timer.timer" "$units/$timer.service" "$units/graphical-session.target.wants/$timer.timer"
    user_systemd daemon-reload
    rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/win11-desktop/update.json" "${XDG_CONFIG_HOME:-$HOME/.config}/win11-desktop/install-pending"
    rmdir "${XDG_CONFIG_HOME:-$HOME/.config}/win11-desktop" 2>/dev/null || true
    rm -f "${bin:?}/win11-taskbar" "${data:?}/win11-desktop/state.json"
    rmdir "$data/win11-desktop" "$data/win11-file-explorer" 2>/dev/null || true
    refresh
    echo "Removed. Your settings remain in ~/.config/win11-file-explorer and ~/.config/win11-task-manager."
    exit ;;
""|--off) ;;
*)
    echo "Usage: ./install.sh [--off|--remove]" >&2
    exit 2 ;;
esac

if ! /usr/bin/python3 -c 'import gi, Xlib, PyQt5.QtSvg, PyQt5.QtNetwork' 2>/dev/null; then
    echo "Missing packages. Install them with:" >&2
    echo "  Ubuntu, Debian:  sudo apt install python3-pyqt5 python3-pyqt5.qtsvg qtwayland5 python3-gi python3-xlib" >&2
    echo "  Fedora:          sudo dnf install python3-gobject python3-qt5 qt5-qtsvg qt5-qtwayland python3-xlib" >&2
    echo "  Arch:            sudo pacman -S --needed python-gobject python-pyqt5 qt5-svg qt5-wayland python-xlib" >&2
    echo "  openSUSE:        sudo zypper install python3-gobject python3-qt5 libQt5Svg5 libqt5-qtwayland python3-python-xlib" >&2
    exit 1
fi
for app in "${apps[@]}"; do
    link="$bin/${app%% *}"
    if [[ -e "$link" && ! -L "$link" ]]; then
        echo "$link exists and is not a link made by this script. Nothing was changed." >&2
        exit 1
    fi
done

# Installed before, so the person has made their choices. The taskbar's command is written last: without it, the
# first installation did not finish.
had=0
if [[ -L "$bin/win11-desktop" ]] && { [[ -e "$bin/win11-taskbar" ]] || ! command -v gnome-shell >/dev/null; }; then had=1; fi

mkdir -p "$data/applications" "$data/icons/hicolor/scalable/apps" "$bin"
for app in "${apps[@]}"; do
    name="${app%% *}" file="$here/${app#* }"
    folder="$(dirname "$file")"
    ln -sfn "$file" "$bin/$name"
    cp "$folder/icon.svg" "$data/icons/hicolor/scalable/apps/$name.svg"
    sed "s|^Exec=$name|Exec=$bin/$name|" "$folder/$name.desktop" > "$data/applications/$name.desktop"
done
refresh

mkdir -p "$units/graphical-session.target.wants"
# %h is the home folder.
sed "s|/usr/bin/win11-desktop|%h/.local/bin/win11-desktop|" "$here/desktop/$timer.service" > "$units/$timer.service"
cp "$here/desktop/$timer.timer" "$units/$timer.timer"
ln -sfn "../$timer.timer" "$units/graphical-session.target.wants/$timer.timer"
user_systemd daemon-reload
user_systemd restart "$timer.timer"

if command -v gnome-shell >/dev/null; then
    # Not in PATH on every system.
    compile="$(command -v glib-compile-schemas || ls /usr/lib/*/glib-2.0/glib-compile-schemas 2>/dev/null | head -1)"
    mkdir -p "$data/gnome-shell/extensions"
    for pair in "taskbar $extension" "lockscreen $lockscreen"; do
        # Swapped in whole, so that a half-copied version is never loaded.
        to="${pair#* }"
        new="$(mktemp -d "$data/gnome-shell/extensions/.win11-XXXXXX")"
        trap 'rm -rf "${new:?}"' EXIT
        cp -r "$here/${pair%% *}/extension/." "$new/"
        cp "$here/LICENSE" "$new/"
        if [[ -n "$compile" ]]; then
            "$compile" --strict "$new/schemas"
        elif [[ ! -e "$new/schemas/gschemas.compiled" ]]; then
            echo "glib-compile-schemas is missing. It comes with the development files of GLib." >&2
            exit 1
        fi
        chmod 755 "$new"
        rm -rf "${to:?}"
        mv "$new" "$to"
        trap - EXIT
    done
    install -m 755 "$here/taskbar/win11-taskbar" "$bin/win11-taskbar"
fi

# The updater's note that a fetched version still waits to be installed.
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/win11-desktop/install-pending"
echo "Installed. “Windows 11 Desktop” in your apps has a switch for each part."
[[ "${1:-}" == "--off" ]] || ((had)) || "$bin/win11-desktop" on
