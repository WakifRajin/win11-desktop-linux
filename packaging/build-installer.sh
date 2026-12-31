#!/usr/bin/env bash
# Builds dist/win11-desktop-installer.run, the one download for every system, and the .deb that is in it.
# Needs what build-deb.sh needs.
set -euo pipefail
umask 022

here="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
"$here/packaging/build-deb.sh"
version="$(cat "$here/VERSION")"
stamp="${SOURCE_DATE_EPOCH:-$(git -C "$here" log -1 --format=%ct 2>/dev/null || date +%s)}"
out="$here/dist/win11-desktop-installer.run"

tmp="$(mktemp -d)"
trap 'rm -rf "${tmp:?}"' EXIT
mkdir "$tmp/package" "$tmp/app"
cp "$here/dist/win11-desktop_${version}_all.deb" "$tmp/package/"
# What install.sh runs from, without tests and pictures.
tar -c -C "$here" --exclude=tests --exclude=__pycache__ --exclude='*.pyc' --exclude=gschemas.compiled \
    VERSION LICENSE install.sh taskbar/extension taskbar/win11-taskbar lockscreen/extension file-explorer settings task-manager desktop | tar -x -C "$tmp/app"
for part in taskbar lockscreen; do
    glib-compile-schemas --strict "$tmp/app/$part/extension/schemas"      # not every system has this tool
done
touch "$tmp/app/BUNDLE"         # so that it knows how to update itself
chmod -R u=rwX,go=rX "$tmp/app"
tar -c -C "$tmp" --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$stamp" package app | gzip -9n > "$tmp/all.tar.gz"

head="$here/packaging/installer-head.sh"
sed "s/@VERSION@/$version/; s/@LINES@/$(wc -l < "$head")/; s/@SUM@/$(sha256sum < "$tmp/all.tar.gz" | cut -d' ' -f1)/" "$head" > "$tmp/run"
cat "$tmp/all.tar.gz" >> "$tmp/run"
install -m 755 "$tmp/run" "$out"
echo "$out"
