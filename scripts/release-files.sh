#!/bin/bash
# Writes the files of a PC snapshot release into OUT: the boot ISO, the
# list of the system's files, the SDK, the sources and the manifest. Used
# for a published release and for a trial's artifact alike.
#
#   release-files.sh OUT
#
# From the environment of build.yml: ROOT, TARGET, NAME (YYYYMMDD-abcdef12
# or YYYYMMDD-abcdef12-rN), REV, REASON, DAY, ISO, APKG_REPO, APKG_REF,
# GITHUB_SHA. SHA256SUMS is left to the caller.
set -eu
out=$1
: "${ROOT:?}" "${TARGET:?}" "${NAME:?}" "${REV:?}" "${DAY:?}" "${ISO:?}" "${APKG_REPO:?}" "${APKG_REF:?}"
mkdir -p "$out"
here=$(cd "$(dirname "$0")/.." && pwd)
cp "$ISO" "$out/aros-$TARGET-$NAME.iso"
cp "$ROOT/manifest.sha256" "$out/aros-$TARGET-$NAME-files.sha256"
when=$(git -C "$ROOT/src" log -1 --format=%cI)
"$here/scripts/pack-tree.sh" "$ROOT/build/bin/$TARGET/AROS/Developer" "$out/aros-$TARGET-$NAME-sdk.tar.xz" "aros-$TARGET-$NAME-sdk" "$when"
"$here/scripts/pack-sources.sh" "$ROOT/src" "$out/aros-$NAME-sources.tar.xz" "aros-$NAME"
python3 "$here/scripts/make-manifest.py" --src "$ROOT/src" --target "$TARGET" \
  "--configure=--target=$TARGET ${PC_FLAGS:?} --with-aros-toolchain=yes" --compiler "$ROOT/toolchain/x86_64-aros-gcc" \
  --extra "apkg=$APKG_REPO@$APKG_REF" --extra "apkg_commit=$(git -C "$ROOT/apkg" rev-parse HEAD)" \
  --revision "$REV" --reason "${REASON:-}" --snapshots-commit "${GITHUB_SHA:-}" \
  --arch x86_64 --abi v1 --aros-base "$DAY" \
  --artifacts "$out" --out "$out/aros-$TARGET-$NAME-manifest.json"
