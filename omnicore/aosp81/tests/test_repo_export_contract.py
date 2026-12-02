"""Source-derived repo manifest -r model (v1.12.37 and v2.54), not the repo CLI.

The fixture models the relevant serialization rules, including group filtering,
implicit path/remote, sorted projects, revision metadata and retained hooks.
"""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import preflight

TAG = 'refs/tags/android-8.1.0_r1'


def fixture_inventory():
    inventory = {path: ('platform/'+path, 'aosp', ())
                 for path in preflight.REQUIRED_PROJECT_DIRS}
    inventory['frameworks/base'] = (preflight.OWNER_NAME, 'omnicore-github', ())
    inventory['build/make'] = ('platform/build', 'aosp', (
        ('copyfile', 'core/root.mk', 'Makefile'), ('linkfile', 'core', 'build/core')))
    inventory['tools/repohooks'] = ('platform/tools/repohooks', 'aosp', ())
    inventory['device/example'] = ('device/example', 'aosp', ())
    for index in range(600-len(inventory)):
        path = f'external/fixture{index:03d}'
        inventory[path] = ('platform/'+path, 'aosp', ())
    return inventory


def export(inventory, *, modern=False, all_groups=True):
    root = ET.Element('manifest')
    ET.SubElement(root, 'remote', name='aosp', fetch='..', review='https://android-review.googlesource.com/')
    ET.SubElement(root, 'remote', name='omnicore-github', fetch='https://github.com/')
    ET.SubElement(root, 'default', remote='aosp', revision=TAG, **{'sync-j': '4'})
    shas = {}
    for path, (name, remote, links) in sorted(inventory.items(), key=lambda entry: entry[1][0]):
        nondefault = path.startswith('external/fixture00') and path[-1] in '01234567'
        if nondefault and not all_groups:
            continue
        revision = (preflight.OWNER_SHA if path == 'frameworks/base' else
                    hashlib.sha1(path.encode()).hexdigest())
        shas[path] = revision
        node = ET.SubElement(root, 'project', name=name, revision=revision)
        if path != name:
            node.set('path', path)
        if remote != 'aosp':
            node.set('remote', remote)
            if modern:
                node.set('groups', 'local::omnicore.xml')
        else:
            node.set('upstream', TAG)
            if modern:
                node.set('dest-branch', TAG)
            if nondefault:
                node.set('groups', 'notdefault,tools')
        for kind, src, dest in links:
            ET.SubElement(node, kind, src=src, dest=dest)
    ET.SubElement(root, 'repo-hooks', **{'in-project': 'platform/tools/repohooks', 'enabled-list': 'pre-upload'})
    return root, shas


class RepoExportContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lock = Path(tmp.name)/'manifest.lock.xml'
        self.inventory = fixture_inventory()
        self.root, self.shas = export(self.inventory, modern=True)

    def validate(self, tree):
        self.lock.write_bytes(ET.tostring(tree, encoding='utf-8', xml_declaration=True))
        return preflight.validate_lock_manifest(self.lock, expected_inventory=self.inventory)

    def test_legacy_and_modern_export(self):
        for modern in (False, True):
            with self.subTest(modern=modern):
                root, expected = export(self.inventory, modern=modern)
                self.assertEqual(self.validate(root), expected)
                self.assertEqual(len(expected), 600)

    def test_filtered_export_rejected(self):
        root, expected = export(self.inventory, all_groups=False)
        self.assertEqual(len(expected), 592)
        with self.assertRaisesRegex(preflight.GateError, 'inventory_mismatch'):
            self.validate(root)

    def test_submanifest_path_rejected(self):
        self.root.set('path', 'nested')
        with self.assertRaisesRegex(preflight.GateError, 'invalid_manifest_root'):
            self.validate(self.root)

    def test_manifest_server_rejected(self):
        ET.SubElement(self.root, 'manifest-server', url='https://untrusted.invalid/')
        with self.assertRaisesRegex(preflight.GateError, 'unresolved_manifest'):
            self.validate(self.root)

    def test_hook_missing_changed_and_duplicate_rejected(self):
        for change in ('missing', 'changed', 'duplicate', 'extra-hook'):
            with self.subTest(change=change):
                root, _ = export(self.inventory)
                hook = root.find('repo-hooks')
                if change == 'missing':
                    root.remove(hook)
                elif change == 'changed':
                    hook.set('in-project', 'platform/art')
                elif change == 'duplicate':
                    root.append(ET.fromstring(ET.tostring(hook)))
                else:
                    hook.set('enabled-list', 'pre-upload post-sync')
                with self.assertRaisesRegex(preflight.GateError, 'invalid_repo_hooks'):
                    self.validate(root)

    def test_remote_overrides_rejected(self):
        for key, value in (('alias', 'other'), ('pushurl', 'https://untrusted.invalid/'),
                           ('revision', 'main'), ('review', 'https://untrusted.invalid/')):
            with self.subTest(key=key):
                root, _ = export(self.inventory)
                root.find("remote[@name='aosp']").set(key, value)
                with self.assertRaisesRegex(preflight.GateError, 'invalid_remote_metadata'):
                    self.validate(root)

    def test_unknown_project_attribute_rejected(self):
        self.root.find("project[@path='art']").set('force-path', 'true')
        with self.assertRaisesRegex(preflight.GateError, 'invalid_project_metadata'):
            self.validate(self.root)

    def test_wrong_release_metadata_rejected(self):
        for key in ('upstream', 'dest-branch'):
            with self.subTest(key=key):
                root, _ = export(self.inventory, modern=True)
                root.find("project[@path='art']").set(key, 'refs/heads/main')
                with self.assertRaisesRegex(preflight.GateError, 'invalid_project_metadata'):
                    self.validate(root)

    def test_copyfile_child_metadata_rejected(self):
        child = self.root.find("project[@path='build/make']/copyfile")
        child.set('unexpected', 'value')
        with self.assertRaisesRegex(preflight.GateError, 'unexpected_project_child'):
            self.validate(self.root)

    def test_wrong_default_revision_rejected(self):
        self.root.find('default').set('revision', 'refs/heads/main')
        with self.assertRaisesRegex(preflight.GateError, 'invalid_default_metadata'):
            self.validate(self.root)


if __name__ == '__main__':
    unittest.main()
