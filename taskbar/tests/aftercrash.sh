#!/bin/bash
# After GNOME switched all extensions off because of a crash: "on" in the
# running session, then lock and unlock with app icons there, then log in again.
here=$(cd "$(dirname "$0")" && pwd); project=$(dirname "$here"); sh=$here/shell.sh
export WIN11_TEST_DIR=${WIN11_TEST_DIR:-${TMPDIR:-/tmp}/win11-crash} WIN11_TEST_HERE=$here
bar() { "$sh" in "$WIN11_TEST_DIR/home/.local/bin/win11-taskbar" "$@"; }
show() { "$sh" eval "$here/state.js"; }
TEST_NOEXT=1 "$sh" start > /dev/null; "$sh" in "$project/../install.sh" --off > /dev/null; bar on > /dev/null; "$sh" stop
TEST_ON= TEST_KEEP=1 "$sh" start > /dev/null; echo "first login:        $(show)"; "$sh" stop
TEST_OFF=1 TEST_KEEP=1 "$sh" start > /dev/null; echo "-- after the crash:"; bar status
bar on; sleep 1; echo "on:                 $(show)"
"$sh" eval "$here/checks/lock.js"
"$sh" stop; TEST_KEEP=1 "$sh" start > /dev/null; echo "logged in again:    $(show)"
bar off; echo "off:                $(show)"; "$sh" stop
