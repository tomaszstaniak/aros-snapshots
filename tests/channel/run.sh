#!/bin/bash
# Four publications of a made-up system into a local stand-in for the
# channel server, keeping two builds; then the channel is checked. After
# that, everything that must stop a publication: the server's drawer and
# the public drawer are compared before and after each of them.
set -eu
apkg=$1; work=$2
here=$(cd "$(dirname "$0")/../.." && pwd)
rm -rf "$work" && mkdir -p "$work/server/nightly" "$work/elsewhere"
CHANNEL_KEYS=$("$here/scripts/make-channel-keys.sh" "$apkg" "$work/keys" pc-x86_64 raspi-aarch64 raspi-aarch64-smp)
export CHANNEL_KEYS CHANNEL_LOCAL=$work/server CHANNEL_KEEP=2

serve() {  # <drawer> <file for the port>
  python3 - "$1" "$2" <<'PY' &
import functools, http.server, sys
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=sys.argv[1]))
open(sys.argv[2], 'w').write(f'{s.server_port}\n')
s.serve_forever()
PY
  pids="$pids $!"
  for _ in $(seq 50); do [ -s "$2" ] && return; sleep 0.1; done
  echo "the web server did not start" >&2; exit 1
}
pids=; trap 'kill $pids 2>/dev/null || true' EXIT
serve "$work/server" "$work/port"
serve "$work/elsewhere" "$work/port2"
public="http://127.0.0.1:$(cat "$work/port")"
other="http://127.0.0.1:$(cat "$work/port2")"
export CHANNEL_PUBLIC=$public

publish() {  # <version> [platform]
  local tree=$work/tree-$1
  mkdir -p "$tree/C" "$tree/Libs" "$tree/Prefs/Env-Archive"
  echo "copy $1" > "$tree/C/Copy"
  echo "library" > "$tree/Libs/test.library"
  echo "setting $1" > "$tree/Prefs/Env-Archive/test.prefs"
  "$here/scripts/channel-publish.sh" nightly "${2:-pc-x86_64}" "$tree" "$1" "$apkg" "$work/publish"
}
state() { (cd "$work" && find server elsewhere -type f -exec shasum -a 256 {} + | sort -k 2; find server elsewhere | sort); }
failed=0
refused() {  # <what> <words of the message> <command...>
  local what=$1 words=$2 rc=0; shift 2
  state > "$work/state-before"
  "$@" > "$work/refused.log" 2>&1 || rc=$?
  state > "$work/state-after"
  if [ $rc -ne 0 ] && grep -qF "$words" "$work/refused.log" && cmp -s "$work/state-before" "$work/state-after"; then
    echo "PASS $what: refused, nothing changed"
  else
    echo "FAIL $what (status $rc)"; cat "$work/refused.log"; diff "$work/state-before" "$work/state-after" || true; failed=1
  fi
}

refused "a first publication that does not say so" "needs CHANNEL_FIRST=yes" publish 20261201
CHANNEL_FIRST=yes publish 20261201
for v in 20261202 20261203 20261204; do publish "$v"; done
python3 "$here/tests/channel/check.py" "$apkg/build/apkg" "$work/server/nightly/pc-x86_64" \
  "$work/keys/identities.json" 20261203 20261204

ch=$work/server/nightly/pc-x86_64
check() { "$here/scripts/channel-publish.sh" check nightly pc-x86_64 "$work/check"; }
state > "$work/state-before"; check; state > "$work/state-after"
if cmp "$work/state-before" "$work/state-after"; then echo "PASS check changes nothing"; else echo "FAIL check changed the channel"; failed=1; fi

CHANNEL_FIRST=yes refused "a first publication into a channel that exists" "already holds this channel" publish 20261205
mv "$ch/current" "$work/current"
refused "a channel whose current cannot be read" "cannot be read on the server" publish 20261205
echo "not a digest" > "$ch/current"
refused "a current that is not a digest" "is not a digest" publish 20261205
rm "$ch/current"; mv "$work/current" "$ch/current"
mv "$ch/snapshots" "$work/snapshots"
refused "a channel whose snapshot cannot be read" "snapshot current names" publish 20261205
mv "$work/snapshots" "$ch/snapshots"
CHANNEL_LOCAL=$work/missing refused "a server without the drawer" "cannot be read on the server" publish 20261205
CHANNEL_FIRST=yes CHANNEL_LOCAL=$work/missing refused "a first publication, server without the drawer" "drawer cannot be read" publish 20261205
CHANNEL_PUBLIC=$other refused "a public address served from another place" "not the same place" publish 20261205
CHANNEL_PUBLIC=$other refused "check, public address served from another place" "not the same place" check
CHANNEL_PUBLIC=http://127.0.0.1:1 refused "a public address that does not answer" "cannot be checked" publish 20261205
# An empty server drawer beside a public address that serves the channel.
mkdir -p "$work/elsewhere/nightly"
CHANNEL_FIRST=yes CHANNEL_LOCAL=$work/elsewhere refused "a first publication into the wrong drawer" "not the same place" publish 20261205

publish 20261205
python3 "$here/tests/channel/check.py" "$apkg/build/apkg" "$ch" "$work/keys/identities.json" 20261204 20261205

# What an update is tested from before the build is published: the public
# channel with the build added. A snapshot's ISO carries a channel number 1
# of its own; a system that accepted one refuses the other with status 14.
iso() {  # <version>: the channel of that snapshot's ISO
  local tree=$work/iso-tree-$1
  mkdir -p "$tree/C"; echo "copy $1" > "$tree/C/Copy"
  mkdir "$work/iso-$1"
  python3 "$here/scripts/make-system-channel.py" --tree "$tree" --version "$1" --platform pc-x86_64 --revision 1 \
    --apkg-source "$apkg" --keys "$work/keys" --channel "$work/iso-$1" > /dev/null
}
iso 20261205; iso 20261206
state > "$work/state-before"
next=$("$here/scripts/next-channel.sh" "$public/nightly/pc-x86_64" pc-x86_64 "$work/iso-20261206" "$work/keys" 20261206 "$apkg" "$work/next")
state > "$work/state-after"
if cmp "$work/state-before" "$work/state-after"; then echo "PASS the next channel leaves the server as it is"; else echo "FAIL the next channel changed the server"; failed=1; fi
python3 "$here/tests/channel/next.py" "$apkg/build/apkg" "$work/keys" "$ch" "$work/iso-20261205" "$work/iso-20261206" "$next" "$work/root" || failed=1
again=$("$here/scripts/next-channel.sh" "$public/nightly/pc-x86_64" pc-x86_64 "$work/iso-20261205" "$work/keys" 20261205 "$apkg" "$work/again")
python3 - "$again" "$work/iso-20261205" <<'PY' || failed=1
import json, sys
from pathlib import Path
def rows(p):
    p = Path(p); d = (p / 'current').read_text().strip()
    return {e['descriptor']['body']['version']: e['archive']['sha256'] for e in json.loads((p / 'snapshots' / d / 'channel.json').read_bytes())['body']['entries']}
ok = rows(sys.argv[1])['20261205'] == rows(sys.argv[2])['20261205']
print('PASS' if ok else 'FAIL', 'a build the channel offers already is tested with this ISO\'s own package')
sys.exit(not ok)
PY

# A server that serves one rsync at a time (rrsync) and is busy at first.
mkdir -p "$work/busy"
cat > "$work/busy/rsync" <<BUSY
#!/bin/sh
n=\$(cat "$work/busy/left")
if [ "\$n" -gt 0 ]; then
  echo \$((n - 1)) > "$work/busy/left"
  echo "/usr/bin/rrsync error: Another instance of rrsync is already accessing this directory." >&2
  exit 12
fi
exec "$(command -v rsync)" "\$@"
BUSY
chmod +x "$work/busy/rsync"
export CHANNEL_LOCK_WAIT=0
echo 3 > "$work/busy/left"
PATH=$work/busy:$PATH publish 20261206 2> "$work/busy/log"
cat "$work/busy/log"
if [ "$(grep -c 'waiting (' "$work/busy/log")" = 3 ]; then echo "PASS a busy server: waited three times, then published"; else echo "FAIL a busy server"; failed=1; fi
python3 "$here/tests/channel/check.py" "$apkg/build/apkg" "$ch" "$work/keys/identities.json" 20261205 20261206
echo 1000 > "$work/busy/left"
PATH=$work/busy:$PATH CHANNEL_LOCK_TRIES=4 refused "a server that stays busy" "Another instance of rrsync" publish 20261207
unset CHANNEL_LOCK_WAIT
for pi in raspi-aarch64 raspi-aarch64-smp; do
  CHANNEL_FIRST=yes publish 20261206 "$pi"
  path="$work/server/nightly/$pi"
  python3 - "$path/snapshots/$(cat "$path/current")/channel.json" <<'PYTHON'
import json, sys
entries = json.load(open(sys.argv[1]))['body']['entries']
assert [e['descriptor']['body']['target'] for e in entries] == ['aarch64-aros-v1-native']
PYTHON
  echo "PASS $pi publishes AArch64"
done
exit $failed
