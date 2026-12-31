#!/usr/bin/env bash
# Someone new installs the package, logs in, turns everything on in the window, logs in again,
# and uninstalls it without turning it off first. In a private, off-screen GNOME Shell; the
# package is laid over /usr for these programs only and nothing on this computer changes.
#   tests/package.sh [FILE.deb]       needs bubblewrap
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
sh="$here/../taskbar/tests/shell.sh"

if [[ "${1:-}" == --root ]]; then       # root of the sandbox only
    mount -t overlay overlay -o "lowerdir=$2/usr:/usr" /usr
    mount -t overlay overlay -o "lowerdir=$2/etc/xdg:/etc/xdg" /etc/xdg
    shift 2
    exec unshare -U --map-user="$ID" --map-group="$ID" "$@"
fi

deb="$(readlink -f "${1:-$(ls "$here"/../dist/win11-desktop_*_all.deb | tail -1)}")"
export ID; ID="$(id -u)"
work="${WIN11_PACKAGE_TEST:-$(mktemp -d)}"
rm -rf "${work:?}/pkg"; mkdir -p "$work/pkg"
dpkg-deb -x "$deb" "$work/pkg"
# As the triggers do after a real installation.
cp /usr/share/icons/hicolor/index.theme "$work/pkg/usr/share/icons/hicolor/"
gtk-update-icon-cache -q -f "$work/pkg/usr/share/icons/hicolor"

bad=0
expect() { if [[ "$2" == *"$3"* ]]; then echo "ok    $1"; else echo "FAIL  $1: $2, not $3"; bad=1; fi; }
missing=""
for app in "file-explorer explorer win11-file-explorer" "task-manager taskman win11-task-manager" "settings winsettings win11-settings" "desktop win11desktop win11-desktop"; do
    read -r folder module name <<< "$app"
    missing+="$(cd "$here/../$folder" && find "$module" -type f ! -path '*/__pycache__/*' | while read -r f; do cmp -s "$f" "$work/pkg/usr/share/$name/$f" || echo "$f "; done)"
done
expect "every file of the apps is in the package" "[$missing]" "[]"
for part in taskbar lockscreen; do
    expect "and of the $part" "[$(diff -rq "$here/../$part/extension" "$work/pkg/usr/share/gnome-shell/extensions/win11-$part@azwad.local" | grep -v gschemas.compiled || true)]" "[]"
done

export WIN11_TEST_DIR="$work/shell" WIN11_TEST_SHOTS="$work" TEST_NEW=1 TEST_NOEXT=1
# Without this user's own copies of the apps.
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
with() { bwrap --dev-bind / / --proc /proc --unshare-user --uid 0 --gid 0 --cap-add ALL "$here/package.sh" --root "$work/pkg" "$@"; }
state() { "$sh" eval "[Main.layoutManager.panelBox.visible ? 'top bar' : 'no top bar', T.ext('ubuntu-dock@ubuntu.com').state === 1 ? 'dock' : 'no dock', T.bar?._bars?.length ? 'taskbar' : 'no taskbar'].join(', ')"; }
pins() { "$sh" in gsettings get org.gnome.shell favorite-apps | grep -o "win11[a-z-]*\|org.gnome.Nautilus" | tr '\n' ' '; }
trap '"$sh" stop' EXIT

echo "-- installed, first login"
with "$sh" start > /dev/null
expect "nothing has changed yet" "$(state)" "top bar, dock, no taskbar"
expect "Settings is a command" "$(with "$sh" in win11-settings --version 2>&1)" "Settings "
expect "and in the apps" "$(with "$sh" in grep '^Exec=' /usr/share/applications/win11-settings.desktop)" win11-settings
expect "it looks for updates after each login" "$(with "$sh" in readlink -e /usr/lib/systemd/user/graphical-session.target.wants/win11-desktop-update.timer)" win11-desktop-update.timer
expect "a release on GitHub is understood" "$(with "$sh" in win11-desktop update --check 2>&1)" ersion
expect "the desktop icons are off" "$(with "$sh" in win11-desktop status | grep '^Desktop:')" " off"
"$sh" eval "return T.until(() => !Main.overview.visible)" > /dev/null
# The window needs a display it can open on; Qt in here uses Xwayland.
with "$sh" run win11-desktop --first-login
window="global.get_window_actors().map(a => a.meta_window).find(w => w.title === 'Windows 11 Desktop')"
expect "the window opens by itself" "$("$sh" eval "return T.until(() => $window, 15000)")" true
"$sh" eval "await T.wait(700); await T.shot('window-off'); const r = $window.get_frame_rect(); await T.click(r.x + r.width - 122 - 34, r.y + r.height - 33)" > /dev/null
expect "one click turns the taskbar on" "$("$sh" eval "return T.until(() => T.bar?._bars?.length, 20000)")" true
"$sh" eval "await T.wait(1500); await T.shot('window-on')" > /dev/null
expect "instead of the dock and top bar" "$(state)" "no top bar, no dock, taskbar"
status="$(with "$sh" in win11-desktop status)"
expect "everything is on" "$(grep -c ' on$' <<< "$status")" 4
expect "the desktop icons too" "$(grep '^Desktop:' <<< "$status")" " on"
expect "File Explorer is pinned" "$(pins)" win11-file-explorer
"$sh" stop

echo "-- logged in again"
export TEST_KEEP=1
with "$sh" start > /dev/null
"$sh" eval "return T.until(() => T.bar?._bars?.length, 20000)" > /dev/null
expect "the taskbar is there" "$(state)" "no top bar, no dock, taskbar"
with "$sh" run win11-desktop --first-login; sleep 1.5
expect "the window stays away" "$("$sh" eval "!!$window")" false
"$sh" stop

echo "-- uninstalled while on, and logged in once more"
"$sh" start > /dev/null
"$sh" in bash -c 'eval "$(sed -n "s/^Exec=//p" "$HOME/.config/autostart/win11-desktop-leftovers.desktop")"'
sleep 1.5
expect "the dock and top bar are back" "$(state)" "top bar, dock, no taskbar"
expect "Files is pinned again" "$(pins)" org.gnome.Nautilus
expect "the shortcut is gone" "$("$sh" in gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)" "[]"
expect "and the clean-up too" "$("$sh" in bash -c 'ls -A "$HOME/.config/autostart" "$HOME/.local/share/win11-desktop" 2>/dev/null | grep -c win11 || true')" 0
exit $bad
