#!/usr/bin/env python3
"""Makes a reference snapshot: one tested nightly, chosen for a quarter
and kept for at least twelve months, under a readable name (2026.12).

    promote-reference.py --name 2026.12 --target pc-x86_64 \
        --snapshot snapshot-20261213-ac8f8469 --out DIR [--index FILE]

Nothing is built again. The nightly's own files (ISO or SD card image,
SDK, sources, file list, manifest, checksums) are downloaded from its
release, checked against its SHA256SUMS and written to
DIR/reference-NAME-TARGET/ with reference.json beside them: the name, the
target, the nightly it is, the full AROS commit, the SHA-256 of every
file and the nightly's test results. The release made from that drawer
keeps the files however long the nightly is kept.

The index of reference snapshots (references/index.json; --index names
the copy to extend, DIR/index.json is written) lists every reference
snapshot and, per target, its release, nightly, commit and ISO. A name
and target that are in the index already are refused: a reference
snapshot does not change once it is published.

Targets are independent: pc-x86_64, raspi-aarch64 and raspi-aarch64-smp
may each name a different nightly under one name, or be left out.

Publishing the drawer as a GitHub release and committing the new index
is a separate step (.github/workflows/reference.yml, publish = true).
A reference snapshot promises the files and the tests of that nightly,
not ABI compatibility of later nightlies.
"""
import argparse, hashlib, json, os, re, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

RELEASES = os.environ.get('AROS_SNAPSHOTS_RELEASES',
                          'https://github.com/tomaszstaniak/aros-snapshots/releases/download')
API = os.environ.get('AROS_SNAPSHOTS_API', 'https://api.github.com/repos/tomaszstaniak/aros-snapshots')
TARGETS = ('pc-x86_64', 'raspi-aarch64', 'raspi-aarch64-smp')
FORMAT = 'aros-reference-snapshots-1'


def fetch(url, tries=4):
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'aros-snapshots-reference'})
            if url.startswith('https://api.github.com') and os.environ.get('GH_TOKEN'):
                req.add_header('Authorization', f"Bearer {os.environ['GH_TOKEN']}")
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            passing = not isinstance(e, urllib.error.HTTPError) or e.code >= 500
            if not passing or attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def nightly_parts(target, snapshot):
    """The nightly's release tag, date and short commit, and the prefix of
    this target's files in it."""
    m = re.fullmatch(r'(raspi-)?snapshot-([0-9]{8})-([0-9a-f]{8})', snapshot)
    if not m:
        sys.exit(f'{snapshot}: not a nightly (snapshot-YYYYMMDD-abcdef12 or raspi-snapshot-...)')
    if bool(m.group(1)) != target.startswith('raspi'):
        sys.exit(f'{snapshot} is not a nightly of {target}')
    date, short = m.group(2), m.group(3)
    return snapshot, date, short, f'aros-{target}-{date}-{short}'


def check_index(index, name, target):
    if index.get('format') != FORMAT:
        sys.exit(f'the index is not {FORMAT}')
    for ref in index.get('references', []):
        if ref.get('name') == name and target in ref.get('targets', {}):
            sys.exit(f'reference snapshot {name} for {target} exists already; it does not change')


def add_to_index(index, name, target, entry):
    refs = index.setdefault('references', [])
    ref = next((r for r in refs if r.get('name') == name), None)
    if not ref:
        ref = {'name': name, 'targets': {}}
        refs.append(ref)
        refs.sort(key=lambda r: r['name'])
    ref['targets'][target] = entry
    return index


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--name', required=True, help='YYYY.MM')
    ap.add_argument('--target', required=True, choices=TARGETS)
    ap.add_argument('--snapshot', required=True, help="the nightly's release tag")
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--index', type=Path, help='the index to extend (default: an empty one)')
    a = ap.parse_args()

    if not re.fullmatch(r'20[0-9]{2}\.(0[1-9]|1[0-2])', a.name):
        sys.exit(f'{a.name}: a reference snapshot is named YYYY.MM')
    index = json.loads(a.index.read_text()) if a.index else {'format': FORMAT, 'references': []}
    check_index(index, a.name, a.target)
    tag, date, short, prefix = nightly_parts(a.target, a.snapshot)
    release = f'reference-{a.name}-{a.target}'
    drawer = a.out / release
    drawer.mkdir(parents=True, exist_ok=True)

    # The nightly's checksums name its files; this target's and the sources.
    sums_names = ['SHA256SUMS'] if a.target == 'pc-x86_64' else \
        [f'{prefix}-SHA256SUMS', f'aros-{date}-{short}-sources-SHA256SUMS']
    want = {}
    for s in sums_names:
        text = fetch(f'{RELEASES}/{tag}/{s}').decode()
        (drawer / s).write_text(text)
        for line in text.splitlines():
            digest, name = line.split(None, 1)
            name = name.lstrip('*').strip()
            if name.startswith(prefix + '-') or name.startswith(prefix + '.') or \
                    name.startswith(f'aros-{date}-{short}-sources'):
                want[name] = digest
    if not any(n.startswith(prefix) for n in want):
        sys.exit(f'{tag} has no files of {a.target}')
    for name, digest in sorted(want.items()):
        dest = drawer / name
        if not dest.exists() or sha256(dest) != digest:
            print(f'downloading {name}', flush=True)
            subprocess.run(['curl', '-fsSL', '--retry', '3', '-o', str(dest), f'{RELEASES}/{tag}/{name}'], check=True)
        if sha256(dest) != digest:
            sys.exit(f'{name}: SHA-256 does not match the SHA256SUMS of {tag}')
    files = {n: want[n] for n in sorted(want)}
    files.update({s: sha256(drawer / s) for s in sums_names})

    manifest = json.loads((drawer / f'{prefix}-manifest.json').read_text())
    commit, commit_date = manifest['sources']['commit'], manifest['sources'].get('commit_date')

    # The tests the nightly passed: the release's own text (its table of
    # checks and the link to the run), kept with the files.
    try:
        info = json.loads(fetch(f'{API}/releases/tags/{tag}'))
        body = info.get('body') or ''
        run = re.search(r'/actions/runs/([0-9]+)', body)
    except (urllib.error.URLError, ValueError):
        body, run = '', None
    (drawer / 'tests.md').write_text(f'# Tests of {tag}\n\nAs its release records them.\n\n{body}\n')
    files['tests.md'] = sha256(drawer / 'tests.md')

    image = next((n for n in files if n.endswith('.iso') or n.endswith('-sdcard.img.xz')), None)
    record = {'format': 'aros-reference-snapshot-1', 'name': a.name, 'target': a.target,
              'release': release, 'snapshot': tag, 'commit': commit, 'commit_date': commit_date,
              'image': image, 'test_run': run.group(1) if run else None,
              'files': files,
              'promise': 'these files and the tests they passed, for at least 12 months; '
                         'no ABI compatibility with later nightlies'}
    (drawer / 'reference.json').write_text(json.dumps(record, indent=1, sort_keys=True) + '\n')
    entry = {'release': release, 'snapshot': tag, 'commit': commit,
             'iso' if a.target == 'pc-x86_64' else 'image': image,
             'reference_json_sha256': sha256(drawer / 'reference.json')}
    add_to_index(index, a.name, a.target, entry)
    (a.out / 'index.json').write_text(json.dumps(index, indent=1, sort_keys=True) + '\n')
    print(json.dumps({'release': release, 'drawer': str(drawer), 'snapshot': tag, 'commit': commit,
                      'files': len(files)}))


if __name__ == '__main__':
    main()
