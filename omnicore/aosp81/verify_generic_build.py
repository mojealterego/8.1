"""Read-only structural sanity check of an AOSP 8.1 generic system image.

SANITY_PASS checks sparse framing or raw ext4 magic, not filesystem contents,
CRC integrity, build provenance, reproducibility or emulator boot.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import struct
from typing import BinaryIO

SPARSE_MAGIC = bytes.fromhex('3aff26ed')
EXT4_MAGIC = bytes.fromhex('53ef')
MIN_IMAGE_BYTES = 1024 * 1024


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


def _validate_sparse(handle: BinaryIO, size: int) -> None:
    """Validate sparse v1 framing without expanding image data or checking CRC."""
    header = handle.read(28)
    if len(header) != 28:
        raise ImageGateError('invalid_sparse_header')
    magic, major, _minor, file_hdr, chunk_hdr, block, blocks, chunks, _crc = struct.unpack('<I4H4I', header)
    if (magic != 0xED26FF3A or major != 1 or file_hdr < 28 or chunk_hdr < 12
            or file_hdr > size or block == 0 or block % 4 or blocks == 0
            or chunks == 0 or chunks > (size-file_hdr)//chunk_hdr):
        raise ImageGateError('invalid_sparse_header')
    if block * blocks < MIN_IMAGE_BYTES:
        raise ImageGateError('image_too_small')
    handle.seek(file_hdr)
    produced = 0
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
        handle.seek(start+total)
    if produced != blocks or handle.tell() != size:
        raise ImageGateError('invalid_sparse_chunk')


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
    with image.open('rb') as handle:
        prefix=handle.read(1082)
        if prefix[:4] == SPARSE_MAGIC:
            handle.seek(0)
            _validate_sparse(handle, size)
        else:
            if size < MIN_IMAGE_BYTES:
                raise ImageGateError('image_too_small')
            if prefix[1080:1082] != EXT4_MAGIC:
                raise ImageGateError('invalid_image_format')
        handle.seek(0)
        for buf in iter(lambda: handle.read(4*1024*1024), b''):
            hash_obj.update(buf)
    return {
        'gate':'F1_IMAGE_SANITY', 'result':'SANITY_PASS',
        'sha256':hash_obj.hexdigest(), 'size_bytes':size,
        'android_api':27, 'emulator_status':'NOT_TESTED',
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
