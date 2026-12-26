#!/usr/bin/env bash
# Runs all tests, in parts side by side. Each part has its own temporary folders.
cd "$(dirname "$(readlink -f "$0")")"
out="$(mktemp -d)"; trap 'rm -rf "$out"' EXIT
pids=(); names=()
part() { local name="$1"; shift; "$@" >"$out/$name" 2>&1 & pids+=($!); names+=("$name"); }
part data python3 test_data.py
mapfile -t tests < <(grep -oP '^    def \Ktest_\w+' test_ui.py)
n=$(( (${#tests[@]} + 2) / 3 ))
for i in 0 1 2; do part "window$((i + 1))" python3 test_ui.py $(printf 'UI.%s ' "${tests[@]:i*n:n}"); done
bad=0
for i in "${!pids[@]}"; do
    if wait "${pids[i]}"; then echo "ok    ${names[i]}: $(grep '^Ran' "$out/${names[i]}")"
    else bad=1; echo "FAIL  ${names[i]}"; grep -v 'This plugin does not support' "$out/${names[i]}"; fi
done
exit $bad
