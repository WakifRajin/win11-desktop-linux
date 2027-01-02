#!/bin/bash
# Runs a private, off-screen GNOME Shell for testing the taskbar.
#
# It has its own home folder, settings, session bus and Wayland display. The
# system bus is reached through a read-only filter, so nothing done in here can
# switch the real Wi-Fi off, lock the screen or shut the computer down.
#
#   shell.sh start [WxH] [scale] [monitors]   start it (your settings are copied in)
#   shell.sh eval 'JS'                        run JavaScript inside it
#   shell.sh shot FILE.png                    save a screenshot
#   shell.sh run CMD...                       run a program inside it
#   shell.sh in CMD...                        run a command with its settings and wait
#   shell.sh log                              show its log
#   shell.sh stop                             stop it and everything it started
set -u
here=$(cd "$(dirname "$0")" && pwd)
project=$(dirname "$here")
# For the checks that start the other parts.
export WIN11_EXPLORER="$project/../file-explorer/file-explorer" WIN11_SETTINGS="$project/../settings/settings"
RUN=${WIN11_TEST_DIR:-${TMPDIR:-/tmp}/win11-taskbar-test}
UUID=win11-taskbar@azwad.local

setenv() {
    REAL_HOME=${REAL_HOME:-$HOME}
    export HOME=$RUN/home XDG_RUNTIME_DIR=$RUN/run WIN11_TASKBAR_TEST=1 PATH=$RUN/home/.local/bin:$PATH
    export DBUS_SESSION_BUS_ADDRESS=unix:path=$RUN/run/bus
    export DBUS_SYSTEM_BUS_ADDRESS=unix:path=$RUN/run/system-bus
    export XDG_CURRENT_DESKTOP=ubuntu:GNOME XDG_SESSION_TYPE=${TEST_SESSION_TYPE:-wayland}
    export NO_AT_BRIDGE=1 GTK_A11Y=none GIO_USE_VFS=local GVFS_DISABLE_FUSE=1
    unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME DISPLAY WAYLAND_DISPLAY \
          XAUTHORITY SESSION_MANAGER GNOME_SETUP_DISPLAY DESKTOP_STARTUP_ID XDG_SESSION_ID INVOCATION_ID
}

wait_for() { for _ in $(seq 1 "$2"); do eval "$1" && return 0; sleep 0.25; done; return 1; }

case "${1:-}" in
start)
    size=${2:-1536x864}; scale=${3:-1}; monitors=${4:-1}
    [ -e "$RUN/pids" ] && { echo "already running; stop it first"; exit 1; }
    # TEST_KEEP=1: the same home again, as after logging out and in.
    # TEST_NOEXT=1: without the taskbar, to try install.sh.
    # TEST_NEW=1: as someone new, with none of your settings and extensions.
    keep=${TEST_KEEP:-}
    [ -n "$keep" ] && rm -rf "$RUN/run" "$RUN/services" || rm -rf "$RUN"
    mkdir -p "$RUN"/{home/.config/dconf,home/.local/share/{applications,gnome-shell/extensions},run,services}
    chmod 700 "$RUN/run"
    real=$HOME; REAL_HOME=$real
    if [ -z "$keep" ]; then
    # Without these GNOME takes this for the first start after an upgrade and
    # reloads extensions while they are still being loaded.
    cp "$real"/.local/share/gnome-shell/update-check-* "$RUN/home/.local/share/gnome-shell/" 2>/dev/null
    if [ -z "${TEST_NEW:-}" ]; then
    cp "$real/.config/dconf/user" "$RUN/home/.config/dconf/user"
    # Copies, not links: a test that installs something would write through a link into your real menu entries.
    for d in applications icons; do
        [ -e "$real/.local/share/$d" ] && cp -r "$real/.local/share/$d" "$RUN/home/.local/share/" 2>/dev/null
    done
    for e in "$real"/.local/share/gnome-shell/extensions/*@*/; do
        [ "$(basename "$e")" = "$UUID" ] && continue
        cp -r "$e" "$RUN/home/.local/share/gnome-shell/extensions/"
    done
    fi
    # TEST_UPDATES=1: with the extension updates waiting for the next login.
    [ -n "${TEST_UPDATES:-}" ] && cp -r "$real/.local/share/gnome-shell/extension-updates" "$RUN/home/.local/share/gnome-shell/"
    cp -r "$here/test-driver@local" "$RUN/home/.local/share/gnome-shell/extensions/"
    if [ -z "${TEST_NOEXT:-}" ]; then
        cp -r "$project/extension" "$RUN/home/.local/share/gnome-shell/extensions/$UUID"
        [ -d "$project/extension/schemas" ] &&
            glib-compile-schemas "$RUN/home/.local/share/gnome-shell/extensions/$UUID/schemas"
        # Our Settings of this copy, not the installed one.
        mkdir -p "$RUN/home/.local/bin"; ln -sf "$(realpath "$project/../settings/settings")" "$RUN/home/.local/bin/win11-settings"
        lock=$RUN/home/.local/share/gnome-shell/extensions/win11-lockscreen@azwad.local      # there, but off
        rm -rf "$lock"; cp -r "$project/../lockscreen/extension" "$lock" && glib-compile-schemas "$lock/schemas"
    fi
    fi
    for s in ca.desrt.dconf org.gnome.Shell.Notifications org.gnome.Shell.Extensions \
             org.gnome.Settings.SearchProvider org.gnome.Calculator.SearchProvider; do
        cp "/usr/share/dbus-1/services/$s.service" "$RUN/services/"
    done
    # TEST_CALENDARS=1: with the calendar service, whose files are all in the private home folder, so it starts empty.
    [ -n "${TEST_CALENDARS:-}" ] && for s in org.gnome.evolution.dataserver.Sources5 org.gnome.evolution.dataserver.Calendar8 org.gnome.Shell.CalendarServer; do
        cp "/usr/share/dbus-1/services/$s.service" "$RUN/services/" 2>/dev/null
    done
    # The settings window needs to be told which display to open on.
    show="WAYLAND_DISPLAY=wayland-test GDK_BACKEND=wayland"; [ -n "${TEST_X11:-}" ] && show="DISPLAY=$TEST_X11 GDK_BACKEND=x11"
    sed -i "s|^Exec=|Exec=/usr/bin/env $show |" "$RUN/services/org.gnome.Shell.Extensions.service"
    cat > "$RUN/bus.conf" <<X
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:path=$RUN/run/bus</listen><servicedir>$RUN/services</servicedir>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>
X
    : > "$RUN/pids"
    setenv
    # 1 is what makes the kernel skip the crash reporter; 0 would still call it.
    prlimit --pid $$ --core=1:1
    ro=(org.freedesktop.DBus.Properties.Get org.freedesktop.DBus.Properties.GetAll org.freedesktop.DBus.Introspectable.Introspect org.freedesktop.DBus.ObjectManager.GetManagedObjects)
    args=()
    for n in org.freedesktop.NetworkManager org.freedesktop.UPower org.freedesktop.hostname1 org.freedesktop.Accounts; do
        args+=(--see=$n "--broadcast=$n=*")
        for m in "${ro[@]}"; do args+=("--call=$n=$m"); done
    done
    args+=(--call=org.freedesktop.UPower=org.freedesktop.UPower.GetDisplayDevice --call=org.freedesktop.UPower=org.freedesktop.UPower.EnumerateDevices
           --call=org.freedesktop.NetworkManager=org.freedesktop.NetworkManager.GetPermissions
           --call=org.freedesktop.NetworkManager=org.freedesktop.NetworkManager.Settings.Connection.GetSettings
           --call=org.freedesktop.Accounts=org.freedesktop.Accounts.FindUserByName --call=org.freedesktop.Accounts=org.freedesktop.Accounts.FindUserById
           --call=org.freedesktop.Accounts=org.freedesktop.Accounts.ListCachedUsers)
    # GNOME only has a lock screen where it finds the login service. Its version can be read, nothing can be asked of it.
    [ -n "${TEST_LOCK:-}" ] && args+=(--see=org.gnome.DisplayManager --call=org.gnome.DisplayManager=org.freedesktop.DBus.Properties.Get)
    if [ -S /run/dbus/system_bus_socket ]; then
    setsid xdg-dbus-proxy unix:path=/run/dbus/system_bus_socket "$RUN/run/system-bus" --filter "${args[@]}" > "$RUN/proxy.log" 2>&1 < /dev/null &
    else        # in a container: an empty bus of its own
    sed "s|<type>session</type>|<type>custom</type>|; s|$RUN/run/bus|$RUN/run/system-bus|; s|<servicedir>.*</servicedir>||" "$RUN/bus.conf" > "$RUN/system-bus.conf"
    setsid dbus-daemon --config-file="$RUN/system-bus.conf" --nofork > "$RUN/proxy.log" 2>&1 < /dev/null &
    fi
    echo $! >> "$RUN/pids"
    [ -S /run/dbus/system_bus_socket ] || { wait_for '[ -S "$RUN/run/system-bus" ]' 40; setsid python3 "$here/systembus.py" > "$RUN/systembus.log" 2>&1 < /dev/null & echo $! >> "$RUN/pids"; }
    setsid dbus-daemon --config-file="$RUN/bus.conf" --nofork > "$RUN/bus.log" 2>&1 < /dev/null &
    echo $! >> "$RUN/pids"
    wait_for '[ -S "$RUN/run/bus" ] && [ -S "$RUN/run/system-bus" ]' 40 || { echo "bus did not start"; exit 1; }
    setsid python3 "$here/systemd.py" > "$RUN/systemd.log" 2>&1 < /dev/null &
    echo $! >> "$RUN/pids"
    # From the settings before the taskbar was installed, whatever is on right now.
    before=$REAL_HOME/.local/share/win11-taskbar/before.json
    if [ -z "$keep" ] && [ -n "${TEST_NEW:-}" ]; then
        gsettings set org.gnome.shell welcome-dialog-last-shown-version 99      # no tour
    elif [ -z "$keep" ]; then
        dconf reset -f /org/gnome/shell/extensions/win11-taskbar/
        # Taken over on the computer it was copied from, and what they were went with the line above.
        for k in focus-active-notification toggle-application-view toggle-message-tray toggle-quick-settings; do
            dconf reset "/org/gnome/shell/keybindings/$k"
        done
        dconf reset /org/gnome/desktop/wm/keybindings/switch-to-workspace-1
        [ -e "$before" ] && python3 - "$before" <<'P'
import json, sys
from gi.repository import Gio
s = Gio.Settings.new("org.gnome.shell")
before = json.load(open(sys.argv[1]))
for key in ("enabled-extensions", "disabled-extensions"):
    s.set_strv(key, before[key])
s.set_boolean("disable-user-extensions", False)
Gio.Settings.sync()
P
        # And with the settings that the taskbar borrows as GNOME has them, and a tiling
        # extension on if there is one, whatever the real desktop has by now.
        for key in dynamic-workspaces workspaces-only-on-primary edge-tiling; do gsettings reset org.gnome.mutter $key; done
        gsettings reset org.gnome.desktop.wm.preferences num-workspaces
        for key in up down mute; do for kind in static quiet-static; do
            gsettings reset org.gnome.settings-daemon.plugins.media-keys volume-$key-$kind 2>/dev/null
        done; done
        tiling=tilingshell@ferrarodomenico.com
        if [ -d "$REAL_HOME/.local/share/gnome-shell/extensions/$tiling" ]; then
            gsettings set org.gnome.shell disabled-extensions "$(gsettings get org.gnome.shell disabled-extensions | sed "s/'$tiling', //; s/, '$tiling'//; s/\['$tiling'\]/[]/")"
            gsettings get org.gnome.shell enabled-extensions | grep -q "$tiling" ||
                gsettings set org.gnome.shell enabled-extensions "$(gsettings get org.gnome.shell enabled-extensions | sed "s/\]$/, '$tiling']/")"
        fi
    fi
    # Tray icons need an extension, which only Ubuntu switches on by itself.
    for tray in ubuntu-appindicators@ubuntu.com appindicatorsupport@rgcjonas.gmail.com; do
        [ -z "$keep" ] && [ -d "/usr/share/gnome-shell/extensions/$tray" ] && [ ! -e /usr/share/gnome-shell/modes/ubuntu.json ] &&
            gsettings set org.gnome.shell enabled-extensions "$(gsettings get org.gnome.shell enabled-extensions | sed "s/^@as //; s/\]$/, '$tray']/; s/^\[, /[/")"
    done
    [ -n "$keep" ] || gsettings set org.gnome.shell enabled-extensions "$(gsettings get org.gnome.shell enabled-extensions | sed "s/^@as //; s/\]$/, 'test-driver@local']/; s/^\[, /[/")"
    gsettings set org.gnome.desktop.interface scaling-factor "$scale" 2>/dev/null
    # Whole-screen scaling, as in an X11 session.
    [ "$scale" -gt 1 ] && gsettings set org.gnome.mutter experimental-features "[]"
    gsettings set org.gnome.desktop.session idle-delay 0
    # No internet in here: extension update checks and the like go nowhere.
    gsettings set org.gnome.system.proxy mode manual
    for p in http https socks; do
        gsettings set org.gnome.system.proxy.$p host 127.0.0.1; gsettings set org.gnome.system.proxy.$p port 9
    done
    gsettings set org.gnome.desktop.screensaver lock-enabled false
    # The desktop icons extension stops every other copy of itself it can find,
    # the one of the real desktop too, so it stays out of the test shell.
    [ -n "$keep" ] || gsettings set org.gnome.shell disabled-extensions "$(gsettings get org.gnome.shell disabled-extensions | sed "s/^@as //; s/\]$/, 'ding@rastersoft.com']/; s/^\[, /[/")"
    [ -n "${TEST_BARE:-}" ] &&      # no extensions but the test driver
        gsettings set org.gnome.shell enabled-extensions "['test-driver@local']" &&
        gsettings set org.gnome.shell disabled-extensions "['ubuntu-dock@ubuntu.com', 'tiling-assistant@ubuntu.com', 'ding@rastersoft.com']"
    [ -n "${TEST_DROP:-}" ] &&      # leave one extension out
        gsettings set org.gnome.shell enabled-extensions "$(gsettings get org.gnome.shell enabled-extensions | sed "s/'$TEST_DROP', //")"
    [ -n "${TEST_ON:-}" ] && bash "$here/on.sh"
    # TEST_OFF=1: all extensions off, as GNOME leaves it after a crash.
    [ -n "${TEST_OFF:-}" ] && gsettings set org.gnome.shell disable-user-extensions true
    vm=(); for _ in $(seq 1 "$monitors"); do vm+=(--virtual-monitor "$size"); done
    gdb=()
    # TEST_GDB=1: a crash leaves its backtrace in the log.
    [ -n "${TEST_GDB:-}" ] && gdb=(gdb -nx -q -batch -iex "set debuginfod enabled off" -ex "handle SIGPIPE nostop noprint pass"
        -ex "handle SIG32 SIG33 SIGUSR1 SIGUSR2 SIGCHLD SIGXCPU nostop noprint pass" -ex run -ex "bt 30" -ex "call (void)gjs_dumpstack()" --args)
    if [ -n "${TEST_NESTED:-}" ]; then  # a Wayland session with this scale in a window there, to read what is really on its screen
        DISPLAY=$TEST_X11 MUTTER_DEBUG_DUMMY_MODE_SPECS=$size MUTTER_DEBUG_DUMMY_MONITOR_SCALES=$TEST_NESTED setsid gnome-shell --nested --wayland \
            --wayland-display=wayland-test --mode=ubuntu > "$RUN/shell.log" 2>&1 < /dev/null &
    elif [ -n "${TEST_X11:-}" ]; then     # an X11 session on this display, e.g. a rootful Xwayland
        DISPLAY=$TEST_X11 XDG_SESSION_TYPE=x11 setsid "${gdb[@]}" gnome-shell --x11 --mode=ubuntu > "$RUN/shell.log" 2>&1 < /dev/null &
    else
    setsid "${gdb[@]}" gnome-shell --headless --force-animations --wayland-display=wayland-test "${vm[@]}" --mode=ubuntu > "$RUN/shell.log" 2>&1 < /dev/null &
    fi
    echo $! >> "$RUN/pids"
    if [ -n "${TEST_OFF:-}" ]; then     # nothing can be asked of it yet: the test driver is off too
        wait_for 'gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell --method org.gnome.Shell.Extensions.ListExtensions >/dev/null 2>&1' 60; sleep 4
    else
    wait_for '"$0" eval "Main.layoutManager._startingUp === false" 2>/dev/null | grep -q true' 120 || { echo "shell did not come up"; tail -30 "$RUN/shell.log"; exit 1; }
    fi
    echo "running in $RUN"
    ;;
eval)
    setenv
    exec python3 "$here/evaljs.py" "$2"
    ;;
shot)
    out=$(realpath "$2"); setenv
    gdbus call --session --dest org.gnome.Shell.Screenshot --object-path /org/gnome/Shell/Screenshot \
        --method org.gnome.Shell.Screenshot.Screenshot true false "$out"
    ;;
run)
    shift; setenv; export WAYLAND_DISPLAY=wayland-test
    d=$("$0" eval 'GLib.getenv("DISPLAY")' 2>/dev/null | tr -d '"'); [ -n "$d" ] && export DISPLAY=$d
    a=$(ls "$RUN"/run/.mutter-Xwaylandauth.* 2>/dev/null | head -1); [ -n "$a" ] && export XAUTHORITY=$a
    setsid "$@" >> "$RUN/apps.log" 2>&1 < /dev/null &
    echo $! >> "$RUN/pids"
    ;;
log) cat "$RUN/shell.log" ;;
in)         # run a command in its environment and wait for it
    shift; setenv; exec "$@"
    ;;
stop)
    [ -e "$RUN/pids" ] || exit 0
    tac "$RUN/pids" | while read -r p; do
        grep -qz "WIN11_TASKBAR_TEST=1" "/proc/$p/environ" 2>/dev/null && kill -TERM -- "-$p" 2>/dev/null
    done
    sleep 1
    for e in /proc/[0-9]*/environ; do
        grep -qz "^HOME=$RUN/home$" "$e" 2>/dev/null && kill -TERM "$(basename "$(dirname "$e")")" 2>/dev/null
    done
    rm -f "$RUN/pids"
    ;;
*) sed -n 2,17p "$0"; exit 1 ;;
esac
