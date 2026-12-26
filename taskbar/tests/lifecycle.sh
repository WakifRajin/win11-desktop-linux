#!/bin/bash
# Installs, logs in again, switches off and on, and uninstalls, in a private
# shell, and compares GNOME's settings with those from before.
here=$(cd "$(dirname "$0")" && pwd); project=$(dirname "$here"); sh=$here/shell.sh
export WIN11_TEST_DIR=${WIN11_TEST_DIR:-${TMPDIR:-/tmp}/win11-life} WIN11_TEST_HERE=$here
bar() { "$sh" in "$WIN11_TEST_DIR/home/.local/bin/win11-taskbar" "$@"; }
# All GNOME Shell settings, without what other extensions note down for themselves meanwhile.
dump() { "$sh" in dconf dump /org/gnome/shell/ | awk '/^\[/ {skip = /win11-taskbar|vitals|clipboard|app-picker/} !skip && !/^(last-|welcome|command-history|reloadstyle|monitor-(width|height)=)/'; }
show() { "$sh" eval "$here/state.js"; }
again() { "$sh" stop; TEST_KEEP=1 "$sh" start > /dev/null; }
TEST_NOEXT=1 "$sh" start; dump > "$WIN11_TEST_DIR.before"
echo "-- before:            $(show)"
"$sh" in "$project/../install.sh" --off | sed "s|$WIN11_TEST_DIR|...|"
bar on; echo "-- installed, same login: $(show)"; bar status
again;       echo "-- logged in again:   $(show)"; bar status
bar off;     echo "-- off:               $(show)"
dump > "$WIN11_TEST_DIR.off"; diff "$WIN11_TEST_DIR.before" "$WIN11_TEST_DIR.off" && echo "settings after off: identical"
again;       echo "-- off, logged in again: $(show)"
bar on;      echo "-- on:                $(show)"
bar uninstall; echo "-- uninstalled:       $(show)"
dump > "$WIN11_TEST_DIR.end"; diff "$WIN11_TEST_DIR.before" "$WIN11_TEST_DIR.end" && echo "settings after uninstall: identical"
ls -A "$WIN11_TEST_DIR/home/.local/bin" "$WIN11_TEST_DIR/home/.local/share" | tr '\n' ' '; echo
"$sh" in dconf dump /org/gnome/shell/extensions/win11-taskbar/
"$sh" stop
