#!/usr/bin/env bash
# Tries the swipes with three and four fingers in a private shell that nobody sees (gestures.js).
here="$(dirname "$(readlink -f "$0")")"; shell="$here/../../taskbar/tests/shell.sh"
export WIN11_TEST_DIR="${TMPDIR:-/tmp}/win11-gestures-test" TEST_NEW=1 TEST_ON=1
id=win11-gestures@azwad.local
trap '"$shell" stop' EXIT
"$shell" start 1440x900 1 >/dev/null || exit 1
"$shell" in bash -c "mkdir -p ~/.local/share/gnome-shell/extensions && ln -s '$here/../winsettings/shell/$id' ~/.local/share/gnome-shell/extensions/$id"
# A shell that runs does not look for new extensions, so this one is told.
"$shell" eval "const f = Gio.File.new_for_path(GLib.get_home_dir() + '/.local/share/gnome-shell/extensions/$id'); const e = Main.extensionManager.createExtensionObject('$id', f, 2); await Main.extensionManager.loadExtension(e); Main.extensionManager.enableExtension('$id'); await T.wait(1000); return e.state" 
out="$(EVAL_TIMEOUT=70 "$shell" eval "$here/gestures.js")"; echo "$out"
"$shell" log | grep -iE "win11-gestures|JS ERROR" -A6 | head -30
grep -q " ok$" <<<"$out" && ! grep -qv " ok$" <<<"$out"
