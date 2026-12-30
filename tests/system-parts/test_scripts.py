#!/usr/bin/env python3
"""Checks what make-distribution.py writes for a large system and for the
user's own post-install script: python3 tests/system-parts/test_scripts.py"""
import importlib, json, re, sys, tempfile, unittest
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[2] / 'scripts'), str(Path(__file__).resolve().parents[1])]
sys.dont_write_bytecode = True
import amigados
m = importlib.import_module('make-distribution')
POSTS = [m.POST_INSTALL.format(name='Example', version='1.0', in_window=how, drawer=m.SETUP_DRAWER).encode()
         for how in ('Execute', m.IN_WINDOW)]
FIRST = m.POST_INSTALL_FIRST.format(name='Example', version='1.0', in_window=m.IN_WINDOW, drawer=m.SETUP_DRAWER).encode()
# As the kits up to 1.1.0-rc4 wrote it, after the user's steps only.
EARLIER = [b'''
; Example 1.0: finishes the installation of the package manager apkg on
; the new system, before its first start (SYS:System/apkg/Finish). Installed
; from an installed system, Prepare-Target first makes the new system's seed.
Execute SYS:System/apkg/Prepare-Target $INSTALLEDSYS
''' + how + b''' SYS:System/apkg/Finish $INSTALLEDSYS
Stack 40960
''' for how in (b'Execute', b'C:apkg --system script-window "Finishing the installation"')]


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
        extras = ['Games/', 'Games/A/'] + [f'Games/A/{i}' for i in range(500)] + ['Readme']
        step = m.extras_step(self.tree, extras)
        self.assertLess(len(step.splitlines()), 40)
        self.assertIn('Copy "SYS:Games" "{target}Games" ALL CLONE QUIET', step)
        self.assertIn('Copy "SYS:Readme" "{target}Readme" CLONE QUIET', step)
        m.write_copy_extras(self.tree, extras)
        listed = (self.tree / 'S/apkg-copy-extras').read_text()
        self.assertEqual(listed.count('CLONE QUIET'), 501)
        self.assertNotIn(' ALL ', listed)
        self.assertNotIn('{{', step + listed)

    def test_no_command_in_backquotes(self):
        # The Shell does not replace a script's key ({target}) in them.
        for text in (m.FINISH, m.VERIFY_PART, m.COMPARE_FILES, m.VERIFY_APP, m.PREPARE_TARGET, m.REPORT, m.FINISH_AT_START):
            for line in text.splitlines():
                if not line.lstrip().startswith(';'):
                    self.assertNotIn('`', line)

    def test_no_line_is_longer_than_readargs_takes(self):
        target = 'AVolumeNameOfThirtyCharacters:'
        fill = dict(name='A distribution with a rather long name', version='2026.12.25', drawer=m.SETUP_DRAWER,
                    stop=m.STOP_VARIABLE, in_window=m.IN_WINDOW, variable=m.SETUP_VARIABLE)
        for text in (m.FINISH_AT_START.format(**fill), m.REPORT.format(**fill), m.PACKAGE_STARTUP.format(**fill),
                     m.POST_INSTALL.format(**fill), m.POST_INSTALL_FIRST.format(**fill), m.FINISH, m.PREPARE_TARGET,
                     m.VERIFY_PART, m.VERIFY_APP, m.COMPARE_FILES):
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
        step = m.VERIFY_PART.format(part='aros-base', drawer=m.SETUP_DRAWER, strict=' --strict', progress='')
        self.assertIn('If NOT EXISTS {target}System/apkg/progress/had-from-system\n', step)
        self.assertIn('verify SYS: aros-base --strict\n    Set apkgcheck $RC\n', step)
        self.assertLess(step.index('were not copied whole'), step.index('/Compare-Files\n'))
        self.assertEqual(step.count('Skip undo'), 2)

    def test_drawers_the_installer_may_leave_out(self):
        (self.tree / 'Extras').mkdir()
        step = m.extras_step(self.tree, [])
        self.assertIn('If NOT EXISTS "{target}Extras"', step)
        self.assertIn('MakeDir >NIL: "{target}Extras"', step)       # empty: kept for the installer
        self.assertNotIn('Copy ', step)
        (self.tree / 'Extras/x').write_text('x')
        self.assertIn('Copy "SYS:Extras" "{target}Extras" ALL', m.extras_step(self.tree, []))
        m.write_copy_extras(self.tree, [])
        self.assertFalse((self.tree / 'S/apkg-copy-extras').exists())

    def test_a_drawer_that_was_only_there_for_the_installer(self):
        (self.tree / 'Demos').mkdir()
        self.assertNotIn('Demos', m.extras_step(self.tree, [], ['Demos']))
        self.assertIn('MakeDir >NIL: "{target}Demos"', m.extras_step(self.tree, []))

    def overlay(self, **files):
        top = self.tree / 'overlay'
        for name, data in files.items():
            p = top / name.replace('__', '/').replace('_dot_', '.')
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return top

    def test_files_for_an_application(self):
        config, tool = 'Packages/dockbar/docks_dot_config', b'\x7fELF'
        top = self.overlay(**{config: b'mine', 'Packages/own/tool': tool, 'Packages/own/readme': b'r'})
        names = m.overlay_packages(top, ['dockbar'])
        self.assertEqual(names, ['Packages/dockbar/docks.config', 'Packages/own/readme', 'Packages/own/tool'])
        kind = m.make_system_channel.is_configuration
        self.assertEqual([kind(n, top) for n in names], [True, True, False])
        m.keep_defaults(top, names)
        self.assertEqual((top / 'System/Defaults/Packages/dockbar/docks.config').read_bytes(), b'mine')
        self.assertFalse((top / 'System/Defaults/Packages/own/tool').exists())
        m.write_copy_extras(top, ['Packages/', 'Packages/dockbar/', *names])
        script = (top / 'S/apkg-copy-extras').read_text()
        self.assertIn('Copy "SYS:System/Defaults/Packages/dockbar/docks.config" "{target}Packages/dockbar/docks.config"', script)
        self.assertIn('Copy "SYS:Packages/own/tool" "{target}Packages/own/tool"', script)
        # With applications the drawer comes from the seed, without them from SYS:.
        self.assertIn('Copy "SYS:Packages" "{target}Packages" ALL', m.extras_step(top, ['Packages/']))
        (top / 'Packages/.apkg').mkdir()
        self.assertNotIn('Copy "SYS:Packages"', m.extras_step(top, ['Packages/']))

    def test_names_that_would_miss_their_application(self):
        for files, said in (({'packages/dockbar/x': b''}, 'call it Packages'),
                            ({'Packages/Dockbar/x': b''}, 'call it Packages/dockbar'),
                            ({'Packages/_dot_apkg/state': b''}, 'take it out')):
            with self.subTest(files=files), self.assertRaises(SystemExit) as stop:
                m.overlay_packages(self.overlay(**files), ['dockbar'])
            self.assertIn(said, str(stop.exception))
            m.remove(self.tree / 'overlay')

    def test_an_applications_programs_are_its_authors(self):
        files = [{'path': 'Dockbar.info', 'type': 'file'}, {'path': 'Dockbar', 'type': 'directory'},
                 {'path': 'Dockbar/Dockbar', 'type': 'file'}, {'path': 'Dockbar/Dockbar.info', 'type': 'file'},
                 {'path': 'Dockbar/theme.config', 'type': 'file', 'config': 'preserve'}]
        entry = {'placement': {'drawer': 'Dockbar'}, 'descriptor': {'body': {'name': 'dockbar', 'files': files}}}
        (self.tree / '.apkg').mkdir()
        (self.tree / '.apkg/state').write_text(m.json.dumps({'body': {'installed': [entry]}}))
        m.check_application_files(self.tree, ['Packages/dockbar/docks.config', 'Packages/dockbar/Dockbar.info',
                                              'Packages/dockbar/theme.config', 'Packages/other/Dockbar', 'Packages/dockbar.info'])
        with self.assertRaises(SystemExit) as stop:
            m.check_application_files(self.tree, ['Packages/dockbar/dockbar'])
        self.assertIn('Packages/dockbar/dockbar: is a file of the package dockbar', str(stop.exception))

    def test_every_part_is_verified_and_repaired(self):
        (self.tree / 'S').mkdir()
        c = {'name': 'Example', 'system_source': 'https://example.org/x'}
        m.write_system_commands(self.tree, c, '0' * 32, ['aros-base-games'], True, [])
        update, repair = ((self.tree / f'S/apkg-{n}-system').read_text() for n in ('update', 'repair'))
        self.assertEqual([l.split()[5] for l in update.splitlines() if l.startswith('C:apkg channel-update')], ['apkg', 'aros-base'])
        self.assertEqual([l.split()[5] for l in repair.splitlines() if l.startswith('C:apkg channel-update')],
                         ['aros-base', 'aros-base-games', 'apkg'])
        self.assertIn('C:apkg verify "{target}" --all --strict\n', repair)
        self.assertIn('C:apkg >RAM:apkg-check verify {target} aros-base-games',
                      m.VERIFY_PART.format(part='aros-base-games', drawer=m.SETUP_DRAWER, strict=' --strict', progress=''))

    def test_one_run_for_all_counts_what_it_checked(self):
        # `apkg verify ROOT --all` returns 0 for a root whose records are gone.
        for template, count in ((m.VERIFY_SYSTEM, 6), (m.VERIFY_APPS, 5)):
            step = template.format(each='EACH', all_checked=m.ALL_CHECKED.format(count=count), drawer=m.SETUP_DRAWER,
                                   strict=' --strict', progress='')
            lines = [l.strip() for l in step.splitlines()]
            search = lines.index(f'Search >NIL: RAM:apkg-check "verified={count} failed=0 packages={count}" QUIET')
            self.assertEqual(lines[search + 1:search + 3], ['If WARN', 'Set apkgcheck 1'])
            self.assertLess(search, next(i for i, l in enumerate(lines) if 'every file matches' in l))
            self.assertLess(search, lines.index('EACH'))

    def test_long_steps_say_what_they_do_when_apkg_can(self):
        (self.tree / 'S').mkdir()
        (self.tree / 'C').mkdir()
        c = {'name': 'Example', 'system_source': 'https://example.org/x'}
        for usage, option in ((b'usage\n', False), (b'usage\n  --progress    say what is done\n', True)):
            (self.tree / 'C/apkg').write_bytes(usage)
            m.write_system_commands(self.tree, c, '0' * 32, ['aros-base-games'], True, [])
            for name in ('update', 'repair'):
                lines = [l for l in (self.tree / f'S/apkg-{name}-system').read_text().splitlines()
                         if l.startswith(('C:apkg channel-update ', 'C:apkg verify '))]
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



class Comparison(unittest.TestCase):
    """Finish's comparison of the new system (DH0:) with the one it was
    installed from (SYS:), run on the host. What apkg says is written here."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.top = Path(self.tmp.name)

    def compare(self, there, here, rows=None, sum_works=True, end=True):
        """THERE, HERE: {name: contents or None for missing}; ROWS: apkg's
        lines, or what follows from THERE. Returns (what was found unlike, what
        could not be compared, was the list read to its end)."""
        volumes = {v: self.top / v[:-1] for v in ('RAM:', 'SYS:', 'DH0:')}
        for root, files in ((volumes['DH0:'], there), (volumes['SYS:'], here)):
            for name, data in files.items():
                if data is not None:
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_text(data)
        if rows is None:
            rows = [f'{"missing" if data is None else "changed"} {name}' for name, data in there.items()]
        volumes['RAM:'].mkdir()
        count = lambda kind: f'{kind} {sum(r.startswith(kind + " ") for r in rows)}'
        (volumes['RAM:'] / 'apkg-new').write_text('\n'.join(
            ['Signature: verified', 'ok 3', count('changed'), 'edited 0', *([count('missing')] if end else []), *rows]) + '\n')
        shell = amigados.Shell(self.top, volumes, {})
        shell.vars.update(apkgtarget='DH0:', apkgunlike='no', apkguncompared='no', apkgcompared='no')
        command = shell.command
        if sum_works == 'cannot be started':
            shell.unknown = ('C:Sha256Sum',)
        elif sum_works is not True:         # what it returns and prints
            shell.command = lambda name, args, line: sum_works if name == 'C:Sha256Sum' else command(name, args, line)
        shell.run(m.COMPARE_FILES.format(name='Example', version='1', drawer=m.SETUP_DRAWER))
        read = lambda n: (volumes['RAM:'] / n).read_text() if (volumes['RAM:'] / n).exists() else ''
        self.assertEqual(shell.vars['apkgunlike'] == 'yes', bool(read('apkg-unlike')))
        self.assertEqual(shell.vars['apkguncompared'] == 'yes', bool(read('apkg-uncompared')))
        return read('apkg-unlike'), read('apkg-uncompared'), shell.vars['apkgcompared'] == 'yes'

    PLAIN = ['C/Which', 'Two Words/A  b', "It's; >here<|(x)#?~%&/a,b=c", '[configuration]', 'missing x', 'pass end',
             'NOT', 'S/a [mode 644]', 'changed 3']
    ODD = ['A"b', 'A*Nb', 'A$apkgtarget', 'A`Delete b`', '" ; Delete DH0:x']

    def test_the_same_on_both(self):
        files = {n: 'edited' for n in self.PLAIN}
        self.assertEqual(self.compare({**files, 'gone': None}, files), ('', '', True))

    def test_other_contents_under_the_same_name(self):
        unlike, uncompared, whole = self.compare({n: 'one' for n in self.PLAIN}, {n: 'two' for n in self.PLAIN})
        for name in self.PLAIN:
            self.assertIn(f'  {name} has other contents\n', unlike)
        self.assertEqual((uncompared, whole), ('', True))

    def test_missing_on_the_new_one_only(self):
        found = self.compare({n: None for n in self.PLAIN}, {n: 'one' for n in self.PLAIN})
        self.assertEqual(found, (''.join(f'  {n} is missing\n' for n in self.PLAIN), '', True))

    def test_a_name_the_shell_would_change_is_not_compared(self):
        files = {n: 'same' for n in self.ODD}
        (self.top / 'DH0').mkdir()
        (self.top / 'DH0/x').write_text('kept')
        unlike, uncompared, whole = self.compare(files, files)
        self.assertEqual((unlike, whole), ('', True))
        for name in self.ODD:
            self.assertIn(f' changed {name}\n', uncompared)
        self.assertEqual((self.top / 'DH0/x').read_text(), 'kept')

    def test_a_byte_apkg_cannot_show_is_not_a_file_missing_on_both(self):
        self.assertIn('caf\\xE9', self.compare({}, {}, ['missing Locale/caf\\xE9'])[1])

    def test_settings(self):
        rows = ['missing S/prefs [configuration]']
        self.assertEqual(self.compare({}, {'S/prefs': 'x'}, rows)[0], '  S/prefs is missing\n')

    def test_a_name_that_ends_as_settings_do(self):
        name = 'S/prefs [configuration]'
        self.assertIn(name, self.compare({name: '1', 'S/prefs': '0'}, {name: '2', 'S/prefs': '0'})[1])

    def test_a_comparison_that_fails_is_no_agreement(self):
        files = {n: 'same' for n in self.PLAIN}
        for how in ((20, ''), (0, ''), (0, 'the same for every file\n'), 'cannot be started'):
            with self.subTest(how), tempfile.TemporaryDirectory() as t:
                self.top = Path(t)
                self.assertFalse(self.compare(files, files, sum_works=how)[2])

    def test_a_file_that_cannot_be_read_is_not_compared(self):
        self.assertIn('C/Which', self.compare({'C/Which': 'x'}, {'C/Which/drawer': 'x'})[1])

    def test_a_list_that_breaks_off_is_not_compared(self):
        self.assertFalse(self.compare({'a': 'x'}, {'a': 'x'}, end=False)[2])
        with tempfile.TemporaryDirectory() as t:
            self.top = Path(t)
            self.assertFalse(self.compare({}, {}, [f'missing f{i}' for i in range(1100)])[2])

    def test_nothing_of_the_list_is_run(self):
        for text in (m.VERIFY_PART, m.COMPARE_FILES):
            self.assertNotIn('Alias', text)
            for line in text.splitlines():
                if line.strip().startswith('Execute '):
                    self.assertEqual(line.strip(), 'Execute SYS:{drawer}/Compare-Files')


if __name__ == '__main__':
    unittest.main()
