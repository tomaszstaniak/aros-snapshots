#!/usr/bin/env python3
"""Makes a reference snapshot: one tested nightly, chosen for a quarter
and kept for at least twelve months, under a readable name (2026.12).

    promote-reference.py --name 2026.12 --target pc-x86_64 \
        --snapshot snapshot-20261213-ac8f8469 --out DIR [--index FILE]
        [--publish-to github|dir:PATH --readme FILE [--git-push]]
    promote-reference.py --rebuild-index --publish-to github|dir:PATH \
        --index FILE [--readme FILE] [--git-push]

Nothing is built again. The nightly's own files are downloaded from its
release, checked against its SHA256SUMS and written to
DIR/reference-NAME-TARGET/ with reference.json beside them: the name, the
target, the nightly it is, the full AROS commit, the SHA-256 of every
file and the tests the nightly passed (tests.md: its release text and the
jobs and steps of its build and test run, which must have succeeded,
with at least one test step).
A nightly is refused unless it has every file a reference keeps: the
image (ISO, or SD card image and system archive), the SDK, the sources,
the file list, the manifest and the checksums.

The index of reference snapshots (references/index.json) lists every
reference snapshot and, per target, its release, nightly, commit, image
and the SHA-256 of its reference.json; references/README.md shows the
same as a table written from the index. A name and target in the index
are refused, unless the entry is the very one this run makes (a run that
stopped after publishing the release is finished by running it again).

--publish-to publishes the drawer as a release and then adds the entry to
the index, in this order, each step resumable:
  - a new release is made as a draft, its files are uploaded (its
    reference.json last) and checked, then it is published;
  - a release that exists already must carry this reference.json, or none
    yet; files it lacks are uploaded, files it has are never replaced and
    must match;
  - the index and README are written; with --git-push they are committed
    and pushed, read again from the remote and the entry added once more
    when the push was refused because another run (another target) pushed
    first. Entries are only ever added.
--rebuild-index writes the index and README from the published reference
releases (after a partial failure, or to check them), each release's
files checked against its reference.json. Entries of the index without a
complete published release are reported and make it fail.

Targets are independent: pc-x86_64, raspi-aarch64 and raspi-aarch64-smp
may each name a different nightly under one name, or be left out. A
reference snapshot promises the files and the tests of that nightly, not
ABI compatibility of later nightlies.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

RELEASES = os.environ.get('AROS_SNAPSHOTS_RELEASES',
                          'https://github.com/tomaszstaniak/aros-snapshots/releases/download')
API = os.environ.get('AROS_SNAPSHOTS_API', 'https://api.github.com/repos/tomaszstaniak/aros-snapshots')
REPO_URL = 'https://github.com/tomaszstaniak/aros-snapshots'
TARGETS = ('pc-x86_64', 'raspi-aarch64', 'raspi-aarch64-smp')
TARGET_TITLES = {'pc-x86_64': 'PC x86_64', 'raspi-aarch64': 'Raspberry Pi', 'raspi-aarch64-smp': 'Raspberry Pi SMP'}
FORMAT = 'aros-reference-snapshots-1'
README_START = '<!-- index: written from index.json by scripts/promote-reference.py -->'
README_END = '<!-- /index -->'
# Tests only: stop on purpose at a step, to check that a second run finishes.
FAIL_AT = os.environ.get('REFERENCE_TEST_FAIL_AT', '')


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
            if not passing or attempt == tries - 1 or url.startswith('file:'):
                raise
            time.sleep(5 * (attempt + 1))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def stop_here(step):
    if FAIL_AT == step:
        sys.exit(f'stopped on purpose at {step} (REFERENCE_TEST_FAIL_AT)')


def dump(obj):
    return json.dumps(obj, indent=1, sort_keys=True) + '\n'


def nightly_parts(target, snapshot):
    """The nightly's release tag, date and short commit, and the prefix of
    this target's files in it."""
    # A revision of a nightly (same AROS commit, a newer build of the
    # snapshot's own part) ends in -rN; its files carry the same suffix.
    m = re.fullmatch(r'(raspi-)?snapshot-([0-9]{8})-([0-9a-f]{8})(-r(?:[2-9]|[1-9][0-9]+))?', snapshot)
    if not m:
        sys.exit(f'{snapshot}: not a nightly (snapshot-YYYYMMDD-abcdef12[-rN] or raspi-snapshot-...)')
    if bool(m.group(1)) != target.startswith('raspi'):
        sys.exit(f'{snapshot} is not a nightly of {target}')
    date, short = m.group(2), m.group(3) + (m.group(4) or '')
    return snapshot, date, short, f'aros-{target}-{date}-{short}'


def required_files(target, prefix, date, short):
    """What a reference keeps of a nightly, the image first; without any of
    these the nightly is refused."""
    sources = f'aros-{date}-{short}-sources.tar.xz'
    common = [f'{prefix}-sdk.tar.xz', f'{prefix}-files.sha256', f'{prefix}-manifest.json', sources]
    if target == 'pc-x86_64':
        return [f'{prefix}.iso', *common, 'SHA256SUMS']
    return [f'{prefix}-sdcard.img.xz', f'{prefix}-system.tar.xz', *common,
            f'{prefix}-SHA256SUMS', f'aros-{date}-{short}-sources-SHA256SUMS']


def add_to_index(index, name, target, entry):
    """Adds the entry. The same entry again changes nothing (False); another
    one for the name and target is refused."""
    if index.get('format') != FORMAT:
        sys.exit(f'the index is not {FORMAT}')
    refs = index.setdefault('references', [])
    ref = next((r for r in refs if r.get('name') == name), None)
    if ref and target in ref['targets']:
        if ref['targets'][target] != entry:
            sys.exit(f'reference snapshot {name} for {target} exists already; it does not change')
        return False
    if not ref:
        ref = {'name': name, 'targets': {}}
        refs.append(ref)
        refs.sort(key=lambda r: r['name'])
    ref['targets'][target] = entry
    return True


def index_entry(record, record_sha):
    return {'release': record['release'], 'snapshot': record['snapshot'], 'commit': record['commit'],
            'iso' if record['target'] == 'pc-x86_64' else 'image': record['image'],
            'reference_json_sha256': record_sha}


def render_readme(readme_text, index):
    """references/README.md with its table written from the index."""
    if README_START not in readme_text or README_END not in readme_text:
        sys.exit(f'the README has no {README_START} ... {README_END} section')
    rows = ['| Name | ' + ' | '.join(TARGET_TITLES[t] for t in TARGETS) + ' |',
            '|---|' + '---|' * len(TARGETS)]
    for ref in sorted(index.get('references', []), key=lambda r: r['name'], reverse=True):
        cells = []
        for t in TARGETS:
            e = ref['targets'].get(t)
            cells.append(f"[{e['snapshot']}]({REPO_URL}/releases/tag/{e['release']}), "
                         f"AROS {e['commit'][:8]}" if e else 'none')
        rows.append(f"| {ref['name']} | " + ' | '.join(cells) + ' |')
    if not index.get('references'):
        rows.append('| none yet |' + ' |' * len(TARGETS))
    head, rest = readme_text.split(README_START, 1)
    tail = rest.split(README_END, 1)[1]
    return head + README_START + '\n' + '\n'.join(rows) + '\n' + README_END + tail


# The test evidence of a nightly.

def run_evidence(target, run_id):
    """The jobs of the nightly's build and test run that concern this
    target, with their steps. Each must have succeeded (or been skipped)."""
    try:
        jobs = json.loads(fetch(f'{API}/actions/runs/{run_id}/jobs'))['jobs']
    except (urllib.error.URLError, ValueError, KeyError) as e:
        sys.exit(f'run {run_id}: its jobs could not be read ({e}); no test evidence')
    variant = 'smp' if target.endswith('-smp') else 'plain'
    mine = [j for j in jobs if not re.search(r'\((plain|smp)\)$', j['name']) or j['name'].endswith(f'({variant})')]
    bad = [j['name'] for j in mine if j.get('conclusion') not in ('success', 'skipped')]
    if bad or not any(j.get('conclusion') == 'success' for j in mine):
        sys.exit(f'run {run_id}: jobs of {target} did not succeed: {", ".join(bad) or "none ran"}')
    if not any(re.search(r'\btest', s['name'], re.I) and s.get('conclusion') == 'success'
               for j in mine for s in j.get('steps', [])):
        sys.exit(f'run {run_id}: no test step of {target} succeeded; no test evidence')
    lines = []
    for j in mine:
        lines.append(f"\n### Job {j['name']}: {j.get('conclusion')}\n\n| Step | Result |\n|---|---|")
        lines += [f"| {s['name']} | {s.get('conclusion')} |" for s in j.get('steps', [])]
    return '\n'.join(lines) + '\n'


def tests_text(target, tag, body):
    """tests.md: the nightly's release text and its run's jobs and steps.
    Refused with a failed check in the release, or without a run whose
    jobs for this target succeeded with a test step among them."""
    rows = re.findall(r'^\|\s*([^|\n]+?)\s*\|\s*(PASS|FAIL)\s*\|', body, re.M)
    run = re.search(r'/actions/runs/([0-9]+)', body)
    failed = [n for n, r in rows if r == 'FAIL']
    if failed:
        sys.exit(f'{tag}: its release records failed checks: {", ".join(failed)}')
    if not run:
        sys.exit(f'{tag}: its release names no build and test run; no test evidence')
    text = (f'# Tests of {tag} ({target})\n\nAs its release records them.\n\n{body.strip()}\n\n'
            f'## The build and test run {run.group(1)}\n{run_evidence(target, run.group(1))}')
    return text, run.group(1)


def prepare(name, target, snapshot, out):
    """Downloads and checks the nightly's files into DIR/reference-NAME-TARGET
    and writes reference.json. Returns the record and its SHA-256."""
    tag, date, short, prefix = nightly_parts(target, snapshot)
    release = f'reference-{name}-{target}'
    drawer = out / release
    drawer.mkdir(parents=True, exist_ok=True)
    required = required_files(target, prefix, date, short)

    # The nightly's checksums name its files; this target's and the sources.
    sums_names = [n for n in required if n.endswith('SHA256SUMS')]
    want = {}
    for s in sums_names:
        try:
            text = fetch(f'{RELEASES}/{tag}/{s}').decode()
        except urllib.error.URLError:
            sys.exit(f'{tag} has no {s}: not a complete nightly')
        (drawer / s).write_text(text)
        for line in text.splitlines():
            digest, fname = line.split(None, 1)
            fname = fname.lstrip('*').strip()
            if fname.startswith(prefix + '-') or fname.startswith(prefix + '.') or \
                    fname.startswith(f'aros-{date}-{short}-sources'):
                want[fname] = digest
    missing = [n for n in required if n not in want and n not in sums_names]
    if missing:
        sys.exit(f'{tag} lacks what a reference keeps: {", ".join(missing)}')
    for fname, digest in sorted(want.items()):
        dest = drawer / fname
        if not dest.exists() or sha256(dest) != digest:
            print(f'downloading {fname}', flush=True)
            subprocess.run(['curl', '-fsSL', '--retry', '3', '-o', str(dest), f'{RELEASES}/{tag}/{fname}'], check=True)
        if sha256(dest) != digest:
            sys.exit(f'{fname}: SHA-256 does not match the SHA256SUMS of {tag}')
        if dest.stat().st_size == 0:
            sys.exit(f'{fname} of {tag} is empty: not a complete nightly')
    files = {n: want[n] for n in sorted(want)}
    files.update({s: sha256(drawer / s) for s in sums_names})

    manifest = json.loads((drawer / f'{prefix}-manifest.json').read_text())
    commit, commit_date = manifest['sources']['commit'], manifest['sources'].get('commit_date')
    if not re.fullmatch(r'[0-9a-f]{40}', commit or '') or not commit.startswith(short[:8]):
        sys.exit(f'{prefix}-manifest.json names commit {commit}, not the full commit of {short[:8]}')

    try:
        body = json.loads(fetch(f'{API}/releases/tags/{tag}')).get('body') or ''
    except (urllib.error.URLError, ValueError) as e:
        sys.exit(f'{tag}: its release text could not be read ({e}); no test evidence')
    text, run = tests_text(target, tag, body)
    (drawer / 'tests.md').write_text(text)
    files['tests.md'] = sha256(drawer / 'tests.md')

    record = {'format': 'aros-reference-snapshot-1', 'name': name, 'target': target,
              'release': release, 'snapshot': tag, 'commit': commit, 'commit_date': commit_date,
              'image': required[0], 'test_run': run,
              'files': files,
              'promise': 'these files and the tests they passed, for at least 12 months; '
                         'no ABI compatibility with later nightlies'}
    (drawer / 'reference.json').write_text(dump(record))
    return record, sha256(drawer / 'reference.json')


# Where releases are published: GitHub (gh), or a drawer for tests.

class DirStore:
    """PATH/RELEASE/ holds the files, PATH/RELEASE/.release.json its state."""
    def __init__(self, path):
        self.path = Path(path)

    def names(self):
        if not self.path.exists():
            return []
        return sorted(p.name for p in self.path.iterdir() if (p / '.release.json').exists())

    def get(self, name):
        d = self.path / name
        if not (d / '.release.json').exists():
            return None
        state = json.loads((d / '.release.json').read_text())
        return {'draft': state['draft'], 'assets': {p.name: sha256(p) for p in d.iterdir() if p.name != '.release.json'}}

    def read(self, name, asset):
        return (self.path / name / asset).read_bytes()

    def create(self, name, title, notes):
        d = self.path / name
        d.mkdir(parents=True)
        (d / '.release.json').write_text(json.dumps({'draft': True, 'title': title, 'notes': notes}))

    def upload(self, name, path):
        dest = self.path / name / path.name
        if dest.exists():
            sys.exit(f'{name} has {path.name} already; it is not replaced')
        shutil.copyfile(path, dest)

    def publish(self, name):
        p = self.path / name / '.release.json'
        state = json.loads(p.read_text())
        state['draft'] = False
        p.write_text(json.dumps(state))


class GitHubStore:
    def __init__(self, repo=None):
        self.repo = ['-R', repo] if repo else []

    def gh(self, *args, ok=True):
        done = subprocess.run(['gh', *args, *self.repo], capture_output=True)
        if ok and done.returncode:
            sys.exit(f'gh {" ".join(args[:2])}: {done.stderr.decode(errors="replace")}')
        return done

    def names(self):
        out = self.gh('release', 'list', '--limit', '1000', '--json', 'tagName').stdout
        return sorted(r['tagName'] for r in json.loads(out) if r['tagName'].startswith('reference-'))

    def get(self, name):
        done = self.gh('release', 'view', name, '--json', 'isDraft,assets', ok=False)
        if done.returncode:
            return None
        info = json.loads(done.stdout)
        assets = {}
        for a in info['assets']:
            digest = a.get('digest') or ''
            assets[a['name']] = digest.split(':', 1)[1] if digest.startswith('sha256:') else \
                hashlib.sha256(self.read(name, a['name'])).hexdigest()
        return {'draft': info['isDraft'], 'assets': assets}

    def read(self, name, asset):
        return self.gh('release', 'download', name, '--pattern', asset, '--output', '-').stdout

    def create(self, name, title, notes):
        self.gh('release', 'create', name, '--draft', '--title', title, '--notes', notes)

    def upload(self, name, path):
        self.gh('release', 'upload', name, str(path))     # no --clobber: an asset is never replaced

    def publish(self, name):
        self.gh('release', 'edit', name, '--draft=false')


def store_for(spec):
    return DirStore(spec[4:]) if spec.startswith('dir:') else GitHubStore(os.environ.get('REFERENCE_REPO'))


def release_notes(record):
    return (f"Reference snapshot {record['name']} for {record['target']}: the nightly {record['snapshot']}, built from "
            f"[aros-development-team/AROS@{record['commit'][:8]}](https://github.com/aros-development-team/AROS/commit/{record['commit']}).\n\n"
            "These are the nightly's own files, copied and checked; nothing was built again. "
            "tests.md holds the checks it passed; reference.json the SHA-256 of every file. "
            "This release does not change, and it promises no ABI compatibility with later nightlies.")


def publish_release(store, drawer, record):
    """Makes the release from the drawer, or finishes one an earlier run
    left. It must carry this reference.json (or none yet); what it lacks is
    uploaded, nothing it has is replaced. Published once complete."""
    name = record['release']
    want = dict(record['files'], **{'reference.json': sha256(drawer / 'reference.json')})
    have = store.get(name)
    if have is None:
        print(f'{name}: new release, a draft until every file is there', flush=True)
        store.create(name, f"AROS reference snapshot {record['name']} ({record['target']})", release_notes(record))
        have = {'draft': True, 'assets': {}}
        stop_here('after-create')
    elif 'reference.json' in have['assets'] and have['assets']['reference.json'] != want['reference.json']:
        sys.exit(f'{name} exists with another reference.json; a reference snapshot does not change')
    wrong = sorted(n for n, d in have['assets'].items() if want.get(n) != d)
    if wrong:
        sys.exit(f"{name} exists with files that are not this reference's: {', '.join(wrong)}; nothing was replaced"
                 + (' (it is a draft: delete it and run again)' if have['draft'] else ''))
    # reference.json last: a release that has it has every other file.
    todo = [n for n in sorted(want) if n not in have['assets'] and n != 'reference.json']
    todo += ['reference.json'] if 'reference.json' not in have['assets'] else []
    for i, n in enumerate(todo):
        print(f'{name}: uploading {n}', flush=True)
        store.upload(name, drawer / n)
        if i == 0:
            stop_here('after-first-upload')
    have = store.get(name)
    if have['assets'] != want:
        sys.exit(f'{name}: its files do not match reference.json')
    if have['draft']:
        stop_here('before-publish')
        store.publish(name)
        print(f'{name}: published', flush=True)
    else:
        print(f'{name}: published already, every file checked', flush=True)
    stop_here('before-index')


def write_index(index_path, readme_path, index):
    index_path.write_text(dump(index))
    if readme_path:
        readme_path.write_text(render_readme(readme_path.read_text(), index))


def git(*args, cwd, ok=True):
    done = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
    if ok and done.returncode:
        sys.exit(f'git {" ".join(args)}: {done.stderr}')
    return done


def register(index_path, readme_path, entries, message, push):
    """Adds the entries (name, target, entry) to the index and the README.
    With push: committed and pushed to the remote's main; a refused push
    is tried again on top of what the remote has then."""
    index_path = index_path.resolve()
    readme_path = readme_path.resolve() if readme_path else None
    top = git('rev-parse', '--show-toplevel', cwd=index_path.parent).stdout.strip() if push else None
    if push:
        mine = {str(index_path), str(readme_path)}
        dirty = [l[3:] for l in git('status', '--porcelain', cwd=top).stdout.splitlines()
                 if str(Path(top) / l[3:]) not in mine]
        if dirty:
            sys.exit(f'the working tree has other changes ({", ".join(dirty)}); --git-push works on a clean checkout')
    for attempt in range(6):
        if push:
            git('fetch', '-q', 'origin', 'main', cwd=top)
            git('reset', '-q', '--hard', 'origin/main', cwd=top)
        index = json.loads(index_path.read_text())
        added = [add_to_index(index, *e) for e in entries]
        write_index(index_path, readme_path, index)
        if not push:
            return
        if not git('status', '--porcelain', cwd=top).stdout.strip():
            print('the index has the entries already', flush=True)
            return
        git('add', str(index_path), *([str(readme_path)] if readme_path else []), cwd=top)
        git('commit', '-q', '-m', message, cwd=top)
        stop_here('before-push')
        if git('push', '-q', 'origin', 'HEAD:main', cwd=top, ok=False).returncode == 0:
            print(f'index pushed ({sum(added)} new entries)', flush=True)
            return
        print('the push was refused (another run pushed first); again on top of it', flush=True)
        time.sleep(2 * (attempt + 1))
    sys.exit('the index could not be pushed')


def rebuild(store, index_path, readme_path, push):
    """The index from the published reference releases, each checked."""
    built = {'format': FORMAT, 'references': []}
    entries = []
    for name in store.names():
        info = store.get(name)
        if not info or info['draft'] or 'reference.json' not in info['assets']:
            print(f'{name}: not a complete published reference, left out', flush=True)
            continue
        raw = store.read(name, 'reference.json')
        record = json.loads(raw)
        want = dict(record['files'], **{'reference.json': hashlib.sha256(raw).hexdigest()})
        if info['assets'] != want or record['release'] != name:
            sys.exit(f'{name}: its files do not match its reference.json')
        entry = (record['name'], record['target'], index_entry(record, want['reference.json']))
        add_to_index(built, *entry)
        entries.append(entry)
    old = json.loads(index_path.read_text()) if index_path.exists() else {'format': FORMAT, 'references': []}
    have = {(r['name'], t) for r in built['references'] for t in r['targets']}
    orphans = sorted(f'{r["name"]} {t}' for r in old.get('references', []) for t in r['targets'] if (r['name'], t) not in have)
    if push:
        register(index_path, readme_path, entries, 'Reference snapshots: index entries added from the releases', True)
    else:
        write_index(index_path, readme_path, built)
    print(json.dumps({'references': len(entries), 'in_the_old_index_without_a_release': orphans}))
    if orphans:
        sys.exit(f'the index names references without a complete published release: {", ".join(orphans)}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--name', help='YYYY.MM')
    ap.add_argument('--target', choices=TARGETS)
    ap.add_argument('--snapshot', help="the nightly's release tag")
    ap.add_argument('--out', type=Path)
    ap.add_argument('--index', type=Path, help='the index to extend (default: an empty one)')
    ap.add_argument('--readme', type=Path, help='references/README.md, its table written from the index')
    ap.add_argument('--publish-to', help='github, or dir:PATH (tests)')
    ap.add_argument('--git-push', action='store_true', help='commit and push the index and README')
    ap.add_argument('--rebuild-index', action='store_true')
    a = ap.parse_args()

    if a.rebuild_index:
        if not (a.publish_to and a.index):
            sys.exit('--rebuild-index needs --publish-to and --index')
        rebuild(store_for(a.publish_to), a.index, a.readme, a.git_push)
        return
    if not (a.name and a.target and a.snapshot and a.out):
        sys.exit('--name, --target, --snapshot and --out are needed')
    if not re.fullmatch(r'20[0-9]{2}\.(0[1-9]|1[0-2])', a.name):
        sys.exit(f'{a.name}: a reference snapshot is named YYYY.MM')
    if a.publish_to and not a.index:
        sys.exit('--publish-to needs --index')
    index = json.loads(a.index.read_text()) if a.index else {'format': FORMAT, 'references': []}
    # Refused early when the index has the name and target already, unless
    # publishing (then only another entry is refused, after the files are
    # known: the same run again finishes what it started).
    if not a.publish_to:
        if any(r.get('name') == a.name and a.target in r.get('targets', {}) for r in index.get('references', [])):
            sys.exit(f'reference snapshot {a.name} for {a.target} exists already; it does not change')
    record, record_sha = prepare(a.name, a.target, a.snapshot, a.out)
    entry = index_entry(record, record_sha)
    add_to_index(index, a.name, a.target, entry)
    (a.out / 'index.json').write_text(dump(index))
    if a.readme:
        (a.out / 'README.md').write_text(render_readme(a.readme.read_text(), index))
    if a.publish_to:
        publish_release(store_for(a.publish_to), a.out / record['release'], record)
        register(a.index, a.readme, [(a.name, a.target, entry)],
                 f'Reference snapshot {a.name} for {a.target}: {a.snapshot}', a.git_push)
    print(json.dumps({'release': record['release'], 'drawer': str(a.out / record['release']),
                      'snapshot': record['snapshot'], 'commit': record['commit'], 'files': len(record['files'])}))


if __name__ == '__main__':
    main()
