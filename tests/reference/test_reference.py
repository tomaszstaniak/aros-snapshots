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


def nightly(root, tag, date, short, targets, commit, body=None, leave_out=()):
    """A release drawer as build.yml / build-raspi.yml publish it."""
    d = root / 'releases' / tag
    d.mkdir(parents=True)
    sums = {}
    def put(name, data, group):
        if any(name.endswith(x) for x in leave_out):
            return
        (d / name).write_bytes(data)
        sums.setdefault(group, []).append(f'{sha(data)}  {name}\n')
    src = f'aros-{date}-{short}-sources'
    for t in targets:
        p = f'aros-{t}-{date}-{short}'
        image = f'{p}.iso' if t == 'pc-x86_64' else f'{p}-sdcard.img.xz'
        group = 'SHA256SUMS' if t == 'pc-x86_64' else f'{p}-SHA256SUMS'
        put(image, f'image of {t}'.encode(), group)
        put(f'{p}-sdk.tar.xz', b'sdk', group)
        if t != 'pc-x86_64':
            put(f'{p}-system.tar.xz', b'system', group)
        put(f'{p}-files.sha256', b'0' * 64 + b'  ./C/Dir\n', group)
        put(f'{p}-manifest.json', json.dumps({'sources': {'commit': commit, 'commit_date': '2026-12-13T16:50:38+01:00'}}).encode(), group)
    put(f'{src}.tar.xz', b'sources', 'SHA256SUMS' if 'pc-x86_64' in targets else f'{src}-SHA256SUMS')
    for group, lines in sums.items():
        (d / group).write_text(''.join(lines))
    api = root / 'api' / 'releases' / 'tags'
    api.mkdir(parents=True, exist_ok=True)
    (api / tag).write_text(json.dumps({'body': body if body is not None else '| apkg-runs | PASS |\n[Build and test run](https://github.com/x/y/actions/runs/123).'}))
    runs = root / 'api' / 'actions' / 'runs' / '123'
    runs.mkdir(parents=True, exist_ok=True)
    step = [{'name': 'Test the installation on a hard disk', 'conclusion': 'success'}]
    (runs / 'jobs').write_text(json.dumps({'jobs': [
        {'name': 'toolchain', 'conclusion': 'success', 'steps': step},
        {'name': 'system', 'conclusion': 'success', 'steps': step},
        {'name': 'system (plain)', 'conclusion': 'success', 'steps': step},
        {'name': 'system (smp)', 'conclusion': 'success', 'steps': step}]}))


class Reference(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        commit = 'ac8f8469ba0c2a46f152dbffe4469bc22430d8a3'
        nightly(self.root, 'snapshot-20261213-ac8f8469', '20261213', 'ac8f8469', ['pc-x86_64'], commit)
        nightly(self.root, 'raspi-snapshot-20261212-7cb8a16d', '20261212', '7cb8a16d',
                ['raspi-aarch64', 'raspi-aarch64-smp'], '7cb8a16d' + 'a' * 32)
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

    # Completeness and test evidence.

    def test_incomplete_nightly_refused(self):
        nightly(self.root, 'snapshot-20261212-7cb8a16d', '20261212', '7cb8a16d', ['pc-x86_64'],
                '7cb8a16d' + 'b' * 32, leave_out=('-sdk.tar.xz',))
        done = self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261212-7cb8a16d', ok=False)
        self.assertIn('lacks what a reference keeps', done.stderr)
        nightly(self.root, 'snapshot-20261211-46131605', '20261211', '46131605', ['pc-x86_64'], '46131605' + 'b' * 32)
        (self.root / 'releases/snapshot-20261211-46131605/aros-pc-x86_64-20261211-46131605-sdk.tar.xz').write_bytes(b'')
        sums = self.root / 'releases/snapshot-20261211-46131605/SHA256SUMS'
        sums.write_text(sums.read_text().replace(sha(b'sdk'), sha(b'')))
        done = self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261211-46131605', ok=False)
        self.assertIn('is empty', done.stderr)

    def test_without_test_evidence_refused(self):
        for i, (body, why) in enumerate([('', 'no build and test run'), ('| apkg-runs | FAIL |\n/actions/runs/123', 'failed checks'),
                                          ('| apkg-runs | PASS |\nno run', 'no build and test run')]):
            tag = f'snapshot-2026121{i}-7cb8a16{i}'
            nightly(self.root, tag, f'2026121{i}', f'7cb8a16{i}', ['pc-x86_64'], f'7cb8a16{i}' + 'c' * 32, body=body)
            done = self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', tag, ok=False)
            self.assertIn(why, done.stderr)
        jobs = self.root / 'api/actions/runs/123/jobs'
        # A run without a test step that succeeded is no evidence.
        j = json.loads(jobs.read_text())
        for job in j['jobs']:
            job['steps'] = [{'name': 'Build the system', 'conclusion': 'success'}]
        jobs.write_text(json.dumps(j))
        done = self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261213-ac8f8469', ok=False)
        self.assertIn('no test step', done.stderr)
        for job in j['jobs']:
            job['steps'] = [{'name': 'Test the installation on a hard disk', 'conclusion': 'success'}]
        j['jobs'][1]['conclusion'] = 'failure'; jobs.write_text(json.dumps(j))
        done = self.promote('--name', '2026.12', '--target', 'pc-x86_64', '--snapshot', 'snapshot-20261213-ac8f8469', ok=False)
        self.assertIn('did not succeed', done.stderr)
        # The Pi SMP reference does not depend on the plain variant's job.
        j['jobs'][1]['conclusion'] = 'success'; j['jobs'][2]['conclusion'] = 'failure'; jobs.write_text(json.dumps(j))
        self.promote('--name', '2026.12', '--target', 'raspi-aarch64-smp', '--snapshot', 'raspi-snapshot-20261212-7cb8a16d')
        self.promote('--name', '2026.12', '--target', 'raspi-aarch64', '--snapshot', 'raspi-snapshot-20261212-7cb8a16d', ok=False)
        rec = json.loads((self.out / 'reference-2026.12-raspi-aarch64-smp/reference.json').read_text())
        self.assertEqual(rec['test_run'], '123')
        self.assertIn('Test the installation', (self.out / 'reference-2026.12-raspi-aarch64-smp/tests.md').read_text())

    # Publishing: a drawer stands for GitHub releases; index and README are copies.

    def publishing(self):
        self.store = self.root / 'store'
        self.index = self.root / 'index.json'
        self.readme = self.root / 'README.md'
        self.index.write_text(json.dumps({'format': 'aros-reference-snapshots-1', 'references': []}))
        self.readme.write_text((REPO / 'references/README.md').read_text())

    def publish(self, target, snapshot, ok=True, fail_at=''):
        self.env['REFERENCE_TEST_FAIL_AT'] = fail_at
        try:
            return self.promote('--name', '2026.12', '--target', target, '--snapshot', snapshot,
                                '--publish-to', f'dir:{self.store}', '--index', str(self.index),
                                '--readme', str(self.readme), ok=ok)
        finally:
            self.env.pop('REFERENCE_TEST_FAIL_AT')

    def release_state(self, name):
        d = self.store / name
        return json.loads((d / '.release.json').read_text())['draft'], sorted(p.name for p in d.iterdir() if p.name != '.release.json')

    def test_publish_release_index_and_readme(self):
        self.publishing()
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469')
        draft, names = self.release_state('reference-2026.12-pc-x86_64')
        self.assertFalse(draft)
        rec = json.loads((self.store / 'reference-2026.12-pc-x86_64/reference.json').read_text())
        self.assertEqual(sorted(names), sorted(list(rec['files']) + ['reference.json']))
        index = json.loads(self.index.read_text())
        self.assertEqual(index['references'][0]['targets']['pc-x86_64']['snapshot'], 'snapshot-20261213-ac8f8469')
        readme = self.readme.read_text()
        self.assertIn('| 2026.12 | [snapshot-20261213-ac8f8469](', readme)
        self.assertNotIn('none yet', readme)
        # The same run again changes nothing and uploads nothing.
        before = self.index.read_bytes()
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469')
        self.assertEqual(self.index.read_bytes(), before)

    def test_resumed_after_a_stop_in_each_step(self):
        self.publishing()
        rel = 'reference-2026.12-pc-x86_64'
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469', ok=False, fail_at='after-create')
        self.assertEqual(self.release_state(rel), (True, []))
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469', ok=False, fail_at='after-first-upload')
        draft, names = self.release_state(rel)
        self.assertTrue(draft); self.assertEqual(len(names), 1); self.assertNotIn('reference.json', names)
        first = (self.store / rel / names[0]).stat().st_mtime_ns
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469', ok=False, fail_at='before-publish')
        self.assertTrue(self.release_state(rel)[0])
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469', ok=False, fail_at='before-index')
        self.assertFalse(self.release_state(rel)[0])
        self.assertEqual(json.loads(self.index.read_text())['references'], [])
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469')
        self.assertEqual((self.store / rel / names[0]).stat().st_mtime_ns, first, 'a file was uploaded again')
        self.assertIn('pc-x86_64', json.loads(self.index.read_text())['references'][0]['targets'])

    def test_published_release_is_not_replaced(self):
        self.publishing()
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469')
        kept = {p.name: p.read_bytes() for p in (self.store / 'reference-2026.12-pc-x86_64').iterdir()}
        # Another nightly under the same name and target.
        nightly(self.root, 'snapshot-20261212-7cb8a16d', '20261212', '7cb8a16d', ['pc-x86_64'], '7cb8a16d' + 'b' * 32)
        done = self.publish('pc-x86_64', 'snapshot-20261212-7cb8a16d', ok=False)
        self.assertIn('does not change', done.stderr)
        # The index lost (a partial failure elsewhere): the release still refuses another reference.json.
        self.index.write_text(json.dumps({'format': 'aros-reference-snapshots-1', 'references': []}))
        done = self.publish('pc-x86_64', 'snapshot-20261212-7cb8a16d', ok=False)
        self.assertIn('another reference.json', done.stderr)
        # A release holding a file that is not the reference's is not touched.
        (self.store / 'reference-2026.12-pc-x86_64/tests.md').write_text('changed')
        kept['tests.md'] = b'changed'
        done = self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469', ok=False)
        self.assertIn('nothing was replaced', done.stderr)
        self.assertEqual({p.name: p.read_bytes() for p in (self.store / 'reference-2026.12-pc-x86_64').iterdir()}, kept)

    def test_index_rebuilt_from_the_releases(self):
        self.publishing()
        self.publish('pc-x86_64', 'snapshot-20261213-ac8f8469')
        self.publish('raspi-aarch64', 'raspi-snapshot-20261212-7cb8a16d')
        whole, readme = self.index.read_text(), self.readme.read_text()
        self.index.write_text(json.dumps({'format': 'aros-reference-snapshots-1', 'references': []}))
        self.readme.write_text((REPO / 'references/README.md').read_text())
        done = subprocess.run([sys.executable, str(PROMOTE), '--rebuild-index', '--publish-to', f'dir:{self.store}',
                               '--index', str(self.index), '--readme', str(self.readme)], env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(self.index.read_text()), json.loads(whole))
        self.assertEqual(self.readme.read_text(), readme)
        # A draft (an unfinished run) is left out; an index entry without a release fails the check.
        self.publish('raspi-aarch64-smp', 'raspi-snapshot-20261212-7cb8a16d', ok=False, fail_at='before-publish')
        done = subprocess.run([sys.executable, str(PROMOTE), '--rebuild-index', '--publish-to', f'dir:{self.store}',
                               '--index', str(self.index), '--readme', str(self.readme)], env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn('raspi-aarch64-smp', self.index.read_text())
        import shutil
        shutil.rmtree(self.store / 'reference-2026.12-raspi-aarch64')
        self.index.write_text(whole)
        done = subprocess.run([sys.executable, str(PROMOTE), '--rebuild-index', '--publish-to', f'dir:{self.store}',
                               '--index', str(self.index)], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('2026.12 raspi-aarch64', done.stderr)

    def test_two_targets_push_the_index_at_once(self):
        """PC and Pi publish at the same time: the second push is refused and
        made again on top of the first; both entries are in the index."""
        git = lambda *a, cwd: subprocess.run(['git', *a], cwd=cwd, check=True, capture_output=True, text=True)
        remote = self.root / 'remote.git'
        git('init', '-q', '--bare', '-b', 'main', str(remote), cwd=self.root)
        seed = self.root / 'seed'
        git('clone', '-q', str(remote), str(seed), cwd=self.root)
        (seed / 'references').mkdir()
        (seed / 'references/index.json').write_text(json.dumps({'format': 'aros-reference-snapshots-1', 'references': []}))
        (seed / 'references/README.md').write_text((REPO / 'references/README.md').read_text())
        git('add', '.', cwd=seed)
        git('-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-qm', 'seed', cwd=seed)
        git('push', '-q', 'origin', 'HEAD:main', cwd=seed)
        a, b = self.root / 'a', self.root / 'b'
        for c in (a, b):
            git('clone', '-q', str(remote), str(c), cwd=self.root)
            git('config', 'user.name', 't', cwd=c); git('config', 'user.email', 't@example.org', cwd=c)
        spec = importlib.util.spec_from_file_location('pr', PROMOTE)
        pr = importlib.util.module_from_spec(spec); spec.loader.exec_module(pr)
        entry = lambda t, s: {'release': f'reference-2026.12-{t}', 'snapshot': s, 'commit': 'f' * 40,
                              'image': 'x', 'reference_json_sha256': '0' * 64}
        real_git, raced = pr.git, []
        def racing_git(*args, cwd, ok=True):
            if args[0] == 'push' and Path(cwd).resolve() == b.resolve() and not raced:
                raced.append(1)       # the PC run pushes between B's commit and push
                pr.git = real_git
                pr.register(a / 'references/index.json', a / 'references/README.md',
                            [('2026.12', 'pc-x86_64', entry('pc-x86_64', 'snapshot-x'))], 'pc', True)
                pr.git = racing_git
            return real_git(*args, cwd=cwd, ok=ok)
        pr.git = racing_git
        pr.register(b / 'references/index.json', b / 'references/README.md',
                    [('2026.12', 'raspi-aarch64', entry('raspi-aarch64', 'raspi-snapshot-x'))], 'pi', True)
        pr.git = real_git
        self.assertTrue(raced)
        check = self.root / 'check'
        git('clone', '-q', str(remote), str(check), cwd=self.root)
        index = json.loads((check / 'references/index.json').read_text())
        self.assertEqual(sorted(index['references'][0]['targets']), ['pc-x86_64', 'raspi-aarch64'])
        readme = (check / 'references/README.md').read_text()
        self.assertIn('snapshot-x', readme); self.assertIn('raspi-snapshot-x', readme)


if __name__ == '__main__':
    unittest.main()
