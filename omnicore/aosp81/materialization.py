"""Read-only F0 checks of repo copyfile/linkfile materialization on isolated Linux.

The inventory must already have been validated against the pinned release
manifest. This module checks materialized paths, not Git object provenance.
It is not a security boundary against a concurrent writer to the checkout.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat
from typing import Mapping

BUFFER_SIZE = 1024 * 1024
Inventory = Mapping[str, tuple[str, str, tuple[tuple[str, str, str], ...]]]


class MaterializationError(RuntimeError):
    """The materialized checkout does not satisfy its source contract."""


def _parts(value: str) -> tuple[str, ...]:
    if not isinstance(value, str) or not value or '\\' in value or '\x00' in value:
        raise MaterializationError('unsafe_path')
    parts = tuple(value.split('/'))
    if any(p in ('', '.', '..', '.git') or p.startswith('.repo') for p in parts):
        raise MaterializationError('unsafe_path:' + value)
    return parts


def _parent(root: Path, parts: tuple[str, ...]) -> Path:
    current = root
    for part in parts:
        current = current / part
        mode = current.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise MaterializationError('symlink_path:' + str(current))
        if not stat.S_ISDIR(mode):
            raise MaterializationError('invalid_parent_type:' + str(current))
    return current


def _source(root: Path, parts: tuple[str, ...]) -> Path:
    path = _parent(root, parts[:-1]) / parts[-1]
    mode = path.lstat().st_mode
    if stat.S_ISLNK(mode):
        raise MaterializationError('symlink_path:' + str(path))
    if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
        raise MaterializationError('invalid_source_type:' + str(path))
    return path


def _stamp(s: os.stat_result) -> tuple[int, ...]:
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _compare_copy(source: Path, target: Path) -> None:
    if not stat.S_ISREG(source.lstat().st_mode) or not stat.S_ISREG(target.lstat().st_mode):
        raise MaterializationError('copyfile_not_regular:' + str(target))
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    with os.fdopen(os.open(source, flags), 'rb') as left, os.fdopen(os.open(target, flags), 'rb') as right:
        a, b = os.fstat(left.fileno()), os.fstat(right.fileno())
        if not (stat.S_ISREG(a.st_mode) and stat.S_ISREG(b.st_mode)):
            raise MaterializationError('copyfile_not_regular:' + str(target))
        if a.st_size != b.st_size:
            raise MaterializationError('copyfile_mismatch:' + str(target))
        while True:
            x, y = left.read(BUFFER_SIZE), right.read(BUFFER_SIZE)
            if x != y:
                raise MaterializationError('copyfile_mismatch:' + str(target))
            if not x:
                break
        if (_stamp(a) != _stamp(os.fstat(left.fileno())) or _stamp(b) != _stamp(os.fstat(right.fileno()))
                or _stamp(a) != _stamp(source.lstat()) or _stamp(b) != _stamp(target.lstat())):
            raise MaterializationError('copyfile_changed_during_check:' + str(target))


def verify_materializations(root: Path, inventory: Inventory) -> dict[str, int]:
    """Verify every declared copy/link, without changing checkout contents.

    Linux repo creates relative symlinks. Require the exact canonical relative
    target, not merely a different path with the same contents. Regular copy
    files are compared byte-for-byte, in bounded-size buffers. Symlink parents,
    special files, duplicate destinations and unsafe paths fail closed.
    """
    tasks: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
    destinations: set[tuple[str, ...]] = set()
    try:
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise MaterializationError('invalid_checkout_root')
        for project, (_, _, directives) in sorted(inventory.items()):
            project_parts = _parts(project)
            for kind, src, dest in directives:
                if kind not in ('copyfile', 'linkfile'):
                    raise MaterializationError('unknown_directive:' + kind)
                source_parts, dest_parts = project_parts + _parts(src), _parts(dest)
                if dest_parts in destinations:
                    raise MaterializationError('duplicate_destination:' + dest)
                destinations.add(dest_parts)
                tasks.append((kind, source_parts, dest_parts))
        counts = {'copyfiles': 0, 'linkfiles': 0}
        for kind, source_parts, dest_parts in tasks:
            source = _source(root, source_parts)
            target = _parent(root, dest_parts[:-1]) / dest_parts[-1]
            if kind == 'copyfile':
                _compare_copy(source, target)
                counts['copyfiles'] += 1
            else:
                if not stat.S_ISLNK(target.lstat().st_mode):
                    raise MaterializationError('linkfile_not_symlink:' + str(target))
                expected = os.path.relpath(source, target.parent)
                if os.readlink(target) != expected or target.resolve(strict=True) != source:
                    raise MaterializationError('linkfile_mismatch:' + str(target))
                counts['linkfiles'] += 1
        return counts
    except (OSError, ValueError, RuntimeError) as exc:
        if isinstance(exc, MaterializationError):
            raise
        raise MaterializationError('materialization_io_error:' + str(exc)) from exc
