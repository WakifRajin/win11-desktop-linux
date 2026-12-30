#!/usr/bin/env bash
# Runs a command on a real desktop that nobody sees: the test shell of the taskbar, on Wayland, on Wayland
# with fractional scaling (where the app draws Wayland windows of its own) or on X11.
#   session.sh wayland|native|x11 FOLDER COMMAND...       keeps pictures of the whole screen in FOLDER
# The programs in it have their own home and settings, and see the system only through a read-only filter.
shell="$(dirname "$(readlink -f "$0")")/../../taskbar/tests/shell.sh"
kind="$1"; out="$(mkdir -p "$2" && realpath "$2")"; shift 2
base="${TMPDIR:-/tmp}/win11-settings-$kind"
unset DISPLAY WAYLAND_DISPLAY QT_QPA_PLATFORM
export WIN11_TEST_PLATFORM="" TEST_NEW=1        # the app chooses the platform itself
inner() { WIN11_TEST_DIR="$base/inner" "$shell" "$@"; }
outer() { WIN11_TEST_DIR="$base/outer" "$shell" "$@"; }
trap 'inner stop; outer stop' EXIT
if [ "$kind" = x11 ]; then
    display=:${TEST_DISPLAY:-79}
    TEST_BARE=1 outer start 1700x1060 1 || exit 1       # one X server window in it; the X11 session runs on that
    outer run Xwayland "$display" -geometry 1440x900 -ac -noreset
    for _ in $(seq 40); do [ -S "/tmp/.X11-unix/X${display#:}" ] && break; sleep 0.25; done
    TEST_X11=$display TEST_ON=1 inner start || exit 1
    # It may come up in the largest size this kind of X server knows.
    DISPLAY=$display xrandr --output "$(DISPLAY=$display xrandr | awk '/ connected/ {print $1; exit}')" --mode 1440x900; sleep 1
    echo "Xft.dpi: 96" | DISPLAY=$display xrdb -merge
    place=(DISPLAY="$display")
else
    TEST_ON=1 inner start 1440x900 1 || exit 1
    if [ "$kind" = native ]; then
        inner in gsettings set org.gnome.mutter experimental-features "['scale-monitor-framebuffer']"; sleep 1
    fi
    x="$(inner eval 'GLib.getenv("DISPLAY")' | tr -d '"')"
    place=(DISPLAY="$x" XAUTHORITY="$(ls "$base"/inner/run/.mutter-Xwaylandauth.* | head -1)" WAYLAND_DISPLAY="$base/inner/run/wayland-test")
fi
inner in env "${place[@]}" "$@" & job=$!
for i in $(seq 1 "${SCREENS:-3}"); do sleep "${EVERY:-4}"; kill -0 $job 2>/dev/null && inner shot "$out/screen-$kind-$i.png" >/dev/null; done
wait $job
