#!/usr/bin/env python3
"""Versions, trust policies and the update commands (scripts/updates.py):
python3 tests/updates/test_updates.py"""
import hashlib, importlib, json, struct, sys, tempfile, unittest, unittest.mock
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[2] / 'scripts'), str(Path(__file__).resolve().parents[1])]
sys.dont_write_bytecode = True
import amigados, updates
m = importlib.import_module('make-distribution')
TARGET = 'x86_64-aros-v1-native'


def policy(*ids, system=None):
    key = lambda i: [{'algorithm': 'ed25519', 'public_key': i * 64}]
    authorities = [{'id': i * 32, 'keys': key(i), **({'permissions': ['system']} if i == system else {})} for i in ids]
    return json.dumps({'body': {'authorities': authorities, 'channels': [{'id': i * 32, 'keys': key(i)} for i in ids]}},
                      sort_keys=True, separators=(',', ':'))


def channel(top, held, version='1.0', revision='1'):
    data = held.encode()
    digest = hashlib.sha256(data).hexdigest()
    body = {'name': 'aros-base', 'version': version, 'revision': revision, 'target': TARGET,
            'files': [{'path': 'S/SystemPolicy', 'type': 'file', 'sha256': digest, 'mode': '420'}]}
    members = [('descriptor.json', json.dumps({'body': body}).encode()), ('signature.json', b'{}'),
               ('objects/' + '0' * 64, b'other'), (f'objects/{digest}', data)]
    pack = b''.join(struct.pack('>I', len(n)) + n.encode() + b'\0' + struct.pack('>I', len(d)) + d for n, d in members)
    pack = b'PKG\1' + struct.pack('>I', len(pack) + 8) + pack
    sha = hashlib.sha256(pack).hexdigest()
    (top / 'archives').mkdir(parents=True)
    (top / 'archives' / f'{sha}.pkg').write_bytes(pack)
    (top / 'snapshots/a').mkdir(parents=True)
    (top / 'snapshots/a/channel.json').write_text(json.dumps(
        {'body': {'entries': [{'descriptor': {'body': body}, 'archive': {'sha256': sha, 'size': str(len(pack))}}]}}))
    (top / 'current').write_text('a\n')
    return top


class Versions(unittest.TestCase):
    def test_refused_with_a_proposal(self):
        for text, better in (('2.0 RC1', '2.0-rc1'), ('2.0 alpha', '2.0-test1'), ('2.0-alpha', '2.0-test1'), ('2.0beta2', '2.0-preview2'),
                             ('v2.0', '2.0'), ('2.0 final', '2.0'), ('2.0-RC1', '2.0-rc1')):
            said = updates.version_problem(text, 1)
            self.assertIn(f'version = "{better}"', said, text)
        for text in ('Winter', '', '2..0', '1.2.3.4.5.6.7.8.9'):
            self.assertIsNotNone(updates.version_problem(text, 1), text)
        self.assertIn('quotes', updates.version_problem(2.0, 1))
        self.assertIsNotNone(updates.version_problem('2.0', 0))
        self.assertIsNotNone(updates.version_problem('2.0', True))

    def test_accepted(self):
        for text in ('2.0', '2026.12.24', '2.0-rc1', '2.0-test3', '2.0-preview1', '2.0-rc1-r2'):
            self.assertIsNone(updates.version_problem(text, 1), text)

    def test_order(self):
        ladder = [('1.9', 1), ('2.0-rc1', 1), ('2.0-rc1', 2), ('2.0-rc2', 1), ('2.0', 1), ('2.0', 2), ('2.0.1', 1), ('2.1-rc1', 1), ('2.10', 1)]
        for i, a in enumerate(ladder):
            for j, b in enumerate(ladder):
                self.assertEqual(updates.version_order(a, b), (j > i) - (j < i), (a, b))
        self.assertIsNone(updates.version_order(('2.0-test2', 1), ('2.0-rc1', 1)))
        self.assertEqual(updates.version_order(('2.0', 1), ('2.0.0', 1)), 0)

    def test_what_may_follow(self):
        entry = lambda v, r: {'descriptor': {'body': {'version': v, 'revision': str(r)}}}
        self.assertIsNone(updates.release_problem(None, '1.0', 1))
        self.assertIsNone(updates.release_problem(entry('2.0-rc1', 1), '2.0', 1))
        self.assertIsNone(updates.release_problem(entry('2.0', 1), '2.0', 1))
        self.assertIsNone(updates.release_problem(entry('2.0', 1), '2.0', 2))
        self.assertIn('older', updates.release_problem(entry('2.0', 1), '2.0-rc2', 1))
        self.assertIn('older', updates.release_problem(entry('2.0', 2), '2.0', 1))
        self.assertIn('no order', updates.release_problem(entry('2.0-test1', 1), '2.0-rc1', 1))


class Policies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.top = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_release_has_the_needed_one(self):
        (self.top / 'empty').mkdir()
        needed = policy('a', system='a')
        self.assertEqual(updates.system_policy(self.top / 'empty', TARGET, needed), (needed, False))

    def test_the_last_one_stays_byte_for_byte(self):
        held = policy('a', 'b', system='a')          # a Kit up to 1.1.0-rc7: repositories too
        c = channel(self.top / 'c', held)
        self.assertEqual(updates.system_policy(c, TARGET, policy('a', system='a')), (held, False))

    def test_another_key_or_permission_needs_approval(self):
        c = channel(self.top / 'c', policy('a', system='a'))
        for needed in (policy('d', system='d'), policy('a', 'd', system='d')):
            self.assertEqual(updates.system_policy(c, TARGET, needed), (needed, True))

    def test_a_key_that_is_only_taken_out_stays_accepted(self):
        # docs/making-a-distribution.md, "The trust policy": a new key makes the
        # whole new list the one to approve, and then the old key is revoked.
        held = policy('a', 'b', system='a')
        c = channel(self.top / 'c', held)
        self.assertEqual(updates.system_policy(c, TARGET, policy('a', system='a')), (held, False))
        replaced = policy('d', system='d')
        self.assertEqual(updates.system_policy(c, TARGET, replaced), (replaced, True))
        self.assertFalse(updates.grants(json.loads(held)) & updates.grants(json.loads(replaced)))

    def test_the_drawer_of_the_medium(self):
        c = channel(self.top / 'c', policy('a', system='a'))
        (c / 'archives/old.pkg').write_bytes(b'old')
        size = updates.local_channel(c, TARGET, ['aros-base'], self.top / 'd')
        self.assertEqual(len(list((self.top / 'd/archives').iterdir())), 1)
        self.assertEqual(size, next((self.top / 'd/archives').iterdir()).stat().st_size)
        self.assertEqual((self.top / 'd/current').read_text(), 'a\n')
        self.assertTrue((self.top / 'd/snapshots/a/channel.json').exists())


class Commands(unittest.TestCase):
    SOURCES = [{'name': 'Example', 'channel': 'e' * 32, 'endpoint': 'https://pkg.distro.net/x'}]

    def every(self):
        for source in (None, 'https://distro.net/system'):
            yield from updates.commands('Example', 'c' * 32, source, ['aros-base-games'], True, ' --progress').items()
            yield from updates.window('Example', source).items()
        yield updates.CHANGES, updates.changes('Example', self.SOURCES, self.SOURCES, True, 'https://distro.net/system', 'c' * 32)

    def test_blocks_are_closed(self):
        for name, text in self.every():
            depth = 0
            labels = {l.split()[1] for l in text.splitlines() if l.strip().startswith('Lab ')}
            for line in text.splitlines():
                word = line.split(';')[0].split()[:2] or ['']
                depth += (word[0] == 'If') - (word[0] == 'EndIf')
                self.assertGreaterEqual(depth, 0, name)
                if word[0] == 'Skip':
                    self.assertIn(word[1], labels, name)
                self.assertLess(len(line), 512, name)
            self.assertEqual(depth, 0, name)

    def runs(self, text):
        """The commands that read a release: (package, does it change anything)."""
        lines = [l.split() for l in text.splitlines() if not l.startswith(';')]
        return [(l[l.index('channel-update') + 4], '--yes' in l) if 'channel-update' in l else ('verify', False)
                for l in lines if 'channel-update' in l or 'verify' in l]

    def test_the_order_of_the_work(self):
        for separate in (True, False):
            tool = ['apkg'] if separate else []
            found = updates.commands('Example', 'c' * 32, None, ['aros-base-games'], separate, '')
            # Everything is looked at before the first package is changed.
            self.assertEqual(self.runs(found[updates.UPDATE]), [('aros-base', False)] + [(p, True) for p in [*tool, 'aros-base']])
            self.assertEqual(self.runs(found[updates.REPAIR]), [(p, False) for p in tool] + [('aros-base', True), ('aros-base', False)]
                             + [(p, True) for p in ['aros-base-games', *tool]] + [('verify', False)])

    def test_no_failure_is_lost(self):
        # What follows a command that changes something looks at its result and
        # keeps a failure for the last command, whose status the script returns.
        for name, text in updates.commands('Example', 'c' * 32, 'https://distro.net/system', ['aros-base-games'], True, '').items():
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if line.startswith('C:apkg') and ('--yes' in line or ' verify ' in line):
                    self.assertEqual(lines[i + 1], 'If $RC GT 0 VAL', line)
                    block = lines[i + 2:lines.index('EndIf', i)]
                    self.assertIn(f'  Set apkgend {updates.FAILED}', block, line)
            self.assertEqual(text.count('Set apkgend "{target}"'), 1, name)
        for name, text in self.every():
            if name in (updates.UPDATE, updates.REPAIR, updates.CHANGES):
                self.assertEqual(text.splitlines()[-1], 'C:apkg >NIL: *>NIL: flush "$apkgend"', name)

    def test_a_change_that_was_not_made_is_no_success(self):
        lines = updates.changes('Example', self.SOURCES, self.SOURCES, True, 'https://distro.net/system', 'c' * 32).splitlines()
        for word in ('source-add', 'source-remove', ' --confirm ', 'system-source', 'channel-open'):
            for i, line in enumerate(lines):
                if word in line and '>T:apkg-plan' not in line and not line.startswith(';') and '"$apkgold"' not in line:
                    self.assertEqual(lines[i + 1].strip(), 'If $RC GT 0 VAL', line)
                    self.assertTrue(any(updates.FAILED in l for l in lines[i + 2:i + 5]), line)

    def test_a_repository_is_known_by_its_name_and_channel(self):
        text = updates.changes('Example', self.SOURCES, self.SOURCES, True)
        row = '"\tExample\t' + 'e' * 32 + '\t"'
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if ' source-remove ' in line:
                self.assertTrue(any(l.startswith('Search >T:apkg-row') and row in l for l in lines[:i]), line)
        self.assertNotIn(f'"{"e" * 32}" QUIET', text)
        # What this release no longer has goes first: a new one may have its name.
        self.assertLess(text.index('Take it off the list?'), text.index('Add the repository'))

    def test_the_last_repository_can_be_withdrawn(self):
        gone = [{'name': 'Example', 'channel': 'e' * 32}]
        with tempfile.TemporaryDirectory() as t:
            tree = Path(t)
            (tree / 'C').mkdir()
            (tree / 'C/apkg').write_bytes(b'')
            for withdrawn, there in ((gone, True), ([], False)):
                m.write_system_commands(tree, {'name': 'Example', 'withdrawn_sources': withdrawn}, 'c' * 32, [], True, [])
                self.assertEqual('source-remove' in (tree / updates.CHANGES).read_text(), there)

    def test_this_medium_is_never_the_network(self):
        for source in (None, 'https://distro.net/system'):
            found = updates.window('Example', source)
            self.assertIn('If NOT EXISTS SYS:SystemUpdate/current', found[updates.WINDOW])
            self.assertIn('Execute $apkgrun $apkgdisk CHANNEL=SYS:SystemUpdate\n', found[updates.CONFIRM])
            self.assertNotIn('Execute $apkgrun $apkgdisk\n', found[updates.CONFIRM])

    def test_no_address_unless_there_is_one(self):
        text = ''.join(updates.commands('Example', 'c' * 32, None, [], True, '').values())
        self.assertNotIn('http', text)
        self.assertIn('Set apkgfrom https://distro.net/system',
                      updates.commands('Example', 'c' * 32, 'https://distro.net/system', [], True, '')[updates.UPDATE])


class Moves(unittest.TestCase):
    """S:apkg-approve-changes run on the host, with an apkg that keeps a list
    of sources as apkg does: one that is added is enabled."""
    ID = 'e' * 32
    OLD, NEW = 'https://old.net/x', 'https://new.net/x'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        top = Path(self.tmp.name)
        self.volumes = {v: top / v[:-1] for v in ('SYS:', 'T:', 'DH0:')}
        self.mark = top / 'DH0/S/apkg-off-eeeeeeeeeeeeeeee'
        self.list, self.down, self.broken = {}, set(), False
        (top / 'DH0/S').mkdir(parents=True)
        for d in ('DH0/.apkg', 'DH0/Packages/.apkg'):
            (top / d).mkdir(parents=True)
            (top / d / 'state').write_text('')
        self.text = updates.changes('Example', [{'name': 'Example', 'channel': self.ID, 'endpoint': self.NEW}], [], True)

    def apkg(self, words, line):
        what, args = words[0], words[2:]
        if what == 'flush':
            return (6 if words[1] == updates.FAILED else 0), ''
        if what == 'source-list':
            return 0, ''.join(f'{n}\t{name}\t{self.ID}\t{at}\t{"enabled" if on else "disabled"}\tkept\n'
                              for n, (name, (at, on)) in enumerate(self.list.items(), 1))
        if what == 'channel-open':
            return 0, ''        # it could be read here, and not a moment later
        if what == 'source-remove':
            del self.list[args[0]]
        if what == 'source-add':
            if args[1] in self.down:
                return 18, ''
            self.assertNotIn(args[0], self.list)
            self.list[args[0]] = (args[1], True)
        if what == 'source-disable':
            if self.broken:
                return 6, ''
            self.list[args[0]] = (self.list[args[0]][0], False)
        return 0, ''

    def approve(self, down=(), broken=False, yes='yes'):
        self.down, self.broken = set(down), broken
        shell = amigados.Shell(self.tmp.name, self.volumes, {'C:apkg': self.apkg})
        said = shell.run(self.text.replace('{target}', 'DH0:').replace('{yes}', yes))
        return shell.rc, said

    def test_both_addresses_fail_and_the_next_run_keeps_the_choice(self):
        for on in (False, True):
            with self.subTest(enabled=on):
                self.list = {'Example': (self.OLD, on)}
                rc, said = self.approve(down=(self.OLD, self.NEW))
                self.assertEqual((rc, self.list), (6, {}))
                self.assertIn('NOT everything', said)
                self.assertEqual('switched off again' in said, not on)
                self.assertEqual(self.approve(down=(self.OLD, self.NEW))[0], 6)      # and once more in vain
                self.assertEqual(self.approve()[0], 0)
                self.assertEqual(self.list, {'Example': (self.NEW, on)})
                self.assertFalse(self.mark.exists())
                self.assertEqual(self.approve()[0], 0)
                self.assertEqual(self.list, {'Example': (self.NEW, on)})

    def test_the_new_address_fails_and_the_old_one_is_put_back(self):
        for on in (False, True):
            self.list = {'Example': (self.OLD, on)}
            self.assertEqual(self.approve(down=(self.NEW,))[0], 6)
            self.assertEqual(self.list, {'Example': (self.OLD, on)})
            self.assertFalse(self.mark.exists())
            self.assertEqual(self.approve()[0], 0)
            self.assertEqual(self.list, {'Example': (self.NEW, on)})

    def test_a_failed_source_disable_is_said_and_made_good(self):
        def moved():
            return self.approve(broken=True)

        def lost():
            self.approve(down=(self.OLD, self.NEW))
            return self.approve(broken=True)

        for fail in (moved, lost):
            with self.subTest(fail.__name__):
                self.list = {'Example': (self.OLD, False)}
                rc, said = fail()
                self.assertEqual((rc, self.list), (6, {'Example': (self.NEW, True)}))
                self.assertIn('could not be switched off again', said)
                self.assertNotIn('stays switched off', said)
                self.assertEqual(self.approve()[0], 0)
                self.assertEqual(self.list, {'Example': (self.NEW, False)})
                self.assertFalse(self.mark.exists())

    def test_a_source_the_user_added_again_stays_enabled(self):
        self.list = {'Example': (self.OLD, False)}
        self.approve(down=(self.OLD, self.NEW))
        self.list = {'Example': (self.NEW, True)}
        self.assertEqual(self.approve()[0], 0)
        self.assertEqual(self.list, {'Example': (self.NEW, True)})
        self.assertFalse(self.mark.exists())

    def test_a_run_that_was_cut_off_is_made_good(self):
        for there in ({}, {'Example': (self.NEW, True)}, {'Example': (self.OLD, False)}):
            self.mark.write_text('off\n')
            self.list = dict(there)
            self.assertEqual(self.approve()[0], 0)
            self.assertEqual(self.list, {'Example': (self.NEW, False)})
            self.assertFalse(self.mark.exists())

    def test_nothing_is_taken_off_the_list_when_the_choice_cannot_be_noted(self):
        self.list = {'Example': (self.OLD, False)}
        command = amigados.Shell.command
        with unittest.mock.patch.object(amigados.Shell, 'command', lambda s, n, a, l: (20, '') if n == 'Copy' else command(s, n, a, l)):
            self.assertEqual(self.approve()[0], 6)
        self.assertEqual(self.list, {'Example': (self.OLD, False)})


class Addresses(unittest.TestCase):
    def test_sample_addresses_are_for_tests(self):
        for a in ('https://example.org/x', 'https://www.example.com', 'http://my.example/x'):
            m.check_address('a', a, True)
            with self.assertRaises(SystemExit):
                m.check_address('a', a, False)
        m.check_address('a', 'https://notexample.org/x', False)


class Release(unittest.TestCase):
    def test_the_route_is_the_real_one(self):
        self.assertIn('https://distro.net', m.update_route({'system_source': 'https://distro.net', 'local_updates': False}))
        self.assertNotIn('ISO', m.update_route({'system_source': 'https://distro.net', 'local_updates': False}))
        self.assertIn('ISO', m.update_route({'system_source': None, 'local_updates': True}))
        self.assertIn('copy of its system channel', m.update_route({'system_source': None, 'local_updates': False}))
        self.assertIn(', or ', m.update_route({'system_source': 'https://distro.net', 'local_updates': True}))


if __name__ == '__main__':
    unittest.main()
