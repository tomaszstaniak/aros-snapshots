#!/bin/bash
# The apkg engine a build or a test uses: a checkout of REPO at REF, and
# DIR naming its engine drawer (engine/ of tomaszstaniak/arospkg, or the
# top of a checkout that is the engine itself).
#
#   scripts/fetch-apkg.sh DIR [REF [REPO]]
#
# REF defaults to .github/apkg-ref, REPO to .github/apkg-repo. The checkout
# goes to DIR.src and DIR becomes a link to its engine drawer. Prints
# "REPO REF COMMIT".
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
dir=${1:?usage: fetch-apkg.sh DIR [REF [REPO]]}
ref=${2:-$(cat "$here/.github/apkg-ref")}
repo=${3:-$(cat "$here/.github/apkg-repo")}
src="$dir.src"
rm -rf "$src" "$dir"
git init -q "$src"
for try in 1 2 3; do
  if git -C "$src" fetch -q --depth 1 "$repo" "$ref"; then break; fi
  [ "$try" = 3 ] && { echo "$repo $ref: not fetched" >&2; exit 1; }
  sleep 15
done
git -C "$src" checkout -q FETCH_HEAD
for d in engine .; do
  if [ -f "$src/$d/tools/build-pkgmanager-mainline.sh" ]; then
    ln -s "$(cd "$src/$d" && pwd)" "$dir"
    break
  fi
done
[ -e "$dir" ] || { echo "$repo $ref holds no apkg engine" >&2; exit 1; }
echo "$repo $ref $(git -C "$src" rev-parse HEAD)"
