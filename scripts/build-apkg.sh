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
tls=
mbedtls=third_party/mbedtls
if [ "${APKG_LOCAL_ONLY:-0}" = 1 ]; then
  tls=-DPKG_FS_LOCAL_ONLY
else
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
  src/apkg/main.c $(make -s print-apkg-sources) \
  $([ -z "$tls" ] && echo src/pkg_tls_aros.c "$obj/pkg_cabundle.c" "$obj"/mbedtls-*.o -lpthread) \
  -o "$out"
