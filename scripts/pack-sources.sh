#!/bin/sh
# Packs the AROS sources a snapshot was built from, with their submodules and
# without git's own data, as a reproducible tar.xz: names sorted, owner and
# times fixed to the commit's date.
#
#   pack-sources.sh <source-checkout> <output.tar.xz> <top-directory-name>
set -eu
src=$1; out=$2; top=$3
case $out in /*) ;; *) out=$(pwd)/$out ;; esac
when=$(git -C "$src" log -1 --format=%cI)
tar -C "$(dirname "$src")" --exclude=.git --exclude=.git/ --sort=name \
  --owner=0 --group=0 --numeric-owner --mtime="$when" \
  --transform "s|^$(basename "$src")|$top|" -cf - "$(basename "$src")" | xz -T0 -6 > "$out"
