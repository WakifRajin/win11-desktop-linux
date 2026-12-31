#!/usr/bin/env bash
# Windows 11 Desktop @VERSION@ for Linux: one download for every system.
#
#   bash win11-desktop-installer.run             install it, or bring it to this version
#   bash win11-desktop-installer.run --remove    remove it, and go back to the desktop from before
#
#   --yes    do not ask before installing what it needs
#   --off    install it, and switch nothing on yet
#
# Ubuntu, Debian and their relatives get the package. Other systems get a copy in the home folder, and only what
# it needs comes from their own package manager. This part is a text to read; what follows its last line is an archive.
# https://github.com/WakifRajin/win11-desktop-linux
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022

version=@VERSION@
lines=@LINES@
sum=@SUM@
self="$(readlink -f "${BASH_SOURCE[0]:-$0}")"

say() { printf '%s\n' "$@"; }
die() { printf '%s\n' "$*" >&2; exit 1; }

remove=0 yes=0 options=() updating=0
for a in "$@"; do
    case "$a" in
    --remove) remove=1 ;;
    --yes|-y) yes=1 ;;
    --off) options=(--off) ;;
    --update) updating=1 yes=0 options=(--off) ;;       # from its own updater: no questions, and nothing is switched on
    --version) say "$version"; exit ;;
    *) sed -n '2,13s/^# \{0,1\}//p' "$self"; [[ "$a" == --help || "$a" == -h ]] && exit 0 || exit 2 ;;
    esac
done

[[ "$(id -u)" != 0 ]] || die "Start it as yourself, without sudo. It asks for the password when it needs it."
data="${XDG_DATA_HOME:-${HOME:?}/.local/share}"
app="${data:?}/win11-desktop/app"
# An update that was cut off between its two renames left only the version from before. It is the good one.
[[ -d "$app" || ! -d "$app.old" ]] || mv "$app.old" "$app"

# Which package manager this system is made with. The tools of others may be there too.
family=other
if [[ -e /run/ostree-booted ]] && command -v rpm-ostree >/dev/null; then family=ostree
elif command -v apt-get >/dev/null && [[ -s /var/lib/dpkg/status ]]; then family=apt
elif command -v pacman >/dev/null && [[ -d /var/lib/pacman/local ]]; then family=pacman
elif command -v zypper >/dev/null; then family=zypper
elif command -v dnf >/dev/null; then family=dnf
fi

as_root() {
    if command -v sudo >/dev/null; then sudo "$@"
    elif command -v pkexec >/dev/null; then pkexec "$@"
    else die "This needs an administrator. Run this as root, and then start the installer again:
  $*"
    fi
}

agree() {   # QUESTION
    ((yes)) && return
    [[ -t 0 ]] || die "Nothing was changed. Start it in a terminal, or with --yes."
    local answer
    read -r -p "$1 [Y/n] " answer
    [[ -z "$answer" || "$answer" == [Yy]* ]] || die "Nothing was changed."
}

if ((remove)); then
    if [[ -x "$app/install.sh" ]]; then
        "$app/install.sh" --remove
        rm -rf "${app:?}" "${app:?}.old" "${app:?}.new"
        rmdir "$data/win11-desktop" 2>/dev/null || true
    elif [[ "$family" == apt ]] && dpkg-query -W win11-desktop >/dev/null 2>&1; then
        win11-desktop off || true
        wait=()
        ((!yes)) || wait=(-y)
        as_root apt-get remove "${wait[@]}" win11-desktop
    else
        die "It was not installed with this installer. Nothing was changed."
    fi
    exit
fi

# A copy from elsewhere, such as a folder made with git, would get into the way of this one.
link="$HOME/.local/bin/win11-desktop"
if [[ -L "$link" && "$(readlink -f "$link")" != "$(readlink -f "$app" || true)/"* ]]; then
    other="$(readlink -f "$link")"
    [[ ! -e "$other" ]] || die "It is already installed from ${other%/desktop/win11-desktop}
Update that one, or remove it with its ./install.sh --remove first. Nothing was changed."
fi

command -v sha256sum >/dev/null && command -v tar >/dev/null && command -v gzip >/dev/null || die "It needs tar, gzip and sha256sum."
tmp="$(mktemp -d)"
trap 'rm -rf "${tmp:?}"' EXIT
tail -n "+$((lines + 1))" "$self" > "$tmp/all.tar.gz"
[[ "$(sha256sum < "$tmp/all.tar.gz")" == "$sum "* ]] || die "The download is damaged or incomplete. Download it again."
tar -xzf "$tmp/all.tar.gz" -C "$tmp" --no-same-owner
rm "$tmp/all.tar.gz"

# The package, unless there is a copy in the home folder already.
if [[ "$family" == apt && ! -d "$app" ]]; then
    ((!updating)) || die "This is not a copy made by the installer."
    say "Installing the package of version $version."
    chmod 755 "$tmp"            # apt reads it as a user of its own
    # Over a package that is there already, the person's switches stay as they are.
    case "$(dpkg-query -W -f='${Status}' win11-desktop 2>/dev/null || true)" in
    ""|*" not-installed"|*" config-files") ;;
    *) options=(--off) ;;
    esac
    command -v gnome-shell >/dev/null || say "This system has no GNOME: File Explorer and Task Manager will work, the taskbar will not."
    wait=()
    ((!yes)) || wait=(-y)
    as_root apt-get install "${wait[@]}" "$tmp/package/win11-desktop_${version}_all.deb"
    say "" "Installed. New versions are found and installed with one click."
    if [[ "${options[*]:-}" == --off || -z "${XDG_CURRENT_DESKTOP:-}" ]]; then
        say "“Windows 11 Desktop” in your apps has a switch for each part."
    else
        win11-desktop on || true
        say "Log out and in again to see the new taskbar."
    fi
    exit
fi

python_works() { /usr/bin/python3 -c 'import sys, gi, Xlib, PyQt5.QtSvg, PyQt5.QtNetwork, PyQt5.QtWidgets; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; }
works() { command -v xdg-mime >/dev/null && python_works; }
if ! works; then
    case "$family" in
    pacman) get=(pacman -S --needed python python-gobject python-pyqt5 qt5-svg qt5-wayland python-xlib xdg-utils ttf-opensans) ;;
    dnf)    get=(dnf install python3 python3-gobject python3-qt5 qt5-qtsvg qt5-qtwayland python3-xlib xdg-utils open-sans-fonts) ;;
    zypper) get=(zypper install python3 python3-gobject python3-qt5 libQt5Svg5 libqt5-qtwayland python3-python-xlib xdg-utils) ;;
    ostree) die "Install what it needs first, restart, and then start this installer again:
  rpm-ostree install python3-qt5 qt5-qtwayland python3-xlib xdg-utils" ;;
    apt)    get=(apt-get install python3-pyqt5 python3-pyqt5.qtsvg qtwayland5 python3-gi python3-xlib xdg-utils) ;;
    *)      die "Install these with your package manager, and then start this installer again:
  Python 3.9 or newer, with PyGObject, PyQt5 (and its Svg module), python-xlib; xdg-utils; and Qt 5 for Wayland" ;;
    esac
    ((!updating)) || die "The new version needs more packages: sudo ${get[*]}"
    say "It needs a few packages of your system:" "  sudo ${get[*]}"
    agree "Install them now?"
    if ((yes)); then
        case "$family" in
        pacman) get+=(--noconfirm) ;;
        zypper) get=(zypper --non-interactive "${get[@]:1}") ;;
        *) get+=(-y) ;;
        esac
    fi
    as_root "${get[@]}"
    python_works || die "They are installed, but Python does not find them. Is /usr/bin/python3 the Python of your system?"
fi

# Copied in next to the old one first, which may take long: /tmp is often another disk. Then two renames swap them.
mkdir -p "${app%/*}"
rm -rf "${app:?}.new"
if ! { cp -a "$tmp/app" "$app.new" && sync -f "$app.new"; }; then
    rm -rf "${app:?}.new"
    die "Your home folder could not be written to. Is the disk full? Nothing was changed."
fi
rm -rf "${app:?}.old"
[[ ! -d "$app" ]] || mv "$app" "$app.old"
if ! mv "$app.new" "$app"; then
    [[ ! -d "$app.old" ]] || mv "$app.old" "$app"
    die "The new version could not be put in place. Nothing was changed."
fi
rm -rf "${app:?}.old"
"$app/install.sh" "${options[@]}"
((updating)) || say "Log out and in again to see the new taskbar. To remove it all: bash $(basename "$self") --remove"
exit
