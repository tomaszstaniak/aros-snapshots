#!/usr/bin/env python3
"""The boot medium's own files (its icon, the icons on its desktop, its boot
images): the overlay may bring them, in any spelling, and they stay on the
medium. Runs anywhere."""
import contextlib, importlib.util, io, shutil, sys, tempfile, unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('make_distribution', SCRIPTS / 'make-distribution.py')
md = importlib.util.module_from_spec(spec)
spec.loader.exec_module(md)
import file_names


class MediumFiles(unittest.TestCase):
    def setUp(self):
        self.top = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.top)
        self.overlay, self.tree = self.top / 'overlay', self.top / 'tree'
        for name in ('disk.info', '.backdrop', 'mach_kernel', 'efi.img', 'boot.catalog', 'efi/boot/x.efi', '.disk/id',
                     'boot/grub/i386-pc/eltorito.img', 'Developer/x', 'Developer.info', 'C/Copy', 'S/Startup-Sequence',
                     'Prefs/Env-Archive/SYS/Packages/Developer'):
            self.put(self.tree, name, 'the snapshot')

    def put(self, top, name, text):
        p = top / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def packed(self):
        with contextlib.redirect_stdout(io.StringIO()):
            parts, _ = md.divide_system(self.tree, self.top / 'channel', [])
        return sorted(n for names in parts.values() for n in names)

    def merge(self):
        """As main() does it."""
        found = md.name_medium_files(self.overlay)
        shutil.copytree(self.overlay, self.tree, dirs_exist_ok=True)
        file_names.check_tree(self.tree, file_names.walk(self.overlay))
        return found

    def test_the_discs_icon_in_any_spelling(self):
        for name in ('disk.info', 'Disk.info', 'DISK.INFO'):
            with self.subTest(name):
                shutil.rmtree(self.overlay, ignore_errors=True)
                self.put(self.overlay, name, name)
                self.put(self.overlay, 'Documentation/a', 'a')
                self.assertEqual(self.merge(), ['disk.info'])
                self.assertEqual((self.tree / 'disk.info').read_text(), name)
                self.assertEqual([p.name for p in self.tree.iterdir() if p.name.lower() == 'disk.info'], ['disk.info'])
                self.assertEqual(md.overlay_extras(self.overlay), ['Documentation/', 'Documentation/a'])
                self.assertNotIn('disk.info', self.packed())

    def test_without_the_snapshots_icon(self):
        # ISOREMOVE took it out, or an ISO of one's own never had it.
        (self.tree / 'disk.info').unlink()
        self.put(self.overlay, 'Disk.info', 'mine')
        self.merge()
        self.assertEqual((self.tree / 'disk.info').read_text(), 'mine')
        self.assertEqual(self.packed(), ['C/Copy', 'S/Startup-Sequence'])

    def test_nothing_of_the_medium_is_copied_or_packed(self):
        for name in ('.Backdrop', 'Mach_Kernel', 'EFI/boot/y.efi', '.Disk/more', 'efi.img'):
            self.put(self.overlay, name, 'mine')
        self.assertEqual(sorted(self.merge()), ['.backdrop', '.disk', 'efi', 'efi.img', 'mach_kernel'])
        self.assertEqual(md.overlay_extras(self.overlay), [])
        self.assertEqual(self.packed(), ['C/Copy', 'S/Startup-Sequence'])

    def test_what_only_looks_like_it(self):
        for name in ('Disk.info.txt', 'Documentation/disk.info', 'mach_kernel.info', 'Games/efi/a'):
            self.put(self.overlay, name, 'mine')
        self.assertEqual(self.merge(), [])
        self.assertEqual({n for n in md.overlay_extras(self.overlay) if not n.endswith('/')},
                         {'Disk.info.txt', 'Documentation/disk.info', 'mach_kernel.info', 'Games/efi/a'})
        self.assertTrue({'Disk.info.txt', 'Documentation/disk.info', 'mach_kernel.info', 'Games/efi/a'} <= set(self.packed()))

    def test_other_names_that_differ_in_case_are_still_refused(self):
        self.put(self.overlay, 'c/copy', 'mine')
        if (self.overlay / 'C/Copy').exists():
            self.skipTest('this disk does not tell capitals from small letters')
        with self.assertRaises(SystemExit):
            self.merge()

    def test_the_scripts_do_not_name_the_icon(self):
        self.put(self.overlay, 'Disk.info', 'mine')
        self.put(self.overlay, 'Documentation/a', 'a')
        self.merge()
        extras = md.overlay_extras(self.overlay)
        md.write_copy_extras(self.tree, extras)
        text = (self.tree / md.COPY_EXTRAS).read_text() + md.extras_step(self.tree, extras)
        self.assertIn('Documentation', text)
        self.assertNotIn('disk.info', text.lower())


if __name__ == '__main__':
    unittest.main()
