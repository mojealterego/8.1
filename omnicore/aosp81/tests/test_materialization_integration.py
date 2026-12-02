"""F0 integration with real temporary Git repositories and materialized paths."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import preflight
import release_provenance


class MaterializationIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root/'.repo/manifests').mkdir(parents=True)
        (self.root/'.repo/manifest.xml').write_text('<manifest/>')
        manifest = ET.Element('manifest')
        ET.SubElement(manifest, 'remote', name='aosp', fetch='..')
        ET.SubElement(manifest, 'default', remote='aosp', revision='refs/tags/android-8.1.0_r1')
        self.repos = {}
        self.shas = {}
        for path in preflight.REQUIRED_PROJECT_DIRS:
            repo = self.root/path
            repo.mkdir(parents=True)
            name = 'platform/build' if path == 'build/make' else 'platform/'+path
            node = ET.SubElement(manifest, 'project', name=name, path=path)
            self.repos[name] = repo
            if path == 'frameworks/base':
                file = repo/'packages/SystemUI/Android.mk'
            elif path == 'build/make':
                file = repo/'core/root.mk'
                ET.SubElement(node, 'copyfile', src='core/root.mk', dest='Makefile')
                ET.SubElement(node, 'linkfile', src='core', dest='build/core')
            else:
                file = repo/'source.txt'
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(path+'\n')
            self.git(repo, 'init', '-q', '-b', 'main')
            self.git(repo, 'add', '.')
            self.git(repo, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
            self.git(repo, 'tag', 'android-8.1.0_r1')
            self.shas[path] = self.git(repo, 'rev-parse', 'HEAD').strip()
        (self.root/'Makefile').write_bytes((self.root/'build/make/core/root.mk').read_bytes())
        (self.root/'build/core').symlink_to('make/core', target_is_directory=True)
        data = ET.tostring(manifest)
        (self.root/'.repo/manifests/default.xml').write_bytes(data)
        self.blob = hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
        ET.SubElement(manifest, 'remote', name='omnicore-github', fetch='https://github.com/')
        for node in manifest.findall('project'):
            node.set('revision', self.shas[node.get('path')])
            if node.get('path') == 'frameworks/base':
                node.set('name', preflight.OWNER_NAME)
                node.set('remote', 'omnicore-github')
        self.lock = self.root/'locked.xml'
        self.lock.write_bytes(ET.tostring(manifest))

    @staticmethod
    def git(repo, *args):
        env = dict(os.environ, GIT_AUTHOR_DATE='2000-01-01T00:00:00Z', GIT_COMMITTER_DATE='2000-01-01T00:00:00Z')
        return subprocess.check_output(['git', '-C', str(repo), *args], text=True, env=env)

    def lookup(self, name, timeout):
        output = self.git(self.repos[name], 'ls-remote', '--exit-code', str(self.repos[name]), release_provenance.TAG, release_provenance.TAG+'^{}')
        return release_provenance.parse_release_refs(output)

    def check(self):
        with patch.object(preflight, 'UPSTREAM_MANIFEST_BLOB', self.blob), patch.object(preflight, 'OWNER_SHA', self.shas['frameworks/base']), patch.object(release_provenance, '_lookup', side_effect=self.lookup):
            return preflight.verify_checkout(self.root, self.lock)

    def test_gate_reports_materializations(self):
        result = self.check()
        self.assertEqual(result['verified_projects'], 7)
        self.assertEqual(result['verified_release_refs'], 6)
        self.assertEqual(result['verified_materializations'], {'copyfiles': 1, 'linkfiles': 1})

    def test_gate_rejects_tampered_copy_without_dirty_git(self):
        (self.root/'Makefile').write_text('tampered\n')
        with self.assertRaisesRegex(preflight.GateError, 'copyfile_mismatch'):
            self.check()

    def test_gate_rejects_missing_link(self):
        (self.root/'build/core').unlink()
        with self.assertRaisesRegex(preflight.GateError, 'materialization_io_error'):
            self.check()

if __name__ == '__main__':
    unittest.main()
