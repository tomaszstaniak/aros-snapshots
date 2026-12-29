#!/bin/bash
# The whole way of a user's system from one snapshot to a newer one:
#
#   1. InstallAROS installs the older snapshot on an empty disk
#      (install-test.py, both installations);
#   2. the installed system is started from its disk and the user's own
#      files and settings are left on it (tests/full-update/user);
#   3. the boot ISO of the newer snapshot is started with that disk beside
#      it, and the installed system is updated with a reset in the middle:
#      - a system that apkg manages (a snapshot that came with apkg set up)
#        with the ISO's own S:apkg-update-system, under the trust policy it
#        holds (tests/full-update/update-managed);
#      - an older one that apkg does not manage is first taken over as the
#        older aros-base (tests/full-update/update);
#   4. the disk is started again: it must be the newer snapshot, verify as
#      it and still hold the user's files (tests/full-update/after).
#
#   full-update-test.sh <older-iso> <older-files> <older-version>
#                       <newer-iso> <newer-tree> <newer-files> <newer-version>
#                       <aros-gcc> <apkg-source> <work> [accel]
#
# <newer-tree> is the tree taken from the newer boot ISO. Each stage only
# runs if the one before it passed. The keys are made for this run only.
#
# SYSTEM_CHANNEL is a channel that offers the newer ISO's aros-base. For an
# update that is to pass, it has to follow the one the older ISO was made with
# (scripts/next-channel.sh).
# A managed system can only be updated from it when both ISOs hold the same
# trust policy. A trial build has keys of its own: there the refusal is
# checked and the update is made as for a system that apkg does not manage.
# With MANAGED_UPDATE_REQUIRED=true (a build that is to be published) a
# different policy is an error: installed snapshots could not be updated.
set -eu
old_iso=$1; old_files=$2; old_version=$3; new_iso=$4; new_tree=$5; new_files=$6; new_version=$7
gcc=$8; apkg=$9; work=${10}; accel=${11:-tcg}
here=$(cd "$(dirname "$0")/.." && pwd)
summary=${GITHUB_STEP_SUMMARY:+--summary $GITHUB_STEP_SUMMARY}
disk="$work/disk.img"

mkdir -p "$work"
policy() { xorriso -osirrox on -indev "$1" -extract /S/SystemPolicy "$2" >/dev/null 2>&1 || rm -f "$2"; }
policy "$old_iso" "$work/policy-older.json"; policy "$new_iso" "$work/policy-newer.json"
stage=update; how="taken over (the older snapshot is not managed by apkg)"
if [ -f "$work/policy-older.json" ]; then
  if [ -n "${SYSTEM_CHANNEL:-}" ] && cmp -s "$work/policy-older.json" "$work/policy-newer.json"; then
    stage=update-managed; how="managed by apkg, updated with the ISO's S:apkg-update-system under its own trust policy"
  elif [ "${MANAGED_UPDATE_REQUIRED:-}" = true ]; then
    echo "::error::the trust policy (S/SystemPolicy) of this ISO is not the one $old_version was installed with, or its channel is missing: installed snapshots could not be updated"
    exit 1
  else
    how="managed by apkg with other keys than this build's: the refusal is checked, then its records are removed and it is taken over"
  fi
fi

PREPARE_ONLY=1 NEW_FILES="$new_files" "$here/scripts/apkg-update-test.sh" \
  "$old_iso" "$old_files" "$old_version" "$new_tree" "$new_version" "$gcc" "$apkg" "$work/channels" "$accel"
input="$work/channels/input"
rm -f "$input/run" "$input/yes" "$input/update-in-background"
mkdir -p "$work/update-input" "$work/after-input"
cp -R "$input"/. "$work/update-input/"
cp "$here/tests/full-update/$stage"/* "$work/update-input/"
if [ "$stage" = update-managed ]; then
  cp -R "$SYSTEM_CHANNEL" "$work/update-input/system-channel"
  rm -f "$work/update-input/system-channel/.publish.lock"
elif [ -f "$work/policy-older.json" ]; then
  printf '%s\n' managed-system-not-taken-over other-policy-is-the-reason refusal-changes-nothing >> "$work/update-input/expected"
fi
cp "$input/apkg" "$input/settings" "$here"/tests/full-update/after/* "$work/after-input/"

if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  echo "Installed $old_version, updated to $new_version. The installed system: $how." >> "$GITHUB_STEP_SUMMARY"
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
