#!/bin/bash
# Switches the taskbar on in the test shell's settings, before that shell starts.
# TEST_ON=1: as on every login. TEST_ON=first: as on the login after installing.
get() { gsettings get org.gnome.shell "$1" | sed 's/^@as //'; }
join() { python3 -c 'import ast,sys; a=[ast.literal_eval(x) for x in sys.argv[1:]]; print(list(dict.fromkeys(sum(a,[]))))' "$@"; }
gsettings set org.gnome.shell enabled-extensions "$(join "['win11-taskbar@azwad.local']" "$(get enabled-extensions)")"
[ "$TEST_ON" = first ] && exit
conflicts="['dash-to-dock@micxgx.gmail.com','ubuntu-dock@ubuntu.com','hidetopbar@mathieu.bidon.ca','openbar@neuromorph','kiwi@kemma']"
gsettings set org.gnome.shell disabled-extensions "$(join "$(get disabled-extensions)" "$conflicts")"
schemas=$HOME/.local/share/gnome-shell/extensions/win11-taskbar@azwad.local/schemas
gsettings --schemadir "$schemas" set org.gnome.shell.extensions.win11-taskbar parked "$conflicts"
