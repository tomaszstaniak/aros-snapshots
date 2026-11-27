#!/bin/bash
# Builds every port of the given categories one by one, so that a port that
# fails does not stop the others. For each port it records the make target,
# the version and install drawer named in its mmakefile, the result, the time
# and the files the build added to the system tree.
#
#   build-ports.sh <aros-root> <target> <category>...
#
# <aros-root> holds src/ (with ports/ inside), build/ (configured, system
# built). Results go to <aros-root>/ports-out/.
set -u

ROOT=$1; TARGET=$2; shift 2
tree="$ROOT/build/bin/$TARGET/AROS"
out="$ROOT/ports-out"
mkdir -p "$out/files" "$out/logs"
table="$out/ports.tsv"
printf 'category\tport\ttarget\tversion\tdrawer\tresult\tseconds\tfiles\n' > "$table"

list() { (cd "$tree" && find . -type f | LC_ALL=C sort) > "$1"; }
field() { sed -n "s/^$1[[:space:]]*:\{0,1\}=[[:space:]]*//p" "$2" | head -n 1; }

began=$(date +%s)
list "$out/before.lst"
cd "$ROOT/build"

for cat in "$@"; do
  for mk in "$ROOT/src/ports/$cat"/*/mmakefile.src; do
    [ -f "$mk" ] || continue
    port=$(basename "$(dirname "$mk")")
    targets=$(sed -n "s/^#MM-\{0,1\}[[:space:]]*ports-$cat[[:space:]]*:[[:space:]]*//p" "$mk" | tr -d '\\' | xargs)
    [ -n "$targets" ] || targets="ports-$cat-$port"
    version=$(field VERSION "$mk")
    drawer=$(field TARGETDIR "$mk")
    # A target named after the CPU is the category's own switch; the port
    # behind it is ports-<category>-<port>.
    case "$targets" in *'$(AROS_TARGET_CPU)'*) targets="ports-$cat-$port" ;; esac
    # Ports written in Rust need a toolchain configured with --enable-rust.
    case "$targets" in
      *'$(TARGET_RUST)'*)
        printf '%s\t%s\t%s\t%s\t%s\tskipped (needs Rust)\t0\t0\n' "$cat" "$port" "$targets" "$version" "$drawer" >> "$table"
        continue ;;
    esac

    if [ $(( $(date +%s) - began )) -gt 18000 ]; then
      printf '%s\t%s\t%s\t%s\t%s\tnot started\t0\t0\n' "$cat" "$port" "$targets" "$version" "$drawer" >> "$table"
      continue
    fi

    start=$(date +%s)
    # shellcheck disable=SC2086
    if timeout 30m make -j"$(nproc)" $targets > "$out/logs/$cat-$port.log" 2>&1; then
      result=built
    else
      result="failed ($?)"
    fi
    list "$out/after.lst"
    LC_ALL=C comm -13 "$out/before.lst" "$out/after.lst" > "$out/files/$cat-$port.lst"
    mv "$out/after.lst" "$out/before.lst"
    count=$(wc -l < "$out/files/$cat-$port.lst")
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$cat" "$port" "$targets" "$version" "$drawer" \
      "$result" "$(( $(date +%s) - start ))" "$count" >> "$table"
    echo "$cat/$port: $result, $count files"
    if [ "$result" = built ]; then
      rm -f "$out/logs/$cat-$port.log"
    else
      tail -n 300 "$out/logs/$cat-$port.log" > "$out/logs/$cat-$port.tail" && rm -f "$out/logs/$cat-$port.log"
    fi
  done
done
rm -f "$out/before.lst"

{
  echo "### Ports: $*"
  echo
  echo "| Category | Port | Version | Result | Seconds | Files added |"
  echo "|---|---|---|---|---|---|"
  tail -n +2 "$table" | awk -F'\t' '{print "| " $1 " | " $2 " | " $4 " | " $6 " | " $7 " | " $8 " |"}'
} >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"
