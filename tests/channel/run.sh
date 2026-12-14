#!/bin/bash
# Four publications of a made-up system into a local stand-in for the
# channel server, keeping two builds; then the channel is checked.
set -eu
apkg=$1; work=$2
here=$(cd "$(dirname "$0")/../.." && pwd)
rm -rf "$work" && mkdir -p "$work/server/nightly"
export CHANNEL_KEYS=$("$here/scripts/make-channel-keys.sh" "$apkg" "$work/keys" pc-x86_64 raspi-aarch64)
export CHANNEL_LOCAL=$work/server CHANNEL_KEEP=2
for v in 20261201 20261202 20261203 20261204; do
  tree=$work/tree-$v
  mkdir -p "$tree/C" "$tree/Libs" "$tree/Prefs/Env-Archive"
  echo "copy $v" > "$tree/C/Copy"
  echo "library" > "$tree/Libs/test.library"
  echo "setting $v" > "$tree/Prefs/Env-Archive/test.prefs"
  "$here/scripts/channel-publish.sh" nightly pc-x86_64 "$tree" "$v" "$apkg" "$work/publish"
done
python3 "$here/tests/channel/check.py" "$apkg/build/apkg" "$work/server/nightly/pc-x86_64" \
  "$work/keys/identities.json" 20261203 20261204
