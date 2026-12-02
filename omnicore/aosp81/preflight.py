"""OmniCore 8.1 source gate: local override and all pinned AOSP checkouts.

Checks local source revisions and official upstream release-tag references.
It never claims AOSP builds or emulator boots and never downloads/changes code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from xml.etree import ElementTree as ET

from git_checkout import CheckoutError, checked_head
from release_provenance import ProvenanceError, verify_release_revisions
from materialization import MaterializationError, verify_materializations

OWNER_SHA = '4a9acdc305c27336f8ef74505800bcc541f6052e'
OWNER_NAME = 'mojealterego/OmniCore-Revolution-System-8.1'
RELEASE_TAG = 'refs/tags/android-8.1.0_r1'
UPSTREAM_MANIFEST_BLOB = 'db59d0d1005e159ea18559d744e9635e6a02883f'
MAX_MANIFEST_BYTES = 8_000_000
Inventory = dict[str, tuple[str, str, tuple[tuple[str, str, str], ...]]]
REQUIRED_PROJECT_DIRS = (
    'frameworks/base', 'art', 'bionic', 'system/core',
    'frameworks/native', 'build/make', 'libcore',
)
SHA_RE = re.compile(r'[a-f0-9]{40}\Z')


class GateError(RuntimeError):
    """Fail closed when a source invariant cannot be proven."""


def _read_manifest(path: Path) -> bytes:
    with path.open('rb') as handle:
        contents = handle.read(MAX_MANIFEST_BYTES + 1)
    if len(contents) > MAX_MANIFEST_BYTES:
        raise GateError('manifest_too_large')
    return contents


def _parse_manifest(contents: bytes) -> ET.Element:
    try:
        text = contents.decode('utf-8-sig')
    except UnicodeError as exc:
        raise GateError('invalid_xml_encoding') from exc
    if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        raise GateError('DTD_not_allowed')
    try:
        node = ET.fromstring(text)
    except ET.ParseError as exc:
        raise GateError('invalid_xml') from exc
    if node.tag != 'manifest':
        raise GateError('not_a_manifest')
    return node


def _xml(path: Path) -> ET.Element:
    return _parse_manifest(_read_manifest(path))


def validate_manifest(path: Path) -> None:
    """Validate the owner fork replacement snippet, not the complete AOSP manifest."""
    root = _xml(path)
    remote = root.findall('remote')
    removal = root.findall('remove-project')
    projects = root.findall('project')
    if (len(remote) != 1 or remote[0].get('name') != 'omnicore-github'
            or remote[0].get('fetch') != 'https://github.com/'):
        raise GateError('untrusted_remote')
    if len(removal) != 1 or removal[0].get('name') != 'platform/frameworks/base':
        raise GateError('incorrect_upstream_removal')
    if len(projects) != 1:
        raise GateError('unexpected_projects')
    if len(root) != 3:
        raise GateError('unknown_manifest_items')
    project = projects[0]
    expected = ('mojealterego/OmniCore-Revolution-System-8.1', 'frameworks/base', 'omnicore-github', OWNER_SHA)
    actual = tuple(project.get(x) for x in ('name', 'path', 'remote', 'revision'))
    if actual != expected or list(project):
        raise GateError('unpinned_or_untrusted_project')


def _safe_rel_path(value: str) -> bool:
    if not value or '\\' in value or '\x00' in value or value.startswith('/'):
        return False
    p = PurePosixPath(value)
    return all(c not in ('', '.', '..', '.repo', '.git') and not c.startswith('.repo') for c in value.split('/')) and str(p) == value


def _project_identity(project: ET.Element, default_remote: str) -> tuple[str, str, tuple[tuple[str, str, str], ...]]:
    links = []
    for child in project:
        src, dest = child.get('src', ''), child.get('dest', '')
        if (child.tag not in ('copyfile', 'linkfile') or set(child.attrib) != {'src', 'dest'}
                or list(child) or not _safe_rel_path(src) or not _safe_rel_path(dest)):
            raise GateError('unexpected_project_child')
        links.append((child.tag, src, dest))
    return project.get('name', ''), project.get('remote', default_remote), tuple(sorted(links))


def load_upstream_inventory(path: Path, *, expected_blob: str | None = None) -> Inventory:
    """Use the exact upstream release manifest, including notdefault projects."""
    contents = _read_manifest(path)
    blob = hashlib.sha1(f'blob {len(contents)}\0'.encode() + contents).hexdigest()
    if blob != (UPSTREAM_MANIFEST_BLOB if expected_blob is None else expected_blob):
        raise GateError('upstream_manifest_blob_mismatch')
    root = _parse_manifest(contents)
    inventory: Inventory = {}
    for project in root.findall('project'):
        relative = project.get('path') or project.get('name', '')
        if not _safe_rel_path(relative) or relative in inventory:
            raise GateError('invalid_upstream_project_path:' + relative)
        inventory[relative] = _project_identity(project, 'aosp')
    if inventory.get('frameworks/base') != ('platform/frameworks/base', 'aosp', ()):
        raise GateError('invalid_upstream_owner_project')
    inventory['frameworks/base'] = (OWNER_NAME, 'omnicore-github', ())
    if set(REQUIRED_PROJECT_DIRS) - inventory.keys():
        raise GateError('invalid_upstream_inventory')
    return inventory


def validate_lock_manifest(path: Path, *, expected_inventory: Inventory) -> dict[str, str]:
    return _validate_lock(_read_manifest(path), expected_inventory)


def _validate_export_envelope(root: ET.Element, expected_inventory: Inventory) -> None:
    """Accept only the flat release lock envelope emitted for this AOSP tree."""
    if root.attrib:
        raise GateError('invalid_manifest_root')
    if any(child.tag not in ('remote', 'default', 'project', 'repo-hooks', 'notice') for child in root):
        raise GateError('unresolved_manifest')
    notices = root.findall('notice')
    if len(notices) > 1 or any(n.attrib or list(n) for n in notices):
        raise GateError('unresolved_manifest')
    hooks = root.findall('repo-hooks')
    expected_hooks = expected_inventory.get('tools/repohooks', ())[:2] == ('platform/tools/repohooks', 'aosp')
    if len(hooks) != int(expected_hooks):
        raise GateError('invalid_repo_hooks')
    if hooks:
        hook = hooks[0]
        if (set(hook.attrib) != {'in-project', 'enabled-list'} or list(hook)
                or hook.get('in-project') != 'platform/tools/repohooks'
                or hook.get('enabled-list', '').split() != ['pre-upload']):
            raise GateError('invalid_repo_hooks')


def _validate_export_metadata(project: ET.Element, revision: str) -> None:
    allowed = {'name', 'path', 'remote', 'revision', 'upstream', 'dest-branch',
               'groups', 'clone-depth', 'sync-c', 'sync-s', 'sync-tags'}
    if set(project.attrib) - allowed:
        raise GateError('invalid_project_metadata')
    for key in ('upstream', 'dest-branch'):
        if key in project.attrib and project.get(key) not in (RELEASE_TAG, revision):
            raise GateError('invalid_project_metadata')
    for key in ('sync-c', 'sync-s', 'sync-tags'):
        if key in project.attrib and project.get(key) not in ('true', 'false'):
            raise GateError('invalid_project_metadata')
    depth = project.get('clone-depth')
    if depth is not None and not re.fullmatch(r'[1-9][0-9]{0,8}', depth):
        raise GateError('invalid_project_metadata')


def _validate_lock(contents: bytes, expected_inventory: Inventory) -> dict[str, str]:
    """Require exact inventory/identity and explicit Git SHA for every project."""
    root = _parse_manifest(contents)
    _validate_export_envelope(root, expected_inventory)
    defaults = root.findall('default')
    if len(defaults) > 1:
        raise GateError('unresolved_manifest')
    default_remote = defaults[0].get('remote', '') if defaults else ''
    if defaults:
        default = defaults[0]
        if (set(default.attrib) - {'remote', 'revision', 'sync-j'} or list(default)
                or default_remote not in ('', 'aosp')
                or default.get('revision', RELEASE_TAG) != RELEASE_TAG
                or not re.fullmatch(r'[1-9][0-9]{0,8}', default.get('sync-j', '4'))):
            raise GateError('invalid_default_metadata')
    remotes = root.findall('remote')
    for name, fetch in (('omnicore-github', 'https://github.com/'), ('aosp', '..')):
        matches = [remote for remote in remotes if remote.get('name') == name]
        if len(matches) != 1 or matches[0].get('fetch') != fetch:
            raise GateError('owner_remote_mismatch' if name == 'omnicore-github' else 'upstream_remote_mismatch')
        remote = matches[0]
        allowed = {'name', 'fetch', 'review'} if name == 'aosp' else {'name', 'fetch'}
        if (set(remote.attrib) - allowed or list(remote)
                or ('review' in remote.attrib and remote.get('review') != 'https://android-review.googlesource.com/')):
            raise GateError('invalid_remote_metadata')
    if len(remotes) != 2:
        raise GateError('unexpected_manifest_remote')
    mapping: dict[str, str] = {}
    identities: Inventory = {}
    for project in root.findall('project'):
        target_path = project.get('path') or project.get('name', '')
        revision = project.get('revision', '')
        if not _safe_rel_path(target_path):
            raise GateError('unsafe_project_path:' + target_path)
        if target_path in mapping:
            raise GateError('duplicate_project_path:' + target_path)
        if not SHA_RE.fullmatch(revision):
            raise GateError('unpinned_revision:' + target_path)
        _validate_export_metadata(project, revision)
        mapping[target_path] = revision
        identities[target_path] = _project_identity(project, default_remote)
    missing = sorted(expected_inventory.keys() - mapping.keys())
    extra = sorted(mapping.keys() - expected_inventory.keys())
    if missing or extra:
        raise GateError('inventory_mismatch:missing=' + ','.join(missing) + ';extra=' + ','.join(extra))
    for relative, expected in expected_inventory.items():
        if identities[relative] != expected:
            raise GateError('project_identity_mismatch:' + relative)
    if mapping.get('frameworks/base') != OWNER_SHA:
        raise GateError('owner_fork_mismatch')
    return mapping


def _git_head(project: Path) -> str:
    try:
        return checked_head(project)
    except CheckoutError as exc:
        raise GateError(str(exc) + ':' + str(project)) from exc


def verify_checkout(root: Path, lock_path: Path | None = None) -> dict:
    """Check exact release inventory, local Git HEADs and official release refs."""
    root = root.resolve(strict=True)
    missing = [name for name in REQUIRED_PROJECT_DIRS if not (root / name).is_dir()]
    if missing:
        raise GateError('incomplete_aosp:' + ','.join(missing))
    if lock_path is None:
        raise GateError('lock_required')
    if not (root / '.repo/manifest.xml').is_file():
        raise GateError('repo_checkout_marker_missing')
    inventory = load_upstream_inventory(root / '.repo/manifests/default.xml')
    lock_contents = _read_manifest(lock_path)
    mapping = _validate_lock(lock_contents, inventory)
    # Detect symlinks/missing directories for ALL projects before Git SHA checks.
    for relative in mapping:
        project = root / relative
        if not project.is_dir():
            raise GateError('project_missing:' + relative)
        # Reject symlinked directory components, not only symlinked final paths.
        partial = root
        for segment in relative.split('/'):
            partial = partial / segment
            if partial.is_symlink():
                raise GateError('symlink_project_path:' + relative)
        if not project.resolve().is_relative_to(root):
            raise GateError('project_escapes_checkout:' + relative)
    for relative, expected_sha in mapping.items():
        project = root / relative
        head = _git_head(project)
        if head != expected_sha:
            raise GateError('head_mismatch:' + relative + ':' + head)
    if not (root / 'frameworks/base/packages/SystemUI/Android.mk').is_file():
        raise GateError('framework_systemui_missing')
    try:
        verified_materializations = verify_materializations(root, inventory)
    except MaterializationError as exc:
        raise GateError(str(exc)) from exc
    try:
        verified_refs = verify_release_revisions(mapping, inventory, owner_sha=OWNER_SHA)
    except ProvenanceError as exc:
        raise GateError(str(exc)) from exc
    return {
        'gate': 'F0_SOURCE_PINNED_CHECKOUT', 'result': 'PASS',
        'framework_commit': OWNER_SHA,
        'verified_projects': len(mapping),
        'verified_release_refs': verified_refs,
        'verified_materializations': verified_materializations,
        'lock_sha256': hashlib.sha256(lock_contents).hexdigest(),
        'build_status': 'NOT_TESTED', 'emulator_status': 'NOT_TESTED',
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest', type=Path, required=True, help='Owner local manifest snippet')
    p.add_argument('--aosp', type=Path, help='Full repo-sync checkout')
    p.add_argument('--lock', type=Path, help='Resolved commit-locked manifest from repo manifest -r')
    args = p.parse_args(argv)
    try:
        validate_manifest(args.manifest)
        if args.aosp is None:
            if args.lock is not None:
                raise GateError('aosp_required_with_lock')
            result = {'gate': 'F0_MANIFEST_ONLY', 'result': 'PASS',
                      'build_status': 'NOT_TESTED', 'emulator_status': 'NOT_TESTED'}
        else:
            result = verify_checkout(args.aosp, args.lock)
    except (GateError, OSError, ValueError) as exc:
        print(json.dumps({'gate': 'F0_SOURCE_PINNED_CHECKOUT', 'result': 'BLOCKED',
                          'reason': str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
