#!/usr/bin/env python3
"""Checks scripts/system_parts.py: python3 tests/system-parts/test.py"""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
sys.dont_write_bytecode = True
os.environ.pop('AROS_KIT_PACKAGE_LIMIT', None)
import system_parts as s

M = 1 << 20
SYSTEM = {f'C/cmd{i}': M // 4 for i in range(100)} | {'S/Startup': 100, 'Libs/a.library': 40 * M}


def drawer(path, n, size):
    return {f'{path}/{i // 50:03d}/file{i:05d}': size for i in range(n)}


class Parts(unittest.TestCase):
    def ok(self, sizes, parts):
        """Every file in exactly one package, none above the limit."""
        names = [n for p in parts.values() for n in p]
        self.assertEqual(sorted(names), sorted(sizes))
        for p, files in parts.items():
            self.assertLessEqual(sum(sizes[n] for n in files), s.LIMIT, p)
        self.assertEqual(parts, s.assign(dict(reversed(list(sizes.items()))), None) if not self.previous else parts)
        return parts
    previous = None

    def test_a_small_system_is_one_package(self):
        sizes = SYSTEM | drawer('Games', 200, M)
        self.assertEqual(list(self.ok(sizes, s.assign(sizes))), ['aros-base'])

    def test_large_drawers_become_packages(self):
        sizes = SYSTEM | drawer('Games', 900, M) | drawer('Emulators', 700, M) | drawer('Docs', 20, M) | {'Readme': 5}
        parts = self.ok(sizes, s.assign(sizes))
        self.assertEqual(sorted(parts), ['aros-base', 'aros-base-emulators', 'aros-base-games'])
        self.assertIn('Docs/000/file00000', parts['aros-base'])

    def test_a_drawer_above_the_limit_is_divided_by_its_drawers(self):
        sizes = SYSTEM | drawer('Extras/Games', 900, M) | drawer('Extras/Media', 800, M) | drawer('Extras/Small', 30, M)
        parts = self.ok(sizes, s.assign(sizes))
        self.assertEqual(sorted(parts), ['aros-base', 'aros-base-extras', 'aros-base-extras-games', 'aros-base-extras-media'])

    def test_one_flat_drawer_and_a_system_drawer(self):
        sizes = SYSTEM | {f'Media/{i:04d}.ogg': 9 * M for i in range(400)}
        self.assertGreaterEqual(len(self.ok(sizes, s.assign(sizes))), 4)
        sizes = SYSTEM | {f'Fonts/{i:04d}': 9 * M for i in range(300)}
        self.ok(sizes, s.assign(sizes))
        sizes = {f'f{i:04d}': 9 * M for i in range(300)}
        self.ok(sizes, s.assign(sizes))

    def test_the_next_release_moves_nothing(self):
        sizes = SYSTEM | drawer('Games', 900, M) | drawer('Extras/Media', 900, M) | drawer('Extras/Tools', 100, M)
        before = s.assign(sizes)
        new = {'Games/New/game': 30 * M, 'Extras/Media/new.ogg': M, 'Extras/Other/x': M, 'C/new': 10, 'Docs/x': 1}
        after = sizes | new
        del after['Games/000/file00003']
        parts = s.assign(after, before)
        self.previous = before
        self.ok(after, parts)
        self.assertEqual(s.moved(parts, before), 0)
        self.assertEqual(sorted(parts), sorted(before))
        self.assertIn('Games/New/game', parts['aros-base-games'])
        self.assertIn('C/new', parts['aros-base'])

    def test_a_large_new_drawer_is_new_package_and_nothing_else_moves(self):
        sizes = SYSTEM | drawer('Games', 900, M) | drawer('Media', 900, M)
        before = self.previous = s.assign(sizes)
        after = sizes | drawer('Emulators', 500, M) | drawer('Games/Big', 800, M)
        parts = self.ok(after, s.assign(after, before))
        self.assertEqual(s.moved(parts, before), 0)
        self.assertEqual(sorted(set(parts) - set(before)), ['aros-base-emulators', 'aros-base-games-big'])

    def test_a_system_that_was_one_package(self):
        sizes = SYSTEM | drawer('Games', 900, M) | drawer('Media', 500, M)
        before = self.previous = {'aros-base': list(sizes)}
        after = sizes | drawer('Media/More', 300, M)
        parts = self.ok(after, s.assign(after, before))
        self.assertGreater(len(parts), 1)
        self.assertIn('C/cmd1', parts['aros-base'])

    def test_a_package_without_files_is_still_named(self):
        # An installed system package cannot be removed, so it stays.
        parts = s.assign({'C/a': 1}, {'aros-base': ['C/a'], 'aros-base-games': ['Games/x']})
        self.assertEqual(parts, {'aros-base': ['C/a'], 'aros-base-games': []})

    def test_case_and_names_of_any_bytes(self):
        name = os.fsdecode(b'Jeux fran\xe7ais')
        sizes = SYSTEM | drawer(name, 900, M) | drawer('Spiele', 900, M)
        parts = s.assign(sizes)
        self.assertIn('aros-base-jeux-francais', parts)
        self.previous = parts
        again = {n.replace('Spiele', 'SPIELE'): v for n, v in sizes.items()}
        self.assertEqual(sorted(s.assign(again, parts)), sorted(parts))
        self.assertEqual(s.moved(s.assign(again, parts), parts), 0)
        self.assertEqual(s.slug('Żółw/日本'), 'zow')
        self.assertEqual(s.slug('日本'), 'files')

    def test_what_cannot_be_packed_is_said(self):
        with self.assertRaisesRegex(s.TooLarge, r'Media/film.mp4 is \d+ bytes'):
            s.assign({'Media/film.mp4': 3 << 30})
        with self.assertRaisesRegex(s.TooLarge, 'packages beside aros-base'):
            s.assign({f'Drawer{i}/f': 1400 * M for i in range(20)})
        many = {f'Extras/Drawer{i:02d}/f': 110 * M for i in range(40)}
        self.assertLessEqual(len(self.ok(many, s.assign(many))), 15)
        self.assertEqual(s.check_lists(['C/a']), (None, None))
        self.assertIn('close to', s.check_lists([f'Extras/some/drawer/with a name{i:06d}' for i in range(54000)])[1])
        self.assertIn('90000 files', s.check_lists([f'Extras/some/drawer/with a name{i:06d}' for i in range(90000)])[0])


if __name__ == '__main__':
    unittest.main()
