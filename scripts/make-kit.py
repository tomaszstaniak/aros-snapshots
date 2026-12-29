#!/usr/bin/env python3
"""Makes the AROS distribution kit: what a distribution's maintainer needs
to build one without building AROS, apkg or PkgManager.

    make-kit.py --version V --apkg-source DIR --aros-bin DIR --out DIR

--apkg-source  the apkg engine: engine/ of a tomaszstaniak/arospkg checkout
               (its committed files go in, at HEAD)
--aros-bin     the AROS x86_64 ABIv1 builds of apkg and PkgManager
               (tools/build-pkgmanager-mainline.sh of that checkout)

Writes OUT/aros-distribution-kit-V/ and OUT/aros-distribution-kit-V.tar.gz
with its .sha256. kit/README.md describes the kit.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCRIPTS = ['make-distribution.py', 'file_names.py', 'iso_remove.py', 'system_parts.py', 'channel_parts.py', 'updates.py', 'make-system-channel.py', 'make-channel-keys.sh', 'compare-distributions.py']
RELEASES = 'https://github.com/tomaszstaniak/aros-snapshots/releases/download'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def anyone(member):
    """The archive does not name the account that made it."""
    member.uid = member.gid = 0
    member.uname = member.gname = ''
    return member


def git(*args, cwd):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', required=True)
    ap.add_argument('--apkg-source', type=Path, required=True)
    ap.add_argument('--apkg-repo', default='', help='the repository the engine is from (recorded in KIT.json)')
    ap.add_argument('--aros-bin', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    name = f'aros-distribution-kit-{a.version}'
    kit = a.out / name
    if kit.exists():
        sys.exit(f'{kit} exists; a kit version is made once')
    kit.mkdir(parents=True)

    # The engine as committed (engine/ of arospkg), without git history.
    src = a.apkg_source.resolve()
    if git('status', '--porcelain', '--untracked-files=no', '.', cwd=src):
        sys.exit(f'{src} has uncommitted changes; the kit takes a commit')
    commit = git('rev-parse', 'HEAD', cwd=src)
    prefix = git('rev-parse', '--show-prefix', cwd=src)
    repo = git('config', '--get', 'remote.origin.url', cwd=src) if subprocess.run(
        ['git', 'config', '--get', 'remote.origin.url'], cwd=src, capture_output=True).returncode == 0 else ''
    repo = a.apkg_repo or repo or 'https://github.com/tomaszstaniak/arospkg'
    top = git('rev-parse', '--show-toplevel', cwd=src)
    archive = subprocess.run(['git', 'archive', '--format=tar', f'HEAD:{prefix}' if prefix else 'HEAD'],
                             cwd=top, check=True, capture_output=True).stdout
    (kit / 'apkg').mkdir()
    subprocess.run(['tar', '-xf', '-', '-C', str(kit / 'apkg')], input=archive, check=True)
    # Only what builds the host apkg and the AROS programs: no test trees
    # and no web portal.
    for drop in ('tests', 'components/arospkg/tests', 'portal'):
        shutil.rmtree(kit / 'apkg' / drop, ignore_errors=True)
    release = re.search(r'#define APKG_RELEASE "([^"]+)"', (kit / 'apkg/include/apkg_release.h').read_text())
    if not release:
        sys.exit(f'{src}: include/apkg_release.h names no APKG_RELEASE; this is not the apkg engine of arospkg')

    (kit / 'bin').mkdir()
    for n in ('apkg', 'PkgManager'):
        shutil.copy2(a.aros_bin / n, kit / 'bin' / n)
        if any(p in (kit / 'bin' / n).read_bytes() for p in (b'/home/', b'/Users/', b'/private/', b'/Volumes/')):
            sys.exit(f'{n} names a directory of the machine it was built on; build it with debug information stripped')

    (kit / 'scripts').mkdir()
    for n in SCRIPTS:
        shutil.copy2(HERE / n, kit / 'scripts' / n)
    for n in ('README.md', 'MOVING-FROM-1.0.0.md', 'build-distribution.sh', 'make-keys.sh'):
        shutil.copy2(REPO / 'kit' / n, kit / n)
    # The README names the kit's version in its title.
    readme = (kit / 'README.md').read_text()
    (kit / 'README.md').write_text(readme.replace('# AROS Distribution Kit\n', f'# AROS Distribution Kit {a.version}\n', 1)
                                    .replace('@KIT_VERSION@', a.version))
    shutil.copytree(REPO / 'examples/distribution', kit / 'example',
                    ignore=shutil.ignore_patterns('keys', 'channel', 'repository', 'bin', 'apkg', 'apkg-fusion', '*.iso', '*-work'))
    url = f'{RELEASES}/kit-{a.version}/{name}.tar.gz'
    (kit / 'build-distribution.yml').write_text(
        (REPO / 'kit/build-distribution.yml').read_text().replace('@KIT_VERSION@', a.version).replace('@KIT_URL@', url))

    # Nothing in the kit names the home or temporary directories of the
    # machine it is made on (generic examples such as /Users/you may stay).
    marks = {os.path.expanduser('~').encode(), b'/home/runner', b'/private/var/folders'}
    for p in kit.rglob('*'):
        if p.is_file() and any(m in p.read_bytes() for m in marks):
            sys.exit(f'{p.relative_to(kit)} names a directory of the machine the kit is made on')
    info = {'kit': a.version, 'apkg_release': release.group(1), 'apkg_commit': commit, 'apkg_repo': repo,
            'aros_snapshots': git('rev-parse', 'HEAD', cwd=REPO),
            'target': 'x86_64-aros-v1-native',
            'aros': {n: sha256(kit / 'bin' / n) for n in ('apkg', 'PkgManager')}}
    (kit / 'KIT.json').write_text(json.dumps(info, indent=1, sort_keys=True) + '\n')
    names = sorted(str(p.relative_to(kit)) for p in kit.rglob('*') if p.is_file())
    (kit / 'SHA256SUMS').write_text(''.join(f'{sha256(kit / n)}  {n}\n' for n in names))

    tgz = a.out / f'{name}.tar.gz'
    with tarfile.open(tgz, 'w:gz') as t:
        t.add(kit, arcname=name, filter=anyone)
    (a.out / f'{name}.tar.gz.sha256').write_text(f'{sha256(tgz)}  {tgz.name}\n')
    print(json.dumps(info))


if __name__ == '__main__':
    main()
