#!/bin/sh
# Packs a drawer of the built system (the whole system, or Developer for the
# SDK) as a reproducible tar.xz with the given top directory name.
#
#   pack-tree.sh <drawer> <output.tar.xz> <top-directory-name> [when]
set -eu
dir=$1; out=$2; top=$3; when=${4:-@0}
case $out in /*) ;; *) out=$(pwd)/$out ;; esac
tar -C "$(dirname "$dir")" --sort=name --owner=0 --group=0 --numeric-owner --mtime="$when" \
  --transform "s|^$(basename "$dir")|$top|" -cf - "$(basename "$dir")" | xz -T0 -6 > "$out"
