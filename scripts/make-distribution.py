#!/usr/bin/env python3
"""Builds a distribution's boot ISO from a snapshot: the snapshot's system,
your files on top, the system registered with apkg under your keys, your
software repositories and the packages you chose installed into the tree,
and the same boot setup as the snapshot's ISO.

    make-distribution.py distribution.toml OUTPUT.iso [--work DIR]

The configuration (all paths relative to the configuration file):

    name = "Example AROS"          # ISO volume name
    version = "2026.12.1"          # your version of the system package aros-base
    snapshot = "snapshot-20261213-ac8f8469"   # a release of aros-snapshots
    # iso = "aros-pc-x86_64-20261213-ac8f8469.iso"   # or a local ISO instead
    keys = "keys"                  # your keys, from scripts/make-channel-keys.sh
    channel = "channel"            # your system channel, written here; publish it
    overlay = "overlay"            # optional: files copied over the system
    trust = ["more-policy.json"]   # optional: other publishers your systems trust
    apkg = "apkg-fusion"           # apkg source tree (built here with make)
    apkg_aros = "apkg"             # optional: the AROS apkg to ship as C:apkg
    pkgmanager_aros = "PkgManager" # optional: the AROS PkgManager, as Utilities/PkgManager

    [[sources]]                    # software repositories, in priority order
    name = "AROS Packages"
    endpoint = "https://..."
    channel = "0123456789abcdef0123456789abcdef"
    enabled = true

    [packages]
    install = ["limpet"]           # installed from the sources into the system

What it does, in order:

1. Takes the snapshot's ISO (downloaded once and checked against the
   release's SHA256SUMS) and unpacks its files.
2. Copies the overlay over them: branding, settings, your own files.
3. Packs the result as two system packages signed with your keys and puts
   them into your channel: `aros-base`, every system file except apkg, and
   `apkg`, the package manager on its own, so it can be updated without a
   new system.
4. Registers both in the tree (apkg takes over the files that are there),
   under a trust policy of your keys plus the `trust` files.
5. Adds the repositories and installs the packages, all through apkg, into
   the applications root SYS:Packages of the tree, never the running system.
6. Writes the ISO with the snapshot's boot records (BIOS and UEFI).

Needs Python 3.11 or later, xorriso, a C compiler and make for the host
apkg, and curl when the ISO is downloaded.
"""
import argparse, hashlib, json, os, shutil, stat, subprocess, sys, tomllib, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASES = 'https://github.com/tomaszstaniak/aros-snapshots/releases/download'
TARGET = 'x86_64-aros-v1-native'
PLATFORM = 'pc-x86_64'
# Files apkg itself consists of; they form the package `apkg`.
APKG_FILES = ['C/apkg', 'Utilities/PkgManager', 'Utilities/PkgManager.info']
# InstallAROS copies a fixed list of drawers (C, Libs, Prefs, ...): the
# registry of apkg (.apkg) and the package drawers (Packages) stay behind.
# This script, run from the boot ISO right after InstallAROS, takes them over.
FINISH_SCRIPT = """; Finishes an installation made with InstallAROS from this boot ISO:
; copies the registry of apkg and the installed packages to the new system
; and checks it. Run it after InstallAROS, before restarting:
;
;   Execute S:apkg-finish-install DH0:
.KEY target/A
.BRA {
.KET }
FailAt 21
If NOT EXISTS {target}C/apkg
  Echo "{target} holds no installed system."
  Quit 20
EndIf
If NOT EXISTS {target}.apkg
  MakeDir {target}.apkg
EndIf
Copy SYS:.apkg {target}.apkg ALL CLONE QUIET
If EXISTS SYS:Packages
  If NOT EXISTS {target}Packages
    MakeDir {target}Packages
  EndIf
  Copy SYS:Packages {target}Packages ALL CLONE QUIET
EndIf
C:apkg verify {target} aros-base
"""
# Files of the ISO medium, not of a system.
MEDIUM_FILES = ['boot.catalog', 'efi.img', '.backdrop', 'disk.info', 'mach_kernel',
                'boot/grub/i386-pc/eltorito.img',   # patched when the ISO is written
                'Developer.info', 'Prefs/Env-Archive/SYS/Packages/Developer']  # only with the SDK
MEDIUM_DRAWERS = ['Developer', 'efi', '.disk']


def say(text):
    print(f'== {text}', flush=True)


def run(*cmd, quiet=False):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f'{Path(str(cmd[0])).name} {cmd[1] if len(cmd) > 1 else ""} failed '
                 f'(exit {done.returncode}):\n{done.stdout}{done.stderr}')
    if not quiet and done.stdout.strip():
        print(done.stdout.strip())
    return done.stdout


def fetch_iso(tag, cache):
    parts = tag.split('-')
    if len(parts) != 3 or parts[0] != 'snapshot':
        sys.exit(f'snapshot must look like snapshot-YYYYMMDD-abcdef12, not {tag}')
    name = f'aros-pc-x86_64-{parts[1]}-{parts[2]}.iso'
    cache.mkdir(parents=True, exist_ok=True)
    iso = cache / name
    sums = cache / f'{tag}-SHA256SUMS'
    if not sums.exists():
        urllib.request.urlretrieve(f'{RELEASES}/{tag}/SHA256SUMS', sums)
    want = next((l.split()[0] for l in sums.read_text().splitlines() if l.endswith(name)), None)
    if not want:
        sys.exit(f'{name} is not listed in the SHA256SUMS of {tag}')
    if not iso.exists() or sha256(iso) != want:
        say(f'downloading {name}')
        run('curl', '-fL', '--retry', '3', '-o', iso, f'{RELEASES}/{tag}/{name}')
        if sha256(iso) != want:
            sys.exit(f'{name}: SHA-256 does not match the release')
    return iso


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def make_writable(top):
    for root, dirs, files in os.walk(top):
        for n in dirs + files:
            p = os.path.join(root, n)
            if not os.path.islink(p):
                os.chmod(p, os.stat(p).st_mode | stat.S_IWUSR | (stat.S_IXUSR if n in dirs else 0))


def inventory(top):
    """Every file under top by relative name, with its size and SHA-256."""
    found = {}
    for root, _, files in os.walk(top):
        for n in files:
            f = Path(root) / n
            if not f.is_symlink():
                found[str(f.relative_to(top))] = sha256(f)
    return found


def merge_policy(base, extra_files):
    policy = json.loads(base.read_text())
    for f in extra_files:
        more = json.loads(Path(f).read_text())['body']
        for kind in ('authorities', 'channels'):
            have = {e['id'] for e in policy['body'][kind]}
            policy['body'][kind] += [e for e in more.get(kind, []) if e['id'] not in have]
    for kind in ('authorities', 'channels'):     # the engine takes them in id order
        policy['body'][kind].sort(key=lambda e: e['id'])
    return json.dumps(policy, sort_keys=True, separators=(',', ':'))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('config', type=Path)
    ap.add_argument('output', type=Path)
    ap.add_argument('--work', type=Path, help='working drawer (default: beside the output)')
    a = ap.parse_args()
    base = a.config.resolve().parent
    c = tomllib.loads(a.config.read_text())
    path = lambda key: (base / c[key]).resolve() if key in c else None
    work = (a.work or a.output.resolve().parent / f'{a.output.stem}-work').resolve()
    out = a.output.resolve()
    keys, channel, apkg_src = path('keys'), path('channel'), path('apkg')
    for key in ('name', 'version', 'keys', 'channel', 'apkg'):
        if key not in c:
            sys.exit(f'{a.config}: "{key}" is missing')
    if not (keys / 'identities.json').exists():
        sys.exit(f'{keys}: no keys; make them with scripts/make-channel-keys.sh <apkg> {keys} {PLATFORM}')
    ids = json.loads((keys / 'identities.json').read_text())
    channel_id = ids.get('channels', {}).get(PLATFORM)
    if not channel_id:
        sys.exit(f'{keys}/identities.json has no channel for {PLATFORM}')

    iso = path('iso') if 'iso' in c else fetch_iso(c['snapshot'], work / 'cache')
    say(f'unpacking {iso.name}')
    tree = work / 'tree'
    if tree.exists():
        make_writable(tree)
        shutil.rmtree(tree)
    tree.mkdir(parents=True)
    run('xorriso', '-osirrox', 'on:auto_chmod_on', '-indev', iso, '-extract', '/', tree, quiet=True)
    make_writable(tree)
    pristine = inventory(tree)

    for key, dest in (('apkg_aros', 'C/apkg'), ('pkgmanager_aros', 'Utilities/PkgManager')):
        if key in c:
            say(f'putting {c[key]} in as {dest}')
            shutil.copyfile(path(key), tree / dest)
            os.chmod(tree / dest, 0o755)

    if 'overlay' in c:
        say('copying the overlay')
        shutil.copytree(path('overlay'), tree, dirs_exist_ok=True)

    (tree / 'S/apkg-finish-install').write_text(FINISH_SCRIPT)

    say('building the host apkg')
    run('make', '-s', '-C', apkg_src, 'build/apkg', quiet=True)
    apkg = apkg_src / 'build/apkg'

    say('packing aros-base and apkg into your channel')
    present = [f for f in APKG_FILES if (tree / f).is_file()]
    common = [sys.executable, HERE / 'make-system-channel.py', '--tree', tree, '--version', c['version'],
              '--apkg-source', apkg_src, '--keys', keys, '--channel', channel, '--platform', PLATFORM]
    excluded = [x for f in MEDIUM_FILES + present for x in ('--exclude-file', f)]
    excluded += [x for d in MEDIUM_DRAWERS for x in ('--exclude', d)]
    base_pkg = json.loads(run(*common, *excluded, quiet=True))
    files = work / 'apkg-files.txt'
    files.write_text('\n'.join(present) + '\n')
    tool_pkg = json.loads(run(*common, '--name', 'apkg', '--files', files, quiet=True)) if present else None

    policy = work / 'policy.json'
    policy.write_text(merge_policy(keys / 'policy.json', [base / t for t in c.get('trust', [])]))
    say('registering the system in the tree')
    for pkg in [base_pkg] + ([tool_pkg] if tool_pkg else []):
        run(apkg, 'channel-update', tree, channel, channel_id, pkg['name'], '--policy', policy,
            '--target', TARGET, '--takeover', '--yes', quiet=True)
        print(f"{pkg['name']} {pkg['version']}: {pkg['files']} files registered")

    # Applications live in their own root, SYS:Packages, which PkgManager
    # and apkg use by default; the system root above holds only the system.
    apps = tree / 'Packages'
    if c.get('sources') or c.get('packages', {}).get('install'):
        apps.mkdir(exist_ok=True)
        if not (apps / '.apkg').exists():
            run(apkg, 'init', apps, TARGET, policy, '--yes', quiet=True)
    for s in c.get('sources', []):
        say(f"adding the repository {s['name']}")
        run(apkg, 'source-add', apps, s['name'], s['endpoint'], s['channel'], '--yes', quiet=True)
        if s.get('enabled', True) is False:
            run(apkg, 'source-disable', apps, s['name'], quiet=True)
    for name in c.get('packages', {}).get('install', []):
        say(f'installing {name}')
        run(apkg, 'source-install', apps, name, '--yes', quiet=True)
    if apps.exists():
        run(apkg, 'list', apps)
    # What apkg keeps beside a root while it works (history of this build,
    # fetched indexes) belongs to the build machine, not to the system.
    for side in tree.glob('Packages.apkg-*'):
        shutil.rmtree(side) if side.is_dir() else side.unlink()

    say('checking the registered system')
    run(apkg, 'verify', tree, 'aros-base', quiet=True)
    run(apkg, 'list', tree)

    say(f'writing {out.name}')
    # Only what changed goes into the new image; the boot images and the
    # rest of the medium stay as the snapshot has them.
    now = inventory(tree)
    changed = sorted(n for n, h in now.items() if pristine.get(n) != h)
    gone = sorted(n for n in pristine if n not in now)
    print(f'{len(changed)} files new or changed, {len(gone)} removed against the snapshot')
    # The boot setup of the snapshot's ISO (GRUB for BIOS and UEFI), written
    # anew around the tree: the snapshot's MBR area is taken from its image.
    (tree / 'boot.catalog').unlink(missing_ok=True)
    out.unlink(missing_ok=True)
    run('xorriso', '-as', 'mkisofs', '-o', out, '-V', c['name'][:32], '-R',
        '-p', 'THE AROS DEV TEAM (WWW.AROS.ORG)', '-sysid', 'AROS-X86_64-PC',
        '--grub2-mbr', f'--interval:local_fs:0s-15s:zero_mbrpt,zero_gpt,zero_apm:{iso}',
        '--protective-msdos-label', '-partition_cyl_align', 'off',
        '-efi-boot-part', '--efi-boot-image', '-c', 'boot.catalog',
        '-b', 'boot/grub/i386-pc/eltorito.img', '-no-emul-boot', '-boot-load-size', '4',
        '-boot-info-table', '--grub2-boot-info',
        '-eltorito-alt-boot', '-e', 'efi.img', '-no-emul-boot', tree, quiet=True)
    print(json.dumps({'iso': out.name, 'bytes': out.stat().st_size, 'sha256': sha256(out),
                      'aros-base': base_pkg['version'], 'channel': str(channel), 'channel_id': channel_id}))


if __name__ == '__main__':
    main()
