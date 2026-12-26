#!/usr/bin/env python3
"""ISOREMOVE: what its lines mean, what they can never touch and what a
build says about them. Runs anywhere; names that are not UTF-8 need a disk
that keeps them (Linux)."""
import contextlib, io, os, shutil, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import file_names, iso_remove as r

# The form of a list in use: comments, empty lines, drawers and files.
LIST = b"""# ISOREMOVE - files and drawers left out of the ISO
#
# Every line is one path relative to the system's top drawer.

Extras/GNU
Prefs/Presets/Wallpapers/2007-comp-entries

# Demo programs are not part of this image.
Demos
Demos.info

Prefs/Presets/Themes/Mason
Prefs/Presets/Icons/Gorilla"""


class IsoRemove(unittest.TestCase):
    def setUp(self):
        self.top = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.top)
        self.tree = self.top / 'tree'
        self.put('Demos/Zune/a', 'aa')
        self.put('Demos/b', 'b')
        self.put('Demos.info', 'i')
        self.put('Extras/GNU/x', 'x')
        self.put('Extras/GNU.info', 'x')
        self.put('Extras/Other/y', 'y')
        self.put('Prefs/Presets/Themes/Mason/t', 't')
        self.put('C/Copy', 'c')

    def put(self, name, text):
        p = self.tree / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def list(self, data, charset=None):
        (self.top / 'ISOREMOVE').write_bytes(data)
        return r.read_list(self.top / 'ISOREMOVE', charset)

    def files(self):
        return {str(p.relative_to(self.tree)) for p in self.tree.rglob('*') if not p.is_dir()}

    def refused(self, call, *said):
        with self.assertRaises(SystemExit) as stop:
            call()
        for text in said:
            self.assertIn(text, str(stop.exception))

    def test_drawers_only_the_installer_asks_for(self):
        self.put('Tools/InstallAROS', 'program')
        self.put('C/IconX', 'x')
        picture = bytes(4) + bytes([0, 8, 0, 2, 0, 1]) + bytes([0, 0, 0, 1]) + bytes(6)
        head = bytearray(78)
        head[:4] = b'\xe3\x10\0\1'
        head[0x16:0x1a] = head[0x36:0x3a] = bytes([0, 0, 0, 1])
        head[0x30] = 3
        icon = bytes(head) + picture + b'PIXL' + (8).to_bytes(4, 'big') + (4).to_bytes(4, 'big') + b'A=B\0' + b'FORMrest'
        (self.tree / 'Tools/InstallAROS.info').write_bytes(icon)
        for n in ('Demos', 'Extras', 'Fonts'):
            (self.tree / n).mkdir(exist_ok=True)
        (self.tree / 'Extras.info').write_text('i')
        (self.tree / 'Demos.info').unlink()
        drawers, notes = r.only_for_the_installer(self.tree, ['Fonts', 'Demos', 'Extras'])
        self.assertEqual(drawers, ['Demos'])
        self.assertIn('Fonts also stays', notes[0])
        self.assertIn('list Extras.info too', notes[1])
        self.assertEqual((self.tree / 'Tools/InstallAROS-Program').read_text(), 'program')
        script = (self.tree / 'Tools/InstallAROS').read_text()
        self.assertLess(script.index('MakeDir >NIL: "/Demos"'), script.index('\nInstallAROS-Program\n'))
        self.assertNotIn('ALL', script + r.leave_out(drawers, 'DH0:') + r.after_the_installer(drawers).decode())
        new = (self.tree / 'Tools/InstallAROS.info').read_bytes()
        self.assertEqual((new[0x30], new[78:98 + 4]), (4, picture + b'PIXL'))
        self.assertTrue(new.endswith(b'FORMrest'))
        self.assertIn(b'C:IconX\0', new)
        self.assertNotIn(b'A=B', new)

    def test_an_icon_that_cannot_start_a_script_keeps_the_drawers(self):
        self.put('Tools/InstallAROS', 'program')
        self.put('Tools/InstallAROS.info', 'not an icon')
        self.put('C/IconX', 'x')
        (self.tree / 'Demos.info').unlink()
        drawers, notes = r.only_for_the_installer(self.tree, ['Demos'])
        self.assertEqual(drawers, [])
        self.assertIn('also stay on the installed system', notes[-1])
        self.assertEqual((self.tree / 'Tools/InstallAROS').read_text(), 'program')

    def test_a_list_in_use(self):
        wanted = self.list(LIST)
        self.assertEqual(wanted[0], (5, 'Extras/GNU'))
        self.assertEqual(len(wanted), 6)
        gone, notes = r.remove(self.tree, wanted)
        self.assertEqual(self.files(), {'Extras/GNU.info', 'Extras/Other/y', 'C/Copy'})
        self.assertEqual([g['path'] for g in gone], ['Extras/GNU', 'Demos', 'Demos.info', 'Prefs/Presets/Themes/Mason'])
        self.assertEqual({'path': 'Demos', 'files': 2, 'drawers': 2, 'bytes': 3}, gone[1])
        self.assertEqual(len([n for n in notes if 'is not in the snapshot' in n]), 2)
        self.assertTrue([n for n in notes if n.startswith('Extras/GNU.info stays')])
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            r.report(gone, notes)
        self.assertIn('ISOREMOVE: 4 paths removed, 5 files, 4 drawers', said.getvalue())
        self.assertIn('warning: ISOREMOVE: line 6: Prefs/Presets/Wallpapers/2007-comp-entries is not in the snapshot', said.getvalue())

    def test_line_ends_spaces_and_spellings(self):
        self.assertEqual(self.list(b'\xef\xbb\xbfDemos/\r\n  ./Extras/GNU \r\n\t# no\r\n\r\nTools/With Space\r\n'),
                         [(1, 'Demos'), (2, 'Extras/GNU'), (5, 'Tools/With Space')])
        gone, _ = r.remove(self.tree, [(1, 'demos/ZUNE')])       # one name on AROS
        self.assertEqual(gone[0]['path'], 'Demos/Zune')

    def test_a_path_never_leaves_the_system(self):
        (self.top / 'mine').write_text('kept')
        for line in (b'../mine', b'Demos/../../mine', b'/etc', b'SYS:Demos', b'Demos//b', b'..', b'.', b'/', b'Demos/./b',
                     b'.apkg', b'System/apkg', b'a\x07b'):
            self.refused(lambda: self.list(b'Demos\n' + line + b'\n'), 'line 2', 'nothing was removed')
        self.assertIn('Demos/b', self.files())

    def test_links_are_removed_and_never_followed(self):
        outside = self.top / 'outside'
        outside.mkdir()
        (outside / 'mine').write_text('kept')
        os.symlink(outside, self.tree / 'Link')
        os.symlink(outside, self.tree / 'Demos/Link')
        self.refused(lambda: r.remove(self.tree, [(1, 'Demos'), (2, 'Link/mine')]), 'Link is a link', 'nothing was removed')
        self.assertIn('Demos/b', self.files())
        r.remove(self.tree, [(1, 'Demos'), (2, 'Link')])
        self.assertEqual((outside / 'mine').read_text(), 'kept')
        self.assertFalse(os.path.lexists(self.tree / 'Link') or (self.tree / 'Demos').exists())

    def test_a_line_is_a_name_and_no_command(self):
        lines = b'Demos/*\n$(touch ran)\n`touch ran`\nDemos; touch ran\nDemos/#?\n'
        gone, notes = r.remove(self.tree, self.list(lines))
        self.assertEqual((gone, len(notes)), ([], 5))
        self.assertIn('not a pattern', notes[0])
        self.assertIn('Demos/b', self.files())

    def test_what_went_with_its_drawer_is_no_warning(self):
        gone, notes = r.remove(self.tree, [(1, 'Demos'), (2, 'Demos/b'), (3, 'Demos')])
        self.assertEqual((len(gone), [n for n in notes if 'line' in n]), (1, []))

    def test_the_overlay_brings_a_drawer_back(self):
        before = {n: '' for n in self.files()}
        r.remove(self.tree, [(1, 'Demos'), (2, 'Extras')])
        self.put('Demos/New', 'new')
        self.assertEqual(r.finish_tree(self.tree, before), ['Extras'])      # empty, for InstallAROS
        self.assertEqual(list((self.tree / 'Extras').iterdir()), [])
        self.assertIn('Demos/New', self.files())

    def test_a_system_that_cannot_start_is_refused(self):
        before = {n: '' for n in self.files()}
        r.remove(self.tree, [(1, 'C')])
        self.refused(lambda: r.finish_tree(self.tree, before), 'C/Copy')
        self.put('C/Copy', 'my own')
        self.assertEqual(r.finish_tree(self.tree, before), [])

    def test_the_name_of_the_list(self):
        self.assertIsNone(r.find_list(self.tree))
        (self.tree / 'IsoRemove').write_text('Demos\n')
        self.refused(lambda: r.find_list(self.tree), 'call it ISOREMOVE')

    def test_names_beyond_ascii_follow_the_overlay(self):
        line = 'Locale/Catalogs/français\n'.encode()
        self.assertEqual(os.fsencode(self.list(line)[0][1]), 'Locale/Catalogs/français'.encode())
        self.assertEqual(os.fsencode(self.list(line, 'iso-8859-1')[0][1]), b'Locale/Catalogs/fran\xe7ais')
        self.assertEqual(os.fsencode(self.list(b'Locale/Catalogs/fran\xe7ais\n')[0][1]), b'Locale/Catalogs/fran\xe7ais')
        self.refused(lambda: self.list(b'fran\xe7ais\n', 'iso-8859-1'), 'not UTF-8')
        self.refused(lambda: self.list('Żółw\n'.encode(), 'iso-8859-1'), 'not in iso-8859-1')
        if not file_names.holds_bytes(self.top):
            self.skipTest('this disk keeps UTF-8 names only')
        drawer = os.path.join(os.fsencode(self.tree), b'Locale/Catalogs/fran\xe7ais')
        os.makedirs(drawer)
        gone, notes = r.remove(self.tree, self.list(line, 'iso-8859-1'))
        self.assertEqual((len(gone), notes, os.path.exists(drawer)), (1, [], False))


if __name__ == '__main__':
    unittest.main()
