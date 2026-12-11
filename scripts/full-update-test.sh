#!/bin/bash
# The whole way of a user's system from one snapshot to a newer one:
#
#   1. InstallAROS installs the older snapshot on an empty disk
#      (install-test.py, both installations);
#   2. the installed system is started from its disk and the user's own
#      files and settings are left on it (tests/full-update/user);
#   3. the boot ISO of the newer snapshot is started with that disk beside
#      it; apkg takes the installed system over as the older aros-base and
#      updates it to the newer one, with a reset in the middle
#      (tests/full-update/update);
#   4. the disk is started again: it must be the newer snapshot, verify as
#      it and still hold the user's files (tests/full-update/after).
#
#   full-update-test.sh <older-iso> <older-files> <older-version>
#                       <newer-iso> <newer-tree> <newer-files> <newer-version>
#                       <aros-gcc> <apkg-source> <work> [accel]
#
# <newer-tree> is the tree taken from the newer boot ISO. Each stage only
# runs if the one before it passed. The keys are made for this run only.
set -eu
old_iso=$1; old_files=$2; old_version=$3; new_iso=$4; new_tree=$5; new_files=$6; new_version=$7
gcc=$8; apkg=$9; work=${10}; accel=${11:-tcg}
here=$(cd "$(dirname "$0")/.." && pwd)
summary=${GITHUB_STEP_SUMMARY:+--summary $GITHUB_STEP_SUMMARY}
disk="$work/disk.img"

PREPARE_ONLY=1 NEW_FILES="$new_files" "$here/scripts/apkg-update-test.sh" \
  "$old_iso" "$old_files" "$old_version" "$new_tree" "$new_version" "$gcc" "$apkg" "$work/channels" "$accel"
input="$work/channels/input"
rm -f "$input/run" "$input/yes" "$input/update-in-background"
mkdir -p "$work/update-input" "$work/after-input"
cp -R "$input"/. "$work/update-input/"
cp "$here"/tests/full-update/update/* "$work/update-input/"
cp "$input/apkg" "$input/settings" "$here/tests/full-update/after/run" "$work/after-input/"

if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  echo "Installed $old_version, updated to $new_version." >> "$GITHUB_STEP_SUMMARY"
fi

python3 "$here/scripts/install-test.py" --iso "$old_iso" --out "$work/install" --accel "$accel" \
  --keep-disk "$disk" $summary
python3 "$here/scripts/install-test.py" --run-on-disk "$disk" --tests-input "$here/tests/full-update/user" \
  --name user --title "The user's files on the installed $old_version" --out "$work/user" --accel "$accel" $summary
python3 "$here/scripts/guest-test.py" --iso "$new_iso" --tests "$work/update-input" --attach "$disk" \
  --out "$work/update" --accel "$accel" --run-timeout 3000 \
  --title "Update of the installed system from the $new_version boot ISO, with a reset in the middle" $summary
python3 "$here/scripts/install-test.py" --run-on-disk "$disk" --tests-input "$work/after-input" \
  --name after --title "The updated system started from its disk" --out "$work/after" --accel "$accel" $summary
