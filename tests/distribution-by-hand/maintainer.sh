#!/bin/bash
# One release of a distribution made by hand, as docs/distribution-by-hand.md
# describes it: no distribution kit and no make-distribution.py. The tools
# are curl, xorriso, python3 and the apkg engine's own (apkg, tools/apkg-build,
# tools/apkg-channel). The work drawer keeps the keys and both channels
# between releases.
#
#   maintainer.sh VERSION SNAPSHOT WORK APKG-FUSION OVERLAY APP-DRAWER
#
# OVERLAY is copied over the snapshot's files (own files, theme, settings);
# APP-DRAWER holds Hello/ and Hello.arospkg.toml (the application). The
# result is WORK/my-aros-VERSION.iso with the system channel, the
# application channel and the policy at /MyDist on the medium, outside the
# drawers InstallAROS copies.
set -euo pipefail
ver=$1 snap=$2 w=$3 F=$4 overlay=$5 app=$6
A="$F/build/apkg"; T="$F/tools"
REL=https://github.com/tomaszstaniak/aros-snapshots/releases/download
mkdir -p "$w"; cd "$w"

# 1. The snapshot, checked against its release, and its AROS commit.
stem=aros-pc-x86_64-${snap#snapshot-}
curl -fsSL -o "SHA256SUMS-$snap" "$REL/$snap/SHA256SUMS"
[ -f "$stem.iso" ] || curl -fsSL -o "$stem.iso" "$REL/$snap/$stem.iso"
grep " $stem.iso\$" "SHA256SUMS-$snap" | sha256sum -c -
if curl -fsSL -o "$stem-manifest.json" "$REL/$snap/$stem-manifest.json"; then
  commit=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['sources']['commit'])" "$stem-manifest.json")
else
  # Releases before 20261212 have no manifest: the full commit of the short
  # one in the tag, from AROS's repository.
  # GitHub limits anonymous API calls per address; a token (GH_TOKEN) lifts it.
  auth=(); [ -z "${GH_TOKEN:-}" ] || auth=(-H "Authorization: Bearer $GH_TOKEN")
  commit=$(curl -fsSL "${auth[@]}" "https://api.github.com/repos/aros-development-team/AROS/commits/${snap##*-}" | python3 -c "import json,sys;print(json.load(sys.stdin)['sha'])")
fi

# 2. Keys, identities and the trust policy: once, kept for every release.
if [ ! -f keys/author.key ]; then
  mkdir -p keys
  "$A" keygen keys/author.key >/dev/null
  "$A" keygen keys/channel.key >/dev/null
  for id in authority system-channel app-channel; do
    python3 -c 'import secrets; print(secrets.token_hex(16))' > "keys/$id"
  done
  python3 - "$A" keys > policy.json <<'PY'
import json, subprocess, sys
apkg, k = sys.argv[1:]
pk = lambda f: json.loads(subprocess.run([apkg, 'key-public', f'{k}/{f}'], capture_output=True, text=True, check=True).stdout)['public_key']
ident = lambda n: open(f'{k}/{n}').read().strip()
key = lambda f: [{'algorithm': 'ed25519', 'public_key': pk(f)}]
print(json.dumps({'body': {'authorities': [{'id': ident('authority'), 'keys': key('author.key'), 'permissions': ['system']}],
                           # apkg wants every list of ids in ascending order
                           'channels': sorted(({'id': ident(c), 'keys': key('channel.key')}
                                               for c in ('system-channel', 'app-channel')), key=lambda e: e['id'])},
                  'format': 'apkg-json-1', 'requires': [], 'schema': '1', 'type': 'policy'},
                 sort_keys=True, separators=(',', ':')), end='')
PY
fi
auth=$(cat keys/authority); sys_chan=$(cat keys/system-channel); app_chan=$(cat keys/app-channel)

# 3. The snapshot's files, the maintainer's over them, the release record.
rm -rf tree; xorriso -osirrox on:auto_chmod_on -indev "$stem.iso" -extract / tree >/dev/null 2>&1; chmod -R u+w tree
[ -f tree/C/apkg ] || { echo "$snap has no C:apkg (snapshots from 20261210 have it); ship your own AROS build of apkg" >&2; exit 1; }
cp -R "$overlay/." tree/
cat > tree/S/Release <<EOF
Distribution: My AROS
Version: $ver
Base snapshot: $snap
AROS commit: $commit
Platform: pc-x86_64 (x86_64, ABIv1)
System channel: $sys_chan
EOF

# 4. The system package: every file of the system, not the medium's own
#    (boot records, UEFI image, the SDK); the user's settings as config.
rm -rf my-base; mkdir my-base; cp -R tree/. my-base/
rm -rf my-base/Developer my-base/efi my-base/.disk
rm -f my-base/boot.catalog my-base/efi.img my-base/.backdrop my-base/disk.info my-base/mach_kernel \
      my-base/boot/grub/i386-pc/eltorito.img my-base/Developer.info my-base/Prefs/Env-Archive/SYS/Packages/Developer
python3 - my-base "$ver" > my-base.arospkg.toml <<'PY'
import json, os, sys
root, ver = sys.argv[1:]
config = sorted(os.path.relpath(os.path.join(d, f), root)
                for d, _, fs in os.walk(os.path.join(root, 'Prefs/Env-Archive')) for f in fs)
print(f'id = "my-base"\nversion = "{ver}"\nrevision = 1\nsummary = "My AROS"\ncategory = "System"\n'
      f'kind = "system"\narch = "x86_64"\nabi = "v1"\ndepends_checked = true\nconfig = {json.dumps(config)}')
PY
python3 "$T/apkg-build" my-base --output "my-base-$ver.pkg" --sign keys/author.key --authority "$auth" --runtime native --engine "$A"

# 5. The system channel and the application's channel, each release added.
python3 "$T/apkg-channel" "my-base-$ver.pkg" --directory system-channel --id "$sys_chan" --sign keys/channel.key --engine "$A"
python3 "$T/apkg-build" "$app/Hello" --output "hello-$ver.pkg" --sign keys/author.key --authority "$auth" --runtime native --engine "$A"
python3 "$T/apkg-channel" "hello-$ver.pkg" --directory app-channel --id "$app_chan" --sign keys/channel.key --engine "$A"

# 6. The boot ISO: the tree, the channels and the policy at /MyDist, the
#    snapshot's boot records (BIOS and UEFI).
rm -rf tree/MyDist; mkdir tree/MyDist
cp -R system-channel app-channel tree/MyDist/; cp policy.json tree/MyDist/policy.json
rm -f tree/boot.catalog "my-aros-$ver.iso"
xorriso -as mkisofs -o "my-aros-$ver.iso" -V "My AROS" -R -sysid AROS-X86_64-PC \
  --grub2-mbr "--interval:local_fs:0s-15s:zero_mbrpt,zero_gpt,zero_apm:$stem.iso" \
  --protective-msdos-label -partition_cyl_align off \
  -efi-boot-part --efi-boot-image -c boot.catalog \
  -b boot/grub/i386-pc/eltorito.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
  -eltorito-alt-boot -e efi.img -no-emul-boot tree >/dev/null 2>&1
printf 'SetEnv ver %s\nSetEnv snap %s\nSetEnv commit %s\nSetEnv chan %s\nSetEnv appchan %s\n' \
  "$ver" "$snap" "$commit" "$sys_chan" "$app_chan" > "settings-$ver"
echo "my-aros-$ver.iso: snapshot $snap, AROS $commit, system channel $sys_chan"
