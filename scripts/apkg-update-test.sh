#!/bin/bash
# Updates a system from an older build to a newer one with apkg inside the
# started older system, with a reset while files are placed
# (tests/apkg-update).
#
#   apkg-update-test.sh <older-iso> <older-version> <newer-iso> <newer-version>
#                       <aros-gcc> <apkg-source> <work> [accel]
#
# Both systems are taken from their boot ISOs. The older ISO is the one that
# is started; the guest's apkg is built with its Developer drawer.
# <work> receives old/, new/, keys/, channel-a/, channel-ab/, input/ and
# results/. The keys are made for this run only.
set -eu
old_iso=$1; old_version=$2; new_iso=$3; new_version=$4; gcc=$5; apkg=$6; work=$7; accel=${8:-tcg}
here=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$work/input"

for side in old new; do
  iso=$old_iso; [ $side = new ] && iso=$new_iso
  xorriso -osirrox on -indev "$iso" -extract / "$work/$side" >/dev/null 2>&1
  chmod -R u+w "$work/$side"
done

[ -x "$apkg/build/apkg" ] || make -s -C "$apkg" build/apkg
( cd "$apkg"
  # shellcheck disable=SC2046
  "$gcc" --sysroot="$work/old/Developer" -O2 -std=gnu11 -Wall -Werror=implicit-function-declaration \
    -DPKG_FS_LOCAL_ONLY '-DPKG_RUNTIME="native"' '-DPKG_ABI="v1"' \
    "-DPKG_BUILD_ID=\"$(git rev-parse --short HEAD)\"" -Iinclude -Isrc/apkg \
    src/apkg/main.c $(make -s print-apkg-sources) -o "$work/input/apkg" )

channel() {  # <tree> <version> <channel directory>
  python3 "$here/scripts/make-system-channel.py" --tree "$1" --version "$2" \
    --apkg-source "$apkg" --keys "$work/keys" --channel "$3"
}
channel "$work/old" "$old_version" "$work/channel-a" > "$work/package-old.json"
channel "$work/old" "$old_version" "$work/channel-ab" > /dev/null
channel "$work/new" "$new_version" "$work/channel-ab" > "$work/package-new.json"
changed=$(diff -rq "$work/old" "$work/new" -x Developer 2>/dev/null | wc -l)
rm -rf "$work/old" "$work/new"

cp "$here"/tests/apkg-update/* "$work/input/"
for c in channel-a channel-ab; do
  mv "$work/$c" "$work/input/$c"
  rm -f "$work/input/$c/.publish.lock"
done
cp "$work/keys/policy.json" "$work/input/"
python3 - "$work/package-new.json" > "$work/input/settings" <<'PY'
import json, sys
p = json.load(open(sys.argv[1]))
print(f"SetEnv apkgchannel {p['channel_id']}\nSetEnv apkgtarget {p['target']}\nSetEnv apkgnew {p['version']}")
PY

if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  echo "Update of aros-base from $old_version to $new_version, $changed files differ or exist on one side only." >> "$GITHUB_STEP_SUMMARY"
fi
python3 "$here/scripts/guest-test.py" --iso "$old_iso" --tests "$work/input" --out "$work/results" \
  --accel "$accel" --disk 4096 --run-timeout 3000 --title "Update between two builds with a reset in the middle" \
  ${GITHUB_STEP_SUMMARY:+--summary "$GITHUB_STEP_SUMMARY"}
