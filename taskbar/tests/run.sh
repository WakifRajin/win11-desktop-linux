#!/bin/bash
# Runs check files side by side, each in a private shell of its own.
#   run.sh [-s WxH] [-x scale, also 1.25] [-m monitors] [-j how many at once] NAME...     (files in tests/checks)
here=$(cd "$(dirname "$0")" && pwd)
size=1536x864 scale=1 monitors=1 most=99
while getopts s:x:m:j: o; do case $o in s) size=$OPTARG;; x) scale=$OPTARG;; m) monitors=$OPTARG;; j) most=$OPTARG;; *) exit 1;; esac; done
shift $((OPTIND - 1))
base=${WIN11_TEST_BASE:-${TMPDIR:-/tmp}/win11-checks}
mkdir -p "$base"
one() {
    export WIN11_TEST_DIR=$base/$1 WIN11_TEST_SHOTS=$base/shots WIN11_TEST_HERE=$here; mkdir -p "$base/shots"
    [[ $1 = lockscreen* ]] && export TEST_LOCK=1
    [[ $1 = calendarevents || $1 = calendarchange ]] && export TEST_CALENDARS=1
    local whole=$scale; [[ $scale = *.* ]] && whole=1
    { TEST_ON=${TEST_ON-1} "$here/shell.sh" start "$size" "$whole" "$monitors" && "$here/shell.sh" eval 'await T.until(() => T.bar?._bars?.length, 20000)' > /dev/null
      [[ $scale = *.* ]] && "$here/shell.sh" in gsettings set org.gnome.mutter experimental-features "['scale-monitor-framebuffer']" &&
          sleep 1 && "$here/shell.sh" in python3 "$here/setscale.py" "$scale" && sleep 2
      "$here/shell.sh" eval "$here/checks/$1.js"
      "$here/shell.sh" shot "$base/$1.png" > /dev/null
      echo "-- errors from the taskbar:"; "$here/shell.sh" log | grep -A4 "win11-taskbar@\|win11-" | head -30
      "$here/shell.sh" stop; } > "$base/$1.txt" 2>&1
}
for name in "$@"; do
    while (( $(jobs -rp | wc -l) >= most )); do wait -n; done
    one "$name" &
done
wait
for name in "$@"; do echo "== $name"; grep -v "^running in" "$base/$name.txt"; done
