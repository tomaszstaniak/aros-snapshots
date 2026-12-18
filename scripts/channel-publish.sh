#!/bin/bash
# Publishes a built system as aros-base into a public signed apkg channel
# on the channel server.
#
#   channel-publish.sh <line> <platform> <system-tree> <version> <apkg-source> <work>
#
# <line>      nightly or stable; each line has its own keys
# <platform>  pc-x86_64, raspi-aarch64, ...; one channel per platform
#
# Environment (GitHub Actions secrets of the line):
#   CHANNEL_KEYS         base64 of a tar.gz of the line's keys drawer
#                        (author.key, channel.key, identities.json)
#   CHANNEL_SSH_KEY      private SSH key of the deploy user
#   CHANNEL_KNOWN_HOSTS  the server's line for known_hosts
#   CHANNEL_HOST         host name; CHANNEL_USER the deploy user
#   CHANNEL_KEEP         builds of aros-base kept in the channel (default 7)
#   CHANNEL_REVISION     the revision of aros-base (default 1): the revision
#                        of the snapshot of the same AROS commit
#   CHANNEL_LOCAL        for a test: a local drawer standing in for the server
#   PREBUILT_CHANNEL     a channel drawer that already holds the signed
#                        aros-base to publish (the one a snapshot ISO
#                        registers, made by make-distribution.py with the
#                        same keys); it is added as it is instead of being
#                        packed again from <system-tree>. PREBUILT_KEYS is
#                        the keys drawer it was made with (its policy.json).
#
# The deploy user may only run rsync inside the channel root, which holds
# the drawers nightly/ and stable/; the channel of a line and platform lies
# under <line>/<platform>/ and is made on the first publication. The order
# keeps the published channel whole at every moment: the new archive and
# snapshot go up first, then current is replaced (rsync writes a temporary
# file and renames it; -c, because size and time alone may match), and only then are archives and snapshots removed
# that neither the new nor the previous current names.
set -eu
line=$1; platform=$2; tree=$3; version=$4; apkg=$5; work=$6
here=$(cd "$(dirname "$0")/.." && pwd)
keep=${CHANNEL_KEEP:-7}
: "${CHANNEL_KEYS:?}"
[ -n "${CHANNEL_LOCAL:-}" ] || : "${CHANNEL_SSH_KEY:?}" "${CHANNEL_KNOWN_HOSTS:?}" "${CHANNEL_HOST:?}" "${CHANNEL_USER:?}"

rm -rf "$work" && mkdir -p "$work/keys" "$work/ssh" "$work/channel/archives" "$work/channel/snapshots"
chmod 700 "$work/keys" "$work/ssh"
trap 'rm -rf "$work/keys" "$work/ssh"' EXIT
printf '%s' "$CHANNEL_KEYS" | base64 -d | tar -xzf - -C "$work/keys"
if [ -n "${CHANNEL_LOCAL:-}" ]; then
  remote="$CHANNEL_LOCAL/$line/$platform"
else
  printf '%s\n' "$CHANNEL_SSH_KEY" > "$work/ssh/id" && chmod 600 "$work/ssh/id"
  printf '%s\n' "$CHANNEL_KNOWN_HOSTS" > "$work/ssh/known_hosts"
  export RSYNC_RSH="ssh -i $work/ssh/id -o UserKnownHostsFile=$work/ssh/known_hosts -o StrictHostKeyChecking=yes -o BatchMode=yes"
  remote="$CHANNEL_USER@$CHANNEL_HOST:$line/$platform"
fi
ch=$work/channel

[ -x "$apkg/build/apkg" ] || make -s -C "$apkg" build/apkg
id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["channels"][sys.argv[2]])' \
  "$work/keys/identities.json" "$platform")

# What the channel holds now: current and the snapshot it names.
before=
mkdir -p "$work/fetched"
rsync -q "$remote/current" "$work/fetched/" 2>/dev/null || true
if [ -f "$work/fetched/current" ]; then
  mv "$work/fetched/current" "$ch/current"
  before=$(cat "$ch/current")
  rsync -rq "$remote/snapshots/$before" "$ch/snapshots/"
fi

pruned=$(python3 "$here/scripts/prune-channel.py" --directory "$ch" --keep $((keep - 1)) --id "$id" \
  --sign "$work/keys/channel.key" --apkg-source "$apkg")
if [ -n "${PREBUILT_CHANNEL:-}" ]; then
  pkg=$(python3 - "$PREBUILT_CHANNEL" "$version" "$work/package.json" <<'PY'
import json, sys
from pathlib import Path
ch, version, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
cur = (ch / 'current').read_text().strip()
entries = json.loads((ch / 'snapshots' / cur / 'channel.json').read_text())['body']['entries']
e = [e for e in entries if e['descriptor']['body']['name'] == 'aros-base']
if len(e) != 1 or e[0]['descriptor']['body']['version'] != version:
    sys.exit(f'{ch}: no aros-base {version} to publish')
e = e[0]
body = e['descriptor']['body']
json.dump({'name': 'aros-base', 'version': body['version'], 'revision': int(body['revision'])}, open(out, 'w'))
print(ch / 'archives' / (e['archive']['sha256'] + '.pkg'))
PY
)
  python3 "$apkg/tools/apkg-channel" "$pkg" --directory "$ch" --id "$id" --sign "$work/keys/channel.key" \
    --engine "$apkg/build/apkg" >/dev/null
  cp "${PREBUILT_KEYS:?the keys drawer of PREBUILT_CHANNEL}/policy.json" "$work/keys/policy.json"
else
  python3 "$here/scripts/make-system-channel.py" --tree "$tree" --version "$version" --platform "$platform" \
    --revision "${CHANNEL_REVISION:-1}" --apkg-source "$apkg" --keys "$work/keys" --channel "$ch" > "$work/package.json"
fi
after=$(cat "$ch/current")
rm -f "$ch/.publish.lock"

# Up: archives and snapshots first, never replacing a file that is there.
rsync -rtq --ignore-existing --chmod=D755,F644 "$ch/archives" "$ch/snapshots" "$remote/"
cp "$work/keys/policy.json" "$work/policy.json"
rsync -cq --chmod=F644 "$work/policy.json" "$remote/policy.json"
rsync -cq --chmod=F644 "$ch/current" "$remote/current"

# Then the clean-up: an empty stand-in for everything to keep, and rsync
# deletes the rest, transferring nothing (--existing --ignore-existing).
keepdir=$work/keep && rm -rf "$keepdir" && mkdir -p "$keepdir/archives" "$keepdir/snapshots"
python3 - "$ch" "$keepdir" "$after" $before <<'PY'
import json, sys
from pathlib import Path
ch, keep, digests = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
for d in digests:
    (keep / 'snapshots' / d).mkdir(exist_ok=True)
    for name in ('channel.json', 'channel.signature.json'):
        (keep / 'snapshots' / d / name).touch()
    for e in json.loads((ch / 'snapshots' / d / 'channel.json').read_bytes())['body']['entries']:
        (keep / 'archives' / (e['archive']['sha256'] + '.pkg')).touch()
PY
mid=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["after"] or "")' "$pruned")
[ -n "$mid" ] && mkdir -p "$keepdir/snapshots/$mid" && touch "$keepdir/snapshots/$mid/channel.json" "$keepdir/snapshots/$mid/channel.signature.json"
rsync -rq --existing --ignore-existing --delete "$keepdir/archives" "$keepdir/snapshots" "$remote/"

python3 - "$work/package.json" "$pruned" "$line" "$platform" <<'PY'
import json, sys
p, pr = json.load(open(sys.argv[1])), json.loads(sys.argv[2])
print(f"Published {p['name']} {p['version']} revision {p.get('revision', 1)} into the {sys.argv[3]} channel for {sys.argv[4]}"
      + (f"; dropped {', '.join(pr['dropped'])}" if pr.get('dropped') else ''))
PY
