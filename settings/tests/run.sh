#!/usr/bin/env bash
# Runs all tests, then draws every page once in light and dark. Nothing on this computer is changed.
cd "$(dirname "$(readlink -f "$0")")"
out="$(mktemp -d)"; trap 'rm -rf "$out"' EXIT
pids=(); names=()
part() { local name="$1"; shift; PYTHONFAULTHANDLER=1 timeout -s ABRT 400 "$@" >"$out/$name.log" 2>&1 & pids+=($!); names+=("$name"); }
part tests python3 test_settings.py
# On a PC without a battery some rows have other names.
part no-battery env WIN11_TEST_NO_BATTERY=1 python3 test_settings.py
part network python3 test_network.py
part devices python3 test_devices.py
part display python3 test_display_sound.py
part system python3 test_system_pages.py
part apps python3 test_apps_accounts.py
part privacy python3 test_privacy_access.py
part search python3 test_search_windows.py
part care python3 test_care.py
part hardware python3 test_hardware.py
part locks python3 test_locks.py
part light python3 gallery.py "$out/light" light 1180x800
part small python3 gallery.py "$out/small" dark 480x640
bad=0
for i in "${!pids[@]}"; do
    log="$out/${names[i]}.log"
    if wait "${pids[i]}"; then echo "ok    ${names[i]}: $(grep -E '^(Ran|ok)' "$log")"
    else bad=1; echo "FAIL  ${names[i]}"; grep -v 'This plugin does not support\|libpng' "$log"; fi
done
exit $bad
