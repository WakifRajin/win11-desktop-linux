#!/usr/bin/env bash
# Signs a package for a release: packaging/sign.sh FILE.deb makes FILE.deb.sig, to be attached beside it.
# The updater refuses a package without it. It is the key of the apt repository, whose secret half only the
# owner of the project has: installed copies accept no other.
set -euo pipefail
here="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
file="${1:?Usage: packaging/sign.sh FILE.deb}"
gpg --batch --yes --local-user AAAB2DEF859F3E9BE0A4DE6C5F728C5A43CFA74D --output "$file.sig" --detach-sign "$file"
gpgv --quiet --keyring "$here/desktop/release.gpg" "$file.sig" "$file"
echo "$file.sig"
