#!/bin/bash
# Updates a system from an older build to a newer one with apkg inside the
# started older system, with a reset while files are placed
# (tests/apkg-update).
#
#   apkg-update-test.sh <older-iso> <older-files> <older-version>
#                       <newer-tree> <newer-version> <aros-gcc> <apkg-source> <work> [accel]
#
# <older-iso>    the boot ISO of the older build; it is the one that is started
# <older-files>  the checksum list published with it (one line per file of
#                the built system); the older package holds exactly these
#                files, taken from the ISO. The ISO itself has more: boot
#                files that only the CD needs.
# <newer-tree>   the built tree of the newer build (bin/pc-x86_64/AROS), or
#                the tree taken from its boot ISO with NEW_FILES set to its
#                checksum list
# The guest's apkg is built with the Developer drawer of the older system.
# <work> receives old/, keys/, input/ and results/. The keys are made for
# this run only. With PREPARE_ONLY=1 the script stops once input/ is ready.
# OLD_REVISION and NEW_REVISION (default 1) give the package revisions: a
# revision of a snapshot has the same version as the one it follows.
set -eu
old_iso=$1; old_files=$2; old_version=$3; new_tree=$4; new_version=$5; gcc=$6; apkg=$7; work=$8; accel=${9:-tcg}
here=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$work/input"

xorriso -osirrox on -indev "$old_iso" -extract / "$work/old" >/dev/null 2>&1
chmod -R u+w "$work/old"
sed -E 's/^[0-9a-f]+ +(\.\/)?//' "$old_files" > "$work/old-files.lst"

[ -x "$apkg/build/apkg" ] || make -s -C "$apkg" build/apkg
"$here/scripts/build-apkg.sh" "$apkg" "$gcc" "$work/old/Developer" "$work/input/apkg"

channel() {  # <tree> <version> <revision> <channel directory> [file list]
  python3 "$here/scripts/make-system-channel.py" --tree "$1" --version "$2" --revision "$3" \
    --apkg-source "$apkg" --keys "$work/keys" --channel "$4" ${5:+--files "$5"}
}
old_rev=${OLD_REVISION:-1}; new_rev=${NEW_REVISION:-1}
channel "$work/old" "$old_version" "$old_rev" "$work/channel-a" "$work/old-files.lst" > "$work/package-old.json"
channel "$work/old" "$old_version" "$old_rev" "$work/channel-ab" "$work/old-files.lst" > /dev/null
new_list=
if [ -n "${NEW_FILES:-}" ]; then
  new_list="$work/new-files.lst"
  sed -E 's/^[0-9a-f]+ +(\.\/)?//' "$NEW_FILES" > "$new_list"
fi
channel "$new_tree" "$new_version" "$new_rev" "$work/channel-ab" $new_list > "$work/package-new.json"
managed=
[ -f "$work/old/S/SystemPolicy" ] && managed=1   # the older build came with apkg set up
rm -rf "$work/old"

# A second system package beside aros-base, the way a library or an SDK
# would come: snapshot-test 1 puts files in Libs and Developer, version 2
# changes one and adds one in C. snapshot-overlap claims C/Copy, a file of
# aros-base, and has to be refused.
extra() {  # <name> <version> <channel directory> <file>=<text> ...
  name=$1; version=$2; dir=$3; shift 3
  tree="$work/extra-$name-$version"
  [ -d "$tree" ] || for f in "$@"; do
    mkdir -p "$tree/$(dirname "${f%%=*}")"
    printf '%s\n' "${f#*=}" > "$tree/${f%%=*}"
  done
  python3 "$here/scripts/make-system-channel.py" --tree "$tree" --version "$version" --name "$name" \
    --exclude none --apkg-source "$apkg" --keys "$work/keys" --channel "$dir" > /dev/null
}
for c in channel-a channel-ab; do
  extra snapshot-test 1 "$work/$c" "Libs/snapshot-test.library=snapshot-test version 1" \
    "Developer/snapshot-test/README=snapshot-test SDK version 1"
done
extra snapshot-test 2 "$work/channel-ab" "Libs/snapshot-test.library=snapshot-test version 2" \
  "Developer/snapshot-test/README=snapshot-test SDK version 1" "C/snapshot-test=snapshot-test version 2"
extra snapshot-overlap 1 "$work/channel-a" "C/Copy=overlapping copy of C/Copy"

cp "$here"/tests/apkg-update/* "$work/input/"
if [ -n "$managed" ]; then
  printf '%s\n' managed-system-not-taken-over other-policy-is-the-reason refusal-changes-nothing >> "$work/input/expected"
fi
for c in channel-a channel-ab; do
  mv "$work/$c" "$work/input/$c"
  rm -f "$work/input/$c/.publish.lock"
done
cp "$work/keys/policy.json" "$work/input/"
python3 - "$work/package-new.json" "$old_version" "$old_rev" "$new_rev" > "$work/input/settings" <<'PY'
import json, sys
p = json.load(open(sys.argv[1]))
print(f"SetEnv apkgchannel {p['channel_id']}\nSetEnv apkgtarget {p['target']}\nSetEnv apkgnew {p['version']}")
print('SetEnv apkgold {}\nSetEnv apkgoldrev {}\nSetEnv apkgnewrev {}'.format(*sys.argv[2:5]))
PY

[ "${PREPARE_ONLY:-}" = 1 ] && exit 0
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  echo "Update of aros-base from $old_version to $new_version." >> "$GITHUB_STEP_SUMMARY"
fi
python3 "$here/scripts/guest-test.py" --iso "$old_iso" --tests "$work/input" --out "$work/results" \
  --accel "$accel" --disk 4096 --run-timeout 3000 --title "Update between two builds with a reset in the middle" \
  ${GITHUB_STEP_SUMMARY:+--summary "$GITHUB_STEP_SUMMARY"}
