#!/bin/bash
# Runs the checks that work on any computer, as someone new would have it, and says whether all is well. GitHub runs this
# on several systems. A check that fails is tried once more with nothing beside it, as slow computers miss a moment.
#   all.sh [-j how many at once] [NAME...]
here=$(cd "$(dirname "$0")" && pwd)
most=3; [[ ${1:-} = -j ]] && { most=$2; shift 2; }
base=${WIN11_TEST_BASE:-${TMPDIR:-/tmp}/win11-all}
one=(accent acrylic appmenus bar bughunt calendar calendarback calendarchange calendarevents clipboard corner dragout dragmore failsafe
     givesback icons lightlook lock lockscreen lockscreen2 lockscreen3 oldapps opensettings osd othermenu plain polish quick quickedit quickmore run
     settings signs snap snapmore stackedge start startapps startkeys startlight startrecent startscroll system taskview touches tray
     update warmup worldclocks)        # not wifi, which needs networks around it
two=(displays dragtwo snip)        # with two displays
export WIN11_TEST_PICTURE=$(realpath "$here/../../docs/screenshots/taskbar/calendar-dark.png") TEST_NEW=1 EVAL_TIMEOUT=${EVAL_TIMEOUT:-180}

# Nothing but lines that are fine, and at least one of them.
fine() {
    local said; said=$(sed '/^-- errors from the taskbar/,$d' "$base/$1.txt" | grep -v '^running in\|^cp: \|^ *$\|^scale \|^"done"$')
    grep -q '\( ok\| True\|^true\)$' <<< "$said" && ! grep -q 'FAIL\|ERROR\|Traceback\|^[A-Za-z]*Error\| False$\|^false$' <<< "$said"
}
passed=() bad=()
group() {       # monitors, names
    local monitors=$1 again=(); shift
    (($#)) || return
    "$here/run.sh" -j "$most" -m "$monitors" "$@" > /dev/null 2>&1
    for name in "$@"; do
        if fine "$name"; then passed+=("$name"); echo "ok     $name"; else again+=("$name"); mv "$base/$name.txt" "$base/$name.first.txt"; fi
    done
    for name in "${again[@]}"; do
        "$here/run.sh" -m "$monitors" "$name" > /dev/null 2>&1
        if fine "$name"; then passed+=("$name"); echo "ok     $name (the second time)"; else bad+=("$name"); echo "FAIL   $name"; fi
    done
}
pick() { local w; for w in "$@"; do [[ " $names " = *" $w "* ]] && echo "$w"; done; }
export WIN11_TEST_BASE=$base; mkdir -p "$base"
names="${*:-${one[*]} ${two[*]}}"
group 1 $(pick "${one[@]}")
group 2 $(pick "${two[@]}")
for name in "${bad[@]}"; do echo; echo "== $name"; head -c 6000 "$base/$name.txt"; done
echo; echo "${#passed[@]} passed, ${#bad[@]} failed${bad[*]:+: ${bad[*]}}"
((! ${#bad[@]}))
