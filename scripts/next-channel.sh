#!/bin/bash
# The channel as it will be once this build is published: what the public
# address serves now, with this build's aros-base added by the same script
# that publishes it. Nothing is sent anywhere.
#
#   next-channel.sh <channel-address> <platform> <system-channel> <keys> <version> <apkg-source> <out>
#
# An installed snapshot has accepted the channel its ISO was made with, which
# is number 1 of the line. The channel in a newer ISO is a number 1 too, with
# other content, so apkg refuses it (status 14). Users update from the public
# channel, whose number is higher; the update test needs that one.
set -eu
address=${1%/}; platform=$2; system=$3; keys=$4; version=$5; apkg=$6; out=$7
rm -rf "$out" && mkdir -p "$out/server/nightly/$platform/snapshots"
place=$out/server/nightly/$platform
get() { curl -fsSL --retry 3 --max-time 300 -H 'Cache-Control: no-cache' -o "$2" "$address/$1"; }
get current "$place/current"
current=$(cat "$place/current")
printf '%s' "$current" | grep -qxE '[0-9a-f]{64}' || { echo "::error::$address/current is not a digest" >&2; exit 1; }
mkdir "$place/snapshots/$current" "$place/archives"
for f in channel.json channel.signature.json; do get "snapshots/$current/$f" "$place/snapshots/$current/$f"; done
# On a day without a new AROS commit the channel offers this version already,
# built by an earlier run; the ISO's own package takes its place here.
own=$(python3 - "$system" <<'PY'
import json, sys
from pathlib import Path
ch = Path(sys.argv[1]); cur = (ch / 'current').read_text().strip()
b = json.loads((ch / 'snapshots' / cur / 'channel.json').read_bytes())['body']['entries'][0]['descriptor']['body']
print(f"{b['version']}-{b['revision']}")
PY
)
id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["channels"][sys.argv[2]])' "$keys/identities.json" "$platform")
python3 "$(dirname "$0")/prune-channel.py" --directory "$place" --keep 1000 --id "$id" --sign "$keys/channel.key" \
  --apkg-source "$apkg" --without "$own" >&2
CHANNEL_KEYS=$(tar -C "$keys" -czf - . | base64 | tr -d '\n') CHANNEL_LOCAL="$out/server" CHANNEL_FIRST= CHANNEL_PUBLIC= \
  PREBUILT_CHANNEL="$system" PREBUILT_KEYS="$keys" \
  "$(dirname "$0")/channel-publish.sh" nightly "$platform" "" "$version" "$apkg" "$out/work" >&2
rm -rf "$out/work"
echo "$place"
