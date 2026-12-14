#!/bin/bash
# C compiler for AROS programs on the Raspberry Pi (aarch64, ABIv1), built
# from the LLVM cross toolchain of the build: the same target and code model
# as the project toolchain the Pi ports are built with. build-apkg.sh adds
# --sysroot (the SDK).
#
# Environment: RASPI_CLANG (clang of the toolchain), RASPI_TOOLS (drawer
# with collect-aros), RASPI_BUILTINS (compiler-rt builtins archive).
set -e
link=yes
for a in "$@"; do
  case "$a" in -c|-E|-S|-M|-MM|-fsyntax-only|--version|-dumpversion|-dumpmachine) link=no ;; esac
done
rt=()
[ "$link" = yes ] && rt=("$RASPI_BUILTINS")
export COMPILER_PATH=$RASPI_TOOLS PATH=$RASPI_TOOLS:$PATH
exec "$RASPI_CLANG" --target=aarch64-unknown-aros -B"$RASPI_TOOLS" \
  -mcmodel=large -ffixed-x18 -fno-pic -fno-pie "$@" "${rt[@]}"
