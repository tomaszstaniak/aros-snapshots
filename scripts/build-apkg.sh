#!/bin/sh
# Builds the apkg command for AROS with the cross compiler and SDK of a
# built system.
#
#   build-apkg.sh <apkg-source> <aros-gcc> <sdk> <output>
#
# <sdk> is the Developer drawer of the built system. apkg reads channels from
# local drawers (a CD, a disk, a network share mounted as a volume) and over
# HTTPS: Mbed TLS and the certificate authorities come with the apkg sources
# (third_party/mbedtls, third_party/cacert) and are compiled in, so the
# system needs nothing else for it. The transfers run in a thread, hence
# pthread from the SDK. APKG_LOCAL_ONLY=1 leaves HTTPS out. APKG_RUNTIME is
# the last part of the system's target: native (default) or raspi.
set -eu
apkg=$1; gcc=$2; sdk=$3; out=$4
case $out in /*) ;; *) out=$(pwd)/$out ;; esac
cd "$apkg"
obj=$(mktemp -d)
trap 'rm -rf "$obj"' EXIT
# apkg 1.1 shares the Shell commands and archive readers with PkgManager.
# Use its release build rather than maintaining a second list of sources.
# Earlier engines and local-only builds use the standalone command below.
if [ "${APKG_LOCAL_ONLY:-0}" != 1 ] && grep -q '^print-apkg-cli-sources:' Makefile; then
  case "${APKG_RUNTIME:-native}" in
    raspi)
      tools=$(dirname "${RASPI_CLANG:-$gcc}")
      ar=$tools/llvm-ar
      objcopy=$tools/llvm-objcopy
      [ -x "$ar" ] || ar=$tools/aarch64-aros-ar
      [ -x "$objcopy" ] || objcopy=$tools/aarch64-aros-objcopy
      [ -x "$ar" ] || ar=$(command -v llvm-ar)
      [ -x "$objcopy" ] || objcopy=$(command -v llvm-objcopy)
      ;;
    *) ar=${gcc%gcc}ar; objcopy=${gcc%gcc}objcopy ;;
  esac
  AROS_V1_SDK="$sdk" AROS_CC="$gcc" AROS_AR="$ar" AROS_OBJCOPY="$objcopy" \
    AROS_RUNTIME="${APKG_RUNTIME:-native}" OUT="$obj" sh tools/build-pkgmanager-mainline.sh
  cp "$obj/apkg" "$out"
  exit 0
fi
tls=
mbedtls=third_party/mbedtls
if [ "${APKG_LOCAL_ONLY:-0}" = 1 ]; then
  tls=-DPKG_FS_LOCAL_ONLY
  if grep -q '^print-apkg-cli-sources:' Makefile; then
    # The local-only build needs the Shell too, without the TLS client.
    set -- $(make -s print-apkg-cli-sources print-apkg-unpack-sources | sed "s@src/apkg/unpack_posix.c@@g") \
      components/arospkg/third_party/aros-xterm/aros_tty_client.c \
      components/arospkg/src/libpkg/launch.c components/arospkg/src/libpkg/util.c \
      components/arospkg/src/libpkg/build.c -DAPKG_UNPACK "$sdk/lib/libz.static.a"
  else
    set --
  fi
else
  set --
  sh tools/ca-bundle-c.sh third_party/cacert/cacert.pem > "$obj/pkg_cabundle.c"
  # AROS's posixc has no inet_pton: Mbed TLS reads addresses with its own.
  for c in "$mbedtls"/library/*.c; do
    "$gcc" --sysroot="$sdk" -Os -std=gnu11 \
      -DMBEDTLS_CONFIG_FILE='"pkg_mbedtls_config.h"' -DMBEDTLS_TEST_SW_INET_PTON \
      -I"$mbedtls" -I"$mbedtls/include" -I"$mbedtls/library" -c "$c" -o "$obj/mbedtls-$(basename "$c" .c).o"
  done
fi
# shellcheck disable=SC2046
"$gcc" --sysroot="$sdk" -O2 -std=gnu11 -Wall -Werror=implicit-function-declaration \
  $tls "-DPKG_RUNTIME=\"${APKG_RUNTIME:-native}\"" '-DPKG_ABI="v1"' \
  "-DPKG_BUILD_ID=\"$(git rev-parse --short HEAD)\"" \
  -DMBEDTLS_CONFIG_FILE='"pkg_mbedtls_config.h"' -I"$mbedtls" -I"$mbedtls/include" \
  -Iinclude -Isrc/apkg \
  src/apkg/main.c $(make -s print-apkg-sources) "$@" \
  $([ -z "$tls" ] && echo src/pkg_tls_aros.c "$obj/pkg_cabundle.c" "$obj"/mbedtls-*.o -lpthread) \
  -o "$out"
