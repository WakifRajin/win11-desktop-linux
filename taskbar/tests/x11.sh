#!/bin/bash
# Runs check files in an X11 session, off screen: a bare private shell shows one
# X server window, and the shell under test runs on that server.
#   x11.sh NAME...        (files in tests/checks, or "lifecycle" or "aftercrash")
# SIZE=3072x1728 SCALE=2: a HiDPI screen.
here=$(cd "$(dirname "$0")" && pwd)
base=${WIN11_TEST_BASE:-${TMPDIR:-/tmp}/win11-x11}
display=:${TEST_DISPLAY:-77}
mkdir -p "$base/shots"
outer() { WIN11_TEST_DIR=$base/outer "$here/shell.sh" "$@"; }
[[ " $* " = *" calendarevents "* || " $* " = *" calendarchange "* ]] && export TEST_CALENDARS=1
export WIN11_TEST_SHOTS=$base/shots WIN11_TEST_HERE=$here
TEST_BARE=1 outer start 3200x1900 1
outer run Xwayland "$display" -geometry ${SIZE:-1536x864} -ac -noreset
for _ in $(seq 40); do [ -S "/tmp/.X11-unix/X${display#:}" ] && break; sleep 0.25; done
export WIN11_TEST_DIR=$base/inner TEST_X11=$display TEST_ON=${TEST_ON-1}
case "$*" in lifecycle|aftercrash) unset TEST_ON; "$here/$1.sh"; outer stop; exit ;; esac
# It may come up in the largest size this kind of X server knows.
fit() { local m; m=$(DISPLAY=$display xrandr 2>/dev/null | awk -v w="${SIZE:-1536x864}" '$1 == w {print w; exit} $1 == "1440x900" {n = $1} END {if (n) print n}' | head -1)
    [ -n "$m" ] && DISPLAY=$display xrandr --output "$(DISPLAY=$display xrandr | awk '/ connected/ {print $1; exit}')" --mode "$m"; sleep 1; }
"$here/shell.sh" start && fit; "$here/shell.sh" eval 'await T.until(() => T.bar?._bars?.length, 20000)' > /dev/null; sleep 3
[ -n "${SCALE:-}" ] && "$here/shell.sh" in python3 "$here/setscale.py" "$SCALE" && sleep 2
# What GNOME's settings service does in a real session. Without it programs have a scale like 1.0008.
echo "Xft.dpi: $((96 * ${SCALE:-1}))" | DISPLAY=$display xrdb -merge
for name in "$@"; do echo "== $name (X11)"; "$here/shell.sh" eval "$here/checks/$name.js"; done
echo "-- errors from the taskbar:"; "$here/shell.sh" log | grep -A4 "win11-taskbar@\|win11-" | head -30
"$here/shell.sh" log | grep -o "STALE .*"
"$here/shell.sh" stop; outer stop
