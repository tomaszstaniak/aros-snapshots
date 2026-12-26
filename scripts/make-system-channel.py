#!/usr/bin/env python3
"""Builds a signed apkg system package from a built AROS tree and publishes
it into a channel directory.

    make-system-channel.py --tree bin/pc-x86_64/AROS --version 20261127 \
        --apkg-source apkg-fusion --keys keys --channel channel

The package holds every file of the tree outside the excluded drawers
(by default Developer, which is too large for one package, and efi). Files
under Prefs/Env-Archive, GRUB's grub.cfg and the Raspberry Pi's config.txt
are marked as configuration, so an update keeps a changed copy.

How the disk starts belongs to the installer, not to the package: GRUB's
core.img is left out, because InstallAROS writes its own one and the boot
sector points at where it lies on the disk. A package copy put over it left
the disk stopping at "GRUB". The efi drawer only serves the boot CD. The keys drawer is created on first use and must stay the same for
later versions: it holds the author key, the channel key and their
identities. policy.json in the keys drawer is what a system has to trust to
accept the package.

An overlay's files in Packages are settings a distribution gives with an
application, or programs of its own. Whatever is not a program there is marked
as configuration too: a copy the user changed stays as it is, and one nobody
changed follows the distribution. Fonts/fontcache is never in the package: AROS
writes it again whenever the fonts it finds have changed.

A kept keys drawer may name one channel per platform in identities.json
("channels": {"pc-x86_64": id, ...}), all signed with the same channel key;
--platform picks one, and policy.json trusts them all.
"""
import argparse, json, os, secrets, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import file_names

# Written by AROS itself on every system that opens a font.
REGENERATED_FILES = {'Fonts/fontcache'}
INSTALLER_FILES = {'boot/grub/i386-pc/core.img'} | REGENERATED_FILES
CONFIGURATION_FILES = {'boot/grub/grub.cfg', 'config.txt'}


def is_program(path):
    with open(path, 'rb') as f:
        return f.read(4) == b'\x7fELF'


def is_configuration(name, tree):
    return (name.startswith('Prefs/Env-Archive/') or name in CONFIGURATION_FILES
            or name.startswith('Packages/') and not is_program(tree / name))


def run(*cmd):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"{cmd[0]} failed:\n{done.stdout}{done.stderr}")
    return done.stdout


def public_key(apkg, key):
    return json.loads(run(apkg, 'key-public', key))['public_key']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tree', required=True, type=Path)
    ap.add_argument('--files', type=Path, help='list of files to take, relative to the tree; default: all')
    ap.add_argument('--name', default='aros-base')
    ap.add_argument('--version', required=True)
    ap.add_argument('--revision', type=int, default=1)
    ap.add_argument('--arch', default='x86_64')
    ap.add_argument('--abi', default='v1')
    ap.add_argument('--exclude', action='append', default=None, help='top drawer to leave out')
    ap.add_argument('--exclude-file', action='append', default=[], help='file to leave out, relative to the tree')
    ap.add_argument('--apkg-source', required=True, type=Path, help='apkg source tree with build/apkg')
    ap.add_argument('--keys', required=True, type=Path)
    ap.add_argument('--channel', required=True, type=Path)
    ap.add_argument('--platform', help='the channel of this platform in identities.json')
    ap.add_argument('--summary', default='AROS system files')
    ap.add_argument('--depends', action='append', default=[],
                    help='a package this one needs, as "name >= version"; an update brings it along')
    a = ap.parse_args()
    exclude = set(a.exclude or ['Developer', 'efi'])
    apkg = a.apkg_source / 'build/apkg'

    a.keys.mkdir(parents=True, exist_ok=True)
    ids = a.keys / 'identities.json'
    if not ids.exists():
        run(apkg, 'keygen', a.keys / 'author.key')
        run(apkg, 'keygen', a.keys / 'channel.key')
        ids.write_text(json.dumps({'authority': secrets.token_hex(16), 'channel': secrets.token_hex(16)}))
    identity = json.loads(ids.read_text())
    if a.platform:
        identity['channel'] = identity['channels'][a.platform]
    channel_key = public_key(apkg, a.keys / 'channel.key')
    channel_ids = sorted(identity['channels'].values()) if 'channels' in identity else [identity['channel']]
    policy = {'body': {'authorities': [{'id': identity['authority'], 'permissions': ['system'],
                                        'keys': [{'algorithm': 'ed25519',
                                                  'public_key': public_key(apkg, a.keys / 'author.key')}]}],
                       'channels': [{'id': c, 'keys': [{'algorithm': 'ed25519', 'public_key': channel_key}]}
                                    for c in channel_ids]},
              'format': 'apkg-json-1', 'requires': [], 'schema': '1', 'type': 'policy'}
    (a.keys / 'policy.json').write_text(json.dumps(policy, sort_keys=True, separators=(',', ':')))

    if a.files:
        names = [os.fsdecode(l) for l in a.files.read_bytes().split(b'\n') if l]
    else:
        names = [str(p.relative_to(a.tree)) for p in a.tree.rglob('*') if p.is_file()]
    names = sorted((n for n in names if n.split('/')[0] not in exclude and n not in INSTALLER_FILES
                    and n not in a.exclude_file), key=os.fsencode)
    config = [n for n in names if is_configuration(n, a.tree)]

    with tempfile.TemporaryDirectory(dir=a.channel.parent if a.channel.parent.exists() else None) as work:
        work = Path(work)
        drawer = work / 'Sys'
        for n in names:
            (drawer / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(a.tree / n, drawer / n)
        # A path that is not UTF-8 is written as its bytes (apkg-build's form).
        listed = ', '.join(json.dumps(n, ensure_ascii=False) if file_names.is_utf8(n) else
                           '{ encoding = "hex", value = "%s" }' % os.fsencode(n).hex() for n in config)
        (work / 'Sys.arospkg.toml').write_text(
            f'id = "{a.name}"\nversion = "{a.version}"\nrevision = {a.revision}\n'
            f'summary = {json.dumps(a.summary)}\ncategory = "System"\nlicense = "APL"\nkind = "system"\n'
            f'arch = "{a.arch}"\nabi = "{a.abi}"\ndepends = {json.dumps(a.depends)}\n'
            f'depends_checked = true\nconfig = [{listed}]\n', encoding='utf-8')
        pkg = work / f'{a.name}-{a.version}-r{a.revision}.pkg'
        run(sys.executable, a.apkg_source / 'tools/apkg-build', drawer, '--output', pkg,
            '--sign', a.keys / 'author.key', '--authority', identity['authority'],
            '--runtime', 'native', '--engine', apkg)
        run(sys.executable, a.apkg_source / 'tools/apkg-channel', pkg, '--directory', a.channel,
            '--id', identity['channel'], '--sign', a.keys / 'channel.key', '--engine', apkg,
            *(['--file-names'] if file_names.others(names) else []))
        size = pkg.stat().st_size
    print(json.dumps({'name': a.name, 'version': a.version, 'revision': a.revision, 'files': len(names),
                      'configuration_files': len(config), 'archive_bytes': size,
                      'channel_id': identity['channel'], 'target': f'{a.arch}-aros-{a.abi}-native'}))


if __name__ == '__main__':
    main()
