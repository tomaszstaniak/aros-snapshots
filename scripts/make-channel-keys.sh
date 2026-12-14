#!/bin/bash
# Makes the keys drawer of a channel line (nightly or stable): an author
# key, a channel key, the authority id and one channel id per platform.
#
#   make-channel-keys.sh <apkg-source> <drawer> <platform>...
#
# Prints the drawer as base64 of a tar.gz, the form channel-publish.sh
# reads from CHANNEL_KEYS. The private keys never leave the drawer and that
# secret; keep a copy of the drawer offline, because a lost channel key
# means a new channel that every system has to trust anew.
set -eu
apkg=$1; drawer=$2; shift 2
[ -x "$apkg/build/apkg" ] || make -s -C "$apkg" build/apkg
[ ! -e "$drawer" ] || { echo "$drawer exists; keys are never replaced" >&2; exit 1; }
mkdir -m 700 "$drawer"
"$apkg/build/apkg" keygen "$drawer/author.key" >/dev/null
"$apkg/build/apkg" keygen "$drawer/channel.key" >/dev/null
python3 - "$drawer/identities.json" "$@" <<'PY'
import json, secrets, sys
json.dump({'authority': secrets.token_hex(16),
           'channels': {p: secrets.token_hex(16) for p in sys.argv[2:]}}, open(sys.argv[1], 'w'))
PY
chmod 600 "$drawer"/*
tar -czf - -C "$drawer" author.key channel.key identities.json | base64 | tr -d '\n'
echo
