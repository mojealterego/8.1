"""Read-only structural sanity check of an AOSP 8.1 generic system image.

SANITY_PASS checks sparse framing and available CRC32 or raw ext4 superblock
geometry, not filesystem contents, authenticity, build provenance or emulator boot.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import struct
import zlib
from typing import BinaryIO

SPARSE_MAGIC = bytes.fromhex('3aff26ed')
EXT4_MAGIC = bytes.fromhex('53ef')
MIN_IMAGE_BYTES = 1024 * 1024
MAX_SPARSE_BYTES = 16 * 1024**3
CRC_BUFFER = 1024 * 1024


class ImageGateError(RuntimeError):
    pass


def _read_prop(path: Path) -> dict[str, str]:
    d: dict[str, str] = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k,v=line.split('=',1)
            if k in d:
                raise ImageGateError('duplicate_build_property:' + k)
            d[k]=v
    return d


def _crc_data(handle: BinaryIO, count: int, crc: int) -> int:
    while count:
        data = handle.read(min(count, CRC_BUFFER))
        if not data:
            raise ImageGateError('invalid_sparse_chunk')
        crc = zlib.crc32(data, crc)
        count -= len(data)
    return crc


def _crc_repeat(pattern: bytes, count: int, crc: int) -> int:
    buf = pattern * (CRC_BUFFER // len(pattern))
    while count:
        n = min(count, len(buf))
        crc = zlib.crc32(buf[:n], crc)
        count -= n
    return crc


def _validate_ext4(handle: BinaryIO, size: int) -> None:
    handle.seek(1024)
    sb = handle.read(1024)
    if len(sb) != 1024 or sb[56:58] != EXT4_MAGIC:
        raise ImageGateError('invalid_image_format')
    def u32(offset: int) -> int:
        return struct.unpack_from('<I', sb, offset)[0]
    log_block, rev = u32(24), u32(76)
    if log_block > 6 or rev not in (0, 1):
        raise ImageGateError('invalid_ext4_geometry')
    block = 1024 << log_block
    blocks = u32(4)
    if rev == 1 and u32(96) & 0x80:
        blocks |= u32(0x150) << 32
    first, bpg, ipg, inodes = u32(20), u32(32), u32(40), u32(0)
    inode_size = 128 if rev == 0 else struct.unpack_from('<H', sb, 88)[0]
    if (first != (1 if block == 1024 else 0) or blocks <= first
            or not MIN_IMAGE_BYTES <= blocks * block <= size
            or not bpg or not ipg or not inodes or ipg > block * 8
            or not 128 <= inode_size <= block or inode_size & (inode_size - 1)):
        raise ImageGateError('invalid_ext4_geometry')
    groups = (blocks - first + bpg - 1) // bpg
    if inodes > groups * ipg:
        raise ImageGateError('invalid_ext4_geometry')


def _validate_sparse(handle: BinaryIO, size: int) -> str:
    """Check sparse v1 framing and supplied CRC32, with bounded memory and work."""
    header = handle.read(28)
    if len(header) != 28:
        raise ImageGateError('invalid_sparse_header')
    magic, major, _minor, file_hdr, chunk_hdr, block, blocks, chunks, checksum = struct.unpack('<I4H4I', header)
    if (magic != 0xED26FF3A or major != 1 or file_hdr < 28 or chunk_hdr < 12
            or file_hdr > size or block == 0 or block % 4 or blocks == 0
            or chunks == 0 or chunks > (size-file_hdr)//chunk_hdr):
        raise ImageGateError('invalid_sparse_header')
    if block * blocks < MIN_IMAGE_BYTES:
        raise ImageGateError('image_too_small')
    if block * blocks > MAX_SPARSE_BYTES:
        raise ImageGateError('image_too_large')
    handle.seek(file_hdr)
    produced = 0
    crc = 0
    has_crc = False
    full_crc = False
    for _ in range(chunks):
        start = handle.tell()
        entry = handle.read(12)
        if len(entry) != 12:
            raise ImageGateError('invalid_sparse_chunk')
        kind, _reserved, count, total = struct.unpack('<2H2I', entry)
        if kind == 0xCAC4:
            if count != 0:
                raise ImageGateError('invalid_sparse_chunk')
            payload = 4
        else:
            if count == 0 or count > blocks-produced:
                raise ImageGateError('invalid_sparse_chunk')
            if kind == 0xCAC1:
                payload = count * block
            elif kind == 0xCAC2:
                payload = 4
            elif kind == 0xCAC3:
                payload = 0
            else:
                raise ImageGateError('invalid_sparse_chunk')
            produced += count
        if total != chunk_hdr+payload or total > size-start:
            raise ImageGateError('invalid_sparse_chunk')
        handle.seek(start+chunk_hdr)
        if kind == 0xCAC1:
            crc = _crc_data(handle, payload, crc)
        elif kind == 0xCAC2:
            pattern = handle.read(4)
            if len(pattern) != 4:
                raise ImageGateError('invalid_sparse_chunk')
            crc = _crc_repeat(pattern, count * block, crc)
        elif kind == 0xCAC3:
            crc = _crc_repeat(b'\0', count * block, crc)
        else:
            has_crc = True
            full_crc = produced == blocks
            if handle.read(4) != struct.pack('<I', crc):
                raise ImageGateError('sparse_crc_mismatch')
        handle.seek(start+total)
    if produced != blocks or handle.tell() != size:
        raise ImageGateError('invalid_sparse_chunk')
    if checksum and checksum != crc:
        raise ImageGateError('sparse_crc_mismatch')
    if checksum or full_crc:
        return 'VERIFIED'
    return 'PARTIAL' if has_crc else 'NOT_PRESENT'


def inspect_product_image(out_dir: Path) -> dict:
    out_dir=out_dir.resolve(strict=True)
    image=out_dir/'system.img'
    prop=out_dir/'system/build.prop'
    if not image.is_file() or image.is_symlink():
        raise ImageGateError('missing_image')
    size = image.stat().st_size
    if size < 4:
        raise ImageGateError('image_too_small')
    if prop.parent.is_symlink() or not prop.is_file() or prop.is_symlink():
        raise ImageGateError('missing_build_prop')
    properties=_read_prop(prop)
    if (properties.get('ro.build.version.sdk') != '27'
            or properties.get('ro.build.version.release') != '8.1.0'):
        raise ImageGateError('incorrect_android_version')
    hash_obj=hashlib.sha256()
    crc_status = 'NOT_APPLICABLE'
    with image.open('rb') as handle:
        prefix=handle.read(1082)
        if prefix[:4] == SPARSE_MAGIC:
            handle.seek(0)
            crc_status = _validate_sparse(handle, size)
        else:
            if size < MIN_IMAGE_BYTES:
                raise ImageGateError('image_too_small')
            _validate_ext4(handle, size)
        handle.seek(0)
        for buf in iter(lambda: handle.read(4*1024*1024), b''):
            hash_obj.update(buf)
    return {
        'gate':'F1_IMAGE_SANITY', 'result':'SANITY_PASS',
        'sha256':hash_obj.hexdigest(), 'size_bytes':size,
        'sparse_crc_status':crc_status, 'android_api':27, 'emulator_status':'NOT_TESTED',
        'hardware_status':'BLOCKED',
    }


def main(argv: list[str] | None=None) -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--product-out',type=Path,required=True)
    args=p.parse_args(argv)
    try:
        result=inspect_product_image(args.product_out)
    except (OSError, ImageGateError, ValueError) as exc:
        print(json.dumps({'gate':'F1_IMAGE_SANITY','result':'BLOCKED','reason':str(exc)},sort_keys=True))
        return 2
    print(json.dumps(result,sort_keys=True))
    return 0


if __name__=='__main__':
    sys.exit(main())
