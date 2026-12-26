#!/usr/bin/env bash
# Installs the Windows 11 Desktop from this folder for the current user. No root needed.
# On Ubuntu 24.04 the .deb package is easier: see README.md.
#   ./install.sh            install everything and switch it on
#   ./install.sh --off      install everything, and switch nothing on yet
#   ./install.sh --remove   go back to the desktop from before and remove it
# File Explorer and Task Manager run from this folder, so keep it. The taskbar is copied.
set -euo pipefail

here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
data="${XDG_DATA_HOME:-${HOME:?}/.local/share}"
bin="${HOME:?}/.local/bin"
uuid=win11-taskbar@azwad.local
extension="${data:?}/gnome-shell/extensions/${uuid:?}"
# name, and its command in this folder. They are started through links, because some desktop tools
# cannot start a command with a space in its path.
apps=("win11-file-explorer file-explorer/file-explorer" "win11-task-manager task-manager/task-manager" "win11-desktop desktop/win11-desktop")

refresh() {
    update-desktop-database "$data/applications" 2>/dev/null || true
    gtk-update-icon-cache -q -t "$data/icons/hicolor" 2>/dev/null || true
}

case "${1:-}" in
--remove)
    "$here/desktop/win11-desktop" off
    [[ ! -e "$extension" ]] || "$here/taskbar/win11-taskbar" uninstall
    for app in "${apps[@]}"; do
        name="${app%% *}"
        rm -f "${data:?}/applications/${name:?}.desktop" "${data:?}/icons/hicolor/scalable/apps/${name:?}.svg"
        [[ ! -L "$bin/$name" ]] || unlink "${bin:?}/${name:?}"
    done
    rm -f "${bin:?}/win11-taskbar" "${data:?}/win11-desktop/state.json"
    rmdir "$data/win11-desktop" 2>/dev/null || true
    refresh
    echo "Removed. Your settings remain in ~/.config/win11-file-explorer and ~/.config/win11-task-manager."
    exit ;;
""|--off) ;;
*)
    echo "Usage: ./install.sh [--off|--remove]" >&2
    exit 2 ;;
esac

if ! /usr/bin/python3 -c 'import gi, Xlib, PyQt5.QtSvg, PyQt5.QtNetwork' 2>/dev/null; then
    echo "Missing packages. On Ubuntu and Debian, install them with:" >&2
    echo "  sudo apt install python3-pyqt5 python3-pyqt5.qtsvg python3-gi python3-xlib" >&2
    exit 1
fi
for app in "${apps[@]}"; do
    link="$bin/${app%% *}"
    if [[ -e "$link" && ! -L "$link" ]]; then
        echo "$link exists and is not a link made by this script. Nothing was changed." >&2
        exit 1
    fi
done

mkdir -p "$data/applications" "$data/icons/hicolor/scalable/apps" "$bin"
for app in "${apps[@]}"; do
    name="${app%% *}" file="$here/${app#* }"
    folder="$(dirname "$file")"
    ln -sfn "$file" "$bin/$name"
    cp "$folder/icon.svg" "$data/icons/hicolor/scalable/apps/$name.svg"
    sed "s|^Exec=$name|Exec=$bin/$name|" "$folder/$name.desktop" > "$data/applications/$name.desktop"
done
refresh

if command -v gnome-shell >/dev/null; then
    # Not in PATH on every system.
    compile="$(command -v glib-compile-schemas || ls /usr/lib/*/glib-2.0/glib-compile-schemas 2>/dev/null | head -1)"
    # Swapped in whole, so that a half-copied version is never loaded.
    mkdir -p "$data/gnome-shell/extensions"
    new="$(mktemp -d "$data/gnome-shell/extensions/.win11-XXXXXX")"
    trap 'rm -rf "${new:?}"' EXIT
    cp -r "$here/taskbar/extension/." "$new/"
    cp "$here/LICENSE" "$new/"
    "${compile:?glib-compile-schemas is missing}" --strict "$new/schemas"
    chmod 755 "$new"
    rm -rf "${extension:?}"
    mv "$new" "$extension"
    trap - EXIT
    install -m 755 "$here/taskbar/win11-taskbar" "$bin/win11-taskbar"
fi

echo "Installed. “Windows 11 Desktop” in your apps has a switch for each part."
[[ "${1:-}" == "--off" ]] || "$bin/win11-desktop" on
