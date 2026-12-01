"""Deterministic F0 manifest contracts, using real temporary Git checkouts."""
from pathlib import Path
import hashlib
import subprocess
import tempfile
import unittest
import sys
from unittest.mock import patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import preflight

PATHS = ('frameworks/base', 'art', 'bionic', 'system/core', 'frameworks/native', 'build/make', 'libcore')
PIN = 'a' * 40


def upstream(paths=PATHS):
    root = ET.Element('manifest')
    ET.SubElement(root, 'remote', name='aosp', fetch='..')
    ET.SubElement(root, 'default', remote='aosp', revision='refs/tags/android-8.1.0_r1')
    for path in paths:
        ET.SubElement(root, 'project', name='platform/' + ('build' if path == 'build/make' else path), path=path)
    return root


def locked(paths=PATHS):
    root = upstream(paths)
    ET.SubElement(root, 'remote', name='omnicore-github', fetch='https://github.com/')
    for node in root.findall('project'):
        node.set('revision', PIN)
        if node.get('path') == 'frameworks/base':
            node.set('name', preflight.OWNER_NAME)
            node.set('remote', 'omnicore-github')
            node.set('revision', preflight.OWNER_SHA)
    return root


class SourceInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.upstream = self.root / 'default.xml'
        self.lock = self.root / 'lock.xml'
        self.write(self.upstream, upstream())
        self.write(self.lock, locked())
        data = self.upstream.read_bytes()
        self.blob = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()

    def write(self, path, tree):
        path.write_bytes(ET.tostring(tree, encoding='utf-8'))

    def check(self):
        inventory = preflight.load_upstream_inventory(self.upstream, expected_blob=self.blob)
        return preflight.validate_lock_manifest(self.lock, expected_inventory=inventory)

    def test_exact_inventory_accepts_build_make(self):
        self.assertEqual(set(self.check()), set(PATHS))

    def test_missing_and_unexpected_project_rejected(self):
        for paths in (PATHS[:-1], PATHS + ('external/extra',)):
            with self.subTest(paths=paths):
                self.write(self.lock, locked(paths))
                with self.assertRaisesRegex(preflight.GateError, 'inventory_mismatch'):
                    self.check()

    def test_same_path_wrong_project_rejected(self):
        root = locked()
        root.find("project[@path='art']").set('name', 'platform/other')
        self.write(self.lock, root)
        with self.assertRaisesRegex(preflight.GateError, 'project_identity_mismatch'):
            self.check()

    def test_wrong_remote_rejected(self):
        root = locked()
        root.find("remote[@name='aosp']").set('fetch', 'https://other.invalid/')
        self.write(self.lock, root)
        with self.assertRaisesRegex(preflight.GateError, 'upstream_remote_mismatch'):
            self.check()

    def test_unresolved_lock_rejected(self):
        root = locked()
        ET.SubElement(root, 'include', name='other.xml')
        self.write(self.lock, root)
        with self.assertRaisesRegex(preflight.GateError, 'unresolved_manifest'):
            self.check()

    def test_upstream_blob_mutation_rejected(self):
        self.upstream.write_bytes(self.upstream.read_bytes()+b'\n')
        with self.assertRaisesRegex(preflight.GateError, 'upstream_manifest_blob_mismatch'):
            self.check()

    def test_real_git_checkout_and_fault_injection(self):
        aosp = self.root / 'aosp'
        manifest_dir = aosp / '.repo/manifests'
        manifest_dir.mkdir(parents=True)
        manifest_path = manifest_dir / 'default.xml'
        manifest_path.write_bytes(self.upstream.read_bytes())
        (aosp / '.repo/manifest.xml').write_text('<manifest/>')
        root = locked()
        shas = {}
        for path in PATHS:
            repo = aosp/path
            repo.mkdir(parents=True)
            target = repo / 'source.txt'
            if path == 'frameworks/base':
                target = repo / 'packages/SystemUI/Android.mk'
                target.parent.mkdir(parents=True)
            target.write_text(path+'\n')
            def git(*args):
                return subprocess.check_output(['git', '-C', str(repo), *args], text=True)
            git('init', '-q', '-b', 'main')
            git('add', '.')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
            shas[path] = git('rev-parse', 'HEAD').strip()
            root.find(f"project[@path='{path}']").set('revision', shas[path])
        self.write(self.lock, root)
        # Trust anchors and upstream transport are substituted; local Git commands run.
        with patch.object(preflight, 'UPSTREAM_MANIFEST_BLOB', self.blob), patch.object(preflight, 'OWNER_SHA', shas['frameworks/base']), patch('release_provenance._lookup', side_effect=lambda name, timeout: shas['build/make' if name == 'platform/build' else name.removeprefix('platform/')]):
            result = preflight.verify_checkout(aosp, self.lock)
            self.assertEqual(result['verified_projects'], len(PATHS))
            (aosp / 'art/source.txt').write_text('tampered')
            with self.assertRaisesRegex(preflight.GateError, 'dirty_tracked_tree'):
                preflight.verify_checkout(aosp, self.lock)

    def test_large_incomplete_inventory_rejected(self):
        paths = PATHS + tuple(f'external/project{i}' for i in range(593))
        self.write(self.upstream, upstream(paths))
        data = self.upstream.read_bytes()
        self.blob = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
        self.write(self.lock, locked(paths[:-1]))
        with self.assertRaisesRegex(preflight.GateError, 'inventory_mismatch'):
            self.check()
        self.write(self.lock, locked(paths))
        self.assertEqual(len(self.check()), 600)

if __name__ == '__main__':
    unittest.main()
