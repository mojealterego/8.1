"""Tests for safe non-destructive staged installation into a real AOSP checkout."""
from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from install_overlay import OverlayError, install_overlay
from snn_overlay import SNN_FILES


class OverlayInstallationTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.aosp = Path(self.t.name)/'aosp'
        self.aosp.mkdir()
        self.overlay = Path(self.t.name)/'omnicore/aosp81/product'
        self.native = Path(self.t.name)/'omnicore/native/snn'
        for name in SNN_FILES:
            path = self.native/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name + '\n')
        (self.native/'src/weights.inc').write_text('untrusted generated file')
        self.target = self.overlay/'packages/apps/OmniCoreHome'
        self.target.mkdir(parents=True)
        (self.target/'Android.mk').write_text('LOCAL_PACKAGE_NAME := OmniCoreHome\n')
        second = self.overlay/'device/omnicore/generic'
        second.mkdir(parents=True)
        (second/'AndroidProducts.mk').write_text('PRODUCT_MAKEFILES := valid\n')

    def call(self, apply=False):
        with patch('install_overlay.verify_checkout', return_value={'result':'PASS'}):
            return install_overlay(self.aosp, self.overlay, lock_path=self.aosp/'locked.xml', apply=apply)

    def test_dry_run_does_not_write(self):
        result = self.call()
        self.assertEqual(result['mode'],'DRY_RUN')
        self.assertEqual(result['actions'],['CREATE', 'CREATE', 'CREATE'])
        self.assertFalse((self.aosp/'packages').exists())

    def test_apply_copies_three_component_directories(self):
        result = self.call(apply=True)
        self.assertEqual(result['mode'],'APPLIED')
        self.assertTrue((self.aosp/'packages/apps/OmniCoreHome/Android.mk').is_file())
        self.assertTrue((self.aosp/'device/omnicore/generic/AndroidProducts.mk').is_file())
        service = self.aosp/'packages/apps/OmniCoreSnn'
        self.assertEqual({str(p.relative_to(service)) for p in service.rglob('*') if p.is_file()},set(SNN_FILES))
        for name in SNN_FILES:
            self.assertEqual((service/name).read_bytes(),(self.native/name).read_bytes())

    def test_apply_twice_is_idempotent(self):
        self.call(apply=True)
        report = self.call(apply=True)
        self.assertEqual(report['actions'],['UNCHANGED', 'UNCHANGED', 'UNCHANGED'])

    def test_refuses_existing_conflicting_files(self):
        self.call(apply=True)
        (self.aosp/'packages/apps/OmniCoreHome/Android.mk').write_text('NOT THE SAME\n')
        with self.assertRaisesRegex(OverlayError,'conflict'):
            self.call(apply=True)
        self.assertEqual((self.aosp/'packages/apps/OmniCoreHome/Android.mk').read_text(),'NOT THE SAME\n')

    def test_refuses_symlink_parent_directory(self):
        outside = Path(self.t.name)/'outside'
        outside.mkdir()
        (self.aosp/'packages').symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(OverlayError,'symlink'):
            self.call(apply=True)
        self.assertEqual(list(outside.iterdir()),[])

    def test_missing_native_source_fails_before_any_installation(self):
        (self.native/'src/snn.c').unlink()
        with self.assertRaisesRegex(ValueError,'missing_snn_source'):
            self.call(apply=True)
        self.assertFalse((self.aosp/'packages').exists())

    def test_symlink_native_source_fails_before_any_installation(self):
        path = self.native/'src/snn.c'
        path.unlink()
        path.symlink_to(self.native/'src/snn.h')
        with self.assertRaisesRegex(ValueError,'symlink_snn_source'):
            self.call(apply=True)
        self.assertFalse((self.aosp/'packages').exists())

    def test_conflict_service_prevents_other_components(self):
        service = self.aosp/'packages/apps/OmniCoreSnn'
        service.mkdir(parents=True)
        (service/'Android.mk').write_text('existing')
        with self.assertRaisesRegex(OverlayError,'conflict'):
            self.call(apply=True)
        self.assertFalse((self.aosp/'packages/apps/OmniCoreHome').exists())
        self.assertFalse((self.aosp/'device').exists())
        self.assertEqual((service/'Android.mk').read_text(),'existing')

    def test_fails_closed_when_source_gate_missing(self):
        with self.assertRaises(Exception):
            install_overlay(self.aosp, self.overlay, lock_path=self.aosp/'missing.lock', apply=True)
        self.assertFalse((self.aosp/'packages').exists())

if __name__=='__main__':
    unittest.main()
