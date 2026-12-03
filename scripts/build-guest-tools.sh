#!/bin/sh
# Builds the guest tools (guest-tools/*) for the system that is tested.
#
#   build-guest-tools.sh <aros-gcc> <sdk> <out>
#
# <aros-gcc>  the cross compiler of the same build
# <sdk>       the Developer drawer of the built system, used as sysroot
# <out>       drawer that receives InputSim and Screenshot
set -eu
gcc=$1; sdk=$2; out=$3
here=$(cd "$(dirname "$0")/.." && pwd)
flags="--sysroot=$sdk -O2 -Wall -Werror=implicit-function-declaration"
mkdir -p "$out"
(cd "$here/guest-tools/inputsim" &&
  "$gcc" $flags -o "$out/InputSim" main.c keyboard.c mouse.c utils.c events.c)
(cd "$here/guest-tools/screenshot" &&
  "$gcc" $flags -o "$out/Screenshot" main.c -ldatatypes -lcybergraphics)
