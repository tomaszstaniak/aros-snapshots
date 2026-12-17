#!/bin/bash
# packages.sh APKG-FUSION-CHECKOUT HOST-APKG WORK VERSIONS: builds, signed
# with fresh test keys, the application app and the system package sysdemo
# in VERSIONS versions (app: 10 files of 512 KB, sys: 16; each version
# changes two of them), the package many (300 files of 512 KB), the
# cumulative channels WORK/chan1..N, WORK/chanrec, WORK/policy.json and
# WORK/chan.id.
set -eu
F=$1 A=$2 W=$3 N=$4; T=$F/tools
mkdir -p "$W"; cd "$W"
"$A" keygen author.key >/dev/null; "$A" keygen channel.key >/dev/null
auth=$(python3 -c "import secrets;print(secrets.token_hex(16))"); chan=$(python3 -c "import secrets;print(secrets.token_hex(16))")
echo "$chan" > chan.id
fill() { # fill FILE SEED KB
  python3 -c "import hashlib,sys;s=sys.argv[1].encode();n=int(sys.argv[3])*1024//32;open(sys.argv[2],'wb').write(b''.join(hashlib.sha256(s+k.to_bytes(4,'little')).digest() for k in range(n)))" "$2" "$1" "$3"
}
mk() { # mk NAME VERSION KIND FILES
  local d=src-$1-$2 base sub manifest
  rm -rf "$d"
  if [ "$3" = system ]; then base=$d/Sys/Libs; sub=Sys; else base=$d/App; sub=App; fi
  mkdir -p "$base"
  for i in $(seq 1 "$4"); do
    seed="$1-$i"; [ "$i" -gt 2 ] || seed="$1-$i-$2"
    fill "$base/f$i" "$seed" 512
  done
  if [ "$3" = system ]; then
    printf 'id = "%s"\nversion = "%s"\nrevision = 1\nsummary = "store test"\ncategory = "System"\nkind = "system"\narch = "x86_64"\nabi = "v1"\ndepends_checked = true\n' "$1" "$2" > "$d/Sys.arospkg.toml"
  else
    printf 'id = "%s"\nversion = "%s"\nrevision = 1\nsummary = "store test"\ncategory = "Utilities"\nkind = "data"\nsubdir = "App"\narch = "x86_64"\nabi = "v1"\ndepends_checked = true\n' "$1" "$2" > "$d/App.arospkg.toml"
  fi
  python3 "$T/apkg-build" "$d/$sub" --output "$1-$2.pkg" --sign author.key --authority "$auth" --runtime native --engine "$A" >/dev/null
}
ch() { python3 "$T/apkg-channel" "$1" --directory "$2" --id "$chan" --sign channel.key --engine "$A" >/dev/null; }
for v in $(seq 1 "$N"); do
  mk app "$v.0" data 10; mk sysdemo "$v.0" system 16
  [ "$v" = 1 ] || cp -R "chan$((v-1))" "chan$v"
  ch "app-$v.0.pkg" "chan$v"; ch "sysdemo-$v.0.pkg" "chan$v"
done
mk many 1.0 data 300; ch many-1.0.pkg chanrec
python3 - "$A" "$auth" "$chan" > policy.json <<'PY'
import json, subprocess, sys
a, auth, chan = sys.argv[1:]
pk = lambda k: json.loads(subprocess.run([a, 'key-public', k], capture_output=True, text=True).stdout)['public_key']
print(json.dumps({'body': {'authorities': [{'id': auth, 'keys': [{'algorithm': 'ed25519', 'public_key': pk('author.key')}], 'permissions': ['system']}],
                           'channels': [{'id': chan, 'keys': [{'algorithm': 'ed25519', 'public_key': pk('channel.key')}]}]},
                  'format': 'apkg-json-1', 'requires': [], 'schema': '1', 'type': 'policy'}, sort_keys=True, separators=(',', ':')), end='')
PY
ls -la *.pkg | awk '{print $5, $9}'
