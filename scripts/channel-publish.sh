#!/bin/bash
# Publishes a built system as aros-base into a public signed apkg channel
# on the channel server.
#
#   channel-publish.sh <line> <platform> <system-tree> <version> <apkg-source> <work>
#   channel-publish.sh check <line> <platform> <work>
#
# "check" reads only: it stops unless the channel can be read on the server
# and the public address serves the same current. A publication makes the
# same check before it writes anything.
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
#   CHANNEL_PUBLIC       the https address under which users read the channels
#                        (the parent of nightly/ and stable/)
#   CHANNEL_FIRST        "yes" for the first publication of a platform, when
#                        there is no channel yet. Without it a channel that
#                        cannot be read stops the publication, whatever the
#                        cause; with it a channel that exists stops it.
#   CHANNEL_LOCK_TRIES, CHANNEL_LOCK_WAIT  how often and at what interval in
#                        seconds a busy server is asked again (60 and 10)
#   CHANNEL_LOCAL        for a test: a local drawer standing in for the server
#                        (CHANNEL_PUBLIC is optional then)
#   PREBUILT_CHANNEL     a channel drawer that already holds the signed
#                        aros-base to publish (the one a snapshot ISO
#                        registers, made by make-distribution.py with the
#                        same keys); it is added as it is instead of being
#                        packed again from <system-tree>. PREBUILT_KEYS is
#                        the keys drawer it was made with (its policy.json).
#
# The deploy user may only run rsync inside the channel root, which holds
# the drawers nightly/ and stable/; the channel of a line and platform lies
# under <line>/<platform>/ and is made on the first publication (CHANNEL_FIRST=yes). The order
# keeps the published channel whole at every moment: the new archive and
# snapshot go up first, then current is replaced (rsync writes a temporary
# file and renames it; -c, because size and time alone may match), the public
# address must serve the new current, and only then are archives and
# snapshots removed that neither the new nor the previous current names.
set -eu
mode=publish
if [ "$1" = check ]; then
  mode=check; line=$2; platform=$3; work=$4
else
  line=$1; platform=$2; tree=$3; version=$4; apkg=$5; work=$6
fi
here=$(cd "$(dirname "$0")/.." && pwd)
keep=${CHANNEL_KEEP:-7}
[ "$mode" = check ] || : "${CHANNEL_KEYS:?}"
[ -n "${CHANNEL_LOCAL:-}" ] || : "${CHANNEL_SSH_KEY:?}" "${CHANNEL_KNOWN_HOSTS:?}" "${CHANNEL_HOST:?}" "${CHANNEL_USER:?}" "${CHANNEL_PUBLIC:?}"
stop() { echo "::error::$line/$platform: $*" >&2; exit 1; }

rm -rf "$work" && mkdir -p "$work/keys" "$work/ssh" "$work/channel/archives" "$work/channel/snapshots"
chmod 700 "$work/keys" "$work/ssh"
trap 'rm -rf "$work/keys" "$work/ssh"' EXIT
if [ -n "${CHANNEL_LOCAL:-}" ]; then
  root="$CHANNEL_LOCAL/$line"
else
  printf '%s\n' "$CHANNEL_SSH_KEY" > "$work/ssh/id" && chmod 600 "$work/ssh/id"
  printf '%s\n' "$CHANNEL_KNOWN_HOSTS" > "$work/ssh/known_hosts"
  export RSYNC_RSH="ssh -i $work/ssh/id -o UserKnownHostsFile=$work/ssh/known_hosts -o StrictHostKeyChecking=yes -o BatchMode=yes"
  root="$CHANNEL_USER@$CHANNEL_HOST:$line"
fi
remote="$root/$platform"
ch=$work/channel

# The server serves one rsync at a time for all lines and platforms (rrsync
# locks the channel root) and refuses the others. Two builds may well publish
# at the same moment, so a refusal for that reason alone waits for its turn;
# every other failure is returned as it is.
rsync() {
  local try=1 tries=${CHANNEL_LOCK_TRIES:-60} code
  while :; do
    if command rsync "$@" 2> "$work/rsync-errors"; then code=0; else code=$?; fi
    if [ "$code" != 0 ] && [ "$try" -lt "$tries" ] &&
       grep -q 'Another instance of rrsync' "$work/rsync-errors"; then
      echo "the channel server is busy with another transfer; waiting ($try of $tries)" >&2
      try=$((try + 1)); sleep "${CHANNEL_LOCK_WAIT:-10}"; continue
    fi
    cat "$work/rsync-errors" >&2
    return "$code"
  done
}

# The current the public address serves, on standard output: empty when
# there is none (HTTP 404). Any other failure is an error.
public_current() {
  local url="${CHANNEL_PUBLIC%/}/$line/$platform/current" code
  rm -f "$work/public-current"
  code=$(curl -sSL --retry 3 --max-time 60 -H 'Cache-Control: no-cache' -o "$work/public-current" -w '%{http_code}' "$url") ||
    { echo "$url cannot be read" >&2; return 1; }
  case $code in
    200) cat "$work/public-current" ;;
    404) ;;
    *) echo "$url answers HTTP $code" >&2; return 1 ;;
  esac
}

# What the channel holds now: current and the snapshot it names. A failed
# read is never taken for an empty channel: the clean-up at the end would
# then delete everything that was published before.
before=
mkdir -p "$work/fetched"
if [ "${CHANNEL_FIRST:-}" = yes ]; then
  rsync "$root/" > "$work/platforms" || stop "the server's $line drawer cannot be read; nothing was changed"
  if awk '{print $NF}' "$work/platforms" | grep -qxF "$platform"; then
    rsync "$remote/" > "$work/held" || stop "the drawer on the server cannot be read; nothing was changed"
    if awk '{print $NF}' "$work/held" | grep -qxF current; then
      stop "CHANNEL_FIRST=yes, but the server already holds this channel; nothing was changed"
    fi
  fi
else
  rsync -q "$remote/current" "$work/fetched/" ||
    stop "the published channel cannot be read on the server; nothing was changed (a first publication needs CHANNEL_FIRST=yes)"
  before=$(cat "$work/fetched/current")
  printf '%s' "$before" | grep -qxE '[0-9a-f]{64}' || stop "current on the server is not a digest; nothing was changed"
  mv "$work/fetched/current" "$ch/current"
  rsync -rq "$remote/snapshots/$before" "$ch/snapshots/" || stop "the snapshot current names cannot be read; nothing was changed"
  [ -f "$ch/snapshots/$before/channel.json" ] || stop "the snapshot current names holds no channel.json; nothing was changed"
fi
if [ -n "${CHANNEL_PUBLIC:-}" ]; then
  public=$(public_current) || stop "the public address cannot be checked; nothing was changed"
  [ "$public" = "$before" ] ||
    stop "the public address serves current '${public:-none}', the server's drawer holds '${before:-none}': they are not the same place; nothing was changed"
fi
if [ "$mode" = check ]; then
  echo "- channel $line/$platform: current ${before:-none (first publication)}${CHANNEL_PUBLIC:+, the same at $CHANNEL_PUBLIC}"
  exit 0
fi

printf '%s' "$CHANNEL_KEYS" | base64 -d | tar -xzf - -C "$work/keys"
[ -x "$apkg/build/apkg" ] || make -s -C "$apkg" build/apkg
id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["channels"][sys.argv[2]])' \
  "$work/keys/identities.json" "$platform")

history=
case "$platform" in
  raspi-aarch64|raspi-aarch64-smp) history=--pi-history; target=aarch64-aros-v1-native ;;
  pc-x86_64) target=x86_64-aros-v1-native ;;
  *) stop "unknown platform $platform" ;;
esac
pruned=$(python3 "$here/scripts/prune-channel.py" $history --directory "$ch" --keep $((keep - 1)) --id "$id" \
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
# Check the actual signed entry before the first write to the server.
python3 - "$ch/snapshots/$after/channel.json" "$work/package.json" "$target" <<'PYTHON'
import json, sys
entries = json.load(open(sys.argv[1]))['body']['entries']
package = json.load(open(sys.argv[2]))
target = sys.argv[3]
def matches(body):
    return (body['name'] == package['name'] and body['version'] == package['version']
            and int(body['revision']) == package['revision'] and body['target'] == target)
if sum(matches(e['descriptor']['body']) for e in entries) != 1:
    sys.exit(f"expected one {package['name']} {package['version']} r{package['revision']} for {target}")
PYTHON
rm -f "$ch/.publish.lock"

# Up: archives and snapshots first, never replacing a file that is there.
rsync -rtq --ignore-existing --chmod=D755,F644 "$ch/archives" "$ch/snapshots" "$remote/"
cp "$work/keys/policy.json" "$work/policy.json"
rsync -cq --chmod=F644 "$work/policy.json" "$remote/policy.json"
rsync -cq --chmod=F644 "$ch/current" "$remote/current"

if [ -n "${CHANNEL_PUBLIC:-}" ]; then
  public=$(public_current) || stop "the new channel is on the server, but the public address cannot be checked; nothing was removed"
  [ "$public" = "$after" ] ||
    stop "the new channel is on the server, but the public address serves '${public:-none}' and not '$after'; nothing was removed"
fi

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
