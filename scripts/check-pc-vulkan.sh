#!/bin/bash
# Compare the shipped files with this build, before packing or signing a release.
set -eu
iso=${1:?expected PC ISO}
tree=${2:?expected AROS build tree}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for path in Devs/Drivers/{nvk.nvdd,nouveau.nvdd,nvgfx.hidd,vulkan.hidd} Libs/vulkan.library; do
    if ! xorriso -abort_on FAILURE -osirrox on -indev "$iso" \
         -extract "/$path" "$tmp/file" >"$tmp/log" 2>&1; then
        cat "$tmp/log" >&2
        echo "Cannot extract $path from PC ISO" >&2
        exit 1
    fi
    if ! test -s "$tmp/file" || ! cmp "$tmp/file" "$tree/$path"; then
        echo "Empty or mismatched $path in PC ISO" >&2
        exit 1
    fi
    (cd "$tree" && sha256sum "$path")
    rm "$tmp/file"
done
