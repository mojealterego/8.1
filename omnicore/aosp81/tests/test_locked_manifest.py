"""Lock manifest and checkout regression tests for the pinned inventory contract."""
from pathlib import Path
import hashlib
import tempfile
import unittest
import sys
from unittest.mock import patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import preflight
from test_source_inventory import PATHS, upstream, locked

PIN = preflight.OWNER_SHA
DUMMY = 'a' * 40


class LockedManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / '.repo/manifests').mkdir(parents=True)
        (self.root / '.repo/manifest.xml').write_text('<manifest/>')
        self.upstream = self.root / '.repo/manifests/default.xml'
        self.upstream.write_bytes(ET.tostring(upstream()))
        data = self.upstream.read_bytes()
        self.blob = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
        self.inventory = preflight.load_upstream_inventory(self.upstream, expected_blob=self.blob)
        for path in PATHS:
            (self.root / path).mkdir(parents=True, exist_ok=True)
        (self.root / 'frameworks/base/packages/SystemUI').mkdir(parents=True)
        (self.root / 'frameworks/base/packages/SystemUI/Android.mk').touch()
        self.lock = self.root / 'manifest.lock.xml'
        self.write(locked())

    def write(self, root):
        self.lock.write_bytes(ET.tostring(root))

    def check(self):
        return preflight.validate_lock_manifest(self.lock, expected_inventory=self.inventory)

    def checkout(self, lock):
        with patch.object(preflight, 'UPSTREAM_MANIFEST_BLOB', self.blob):
            return preflight.verify_checkout(self.root, lock)

    def test_locked_manifest_tracks_all_required_projects(self):
        self.assertEqual(len(self.check()), 7)

    def test_rejects_floating_revision(self):
        root = locked()
        root.find("project[@path='art']").set('revision', 'main')
        self.write(root)
        with self.assertRaisesRegex(preflight.GateError, 'unpinned'):
            self.check()

    def test_rejects_duplicate_project_path(self):
        root = locked()
        ET.SubElement(root, 'project', name='evil', path='art', revision=DUMMY)
        self.write(root)
        with self.assertRaisesRegex(preflight.GateError, 'duplicate'):
            self.check()

    def test_rejects_absolute_project_path(self):
        root = locked()
        root.find("project[@path='libcore']").set('path', '/tmp/escape')
        self.write(root)
        with self.assertRaisesRegex(preflight.GateError, 'unsafe'):
            self.check()

    def test_rejects_symlink_project_directory(self):
        (self.root / 'art').rmdir()
        (self.root / 'art').symlink_to(self.root / 'libcore', target_is_directory=True)
        with patch('preflight._git_head', return_value=DUMMY):
            with self.assertRaisesRegex(preflight.GateError, 'symlink'):
                self.checkout(self.lock)

    def test_rejects_mismatched_revision(self):
        with patch('preflight._git_head', return_value='b' * 40):
            with self.assertRaisesRegex(preflight.GateError, 'head_mismatch'):
                self.checkout(self.lock)

    def test_checks_every_project_head(self):
        with patch('preflight._git_head', side_effect=lambda p: PIN if p.name == 'base' else DUMMY) as head, patch('release_provenance._lookup', return_value=DUMMY):
            result = self.checkout(self.lock)
            self.assertEqual(result['verified_projects'], 7)
            self.assertEqual(head.call_count, 7)
            self.assertEqual(result['build_status'], 'NOT_TESTED')

    def test_no_lockfile_is_never_source_verified(self):
        with self.assertRaisesRegex(preflight.GateError, 'lock_required'):
            self.checkout(None)

    def test_rejects_small_lock_at_default_threshold(self):
        # The production trust anchor must never accept a synthetic manifest.
        with self.assertRaisesRegex(preflight.GateError, 'upstream_manifest_blob_mismatch'):
            preflight.verify_checkout(self.root, self.lock)


if __name__ == '__main__':
    unittest.main()
