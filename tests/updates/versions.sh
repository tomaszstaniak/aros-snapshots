#!/bin/bash
# Releases of a small system in the order a distribution has them, taken by an
# installed system with the real apkg:  versions.sh KIT KEYS   (Linux)
# KIT: an unpacked kit whose apkg/build/apkg was built. KEYS: a drawer of keys.
set -u
kit=$(cd "$1" && pwd) keys=$(cd "$2" && pwd); apkg=$kit/apkg/build/apkg; bad=0
w=$(mktemp -d); trap 'rm -rf "$w"' EXIT; cd "$w"
mkdir -p tree/C tree/S root channel
id=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['channels']['pc-x86_64'])" "$keys/identities.json")
python3 - "$kit" "$apkg" "$keys" <<'P'
import importlib, sys; from pathlib import Path
sys.path.insert(0, sys.argv[1] + '/scripts'); m = importlib.import_module('make-distribution')
Path('policy').write_text(m.system_policy(Path(sys.argv[2]), Path(sys.argv[3])))
P
say() { if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1: $2, expected $3"; bad=1; fi; }
publish() { # VERSION REVISION, as make-distribution.py does it
  python3 - "$kit" "$1" "$2" > why <<'P' || return 1
import sys; from pathlib import Path
sys.path.insert(0, sys.argv[1] + '/scripts'); import channel_parts, updates
v, r = sys.argv[2], int(sys.argv[3])
sys.exit(updates.version_problem(v, r) or updates.release_problem(channel_parts.newest(Path('channel'), 'x86_64-aros-v1-native').get('aros-base'), v, r))
P
  echo "$1 $2" > tree/S/Release; echo "apkg $1 $2" > tree/C/apkg; echo C/apkg > apkg.txt; echo S/Release > base.txt
  minimum=; [[ $1 =~ ^[0-9.]+$ ]] && minimum=" >= $1"
  for p in apkg aros-base; do
    f=base.txt; d=(--depends "apkg$minimum"); [ $p = apkg ] && f=apkg.txt && d=()
    python3 "$kit/scripts/make-system-channel.py" --tree tree --version "$1" --revision "$2" --apkg-source "$kit/apkg" --keys "$keys" \
      --channel channel --platform pc-x86_64 --name $p --files $f "${d[@]}" > pack.log 2>&1 || { cat pack.log; return 2; }
  done
}
update() { for p in apkg aros-base; do "$apkg" channel-update root channel "$id" $p --policy policy "$@" --yes > update.log 2>&1; rc=$?; done; return $rc; }
# As S:apkg-update-system does it: the package apkg, then the system.
have() { echo "$(cat root/S/Release) / $(cat root/C/apkg)"; }
publish 1.9 1 && update --target x86_64-aros-v1-native --takeover; say "the first release is installed" $? 0; say "1.9 installed" "$(have)" "1.9 1 / apkg 1.9 1"
for r in "2.0-rc1 1" "2.0-rc2 1" "2.0 1" "2.0 2" "2.0.1 1"; do
  publish $r; say "$r is published" $? 0
  update; say "$r returns 0" $? 0; say "$r is taken" "$(have)" "$r / apkg $r"
done
for r in "2.0 3" "2.0.1-rc1 1" "2.0 RC1:1" "2.1 alpha:1"; do
  if [[ $r = *:* ]]; then publish "${r%:*}" 1; else publish $r; fi
  say "$r is refused before anything is made" $? 1
done
publish 2.0.1 1; say "the same release again is accepted as it is" $? 0
update; say "it returns 0" $? 0; say "and changes nothing" "$(have)" "2.0.1 1 / apkg 2.0.1 1"
exit $bad
