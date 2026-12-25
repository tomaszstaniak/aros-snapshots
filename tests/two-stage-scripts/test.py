#!/usr/bin/env python3
"""Checks the scripts make-distribution.py writes for an installation from an
installed system: python3 tests/two-stage-scripts/test.py"""
import importlib, re, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
sys.dont_write_bytecode = True
m = importlib.import_module('make-distribution')
FILL = dict(name='Example', version='1.0', drawer=m.SETUP_DRAWER)
POSTS = [m.POST_INSTALL.format(**FILL).encode()]
FIRST = m.POST_INSTALL_FIRST.format(**FILL).encode()
# As kit 1.0.0 wrote it, after the user's steps only.
EARLIER = [b'''
; Example 1.0: finishes the installation of the package manager apkg on
; the new system, before its first start (SYS:System/apkg/Finish). Installed
; from an installed system, Prepare-Target first makes the new system's seed.
Execute SYS:System/apkg/Prepare-Target $INSTALLEDSYS
Execute SYS:System/apkg/Finish $INSTALLEDSYS
Stack 40960
''']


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
            for before, step in [(FIRST, s) for s in POSTS] + [(b'', s) for s in EARLIER]:
                with self.subTest(own=own, step=step):
                    post.write_bytes(before + own + step)
                    self.assertTrue(m.strip_integration(self.tree))
                    self.assertEqual(post.read_bytes().rstrip(b'\n'), own.rstrip(b'\n'))

    def test_a_name_two_disks_share_stops_before_anything_is_written(self):
        step = m.ONE_DISK.format()
        self.assertIn('C:apkg >NIL: flush {target}\nIf $RC EQ 14 VAL\n', step)
        self.assertIn('  Skip end\n', step)
        self.assertLess(m.FINISH.index('{one_disk}'), m.FINISH.index('finished counts only'))

    def test_no_command_in_backquotes(self):
        # The Shell does not replace a script's key ({target}) in them.
        for text in (m.FINISH, m.VERIFY_PART, m.VERIFY_APP, m.PREPARE_TARGET, m.REPORT, m.FINISH_AT_START):
            for line in text.splitlines():
                if not line.lstrip().startswith(';'):
                    self.assertNotIn('`', line)

    def test_no_line_is_longer_than_readargs_takes(self):
        target = 'AVolumeNameOfThirtyCharacters:'
        fill = dict(name='A distribution with a rather long name', version='2026.12.25', drawer=m.SETUP_DRAWER,
                    stop=m.STOP_VARIABLE, variable=m.SETUP_VARIABLE)
        for text in (m.FINISH_AT_START.format(**fill), m.REPORT.format(**fill), m.PACKAGE_STARTUP.format(**fill),
                     m.POST_INSTALL.format(**fill), m.POST_INSTALL_FIRST.format(**fill), m.FINISH, m.PREPARE_TARGET,
                     m.VERIFY_PART, m.VERIFY_APP):
            for short, long in (('{{target}}', target), ('{target}', target), ('{drawer}', m.SETUP_DRAWER),
                                ('@LOG@', ''), ('@T@', target), ('@S@', f'{target}{m.SETUP_DRAWER}/seed')):
                text = text.replace(short, long)
            for line in text.splitlines():
                if line.strip() and not line.startswith(';'):
                    # The Shell takes the redirection off the line.
                    arguments = re.sub(r'>+(?:"[^"]*"|\S+) ?', '', line.strip().partition(' ')[2], count=1)
                    self.assertLessEqual(len(arguments), 255, line)

    def test_the_users_steps_cannot_hide_an_unfinished_installation(self):
        # Before them the new system loses the record of the one it is made
        # from, so its first start finishes what a Quit or an error cut off.
        self.assertIn(b' SYS:System/apkg/Prepare-Target $INSTALLEDSYS\nEndIf\n', FIRST)
        for step in POSTS:
            self.assertLess(step.index(b'/Finish $'), step.index(b'/Report $'))
        report = m.REPORT.format(name='Example', version='1.0', drawer=m.SETUP_DRAWER)
        self.assertIn('If NOT EXISTS {target}System/apkg/finished\n  C:RequestChoice', report)
        prepare = m.PREPARE_TARGET.format(name='Example', version='1.0', drawer=m.SETUP_DRAWER, variable=m.SETUP_VARIABLE)
        self.assertLess(prepare.index('Delete >NIL: {target}System/apkg/finished'), prepare.index('SYS: is not managed'))

    def test_steps_of_the_user_that_get_in_the_way_are_named(self):
        notes = m.own_post_install(b'; Quit\nCopy SYS:Packages $INSTALLEDSYS"Packages" ALL\nQuit 5\nCopy SYS:PackagesX a\n')
        self.assertEqual([n.split(':')[0] for n in notes], ['line 2', 'line 3'])

    def test_changes_made_on_the_stick_are_not_a_fault_of_the_copy(self):
        step = m.VERIFY_PART.format(part='aros-base', drawer=m.SETUP_DRAWER, strict=' --strict')
        self.assertIn('If NOT EXISTS {target}System/apkg/progress/had-from-system\n', step)
        self.assertIn('verify SYS: aros-base --strict\n    Set apkgcheck $RC\n', step)
        self.assertLess(step.index('were not copied whole'), step.index('The two lists are not the same'))
        self.assertEqual(step.count('Skip undo'), 2)

    def test_what_the_user_deleted_is_not_copied(self):
        step = m.extras_step(['Games/', 'Games/a', 'Readme'])
        for name in ('Games', 'Games/a', 'Readme'):
            self.assertIn(f'If EXISTS "SYS:{name}"\n', step)
        lines = [l.split()[0] for l in step.splitlines() if l.strip()]
        self.assertEqual(lines.count('If'), lines.count('EndIf'))

    def test_every_block_of_finish_is_closed(self):
        text = m.VERIFY_PART.format(part='aros-base', drawer=m.SETUP_DRAWER, strict=' --strict')
        words = [l.split()[0] for l in text.splitlines() if l.strip()]
        self.assertEqual(words.count('If'), words.count('EndIf'))


if __name__ == '__main__':
    unittest.main()
