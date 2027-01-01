#!/bin/bash
set -eu
check=$(cd "$(dirname "$0")/.." && pwd)/scripts/check-pc-vulkan.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
mkdir -p tree/Devs/Drivers tree/Libs
for path in Devs/Drivers/{nvk.nvdd,nouveau.nvdd,nvgfx.hidd,vulkan.hidd} Libs/vulkan.library; do
    echo "$path" >"tree/$path"
done
image() {
    xorriso -as mkisofs -quiet -R -o "$1.iso" tree
}
reject() {
    if bash "$check" "$1.iso" tree >log 2>&1; then
        echo "Accepted $1 ISO" >&2
        exit 1
    fi
    grep -F "$2" log
}
image good
bash "$check" good.iso tree
driver=tree/Devs/Drivers/nvk.nvdd
mv "$driver" saved
image missing
: >"$driver"
image empty
echo other >"$driver"
image different
mv saved "$driver"
reject missing 'Cannot extract Devs/Drivers/nvk.nvdd'
reject empty 'Empty or mismatched Devs/Drivers/nvk.nvdd'
reject different 'Empty or mismatched Devs/Drivers/nvk.nvdd'
