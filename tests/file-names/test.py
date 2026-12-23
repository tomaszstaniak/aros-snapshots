#!/usr/bin/env python3
"""Checks scripts/file_names.py: python3 tests/file-names/test.py"""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path
SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True
import file_names as f


def overlay(top, *names):
    top.mkdir()
    for n in names:
        p = Path(os.fsdecode(os.path.join(os.fsencode(top), n if isinstance(n, bytes) else n.encode())))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'x')
    return top


class Names(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.raw = f.holds_bytes(self.d)

    def tearDown(self):
        self.tmp.cleanup()

    def prepare(self, *names, charset=None, unsafe=lambda n: False):
        try:
            return f.prepare_overlay(overlay(self.d / 'overlay', *names), charset, self.d / 'staged', unsafe)
        except SystemExit as e:
            self.assertFalse((self.d / 'staged').exists())
            return str(e)

    def test_names_stay_as_they_are_without_a_charset(self):
        self.assertEqual(self.prepare('Locale/français/a', 'e\u0301'), ['Locale', 'Locale/français', 'Locale/français/a', 'e\u0301'])

    def test_a_charset_writes_its_bytes_or_the_build_moves_to_linux(self):
        got = self.prepare('français/Español.guide', 'c/a', charset='iso-8859-1')
        if self.raw:
            self.assertEqual([os.fsencode(n) for n in got], [b'c', b'c/a', b'fran\xe7ais', b'fran\xe7ais/Espa\xf1ol.guide'])
        else:
            self.assertIn('Build it on Linux', got)

    def test_a_letter_outside_the_charset_is_named(self):
        said = self.prepare('Żółw.guide', charset='iso-8859-1')
        self.assertIn('Żółw.guide (\\xc5\\xbb', said)
        self.assertIn('U+017B', said)

    def test_a_decomposed_letter_is_explained_not_composed(self):
        self.assertIn('decomposed', self.prepare('fran\u0063\u0327ais', charset='iso-8859-1'))

    def test_unknown_charsets_and_windows_code_pages(self):
        for charset in ('cp1250', 'utf-8', 'latin1', ''):
            with self.subTest(charset=charset), tempfile.TemporaryDirectory() as d:
                self.assertRaises(SystemExit, f.prepare_overlay, overlay(Path(d) / 'o', 'a'), charset, Path(d) / 's', lambda n: False)

    def test_what_cannot_be_used_is_named_together(self):
        said = self.prepare('.apkg/x', 'db/x', 'System/apkg/Finish', 'C/.ameta', 'x' * 101, 'Bad{name', unsafe=lambda n: '{' in n)
        for part in ('.apkg/x', 'db/x', 'System/apkg/Finish', '.ameta', '101 bytes', 'Bad{name'):
            self.assertIn(part, said)

    def test_fold_and_collisions(self):
        latin = lambda s: os.fsdecode(s.encode('latin-1'))
        self.assertEqual(f.collisions([latin('É'), latin('é')]), [(latin('É'), latin('é'))])
        self.assertEqual(f.collisions([latin('×'), latin('÷'), latin('ß'), latin('ÿ')]), [])
        self.assertEqual(f.collisions(['Żółw', 'żółw']), [])      # their UTF-8 bytes differ to AROS
        self.assertEqual(f.collisions(['C/A', 'c/a']), [('C/A', 'c/a')])

    def test_the_merged_tree(self):
        names = ['Année', 'ANNée']
        if not self.raw:
            self.skipTest('needs a volume that tells letters\' case apart')
        overlay(self.d / 'tree', *names)
        with self.assertRaises(SystemExit) as e:
            f.check_tree(self.d / 'tree', ['ANNée'])
        self.assertIn('of the snapshot', str(e.exception))

    def test_names_that_are_not_utf8(self):
        if not self.raw:
            self.skipTest('needs a volume that keeps any bytes')
        self.assertEqual([os.fsencode(n) for n in self.prepare(b'\xaf\xf3\xb3w', b'\xdb\xf3\xeew')], [b'\xaf\xf3\xb3w', b'\xdb\xf3\xeew'])

    def test_mixed_names_with_a_charset(self):
        if not self.raw:
            self.skipTest('needs a volume that keeps any bytes')
        self.assertIn('every name in the overlay must be', self.prepare(b'\xe9', 'é', charset='iso-8859-1'))


if __name__ == '__main__':
    unittest.main()
