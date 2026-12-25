#!/usr/bin/env python3
"""Checks what make-distribution.py writes for a large system and for the
user's own post-install script: python3 tests/system-parts/test_scripts.py"""
import importlib, json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
sys.dont_write_bytecode = True
m = importlib.import_module('make-distribution')
POSTS = [m.POST_INSTALL.format(name='Example', version='1.0', in_window=how, drawer=m.SETUP_DRAWER).encode()
         for how in ('Execute', m.IN_WINDOW)]


class Scripts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_apkg_step_comes_off_and_the_users_bytes_stay(self):
        post = self.tree / m.POST_INSTALL_FILE
        post.parent.mkdir(parents=True)
        for own in (b'Echo "Pr\xe9par\xe9"', b'Echo "Pr\xe9par\xe9"\n', 'Echo "Żółw"'.encode(), b'A\r\nB'):
            for step in POSTS:
                with self.subTest(own=own, step=step):
                    post.write_bytes(own + step)
                    self.assertTrue((own + step).split(b'\n')[0].startswith(own.split(b'\n')[0]))
                    self.assertTrue(m.strip_integration(self.tree))
                    self.assertEqual(post.read_bytes().rstrip(b'\n'), own.rstrip(b'\n'))

    def test_the_last_step_gets_a_window_when_apkg_can_open_one(self):
        (self.tree / 'C').mkdir()
        for usage, how in ((b'usage\n', 'Execute'), (b'  script-window TITLE SCRIPT [ARGUMENT]\n', m.IN_WINDOW)):
            (self.tree / 'C/apkg').write_bytes(usage)
            self.assertEqual(m.in_window(self.tree), how)

    def test_a_name_two_disks_share_stops_before_anything_is_written(self):
        step = m.ONE_DISK.format()
        self.assertIn('C:apkg >NIL: flush {target}\nIf $RC EQ 14 VAL\n', step)
        self.assertIn('  Skip end\n', step)
        self.assertLess(m.FINISH.index('{one_disk}'), m.FINISH.index('finished counts only'))

    def test_whole_drawers_from_the_medium_and_single_files_from_a_system(self):
        drawer = self.tree / 'setup'
        drawer.mkdir()
        extras = ['Games/', 'Games/A/'] + [f'Games/A/{i}' for i in range(500)] + ['Readme']
        step = m.extras_step(self.tree, extras, drawer)
        self.assertLess(len(step.splitlines()), 40)
        self.assertIn('Copy "SYS:Games" "{target}Games" ALL CLONE QUIET', step)
        self.assertIn('Copy "SYS:Readme" "{target}Readme" CLONE QUIET', step)
        listed = (drawer / 'Copy-Extras').read_text()
        self.assertEqual(listed.count('CLONE QUIET'), 501)
        self.assertNotIn(' ALL ', listed)
        self.assertNotIn('{{', step + listed)

    def test_drawers_the_installer_may_leave_out(self):
        (self.tree / 'Extras').mkdir()
        step = m.extras_step(self.tree, [], self.tree)
        self.assertIn('If NOT EXISTS "{target}Extras"', step)
        self.assertFalse((self.tree / 'Copy-Extras').exists())

    def test_every_part_is_verified_and_repaired(self):
        (self.tree / 'S').mkdir()
        c = {'name': 'Example', 'system_source': 'https://example.org/x'}
        m.write_system_commands(self.tree, c, '0' * 32, ['aros-base-games'], True)
        update, repair = ((self.tree / f'S/apkg-{n}-system').read_text() for n in ('update', 'repair'))
        self.assertEqual(update.count('channel-update'), 1)
        self.assertEqual([l.split()[5] for l in repair.splitlines() if l.startswith('C:apkg channel-update')],
                         ['aros-base', 'aros-base-games', 'apkg'])
        self.assertTrue(repair.rstrip().endswith('verify {target} --all --strict'))
        self.assertIn('{target}System/apkg/finish.log verify {target} aros-base-games',
                      m.VERIFY_PART.format(part='aros-base-games', drawer=m.SETUP_DRAWER, strict=' --strict', progress=''))

    def test_long_steps_say_what_they_do_when_apkg_can(self):
        (self.tree / 'S').mkdir()
        (self.tree / 'C').mkdir()
        c = {'name': 'Example', 'system_source': 'https://example.org/x'}
        for usage, option in ((b'usage\n', False), (b'usage\n  --progress    say what is done\n', True)):
            (self.tree / 'C/apkg').write_bytes(usage)
            m.write_system_commands(self.tree, c, '0' * 32, ['aros-base-games'], True)
            for name in ('update', 'repair'):
                lines = [l for l in (self.tree / f'S/apkg-{name}-system').read_text().splitlines()
                         if l.startswith('C:apkg ')]
                self.assertTrue(lines)
                self.assertEqual([l.endswith(' --progress') for l in lines], [option] * len(lines))

    def test_a_full_channel_is_said_with_numbers(self):
        entry = {'descriptor': {'body': {'name': 'aros-base', 'pad': 'x' * (9 << 20)}}}
        (self.tree / 'snapshots/a').mkdir(parents=True)
        self.assertIsNone(m.channel_parts.full(self.tree, 1 << 30))       # no release yet
        (self.tree / 'current').write_text('a')
        (self.tree / 'snapshots/a/channel.json').write_text(json.dumps({'body': {'entries': [entry]}}))
        self.assertIsNone(m.channel_parts.full(self.tree, 1 << 20))
        self.assertIn('1 releases', m.channel_parts.full(self.tree, 8 << 20))
        self.assertEqual(m.channel_parts.keep(self.tree, 1 << 20), None)

    def test_the_newest_releases_that_fit_stay(self):
        def entry(name, version, size):
            return {'descriptor': {'body': {'name': name, 'version': version, 'revision': '1', 'authority': 'a', 'target': 't',
                                            'pad': 'x' * size}}}
        entries = [entry('aros-base', v, 3 << 20) for v in ('1.10', '1.2', '1.9', '1.3')] + [entry('aros-base-games', '1', 1 << 20)]
        (self.tree / 'snapshots/a').mkdir(parents=True)
        (self.tree / 'current').write_text('a')
        (self.tree / 'snapshots/a/channel.json').write_text(json.dumps({'body': {'entries': entries}}))
        keep = m.channel_parts.keep
        self.assertIsNone(keep(self.tree, 2 << 20))
        self.assertEqual(keep(self.tree, 4 << 20), 3)
        self.assertEqual(keep(self.tree, 7 << 20), 2)
        self.assertEqual(keep(self.tree, 12 << 20), 0)      # one release alone is not kept: some may be applying it


if __name__ == '__main__':
    unittest.main()
