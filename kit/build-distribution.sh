#!/bin/bash
# Builds a distribution's boot ISO, its software repository and its system
# channel from a distribution drawer (distribution.toml and what it names),
# with the tools of this kit. Runs on Linux (tested on Ubuntu 24.04) with
# Python 3.11 or later, xorriso, curl, a C compiler, make and zlib.
#
#   build-distribution.sh DRAWER OUT [--previous DIR] [--publish COMMAND | --test-build]
#
# DRAWER  your distribution drawer, with distribution.toml. Its paths for
#         apkg (the apkg engine), apkg_aros and pkgmanager_aros may be left out
#         of the drawer: the kit's are used.
# OUT     where the results go: the ISO, repository/, channel/, the build's
#         log and manifest (BUILD.json) and SHA256SUMS. Everything in OUT
#         can be published; no private key is ever written there.
# --previous DIR  what you published last time (DIR/channel and
#         DIR/repository): a new release is added to them, so systems
#         installed from an older ISO find it. Without it, the channel and
#         repository start empty (a first release).
# --publish COMMAND  publishes a drawer at its address: run as
#         `COMMAND repository DIR` once the repository is built, before the
#         ISO (apkg checks the repository at its published address while it
#         builds the ISO), and as `COMMAND channel DIR` at the end. Each
#         drawer is published in two calls: DIR first holds everything but
#         the index pointer `current`, then only `current`, so a system
#         never sees a pointer to files not yet there. COMMAND adds files
#         and never deletes (rsync without --delete). Before each call the
#         drawer is checked for private keys. Without [repository] in
#         distribution.toml only the channel is published.
# --test-build  without publishing: the ISO lists your repository by the
#         build machine's drawer. For trying things out only.
# Neither is needed when distribution.toml has no [repository] and no
#         system_source: nothing of yours is on a server, and the ISO brings
#         the release to installed systems itself.
#
# Keys: DRAWER/keys (made once with make-keys.sh), or, in CI, the
# environment variable DISTRIBUTION_KEYS holding what make-keys.sh printed.
# They are unpacked into a private temporary drawer outside DRAWER and OUT
# and removed when the build ends.
set -euo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 2 ] || { sed -n '2,38p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
drawer=$(cd "$1" && pwd); out=$2; shift 2
previous= publish= test_build=
while [ $# -gt 0 ]; do
  case $1 in
    --previous) previous=$(cd "$2" && pwd); shift 2;;
    --publish) publish=$2; shift 2;;
    --test-build) test_build=1; shift;;
    *) echo "unknown option $1" >&2; exit 2;;
  esac
done
for tool in python3 xorriso curl make cc; do
  command -v $tool >/dev/null || { echo "$tool is needed" >&2; exit 1; }
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or later is needed" >&2; exit 1; }
[ -f "$drawer/distribution.toml" ] || { echo "$drawer has no distribution.toml" >&2; exit 1; }

# Refuses when DIR holds any byte of a private key: the seed of each key,
# as text or as bytes.
no_keys() {
  python3 - "$1" "$d/$keys" <<'PY'
import os, sys
where, keys = sys.argv[1:]
secrets = []
for n in os.listdir(keys):
    for line in open(os.path.join(keys, n), 'rb').read().splitlines():
        if line.startswith(b'Seed: '):
            seed = line[6:].strip()
            secrets += [seed, bytes.fromhex(seed.decode())]
for root, _, files in os.walk(where):
    for n in files:
        with open(os.path.join(root, n), 'rb') as f:
            tail = b''                        # archives can be larger than the memory
            while block := f.read(8 << 20):
                block = tail + block
                if any(s in block for s in secrets):
                    sys.exit(f'{os.path.join(root, n)} holds a private key; nothing is published')
                tail = block[-128:]
PY
}
# Publishes PART from DIR: everything but `current`, then `current`.
publish_part() {
  local part=$1 dir=$2 rest last
  no_keys "$dir"
  rest="$work/publish-$part"; last="$work/publish-$part-current"
  rm -rf "$rest" "$last"; cp -R "$dir" "$rest"; mkdir -p "$last"
  find "$rest" -name current -type f | while read -r f; do
    rel=${f#"$rest"/}; mkdir -p "$last/$(dirname "$rel")"; mv "$f" "$last/$rel"
  done
  $publish "$part" "$rest"
  $publish "$part" "$last"
}

work=$(mktemp -d "${TMPDIR:-/tmp}/distribution.XXXXXX")
chmod 700 "$work"
trap 'rm -rf "$work"' EXIT
# A copy of the drawer to build in, with the kit's tools where the drawer
# has none, and the keys from the drawer or the environment.
cp -R "$drawer" "$work/d"
d="$work/d"
python3 - "$d/distribution.toml" "$kit" "$d" <<'PY'
import sys, tomllib, os
cfg, kit, d = sys.argv[1:]
c = tomllib.load(open(cfg, 'rb'))
for key, ours in (('apkg', 'apkg'), ('apkg_aros', 'bin/apkg'), ('pkgmanager_aros', 'bin/PkgManager')):
    name = c.get(key)
    if name and not os.path.exists(os.path.join(d, name)):
        os.makedirs(os.path.dirname(os.path.join(d, name)) or d, exist_ok=True)
        os.symlink(os.path.join(kit, ours), os.path.join(d, name))
        print(f'{key}: the kit\'s {ours}')
PY
keys=$(python3 -c "import tomllib,sys;print(tomllib.load(open(sys.argv[1],'rb'))['keys'])" "$d/distribution.toml")
if [ -n "${DISTRIBUTION_KEYS:-}" ]; then
  rm -rf "$d/$keys"; mkdir -m 700 "$d/$keys"
  printf '%s' "$DISTRIBUTION_KEYS" | base64 -d | tar -xzf - -C "$d/$keys"
  echo "keys: from DISTRIBUTION_KEYS"
fi
[ -f "$d/$keys/channel.key" ] || { echo "no keys: make them once with $kit/make-keys.sh" >&2; exit 1; }
# Every identity is made with the keys, never during a build: a build's
# drawer is temporary, and an identity made in it would be lost.
python3 - "$d/distribution.toml" "$d/$keys" <<'PY'
import json, os, sys, tomllib
c = tomllib.load(open(sys.argv[1], 'rb'))
ids = json.load(open(os.path.join(sys.argv[2], 'identities.json')))
if 'repository' in c and ('repository' not in ids or not os.path.exists(os.path.join(sys.argv[2], 'repository.key'))):
    sys.exit("your keys have no repository key; make them with this kit's make-keys.sh")
PY
if [ -n "$previous" ]; then
  for part in channel repository; do
    name=$(python3 -c "import tomllib,sys;c=tomllib.load(open(sys.argv[1],'rb'));print(c['channel'] if sys.argv[2]=='channel' else c.get('repository',{}).get('directory',''))" "$d/distribution.toml" $part)
    if [ -n "$name" ] && [ -d "$previous/$part" ]; then rm -rf "$d/$name"; cp -R "$previous/$part" "$d/$name"; echo "$part: continued from $previous/$part"; fi
  done
fi

version=$(python3 -c "import tomllib,sys;print(tomllib.load(open(sys.argv[1],'rb'))['version'])" "$d/distribution.toml")
iso="$work/$(python3 -c "import tomllib,sys,re;c=tomllib.load(open(sys.argv[1],'rb'));print(re.sub(r'[^A-Za-z0-9._-]+','-',c['name']).strip('-').lower())" "$d/distribution.toml")-$version.iso"
server=$(python3 -c "import tomllib,sys;c=tomllib.load(open(sys.argv[1],'rb'));print('yes' if c.get('repository') or c.get('system_source') else '')" "$d/distribution.toml")
[ -n "$publish" ] || [ -n "$test_build" ] || [ -z "$server" ] || {
  echo "distribution.toml names an address of yours: give --publish COMMAND (or --test-build to try without publishing)" >&2; exit 2; }
repodir=$(python3 -c "import tomllib,sys;print(tomllib.load(open(sys.argv[1],'rb')).get('repository',{}).get('directory',''))" "$d/distribution.toml")
if [ -n "$repodir" ]; then
  python3 "$kit/scripts/make-distribution.py" "$d/distribution.toml" "$iso" --repository-only $([ -n "$publish" ] || echo --local-repository)
fi
if [ -n "$publish" ]; then
  if [ -n "$repodir" ]; then publish_part repository "$d/$repodir"; fi
  python3 "$kit/scripts/make-distribution.py" "$d/distribution.toml" "$iso" --retire-old-releases | tee "$work/make.log"
else
  python3 "$kit/scripts/make-distribution.py" "$d/distribution.toml" "$iso" $([ -z "$test_build" ] || echo --local-repository) --retire-old-releases | tee "$work/make.log"
fi

# The results, and nothing private: the keys stay in $work.
mkdir -p "$out"
cp "$iso" "$iso.contents.json" "$out/"
cp "$work/make.log" "$out/build.log"
# The trust policy the installed system holds (public keys only), taken
# from the ISO's SYS:S/SystemPolicy: an update must name exactly this file.
xorriso -osirrox on -indev "$iso" -extract /S/SystemPolicy "$out/system-policy.json" >/dev/null 2>&1
chmod u+w "$out/system-policy.json"
# The one of the applications (SYS:Packages).
xorriso -osirrox on -indev "$iso" -extract /S/ApplicationsPolicy "$out/applications-policy.json" >/dev/null 2>&1 &&
  chmod u+w "$out/applications-policy.json"
python3 - "$d/distribution.toml" "$d" "$out" <<'PY'
import json, shutil, sys, tomllib, os
cfg, d, out = sys.argv[1:]
c = tomllib.load(open(cfg, 'rb'))
for name, part in ((c['channel'], 'channel'), (c.get('repository', {}).get('directory'), 'repository')):
    if name and os.path.isdir(os.path.join(d, name)):
        shutil.rmtree(os.path.join(out, part), ignore_errors=True)
        shutil.copytree(os.path.join(d, name), os.path.join(out, part))
PY
python3 - "$out" "$kit" "$work/make.log" <<'PY'
import hashlib, json, os, sys
out, kit, log = sys.argv[1:]
kitinfo = json.load(open(os.path.join(kit, 'KIT.json')))
last = open(log).read().strip().splitlines()[-1]
result = json.loads(last)
result['channel'] = 'channel'   # the build's temporary drawer means nothing here
json.dump({'kit': kitinfo, 'result': result}, open(os.path.join(out, 'BUILD.json'), 'w'), indent=1, sort_keys=True)
PY
# No private key in what is published.
no_keys "$out"
python3 - "$out" <<'PY'
import hashlib, os, sys
out = sys.argv[1]
names = sorted(os.path.relpath(os.path.join(r, n), out) for r, _, fs in os.walk(out) for n in fs if n != 'SHA256SUMS')
with open(os.path.join(out, 'SHA256SUMS'), 'w') as f:
    for n in names:
        with open(os.path.join(out, n), 'rb') as g:
            f.write(f"{hashlib.file_digest(g, 'sha256').hexdigest()}  {n}\n")
PY
if [ -n "$publish" ]; then publish_part channel "$out/channel"; fi
echo "done: $out"
