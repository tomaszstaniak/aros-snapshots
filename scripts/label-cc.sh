#!/bin/sh
# A compiler for apkg-fusion's tools/build-pkgmanager-mainline.sh (AROS_CC)
# that marks one build of apkg and PkgManager, so that two builds of the
# same sources differ and say which one they are:
#
#   LABEL_CC=x86_64-aros-gcc LABEL=0.9.0-rc1+test.2 AROS_CC=scripts/label-cc.sh \
#     AROS_V1_TC=... AROS_V1_SDK=... OUT=... sh tools/build-pkgmanager-mainline.sh
#
# The apkg program gets "$VER: apkg LABEL" (shown by the Version command);
# PkgManager reports LABEL as its version (its PM_TEST_VERSION, in $VER:,
# the About window and the ARexx VERSION command). Everything else is
# compiled as it is. The sources are not changed.
set -eu
cc=${LABEL_CC:?LABEL_CC names the real compiler}
label=${LABEL:?LABEL is the version text of this build}
case $label in *[!A-Za-z0-9.+_-]*) echo "LABEL: letters, digits and . + _ - only" >&2; exit 2 ;; esac
which=
for arg; do
  case $arg in
    */apkg) which=apkg ;;
    */PkgManager) which=PkgManager ;;
  esac
done
case $which in
  apkg)
    header=${TMPDIR:-/tmp}/label-cc-$$.h
    printf 'static const char apkg_build_label[] __attribute__((used)) = "$VER: apkg %s";\n' "$label" > "$header"
    rc=0
    "$cc" "$@" -include "$header" || rc=$?
    rm -f "$header"
    exit $rc ;;
  PkgManager)
    exec "$cc" "$@" "-DPM_TEST_VERSION=\"$label\"" ;;
esac
exec "$cc" "$@"
