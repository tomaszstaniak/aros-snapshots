#!/bin/bash
# Packs a built AROS system as the apkg system package aros-base, publishes
# it into a signed channel and runs tests/apkg-system inside the started
# system: a plain copy of the system on a second disk is taken over by apkg,
# verified, damaged and repaired.
#
#   apkg-system-test.sh <iso> <system-tree> <aros-gcc> <apkg-source> <version> <work> [accel]
#
# <system-tree>  the built tree (bin/pc-x86_64/AROS); its Developer drawer is
#                the SDK the guest's apkg is built with
# <aros-gcc>     the cross compiler of the same build
# <apkg-source>  a checkout of apkg; the host engine is built there if absent
# <work>         receives keys/, channel/, input/ and results/
#
# The keys are made for this run only. A channel meant for users needs keys
# that are kept.
set -eu
iso=$1; tree=$2; gcc=$3; apkg=$4; version=$5; work=$6; accel=${7:-tcg}
here=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$work/input"

[ -x "$apkg/build/apkg" ] || make -s -C "$apkg" build/apkg

# The command line client for the guest, without the network transport: the
# channel is read from the CD.
( cd "$apkg"
  # shellcheck disable=SC2046
  "$gcc" --sysroot="$tree/Developer" -O2 -std=gnu11 -Wall -Werror=implicit-function-declaration \
    -DPKG_FS_LOCAL_ONLY '-DPKG_RUNTIME="native"' '-DPKG_ABI="v1"' \
    "-DPKG_BUILD_ID=\"$(git rev-parse --short HEAD)\"" -Iinclude -Isrc/apkg \
    src/apkg/main.c $(make -s print-apkg-sources) -o "$work/input/apkg" )

python3 "$here/scripts/make-system-channel.py" --tree "$tree" --version "$version" \
  --apkg-source "$apkg" --keys "$work/keys" --channel "$work/channel" | tee "$work/package.json"

cp "$here"/tests/apkg-system/* "$work/input/"
cp -R "$work/channel" "$work/input/channel"
rm -f "$work/input/channel/.publish.lock"
cp "$work/keys/policy.json" "$work/input/"
python3 - "$work/package.json" > "$work/input/settings" <<'PY'
import json, sys
p = json.load(open(sys.argv[1]))
print(f"SetEnv apkgchannel {p['channel_id']}\nSetEnv apkgtarget {p['target']}")
PY

python3 "$here/scripts/guest-test.py" --iso "$iso" --tests "$work/input" --out "$work/results" \
  --accel "$accel" --disk 4096 --run-timeout 3000 --title "The system as an apkg package" \
  ${GITHUB_STEP_SUMMARY:+--summary "$GITHUB_STEP_SUMMARY"}
