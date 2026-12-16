#!/usr/bin/env python3
"""Reference snapshots on isolated data: made-up nightly releases served
from a drawer (file:// addresses), promoted with promote-reference.py,
and resolved by make-distribution.py as snapshot = "YYYY.MM".

    python3 tests/reference/test_reference.py
"""
import hashlib, importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
PROMOTE = REPO / 'scripts/promote-reference.py'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def nightly(root, tag, date, short, targets, commit):
    """A release drawer as build.yml / build-raspi.yml publish it."""
    d = root / 'releases' / tag
    d.mkdir(parents=True)
    sums = {}
    def put(name, data, group):
        (d / name).write_bytes(data)
        sums.setdefault(group, []).append(f'{sha(data)}  {name}\n')
    src = f'aros-{date}-{short}-sources'
    for t in targets:
        p = f'aros-{t}-{date}-{short}'
        image = f'{p}.iso' if t == 'pc-x86_64' else f'{p}-sdcard.img.xz'
        group = 'SHA256SUMS' if t == 'pc-x86_64' else f'{p}-SHA256SUMS'
        put(image, f'image of {t}'.encode(), group)
        put(f'{p}-sdk.tar.xz', b'sdk', group)
        put(f'{p}-files.sha256', b'', group)
        put(f'{p}-manifest.json', json.dumps({'sources': {'commit': commit, 'commit_date': '2026-12-13T16:50:38+01:00'}}).encode(), group)
    put(f'{src}.tar.xz', b'sources', 'SHA256SUMS' if 'pc-x86_64' in targets else f'{src}-SHA256SUMS')
    for group, lines in sums.items():
        (d / group).write_text(''.join(lines))
    api = root / 'api' / 'releases' / 'tags'
    api.mkdir(parents=True, exist_ok=True)
    (api / tag).write_text(json.dumps({'body': '| apkg-runs | PASS |\n[Build and test run](https://github.com/x/y/actions/runs/123).'}))


class Reference(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        commit = 'ac8f8469ba0c2a46f152dbffe4469bc22430d8a3'
        nightly(self.root, 'snapshot-20261213-ac8f8469', '20261213', 'ac8f8469', ['pc-x86_64'], commit)
        nightly(self.root, 'raspi-snapshot-20261212-7cb8a16d', '20261212', '7cb8a16d',
                ['raspi-aarch64', 'raspi-aarch64-smp'], '7cb8a16d' + '0' * 32)
        self.env = dict(os.environ, AROS_SNAPSHOTS_RELEASES=(self.root / 'releases').as_uri(),
                        AROS_SNAPSHOTS_API=(self.root / 'api').as_uri())
        self.out = self.root / 'out'

    def tearDown(self):
        self.tmp.cleanup()

    def promote(self, *args, ok=True):
        done = subprocess.run([sys.executable, str(PROMOTE), '--out', str(self.out), *args],
                              env=self.env, capture_output=True, text=True)
        if ok:
            self.assertEqual(done.returncode, 0, done.stderr)
        else:
            self.assertNotEqual(done.returncode, 0)
        return done

    def test_pc_reference(self):
        self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261213-ac8f8469')
        drawer = self.out / 'reference-2026.12-pc-x86_64'
        rec = json.loads((drawer / 'reference.json').read_text())
        self.assertEqual(rec['snapshot'], 'snapshot-20261213-ac8f8469')
        self.assertEqual(rec['commit'], 'ac8f8469ba0c2a46f152dbffe4469bc22430d8a3')
        self.assertEqual(rec['image'], 'aros-pc-x86_64-20261213-ac8f8469.iso')
        self.assertEqual(rec['test_run'], '123')
        for name, digest in rec['files'].items():
            self.assertEqual(sha((drawer / name).read_bytes()), digest, name)
        index = json.loads((self.out / 'index.json').read_text())
        self.assertEqual(index['references'][0]['targets']['pc-x86_64']['release'], 'reference-2026.12-pc-x86_64')

    def test_pi_targets_are_independent(self):
        self.promote('--name', '2026.12', '--target', 'raspi-aarch64', '--snapshot', 'raspi-snapshot-20261212-7cb8a16d')
        files = json.loads((self.out / 'reference-2026.12-raspi-aarch64/reference.json').read_text())['files']
        self.assertFalse(any('-smp-' in n for n in files), 'the plain Pi reference holds SMP files')
        self.promote('--name', '2026.12', '--target', 'raspi-aarch64-smp', '--snapshot', 'raspi-snapshot-20261212-7cb8a16d',
                     '--index', str(self.out / 'index.json'))
        index = json.loads((self.out / 'index.json').read_text())
        self.assertEqual(sorted(index['references'][0]['targets']), ['raspi-aarch64', 'raspi-aarch64-smp'])

    def test_published_reference_does_not_change(self):
        self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261213-ac8f8469')
        index = self.out / 'index.json'
        kept = self.root / 'index-published.json'
        kept.write_bytes(index.read_bytes())
        done = self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261213-ac8f8469',
                            '--index', str(kept), ok=False)
        self.assertIn('does not change', done.stderr)

    def test_wrong_names_refused(self):
        self.promote('--name', '2026-12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261213-ac8f8469', ok=False)
        self.promote('--name', '2026.12', '--target', 'raspi-aarch64', '--snapshot', 'snapshot-20261213-ac8f8469', ok=False)

    def test_kit_resolves_reference_name(self):
        self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261213-ac8f8469')
        # The published reference release serves the copies, not the nightly.
        pub = self.root / 'published'
        (pub).mkdir()
        os.symlink(self.out / 'reference-2026.12-pc-x86_64', pub / 'reference-2026.12-pc-x86_64')
        os.environ['AROS_SNAPSHOTS_RELEASES'] = pub.as_uri()
        os.environ['AROS_SNAPSHOTS_REFERENCES'] = (self.out / 'index.json').as_uri()
        try:
            spec = importlib.util.spec_from_file_location('md', REPO / 'scripts/make-distribution.py')
            md = importlib.util.module_from_spec(spec); spec.loader.exec_module(md)
            snap = md.resolve_snapshot('2026.12', self.root / 'cache')
            self.assertEqual((snap['reference'], snap['snapshot'], snap['release']),
                             ('2026.12', 'snapshot-20261213-ac8f8469', 'reference-2026.12-pc-x86_64'))
            self.assertEqual(snap['commit'], 'ac8f8469ba0c2a46f152dbffe4469bc22430d8a3')
            iso = md.fetch_iso(snap, self.root / 'cache')
            self.assertEqual(iso.read_bytes(), b'image of pc-x86_64')
            # A nightly's tag still works, with its commit from its manifest.
            os.environ['AROS_SNAPSHOTS_RELEASES'] = (self.root / 'releases').as_uri()
            md.RELEASES = os.environ['AROS_SNAPSHOTS_RELEASES']
            snap = md.resolve_snapshot('snapshot-20261213-ac8f8469', self.root / 'cache2')
            self.assertEqual((snap['reference'], snap['commit']), (None, 'ac8f8469ba0c2a46f152dbffe4469bc22430d8a3'))
            with self.assertRaises(SystemExit):
                md.resolve_snapshot('2027.03', self.root / 'cache3')
            # A reference release whose files were replaced is refused.
            md.RELEASES = pub.as_uri()
            rec = self.out / 'reference-2026.12-pc-x86_64/reference.json'
            rec.write_text(rec.read_text().replace('ac8f8469ba0c', 'bad0bad0bad0'))
            with self.assertRaises(SystemExit):
                md.resolve_snapshot('2026.12', self.root / 'cache4')
        finally:
            os.environ.pop('AROS_SNAPSHOTS_RELEASES'); os.environ.pop('AROS_SNAPSHOTS_REFERENCES')


if __name__ == '__main__':
    unittest.main()
