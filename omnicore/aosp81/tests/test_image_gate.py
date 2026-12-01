"""Structural fixtures, not Android builds or filesystem integrity checks."""
from pathlib import Path
import hashlib
import struct
import tempfile
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from verify_generic_build import ImageGateError, inspect_product_image


def sparse(chunks, blocks=256, major=1, block_size=4096):
    header = struct.pack('<I4H4I', 0xED26FF3A, major, 0, 28, 12,
                         block_size, blocks, len(chunks), 0)
    return header + b''.join(struct.pack('<2H2I', kind, 0, count, 12+len(data))+data
                             for kind, count, data in chunks)


class ImageGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        (self.out/'system').mkdir()
        (self.out/'system/build.prop').write_text('ro.build.version.release=8.1.0\nro.build.version.sdk=27\n')
        self.image = self.out/'system.img'
        self.valid = sparse([(0xCAC1, 1, bytes(4096)), (0xCAC2, 1, b'1234'),
                             (0xCAC3, 254, b''), (0xCAC4, 0, bytes(4))])
        self.image.write_bytes(self.valid)

    def test_android_sparse_image_structure_accepted_as_sanity_only(self):
        result = inspect_product_image(self.out)
        self.assertEqual(result['result'], 'SANITY_PASS')
        self.assertEqual(result['emulator_status'], 'NOT_TESTED')
        self.assertEqual(result['sha256'], hashlib.sha256(self.valid).hexdigest())
        self.assertEqual(result['size_bytes'], len(self.valid))

    def test_missing_image_blocked(self):
        self.image.unlink()
        with self.assertRaisesRegex(ImageGateError, 'missing_image'):
            inspect_product_image(self.out)

    def test_short_image_blocked(self):
        self.image.write_bytes(b'abc')
        with self.assertRaisesRegex(ImageGateError, 'image_too_small'):
            inspect_product_image(self.out)

    def test_unknown_image_format_blocked(self):
        self.image.write_bytes(b'x'*(1024*1024+10))
        with self.assertRaisesRegex(ImageGateError, 'invalid_image_format'):
            inspect_product_image(self.out)

    def test_wrong_android_api_blocked(self):
        (self.out/'system/build.prop').write_text('ro.build.version.release=8.1.0\nro.build.version.sdk=28\n')
        with self.assertRaisesRegex(ImageGateError, 'incorrect_android_version'):
            inspect_product_image(self.out)

    def test_magic_only_rejected(self):
        self.image.write_bytes(struct.pack('<I', 0xED26FF3A)+bytes(1024*1024))
        with self.assertRaisesRegex(ImageGateError, 'invalid_sparse_header'):
            inspect_product_image(self.out)

    def test_malformed_sparse_chunks_rejected(self):
        cases = [self.valid[:-1], self.valid+b'x', sparse([(0xCAC3, 255, b'')]),
                 sparse([(0xCAC3, 257, b'')]), sparse([(0xCAC1, 256, b'x')]),
                 sparse([(0xCAFF, 256, b'')]), sparse([(0xCAC2, 256, b'')]),
                 sparse([(0xCAC3, 255, b''), (0xCAC4, 1, bytes(4))])]
        for i, data in enumerate(cases):
            with self.subTest(case=i):
                self.image.write_bytes(data)
                with self.assertRaisesRegex(ImageGateError, 'invalid_sparse_chunk'):
                    inspect_product_image(self.out)

    def test_invalid_sparse_headers_rejected(self):
        for data in (sparse([(0xCAC3, 256, b'')], major=2),
                     sparse([(0xCAC3, 256, b'')], block_size=4095), self.valid[:20]):
            with self.subTest(data=data[:28]):
                self.image.write_bytes(data)
                with self.assertRaisesRegex(ImageGateError, 'invalid_sparse_header'):
                    inspect_product_image(self.out)

    def test_small_expanded_sparse_rejected(self):
        self.image.write_bytes(sparse([(0xCAC3, 1, b'')], blocks=1))
        with self.assertRaisesRegex(ImageGateError, 'image_too_small'):
            inspect_product_image(self.out)

    def test_parent_symlink_rejected(self):
        (self.out/'system').rename(self.out/'elsewhere')
        (self.out/'system').symlink_to(self.out/'elsewhere', target_is_directory=True)
        with self.assertRaisesRegex(ImageGateError, 'missing_build_prop'):
            inspect_product_image(self.out)

    def test_raw_ext4_magic_legacy_sanity(self):
        raw = bytearray(1024*1024)
        raw[1080:1082] = b'\x53\xef'
        self.image.write_bytes(raw)
        self.assertEqual(inspect_product_image(self.out)['result'], 'SANITY_PASS')


if __name__ == '__main__':
    unittest.main()
