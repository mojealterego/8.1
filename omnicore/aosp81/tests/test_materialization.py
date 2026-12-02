"""Deterministic filesystem contract tests for the actual F0 materialization gate."""
from pathlib import Path
import hashlib
import os
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from materialization import MaterializationError, verify_materializations


class MaterializationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.make = self.root / 'build/make'
        self.soong = self.root / 'build/soong'
        self.make.mkdir(parents=True)
        self.soong.mkdir()
        self.inventory = {
            'build/make': ('platform/build', 'aosp', (
                ('copyfile', 'core/root.mk', 'Makefile'),
                ('linkfile', 'CleanSpec.mk', 'build/CleanSpec.mk'),
                ('linkfile', 'buildspec.mk.default', 'build/buildspec.mk.default'),
                ('linkfile', 'core', 'build/core'),
                ('linkfile', 'envsetup.sh', 'build/envsetup.sh'),
                ('linkfile', 'target', 'build/target'),
                ('linkfile', 'tools', 'build/tools'),
            )),
            'build/soong': ('platform/build/soong', 'aosp', (
                ('linkfile', 'root.bp', 'Android.bp'),
                ('linkfile', 'bootstrap.bash', 'bootstrap.bash'),
            )),
        }
        for path, (_, _, directives) in self.inventory.items():
            for kind, src, dest in directives:
                source = self.root / path / src
                if src in ('core', 'target', 'tools'):
                    source.mkdir(parents=True, exist_ok=True)
                else:
                    source.parent.mkdir(parents=True, exist_ok=True)
                    source.write_bytes((path + '/' + src + '\n').encode())
                target = self.root / dest
                target.parent.mkdir(parents=True, exist_ok=True)
                if kind == 'copyfile':
                    target.write_bytes(source.read_bytes())
                else:
                    target.symlink_to(os.path.relpath(source, target.parent))

    def check(self):
        return verify_materializations(self.root, self.inventory)

    def test_nine_aosp_materializations(self):
        self.assertEqual(self.check(), {'copyfiles': 1, 'linkfiles': 8})

    def test_empty_inventory(self):
        self.assertEqual(verify_materializations(self.root, {}), {'copyfiles': 0, 'linkfiles': 0})

    def test_copy_same_size_changed(self):
        target = self.root/'Makefile'
        target.write_bytes(b'x' * target.stat().st_size)
        with self.assertRaisesRegex(MaterializationError, 'copyfile_mismatch'):
            self.check()

    def test_copy_missing(self):
        (self.root/'Makefile').unlink()
        with self.assertRaises(MaterializationError):
            self.check()

    def test_copy_symlink(self):
        target = self.root/'Makefile'
        target.unlink()
        target.symlink_to('build/make/core/root.mk')
        with self.assertRaises(MaterializationError):
            self.check()

    def test_link_wrong_target_even_when_contents_same(self):
        source = self.make/'envsetup.sh'
        other = self.make/'other.sh'
        other.write_bytes(source.read_bytes())
        target = self.root/'build/envsetup.sh'
        target.unlink()
        target.symlink_to('make/other.sh')
        with self.assertRaisesRegex(MaterializationError, 'linkfile_mismatch'):
            self.check()

    def test_link_plain_file_rejected(self):
        target = self.root/'build/envsetup.sh'
        target.unlink()
        target.write_bytes((self.make/'envsetup.sh').read_bytes())
        with self.assertRaisesRegex(MaterializationError, 'linkfile_not_symlink'):
            self.check()

    def test_link_absolute_even_inside_root_rejected(self):
        target = self.root/'build/envsetup.sh'
        target.unlink()
        target.symlink_to(self.make/'envsetup.sh')
        with self.assertRaisesRegex(MaterializationError, 'linkfile_mismatch'):
            self.check()

    def test_link_missing_source(self):
        (self.make/'envsetup.sh').unlink()
        with self.assertRaises(MaterializationError):
            self.check()

    def test_source_symlink_rejected(self):
        source = self.make/'envsetup.sh'
        source.unlink()
        source.symlink_to('CleanSpec.mk')
        with self.assertRaisesRegex(MaterializationError, 'symlink_path'):
            self.check()

    def test_destination_parent_symlink_rejected(self):
        (self.root/'redirect').symlink_to(self.root/'build', target_is_directory=True)
        inv = {'build/make': ('platform/build', 'aosp', (('linkfile','envsetup.sh','redirect/envsetup.sh'),))}
        with self.assertRaisesRegex(MaterializationError, 'symlink_path'):
            verify_materializations(self.root, inv)

    def test_duplicate_destination_rejected(self):
        inv = dict(self.inventory)
        inv['other'] = ('platform/other','aosp',(('copyfile','file','Makefile'),))
        with self.assertRaisesRegex(MaterializationError, 'duplicate_destination'):
            verify_materializations(self.root, inv)

    def test_unsafe_paths_rejected(self):
        for source, dest in [('core/root.mk','../outside'),('../outside','Makefile'),('core/root.mk','/tmp/escape'),('core/root.mk','.git/config'),('core/root.mk','build//file')]:
            with self.subTest(source=source,dest=dest), self.assertRaisesRegex(MaterializationError,'unsafe_path'):
                verify_materializations(self.root, {'build/make': ('platform/build','aosp',(('copyfile',source,dest),))})

    def test_unknown_directive_rejected(self):
        with self.assertRaisesRegex(MaterializationError,'unknown_directive'):
            verify_materializations(self.root, {'build/make': ('platform/build','aosp',(('write','core/root.mk','Makefile'),))})

    def test_special_source_rejected_without_blocking(self):
        source = self.make/'envsetup.sh'
        source.unlink()
        os.mkfifo(source)
        with self.assertRaisesRegex(MaterializationError,'invalid_source_type'):
            self.check()

    def test_multibuffer_copy_and_last_byte_corruption(self):
        source = self.make/'core/root.mk'
        target = self.root/'Makefile'
        data = hashlib.sha256(b'fixed-seed').digest() * 100000
        source.write_bytes(data)
        target.write_bytes(data)
        self.check()
        with target.open('r+b') as handle:
            handle.seek(-1, os.SEEK_END)
            handle.write(bytes([data[-1]^1]))
        with self.assertRaisesRegex(MaterializationError,'copyfile_mismatch'):
            self.check()

    def test_no_writes_to_checkout(self):
        def snapshot():
            return {str(p.relative_to(self.root)): ('link',os.readlink(p)) if p.is_symlink() else ('file',p.read_bytes(),p.stat().st_mtime_ns) if p.is_file() else ('dir',) for p in self.root.rglob('*')}
        before = snapshot()
        self.check()
        self.assertEqual(snapshot(), before)

if __name__ == '__main__':
    unittest.main()
