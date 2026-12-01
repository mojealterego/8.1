"""Structural fixtures, not Android builds or filesystem integrity checks."""
from pathlib import Path
import hashlib
import struct
import zlib
import tempfile
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from verify_generic_build import ImageGateError, inspect_product_image


def sparse(chunks, blocks=256, major=1, block_size=4096, checksum=0):
    header = struct.pack('<I4H4I', 0xED26FF3A, major, 0, 28, 12,
                         block_size, blocks, len(chunks), checksum)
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
                             (0xCAC3, 254, b''), (0xCAC4, 0, struct.pack('<I', zlib.crc32(bytes(4096)+b'1234'*1024+bytes(254*4096))))])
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

    def test_sparse_crc_integrity(self):
        raw = b'abcd'*1024
        expanded = raw + b'1234'*1024 + bytes(254*4096)
        crc = zlib.crc32(expanded)
        chunks = [(0xCAC1, 1, raw), (0xCAC4, 0, struct.pack('<I', zlib.crc32(raw))),
                  (0xCAC2, 1, b'1234'), (0xCAC3, 254, b''),
                  (0xCAC4, 0, struct.pack('<I', crc))]
        self.image.write_bytes(sparse(chunks, checksum=crc))
        self.assertEqual(inspect_product_image(self.out)['sparse_crc_status'], 'VERIFIED')
        for data in (sparse(chunks, checksum=crc^1),
                     sparse([(0xCAC1, 1, b'xbcd'+raw[4:])]+chunks[1:], checksum=crc),
                     sparse(chunks[:-1]+[(0xCAC4, 0, bytes(4))])):
            with self.subTest(data=data[:32]):
                self.image.write_bytes(data)
                with self.assertRaisesRegex(ImageGateError, 'sparse_crc_mismatch'):
                    inspect_product_image(self.out)

    def test_sparse_without_crc_explicitly_unverified(self):
        self.image.write_bytes(sparse([(0xCAC3, 256, b'')]))
        self.assertEqual(inspect_product_image(self.out)['sparse_crc_status'], 'NOT_PRESENT')

    def test_prefix_crc_is_not_full_image_verification(self):
        data = bytes(4096)
        self.image.write_bytes(sparse([(0xCAC1, 1, data),
            (0xCAC4, 0, struct.pack('<I', zlib.crc32(data))), (0xCAC3, 255, b'')]))
        self.assertEqual(inspect_product_image(self.out)['sparse_crc_status'], 'PARTIAL')

    def test_sparse_logical_size_limit(self):
        self.image.write_bytes(sparse([(0xCAC3, 4194305, b'')], blocks=4194305))
        with self.assertRaisesRegex(ImageGateError, 'image_too_large'):
            inspect_product_image(self.out)

    def test_raw_ext4_geometry(self):
        raw = bytearray(1024*1024)
        for offset, value in ((0, 64), (4, 256), (20, 0), (24, 2),
                              (32, 256), (40, 64), (76, 1)):
            struct.pack_into('<I', raw, 1024+offset, value)
        struct.pack_into('<H', raw, 1024+56, 0xEF53)
        struct.pack_into('<H', raw, 1024+88, 256)
        self.image.write_bytes(raw)
        self.assertEqual(inspect_product_image(self.out)['result'], 'SANITY_PASS')
        for offset, value in ((0, 0), (4, 257), (20, 1), (24, 7), (32, 0), (40, 0), (76, 2), (88, 129)):
            with self.subTest(offset=offset):
                invalid = bytearray(raw)
                struct.pack_into('<I' if offset != 88 else '<H', invalid, 1024+offset, value)
                self.image.write_bytes(invalid)
                with self.assertRaisesRegex(ImageGateError, 'invalid_ext4_geometry'):
                    inspect_product_image(self.out)
        raw = bytearray(1024*1024)
        raw[1080:1082] = b'\x53\xef'
        self.image.write_bytes(raw)
        with self.assertRaisesRegex(ImageGateError, 'invalid_ext4_geometry'):
            inspect_product_image(self.out)


if __name__ == '__main__':
    unittest.main()
