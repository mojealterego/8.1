"""Verify locked AOSP revisions against the official HTTPS release-tag refs."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from typing import Mapping

TAG = 'refs/tags/android-8.1.0_r1'
SHA = re.compile(r'[0-9a-f]{40}\Z')
SEGMENT = re.compile(r'[A-Za-z0-9_.-]+\Z')
HOST = 'https://android.googlesource.com/'
TOTAL_TIMEOUT = 900
QUERY_TIMEOUT = 30


class ProvenanceError(RuntimeError):
    pass


def parse_release_refs(output: str) -> str:
    refs: dict[str, str] = {}
    for line in output.splitlines():
        parts = line.split('\t')
        if len(parts) != 2:
            raise ProvenanceError('invalid_release_refs')
        sha, ref = parts
        if not SHA.fullmatch(sha) or sha == '0'*40 or ref not in (TAG, TAG+'^{}') or ref in refs:
            raise ProvenanceError('invalid_release_refs')
        refs[ref] = sha
    if TAG not in refs:
        raise ProvenanceError('release_tag_missing')
    return refs.get(TAG+'^{}', refs[TAG])


def _lookup(name: str, timeout: float) -> str:
    if not name or any(not SEGMENT.fullmatch(p) or p in ('.', '..') or p.startswith('-') for p in name.split('/')):
        raise ProvenanceError('untrusted_release_project')
    with tempfile.TemporaryDirectory(prefix='omnicore-release-') as tmp:
        env = {'PATH': os.defpath, 'HOME': tmp, 'XDG_CONFIG_HOME': tmp, 'LC_ALL': 'C',
               'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
               'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'https'}
        try:
            output = subprocess.check_output(
                ['git', '-c', 'http.sslVerify=true', '-c', 'http.followRedirects=false',
                 '-c', 'credential.helper=', 'ls-remote', '--exit-code', HOST+name, TAG, TAG+'^{}'],
                env=env, cwd=tmp, stderr=subprocess.DEVNULL, timeout=timeout, text=True)
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise ProvenanceError('release_lookup_failed:' + name) from exc
    return parse_release_refs(output)


def verify_release_revisions(mapping: Mapping[str, str], inventory: Mapping[str, tuple], *, owner_sha: str) -> int:
    """Return number of verified upstream refs; the owner fork is separately pinned."""
    if set(mapping) != set(inventory) or mapping.get('frameworks/base') != owner_sha:
        raise ProvenanceError('release_inventory_mismatch')
    if inventory.get('frameworks/base', ())[:2] != ('mojealterego/OmniCore-Revolution-System-8.1', 'omnicore-github'):
        raise ProvenanceError('untrusted_release_project')
    deadline = time.monotonic() + TOTAL_TIMEOUT
    verified = 0
    for path in sorted(mapping):
        if path == 'frameworks/base':
            continue
        name, remote, _ = inventory[path]
        if remote != 'aosp' or not SHA.fullmatch(mapping[path]):
            raise ProvenanceError('untrusted_release_project:' + path)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProvenanceError('release_deadline_exceeded')
        if _lookup(name, min(remaining, QUERY_TIMEOUT)) != mapping[path]:
            raise ProvenanceError('release_revision_mismatch:' + path)
        verified += 1
    return verified
