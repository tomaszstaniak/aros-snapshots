#!/bin/bash
# Makes your distribution's keys, once: the system's author and channel
# keys, your repository's key, and their identities, in DRAWER (default:
# keys). Prints the same as one line (base64 of a tar.gz): put it into
# your CI's secrets as DISTRIBUTION_KEYS. Keep a copy of DRAWER offline: a
# lost channel key means a new channel that every installed system has to
# trust anew. Never commit it.
#
#   make-keys.sh [DRAWER]
set -euo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
drawer=${1:-keys}
bash "$kit/scripts/make-channel-keys.sh" "$kit/apkg-fusion" "$drawer" pc-x86_64 >/dev/null
"$kit/apkg-fusion/build/apkg" keygen "$drawer/repository.key" >/dev/null
chmod 600 "$drawer/repository.key"
python3 - "$drawer/identities.json" <<'PY'
import json, secrets, sys
p = sys.argv[1]
ids = json.load(open(p))
ids['repository'] = {'authority': secrets.token_hex(16), 'channel': secrets.token_hex(16)}
json.dump(ids, open(p, 'w'))
PY
tar -czf - -C "$drawer" author.key channel.key repository.key identities.json | base64 | tr -d '\n'
echo
