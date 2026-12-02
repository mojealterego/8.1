"""Deterministic release-ref contract tests, including actual Git tag transport."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_provenance as provenance

A = 'a' * 40
B = 'b' * 40
C = 'c' * 40
TAG = 'refs/tags/android-8.1.0_r1'


class ReleaseProvenanceTests(unittest.TestCase):
    def test_lightweight_and_annotated_tags(self):
        self.assertEqual(provenance.parse_release_refs(f'{A}\t{TAG}\n'), A)
        self.assertEqual(provenance.parse_release_refs(f'{A}\t{TAG}\n{B}\t{TAG}^{{}}\n'), B)

    def test_invalid_ref_output_rejected(self):
        for output in ('', f'{A}\trefs/heads/main\n', f'{A}\t{TAG}^{{}}\n',
                       f'{A}\t{TAG}\n{A}\t{TAG}\n', f'bad\t{TAG}\n',
                       f'{A}\t{TAG}\n{B}\trefs/heads/main\n'):
            with self.subTest(output=output), self.assertRaises(provenance.ProvenanceError):
                provenance.parse_release_refs(output)

    def test_exact_inventory_release_match(self):
        inventory = {'frameworks/base': ('mojealterego/OmniCore-Revolution-System-8.1', 'omnicore-github', ()),
                     'art': ('platform/art', 'aosp', ()), 'build/make': ('platform/build', 'aosp', ())}
        mapping = {'frameworks/base': C, 'art': A, 'build/make': B}
        with patch.object(provenance, '_lookup', side_effect=[A, B]) as lookup:
            self.assertEqual(provenance.verify_release_revisions(mapping, inventory, owner_sha=C), 2)
            self.assertEqual([x.args[0] for x in lookup.call_args_list], ['platform/art', 'platform/build'])
        with patch.object(provenance, '_lookup', return_value=B):
            with self.assertRaisesRegex(provenance.ProvenanceError, 'release_revision_mismatch:art'):
                provenance.verify_release_revisions(mapping, inventory, owner_sha=C)

    def test_missing_extra_or_untrusted_projects(self):
        inventory = {'frameworks/base': ('mojealterego/OmniCore-Revolution-System-8.1', 'omnicore-github', ())}
        for mapping in ({}, {'frameworks/base': C, 'extra': A}, {'frameworks/base': A}):
            with self.subTest(mapping=mapping), self.assertRaises(provenance.ProvenanceError):
                provenance.verify_release_revisions(mapping, inventory, owner_sha=C)
        inventory['art'] = ('platform/art', 'evil', ())
        with self.assertRaisesRegex(provenance.ProvenanceError, 'untrusted_release_project'):
            provenance.verify_release_revisions({'frameworks/base': C, 'art': A}, inventory, owner_sha=C)

    def test_network_failure_fails_closed(self):
        with patch.object(provenance.subprocess, 'check_output', side_effect=subprocess.TimeoutExpired('git', 1)):
            with self.assertRaisesRegex(provenance.ProvenanceError, 'release_lookup_failed'):
                provenance._lookup('platform/art', 1)

    def test_url_and_environment_isolation(self):
        with patch.dict(os.environ, {'GIT_CONFIG_COUNT': '1', 'GIT_SSL_NO_VERIFY': '1', 'HTTPS_PROXY': 'http://example.invalid'}):
            with patch.object(provenance.subprocess, 'check_output', return_value=f'{A}\t{TAG}\n') as run:
                self.assertEqual(provenance._lookup('platform/art', 3), A)
                args, kwargs = run.call_args
                self.assertIn('https://android.googlesource.com/platform/art', args[0])
                self.assertNotIn('GIT_SSL_NO_VERIFY', kwargs['env'])
                self.assertNotIn('HTTPS_PROXY', kwargs['env'])
                self.assertNotIn('GIT_CONFIG_COUNT', kwargs['env'])
                self.assertIn('http.sslVerify=true', args[0])
                self.assertIn('http.followRedirects=false', args[0])
        for name in ('../art', 'https://evil.invalid/repo', 'platform/../art', '-x', 'platform/a?x=1', 'platform//art'):
            with self.subTest(name=name), self.assertRaisesRegex(provenance.ProvenanceError, 'untrusted_release_project'):
                provenance._lookup(name, 1)

    def test_deadline_and_failure_do_not_continue(self):
        inventory = {'frameworks/base': ('mojealterego/OmniCore-Revolution-System-8.1', 'omnicore-github', ()),
                     'art': ('platform/art', 'aosp', ()), 'build/make': ('platform/build', 'aosp', ())}
        mapping = {'frameworks/base': C, 'art': A, 'build/make': B}
        with patch.object(provenance.time, 'monotonic', side_effect=[0, 901]), patch.object(provenance, '_lookup') as lookup:
            with self.assertRaisesRegex(provenance.ProvenanceError, 'release_deadline_exceeded'):
                provenance.verify_release_revisions(mapping, inventory, owner_sha=C)
            lookup.assert_not_called()

    def test_actual_git_annotated_release_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)/'upstream'
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(repo), *args], text=True)
            git('init', '-q', '-b', 'main')
            (repo/'src').write_text('release\n')
            git('add', 'src')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'release')
            release = git('rev-parse', 'HEAD').strip()
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'tag', '-a', 'android-8.1.0_r1', '-m', 'release')
            (repo/'src').write_text('later\n')
            git('add', 'src')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'later')
            later = git('rev-parse', 'HEAD').strip()
            result = git('ls-remote', '--exit-code', str(repo), TAG, TAG+'^{}')
            self.assertEqual(provenance.parse_release_refs(result), release)
            self.assertNotEqual(provenance.parse_release_refs(result), later)
            inventory = {'frameworks/base': ('mojealterego/OmniCore-Revolution-System-8.1', 'omnicore-github', ()), 'art': ('platform/art', 'aosp', ())}
            with patch.object(provenance, '_lookup', side_effect=lambda *args: provenance.parse_release_refs(git('ls-remote', '--exit-code', str(repo), TAG, TAG+'^{}'))):
                self.assertEqual(provenance.verify_release_revisions({'frameworks/base': C, 'art': release}, inventory, owner_sha=C), 1)
                with self.assertRaisesRegex(provenance.ProvenanceError, 'release_revision_mismatch'):
                    provenance.verify_release_revisions({'frameworks/base': C, 'art': later}, inventory, owner_sha=C)

class PreflightProvenanceTests(unittest.TestCase):
    def test_gate_requires_upstream_revision_match(self):
        import preflight
        import hashlib
        from xml.etree import ElementTree as ET
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'.repo/manifests').mkdir(parents=True)
            (root/'.repo/manifest.xml').write_text('<manifest/>')
            upstream = ET.Element('manifest')
            ET.SubElement(upstream, 'remote', name='aosp', fetch='..')
            ET.SubElement(upstream, 'default', remote='aosp')
            for path in preflight.REQUIRED_PROJECT_DIRS:
                (root/path).mkdir(parents=True, exist_ok=True)
                ET.SubElement(upstream, 'project', name='platform/'+path, path=path)
            data = ET.tostring(upstream)
            (root/'.repo/manifests/default.xml').write_bytes(data)
            blob = hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
            ET.SubElement(upstream, 'remote', name='omnicore-github', fetch='https://github.com/')
            for node in upstream.findall('project'):
                node.set('revision', A)
                if node.get('path') == 'frameworks/base':
                    node.set('name', preflight.OWNER_NAME)
                    node.set('remote', 'omnicore-github')
                    node.set('revision', preflight.OWNER_SHA)
            lock = root/'lock.xml'
            lock.write_bytes(ET.tostring(upstream))
            systemui = root/'frameworks/base/packages/SystemUI'
            systemui.mkdir(parents=True)
            (systemui/'Android.mk').touch()
            with patch.object(preflight, 'UPSTREAM_MANIFEST_BLOB', blob), patch.object(preflight, '_git_head', side_effect=lambda p: preflight.OWNER_SHA if p.name == 'base' else A):
                with patch.object(provenance, '_lookup', return_value=B):
                    with self.assertRaisesRegex(preflight.GateError, 'release_revision_mismatch'):
                        preflight.verify_checkout(root, lock)
                with patch.object(provenance, '_lookup', return_value=A):
                    report = preflight.verify_checkout(root, lock)
                    self.assertEqual(report['verified_release_refs'], len(preflight.REQUIRED_PROJECT_DIRS)-1)
                    self.assertEqual(report['result'], 'PASS')
                with patch.object(provenance, '_lookup', side_effect=provenance.ProvenanceError('release_lookup_failed')):
                    with self.assertRaisesRegex(preflight.GateError, 'release_lookup_failed'):
                        preflight.verify_checkout(root, lock)


if __name__ == '__main__':
    unittest.main()
