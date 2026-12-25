#!/bin/bash
# Two disks with the same volume name: an update changes the disk it was given
# and nothing on the other one, whichever of the two DOS finds first.
#
#   test.sh ONE.img TWO.img NEWER.iso CHANNEL OUT [guest-test options]
#
# ONE.img and TWO.img are raw disks, each installed by InstallAROS from the ISO
# of the older release (install-test.py --keep-disk); two installations, not a
# copy, so that their volumes differ as those of two users' disks do, and not
# both at the same moment: DOS mounts only one of two volumes with the same name
# and the same second of creation. The two
# releases have different versions; S/Release of the disk and of the newer ISO
# say which one a disk has. CHANNEL is the channel/ of the newer build. The
# images are not changed: the test works on copies in OUT.
set -eu
[ $# -ge 5 ] || { sed -n '2,15s/^# \{0,1\}//p' "$0"; exit 2; }
one=$1; two=$2; iso=$3; channel=$4; out=$5; shift 5
here=$(cd "$(dirname "$0")" && pwd); scripts=$here/../../scripts
[ -e "$out" ] && { echo "$out exists"; exit 2; }
mkdir -p "$out/tests" "$out/mark"
cp "$here/run" "$here/find" "$here/state" "$out/tests/"; cp -R "$channel" "$out/tests/channel"
# The version line of the newer release, for the checks in run.
xorriso -osirrox on -indev "$iso" -extract /S/Release "$out/release" >/dev/null 2>&1
version=$(sed -n 's/^Version: //p' "$out/release")
[ -n "$version" ] || { echo "$iso has no version in S/Release"; exit 2; }
printf 'Set newer "Version: %s"\n' "$version" >"$out/tests/newer"
copy() { cp -c "$1" "$2" 2>/dev/null || cp --reflink=auto "$1" "$2"; }

# The disk to update has a file of the user's at its top.
printf 'Echo >SYS:disk-to-update "yes"\nEcho "PASS marked" >RESULTS:results.txt\nWait 3\nEcho "done" >RESULTS:done\n' >"$out/mark/run"
order() {  # order NAME TO-UPDATE OTHER first|second
  local d=$out/$1 name=$1 mine other rc=0; mkdir "$d"
  mine=$d/to-update.img; other=$d/other.img
  copy "$2" "$mine"; copy "$3" "$other"
  python3 "$scripts/install-test.py" --run-on-disk "$mine" --tests-input "$out/mark" --name mark --out "$d/mark" >"$d/mark.log" 2>&1 \
    || { echo "FAIL $name: the disk could not be marked"; return 1; }
  python3 "$here/manifest.py" "$other" >"$d/other-before.list" || return 1
  python3 "$here/manifest.py" "$mine" >"$d/mine-before.list" || return 1
  local a=$mine b=$other; [ "$4" = second ] && { a=$other; b=$mine; }
  python3 "$scripts/guest-test.py" --iso "$iso" --tests "$out/tests" --attach "$a" --attach-too "$b" --out "$d/guest" \
    --run-timeout 3000 ${options[@]+"${options[@]}"} >"$d/guest.log" 2>&1 || rc=$?
  python3 "$here/manifest.py" "$other" >"$d/other-after.list" || return 1
  python3 "$here/manifest.py" "$mine" >"$d/mine-after.list" || return 1
  if cmp -s "$d/other-before.list" "$d/other-after.list"; then echo "PASS $name: all $(($(wc -l <"$d/other-after.list"))) entries of the other disk are unchanged"
  else echo "FAIL $name: the other disk changed"; diff "$d/other-before.list" "$d/other-after.list" | head -5; rc=1; fi
  if cmp -s "$d/mine-before.list" "$d/mine-after.list"; then echo "FAIL $name: the named disk did not change"; rc=1; fi
  [ $rc = 0 ] && echo "PASS $name" || { echo "FAIL $name"; tail -20 "$d/guest.log"; }
  return $rc
}
options=("$@")
order first "$one" "$two" first >"$out/first.txt" 2>&1 & p=$!
order second "$one" "$two" second >"$out/second.txt" 2>&1 & q=$!
rc=0; wait $p || rc=1; wait $q || rc=1
cat "$out/first.txt" "$out/second.txt"
exit $rc
