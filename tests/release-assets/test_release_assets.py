#!/usr/bin/env python3
"""scripts/release-assets.py and the last steps of build.yml and
build-raspi.yml against a stand-in for gh (the file gh next to this one):
no network, no token, no release. The steps are taken from the workflow
files as they are and run with bash -e, as the runner does.

    python3 tests/release-assets/test_release_assets.py
"""
import hashlib, json, os, re, subprocess, sys, tempfile, textwrap, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TOOL = REPO / 'scripts/release-assets.py'
COMMIT = '4eb35f1d' + '0' * 32
NAME = '20270101-4eb35f1d'


def step(workflow, name):
    """The run block of a step."""
    text = (REPO / '.github/workflows' / workflow).read_text()
    found = re.findall(r'^      - name: ' + re.escape(name) + r'\n(.*?)(?=^      - |^      #|^  \S|\Z)', text, re.S | re.M)
    assert len(found) == 1, (workflow, name, len(found))
    return textwrap.dedent(found[0].split('        run: |\n', 1)[1])


class Case(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.store = self.root / 'gh.json'
        self.save(releases=[{'id': 1, 'tag_name': 'another', 'draft': False, 'assets': []}], faults=[], log=[], violations=[])
        (self.root / 'bin').mkdir()
        (self.root / 'bin/python3').symlink_to(sys.executable)      # the steps and gh run with the Python of the test
        self.env = {'PATH': f'{HERE}:{self.root}/bin:/usr/bin:/bin:/usr/local/bin:/sbin', 'HOME': t.name,
                    'FAKE_GH': str(self.store), 'RELEASE_WAIT': '0', 'RELEASE_ATTEMPTS': '4'}

    def save(self, **change):
        s = json.loads(self.store.read_text()) if self.store.exists() else {}
        s.update(change)
        self.store.write_text(json.dumps(s))

    def read(self, key):
        return json.loads(self.store.read_text())[key]

    def faults(self, *pairs):
        self.save(faults=[{'on': on, 'how': how} for on, how in pairs])

    def release(self, tag):
        found = [r for r in self.read('releases') if r['tag_name'] == tag]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else None

    def holds(self, tag, files):
        """The release has exactly these files, whole."""
        self.assertEqual({a['name']: (a['state'], a['digest']) for a in self.release(tag)['assets']},
                         {n: ('uploaded', 'sha256:' + hashlib.sha256(d).hexdigest()) for n, d in files.items()})
        self.assertEqual(self.read('violations'), [])

    def uploads(self):
        return [l for l in self.read('log') if l.startswith('upload')]

    def drawer(self, name, files):
        d = self.root / name
        d.mkdir(parents=True, exist_ok=True)
        for n, data in files.items():
            (d / n).write_bytes(data)
        return d

    def run_tool(self, *args, ok=True):
        p = subprocess.run([sys.executable, TOOL, *map(str, args)], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        self.assertNotIn('Traceback', p.stderr)
        return p.stdout + p.stderr


class Tool(Case):
    FILES = {'a.iso': b'image', 'b.tar.xz': b'sdk', 'SHA256SUMS': b'sums'}

    def put(self, files=None, tag='t', ok=True, extra=('--exact',)):
        d = self.drawer('files', files or self.FILES)
        (self.root / 'notes').write_text('notes of this run')
        return self.run_tool('put', '--tag', tag, '--title', 'T', '--notes-file', self.root / 'notes',
                             '--record', self.root / 'record', '--group', f'g={d}', *extra, ok=ok)

    def publish(self, *options, ok=True):
        return self.run_tool('publish', '--record', self.root / 'record', *options, ok=ok)

    def test_new_release(self):
        self.assertEqual(self.run_tool('state', '--tag', 't'), 'none\n')
        self.put()
        self.holds('t', self.FILES)
        self.assertEqual(self.run_tool('state', '--tag', 't'), 'draft\n')
        self.publish()
        self.assertEqual(self.run_tool('state', '--tag', 't'), 'public\n')
        self.assertTrue(self.release('t')['latest'])

    def test_408_is_sent_again_and_the_empty_entry_goes(self):
        self.faults(('upload b.tar.xz', '408'), ('upload b.tar.xz', 'broken'), ('upload a.iso', 'broken'))
        self.put()
        self.holds('t', self.FILES)
        self.assertEqual(self.read('log').count('delete'), 2)

    def test_lost_answers(self):
        self.faults(('create', 'lost'), ('upload a.iso', 'lost'), ('list', '502'), ('view', '502'), ('edit', 'lost'))
        self.put()
        self.holds('t', self.FILES)
        self.assertEqual(sum('a.iso' in u for u in self.uploads()), 1)
        self.publish()
        self.assertFalse(self.release('t')['draft'])

    def test_an_upload_that_hangs(self):
        self.env['RELEASE_UPLOAD_TIMEOUT'] = '2'
        self.faults(('upload a.iso', 'hang'))
        self.assertIn('no end after 2 seconds', self.put())
        self.holds('t', self.FILES)

    def test_gives_up_then_goes_on(self):
        self.faults(*[('upload b.tar.xz', 'broken')] * 4)
        self.assertIn('could not be uploaded', self.put(ok=False))
        self.assertTrue(self.release('t')['draft'])
        self.assertFalse((self.root / 'record').exists())
        before = len(self.uploads())
        self.put()
        self.holds('t', self.FILES)
        self.assertEqual(self.uploads()[before:], ['upload b.tar.xz'])

    def test_no_permission_is_not_repeated(self):
        self.faults(('upload a.iso', '403'))
        self.put(ok=False)
        self.assertEqual(sum('a.iso' in u for u in self.uploads()), 1)
        self.faults(('create', '403'))
        self.put(tag='u', ok=False)
        self.assertIsNone(self.release('u'))

    def test_an_unreadable_list_is_not_an_absent_release(self):
        self.faults(*[('list', '502')] * 4)
        self.put(ok=False)
        self.assertIsNone(self.release('t'))

    def test_bytes_that_arrive_changed(self):
        self.faults(('upload a.iso', 'wrong'))
        self.assertIn('not replaced', self.put(ok=False))
        self.assertEqual(self.read('violations'), [])

    def test_a_draft_of_another_build(self):
        self.put()
        before, log = self.read('releases'), len(self.uploads())
        self.assertIn('another build: a.iso', self.put({**self.FILES, 'a.iso': b'IMAGE'}, ok=False))
        (self.root / 'files/b.tar.xz').unlink()
        self.assertIn('another build: b.tar.xz', self.put({'a.iso': b'image'}, ok=False))
        self.assertEqual(self.read('releases'), before)
        self.assertEqual(len(self.uploads()), log)

    def test_a_public_release_is_refused(self):
        self.put(); self.publish()
        before = self.read('releases')
        self.assertIn('never changed', self.put(ok=False))
        self.assertEqual(self.read('releases'), before)

    def test_two_releases_of_one_tag(self):
        self.save(releases=[{'id': i, 'tag_name': 't', 'draft': True, 'assets': []} for i in (5, 6)])
        self.assertIn('2 releases', self.put(ok=False))

    def test_unknown_or_nonempty_upload_is_never_deleted(self):
        self.put()
        for state, size in [('starter', 17), ('unknown', 0)]:
            releases = self.read('releases')
            releases[0]['assets'][0].update(state=state, size=size, digest=None)
            self.save(releases=releases)
            self.assertIn('entry was kept', self.put(ok=False))
            self.assertEqual(self.read('releases'), releases)

    def test_publish_wants_every_file(self):
        self.put()
        whole = self.read('releases')
        for change in ('gone', 'foreign', 'starter', 'other'):
            rs = json.loads(json.dumps(whole))
            a = next(r for r in rs if r['tag_name'] == 't')['assets']
            if change == 'gone': a.pop()
            if change == 'foreign': a.append({**a[0], 'id': 999, 'name': 'x'})
            if change == 'starter': a[0]['state'] = 'starter'
            if change == 'other': a[0]['digest'] = 'sha256:' + '0' * 64
            self.save(releases=rs)
            self.assertIn('not complete', self.publish(ok=False))
            self.assertTrue(self.release('t')['draft'])
        self.save(releases=whole)
        self.publish('--', '--latest=false')
        self.assertFalse(self.release('t')['latest'])
        self.publish()      # a second time changes nothing

    def test_names_and_empty_files(self):
        self.put({'a b': b'x'}, ok=False)
        (self.root / 'files/a b').unlink()
        self.put({'a': b''}, ok=False)
        self.assertIsNone(self.release('t'))


class Workflow(Case):
    def setUp(self):
        super().setUp()
        self.summary, self.output = self.root / 'summary', self.root / 'output'

    def run_step(self, workflow, name, ok=True, **env):
        self.summary.write_text(''); self.output.write_text('')
        script = re.sub(r'\$\{\{.*?\}\}', '', step(workflow, name))
        p = subprocess.run(['bash', '-e', '-c', script], cwd=REPO, capture_output=True, text=True, timeout=60, env={
            **self.env, 'ROOT': str(self.root), 'SHA': COMMIT, 'REV': '1', 'REVSUFFIX': '', 'NAME': NAME,
            'GITHUB_STEP_SUMMARY': str(self.summary), 'GITHUB_OUTPUT': str(self.output), 'GITHUB_SERVER_URL': 'https://example',
            'GITHUB_REPOSITORY': 'o/r', 'GITHUB_RUN_ID': '7', **env})
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        self.assertNotIn('Traceback', p.stderr)
        return p.stdout + p.stderr

    def outputs(self):
        return dict(l.split('=', 1) for l in self.output.read_text().splitlines())


class Raspi(Workflow):
    TAG = f'raspi-snapshot-{NAME}'

    def variant(self, v, build=b'1'):
        p = f'aros-raspi-aarch64{"-smp" if v == "smp" else ""}-{NAME}'
        files = {f'{p}{e}': p.encode() + e.encode() + build for e in
                 ('-SHA256SUMS', '-files.sha256', '-manifest.json', '-sdcard.img.xz', '-sdk.tar.xz', '-system.tar.xz')}
        self.drawer(f'variants/raspi-{v}/out', files)
        return files

    def sources(self):
        files = {f'aros-{NAME}-sources.tar.xz': b'sources', f'aros-{NAME}-sources-SHA256SUMS': b'sums'}
        self.drawer('variants/raspi-sources', files)
        return files

    def release_step(self, ok=True):
        return self.run_step('build-raspi.yml', 'Publish the snapshot', ok, TARGET='raspi-aarch64')

    def public_step(self, ok=True):
        return self.run_step('build-raspi.yml', 'Make a new release public', ok, TAG=self.TAG)

    def test_both_variants(self):
        files = self.variant('plain') | self.variant('smp') | self.sources()
        self.release_step()
        self.holds(self.TAG, files)
        self.assertEqual(self.outputs(), {'added': ' plain smp', 'draft': '1', 'tag': self.TAG})
        self.assertIn('Variants: plain smp.', self.release(self.TAG)['body'])
        self.public_step()
        r = self.release(self.TAG)
        self.assertEqual((r['draft'], r['latest']), (False, False))

    def test_the_run_of_2027_01_01(self):
        # 53124298972: the sources stopped with HTTP 408. Sent again here.
        files = self.variant('plain') | self.variant('smp') | self.sources()
        self.faults((f'upload aros-{NAME}-sources.tar.xz', 'broken'))
        self.release_step()
        self.holds(self.TAG, files)

    def test_a_stopped_draft_is_finished_and_made_public(self):
        files = self.variant('plain') | self.variant('smp') | self.sources()
        self.faults(*[(f'upload aros-raspi-aarch64-smp-{NAME}-sdk.tar.xz', 'broken')] * 4)
        self.release_step(ok=False)
        self.assertEqual(self.outputs(), {})
        self.release_step()
        self.holds(self.TAG, files)
        self.assertEqual(self.outputs(), {'added': ' plain smp', 'draft': '1', 'tag': self.TAG})

    def test_a_draft_of_another_build_stays(self):
        self.variant('plain'); self.sources()
        self.release_step()
        before = self.read('releases')
        self.variant('plain', b'2')
        self.assertIn('another build', self.release_step(ok=False))
        self.assertEqual(self.read('releases'), before)
        self.assertEqual(self.outputs(), {})

    def test_a_variant_added_to_a_public_release(self):
        files = self.variant('plain') | self.sources()
        self.release_step(); self.public_step()
        self.variant('plain', b'2')         # built again: what is public stays
        files |= self.variant('smp')
        self.release_step()
        self.holds(self.TAG, files)
        self.assertEqual(self.outputs(), {'added': ' smp', 'tag': self.TAG})
        self.assertIn('Variants: plain smp.', self.release(self.TAG)['body'])
        self.release_step()
        self.assertEqual(self.outputs(), {})
        self.assertIn('nothing added', self.summary.read_text())

    def test_no_variant(self):
        self.sources()
        self.release_step(ok=False)
        self.assertIsNone(self.release(self.TAG))


class Pc(Workflow):
    TAG = f'snapshot-{NAME}'
    MAKE = 'Make the release as a draft and compare its files'

    def files(self, build=b'1'):
        files = {f'aros-pc-x86_64-{NAME}{e}': e.encode() + build for e in ('.iso', '-files.sha256', '-sdk.tar.xz', '-manifest.json')}
        files |= {f'aros-{NAME}-sources.tar.xz': b'sources', 'SHA256SUMS': b'sums' + build}
        self.drawer('release', files)
        (self.root / 'notes.md').write_text('notes')
        return files

    def pc(self, name, ok=True):
        return self.run_step('build.yml', name, ok, TAG=self.TAG, TARGET='pc-x86_64')

    def test_publish(self):
        files = self.files()
        self.faults((f'upload aros-pc-x86_64-{NAME}.iso', 'broken'), ('edit', '502'))
        self.pc(self.MAKE)
        self.holds(self.TAG, files)
        self.assertTrue(self.release(self.TAG)['draft'])
        self.pc('Publish the snapshot')
        self.assertFalse(self.release(self.TAG)['draft'])

    def test_a_stopped_draft(self):
        files = self.files()
        self.faults(*[('upload SHA256SUMS', '408')] * 4)
        self.pc(self.MAKE, ok=False)
        self.pc(self.MAKE)
        self.holds(self.TAG, files)
        self.files(b'2')
        self.assertIn('another build', self.pc(self.MAKE, ok=False))
        self.holds(self.TAG, files)

    def test_the_check_before(self):
        # A public release ends the step without an error; a draft or none
        # goes on (and stops here at the channel server that is not set).
        check = 'Check what is published'
        self.assertIn('not configured', self.pc(check, ok=False))
        self.files(); self.pc(self.MAKE)
        self.assertIn('not configured', self.pc(check, ok=False))
        self.pc('Publish the snapshot')
        self.pc(check)
        self.assertIn('exists already', self.summary.read_text())
        self.assertEqual(self.outputs(), {})
        self.faults(*[('list', '502')] * 4)
        self.assertNotIn('not configured', self.pc(check, ok=False))


class Files(unittest.TestCase):
    def test_no_release_is_written_past_the_tool(self):
        for w in ('build.yml', 'build-raspi.yml'):
            text = (REPO / '.github/workflows' / w).read_text()
            self.assertEqual(re.findall(r'gh release (?:create|upload|edit|delete).*', text), [])


if __name__ == '__main__':
    unittest.main()
