#!/bin/bash
# The volume keys change the volume without a sound while the taskbar is on, and with GNOME's sound without it. With
# GNOME's own service for these keys and a made-up sound card: /dev/snd is hidden from all of it.
#   tests/volumekeys.sh       needs bubblewrap, pipewire and wireplumber 0.4
here="$(dirname "$(readlink -f "$0")")"; shell="$here/shell.sh"
export WIN11_TEST_DIR="${WIN11_TEST_DIR:-${TMPDIR:-/tmp}/win11-volume-test}" TEST_ON=1
sound="$WIN11_TEST_DIR/sound"; pids=()
trap 'cp "$sound/pw-mon.log" "${WIN11_TEST_DIR}.log"; kill "${pids[@]}" 2>/dev/null; "$shell" stop' EXIT
"$shell" start 1440x900 1 > /dev/null || exit 1
"$shell" eval "return T.until(() => T.bar?._bars?.length && !Main.overview.visible, 20000)" > /dev/null
mkdir -p "$sound/wp"
cp -r /usr/share/wireplumber/. "$sound/wp/"
# Nothing that looks for real devices.
rm -rf "$sound/wp/bluetooth.lua.d" "$sound/wp/bluetooth.conf"
sed -i '/_monitor.enable()/d; /suspend-node/d' "$sound/wp/main.lua.d/90-enable-all.lua"
sed -i '/bluetooth/d' "$sound/wp/wireplumber.conf"
apart() { "$shell" in env -u PIPEWIRE_REMOTE -u PULSE_SERVER bwrap --dev-bind / / --tmpfs /dev/snd --setenv WIREPLUMBER_CONFIG_DIR "$sound/wp" --setenv WIREPLUMBER_DATA_DIR "$sound/wp" "$@"; }
back() { apart "$@" > "$sound/$(basename "${@: -1}" | tr -c "a-z-\n" _ | cut -c1-30).log" 2>&1 & pids+=($!); }
back pipewire; sleep 0.7
back wireplumber; back pipewire-pulse; sleep 1
back pw-cli -m create-node adapter '{ factory.name=support.null-audio-sink node.name=made-up media.class=Audio/Sink object.linger=true audio.position=[FL FR] }'; sleep 1
apart wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.40
back env WAYLAND_DISPLAY=wayland-test GDK_BACKEND=wayland /usr/libexec/gsd-media-keys; sleep 2
back pw-mon; sleep 0.5
level() { apart wpctl get-volume @DEFAULT_AUDIO_SINK@ | grep -o '[0-9.]*' | head -1; }
sounds() { grep -c 'event.id = "audio-volume-change"\|media.name = "audio-volume-change"\|event.id.*audio-volume' "$sound/pw-mon.log"; }
press() { "$shell" eval "await T.key('$1'); await T.wait(700); return Main.osdWindowManager._osdWindows.some(o => o?.visible)" | tail -1; }
bad=0
expect() { if [[ "$2" == "$3" ]]; then echo "ok    $1"; else echo "FAIL  $1: $2, not $3"; bad=1; fi; }
before=$(level); n=$(sounds)
seen=$(press AudioRaiseVolume); after=$(level)
expect "the key makes it louder ($before to $after)" "$(awk "BEGIN{print ($after > $before)}")" 1
expect "and shows how loud" "$seen" true
expect "without a sound" "$(sounds)" "$n"
press AudioLowerVolume > /dev/null; low=$(level)
expect "the other key makes it quieter ($after to $low)" "$(awk "BEGIN{print ($low < $after)}")" 1
press AudioMute > /dev/null; press AudioMute > /dev/null
expect "without a sound too" "$(sounds)" "$n"
"$shell" eval "Main.extensionManager.disableExtension('win11-taskbar@azwad.local'); await T.wait(2500)" > /dev/null
expect "without the taskbar the keys are GNOME's" "$("$shell" in gsettings get org.gnome.settings-daemon.plugins.media-keys volume-up-static)" "['XF86AudioRaiseVolume', '<Ctrl>XF86AudioRaiseVolume']"
low=$(level); press AudioRaiseVolume > /dev/null
expect "they still work" "$(awk "BEGIN{print ($(level) > $low)}")" 1
expect "and there is a sound again" "$(( $(sounds) > n ))" 1
"$shell" eval "Main.extensionManager.enableExtension('win11-taskbar@azwad.local'); await T.wait(4000)" > /dev/null
sleep 1; n=$(sounds); press AudioLowerVolume > /dev/null
expect "on again, silent again at once" "$(sounds)" "$n"
exit $bad
