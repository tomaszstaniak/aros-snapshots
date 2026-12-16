#!/usr/bin/env python3
"""Makes the AROS distribution kit: what a distribution's maintainer needs
to build one without building AROS, apkg or PkgManager.

    make-kit.py --version V --apkg-source DIR --aros-bin DIR --out DIR

--apkg-source  an apkg-fusion checkout (its committed files go in, at HEAD)
--aros-bin     the AROS x86_64 ABIv1 builds of apkg and PkgManager
               (tools/build-pkgmanager-mainline.sh of that checkout)

Writes OUT/aros-distribution-kit-V/ and OUT/aros-distribution-kit-V.tar.gz
with its .sha256. kit/README.md describes the kit.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCRIPTS = ['make-distribution.py', 'make-system-channel.py', 'make-channel-keys.sh', 'compare-distributions.py']
RELEASES = 'https://github.com/tomaszstaniak/aros-snapshots/releases/download'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def git(*args, cwd):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', required=True)
    ap.add_argument('--apkg-source', type=Path, required=True)
    ap.add_argument('--aros-bin', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    name = f'aros-distribution-kit-{a.version}'
    kit = a.out / name
    if kit.exists():
        sys.exit(f'{kit} exists; a kit version is made once')
    kit.mkdir(parents=True)

    # apkg-fusion as committed, without its git history.
    src = a.apkg_source.resolve()
    if git('status', '--porcelain', '--untracked-files=no', cwd=src):
        sys.exit(f'{src} has uncommitted changes; the kit takes a commit')
    commit = git('rev-parse', 'HEAD', cwd=src)
    archive = subprocess.run(['git', 'archive', '--format=tar', 'HEAD'], cwd=src, check=True, capture_output=True).stdout
    (kit / 'apkg-fusion').mkdir()
    subprocess.run(['tar', '-xf', '-', '-C', str(kit / 'apkg-fusion')], input=archive, check=True)
    # Only what builds the host apkg and the AROS programs: no test trees
    # and no web portal.
    for drop in ('tests', 'components/arospkg/tests', 'portal'):
        shutil.rmtree(kit / 'apkg-fusion' / drop, ignore_errors=True)

    (kit / 'bin').mkdir()
    for n in ('apkg', 'PkgManager'):
        shutil.copy2(a.aros_bin / n, kit / 'bin' / n)
        if any(p in (kit / 'bin' / n).read_bytes() for p in (b'/home/', b'/Users/', b'/private/', b'/Volumes/')):
            sys.exit(f'{n} names a directory of the machine it was built on; build it with debug information stripped')

    (kit / 'scripts').mkdir()
    for n in SCRIPTS:
        shutil.copy2(HERE / n, kit / 'scripts' / n)
    for n in ('README.md', 'build-distribution.sh', 'make-keys.sh'):
        shutil.copy2(REPO / 'kit' / n, kit / n)
    shutil.copytree(REPO / 'examples/distribution', kit / 'example',
                    ignore=shutil.ignore_patterns('keys', 'channel', 'repository', 'bin', 'apkg-fusion', '*.iso', '*-work'))
    url = f'{RELEASES}/kit-{a.version}/{name}.tar.gz'
    (kit / 'build-distribution.yml').write_text(
        (REPO / 'kit/build-distribution.yml').read_text().replace('@KIT_VERSION@', a.version).replace('@KIT_URL@', url))

    # Nothing in the kit names the home or temporary directories of the
    # machine it is made on (generic examples such as /Users/you may stay).
    marks = {os.path.expanduser('~').encode(), b'/home/runner', b'/private/var/folders'}
    for p in kit.rglob('*'):
        if p.is_file() and any(m in p.read_bytes() for m in marks):
            sys.exit(f'{p.relative_to(kit)} names a directory of the machine the kit is made on')
    info = {'kit': a.version, 'apkg_fusion': commit,
            'aros_snapshots': git('rev-parse', 'HEAD', cwd=REPO),
            'target': 'x86_64-aros-v1-native',
            'aros': {n: sha256(kit / 'bin' / n) for n in ('apkg', 'PkgManager')}}
    (kit / 'KIT.json').write_text(json.dumps(info, indent=1, sort_keys=True) + '\n')
    names = sorted(str(p.relative_to(kit)) for p in kit.rglob('*') if p.is_file())
    (kit / 'SHA256SUMS').write_text(''.join(f'{sha256(kit / n)}  {n}\n' for n in names))

    tgz = a.out / f'{name}.tar.gz'
    with tarfile.open(tgz, 'w:gz') as t:
        t.add(kit, arcname=name)
    (a.out / f'{name}.tar.gz.sha256').write_text(f'{sha256(tgz)}  {tgz.name}\n')
    print(json.dumps(info))


if __name__ == '__main__':
    main()
