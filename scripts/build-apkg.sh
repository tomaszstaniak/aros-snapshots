#!/bin/sh
# Builds the apkg command for AROS with the cross compiler and SDK of a
# built system.
#
#   build-apkg.sh <apkg-source> <aros-gcc> <sdk> <output>
#
# <sdk> is the Developer drawer of the built system. This build reads
# channels from local drawers only (a CD, a disk, a network share mounted as
# a volume); it has no HTTPS transport yet.
set -eu
apkg=$1; gcc=$2; sdk=$3; out=$4
case $out in /*) ;; *) out=$(pwd)/$out ;; esac
cd "$apkg"
# shellcheck disable=SC2046
"$gcc" --sysroot="$sdk" -O2 -std=gnu11 -Wall -Werror=implicit-function-declaration \
  -DPKG_FS_LOCAL_ONLY '-DPKG_RUNTIME="native"' '-DPKG_ABI="v1"' \
  "-DPKG_BUILD_ID=\"$(git rev-parse --short HEAD)\"" -Iinclude -Isrc/apkg \
  src/apkg/main.c $(make -s print-apkg-sources) -o "$out"
