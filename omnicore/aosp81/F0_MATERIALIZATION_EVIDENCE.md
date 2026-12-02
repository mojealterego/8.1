# F0-MAT-001 — materialized copyfile/linkfile integrity

Date: 2026-12-02. Last confirmed remote base: 6936d07fc1bfea448dbba6fd5029fccc198a5a7a. No current remote HEAD observation or publication: GitHub connector rate-limited repeatedly; direct raw.githubusercontent.com access failed DNS (curl exit 6). No remote branch created or modified.

## Implementation

The actual F0 preflight calls `verify_materializations(root, inventory)` after local Git revision checks and before external release lookups. The result reports the checked copyfile/linkfile counts. Failure raises GateError (existing fail-closed CLI). `materialization.py` verifies exact copy bytes using 1 MiB buffers, canonical relative links, directory containment by component, safe file types, source existence, and unique destinations. It reads no network and writes nothing to the checkout. The canonical relative symlink policy is intentionally strict for the Linux repo checkout. Trusted isolated checkout required; checks do not claim immunity to concurrent parent-directory replacement. Copy metadata is checked for observed changes during reading, but permissions and xattrs are not certified. Full real AOSP repo tool compatibility and build-host baseline remain separate F0 criteria.

## Evidence and model

Mode HYBRID: actual Python code, real Linux filesystem and Git commands in temporary directories, deterministic AOSP source layout fixtures. Nine copy/link declarations reproduce the previously inspected official default.xml (Git blob db59d0d1005e159ea18559d744e9635e6a02883f); fixture file contents are synthetic. Integrated model creates seven real repositories with controlled commit timestamps and release tags, executes actual Git source checks and actual local ls-remote; only upstream transport and fixture trust anchors are substituted. No RNG. Multi-buffer corruption fixture uses SHA-256 of a fixed seed. No actual 600-project AOSP checkout was tested.

Baseline reconstruction verified against the last confirmed GitHub blobs:
- preflight.py 14ab4d095952627987163c3816b230e6c0ccec02
- git_checkout.py 9be3effd28c992bcae350ab7b94db31551fa5444
- release_provenance.py dc602a425db80270151b4bf822d8203d237e4ac2

Environment: Linux, Python 3.13.5, Git 2.47.3. Commands from omnicore/aosp81:
- `python3 -m unittest discover -s tests -v`: RED before module existed, exit 1, missing module.
- Same command with module only: GREEN, 17 methods, exit 0.
- `python3 -m unittest discover -s tests -p test_materialization_integration.py -v`: RED against exact old gate, 3 methods, 2 failures and 1 error, exit 1. Old gate accepted a tampered root Makefile and missing build/core link.
- `python3 -m unittest discover -s tests -v`: GREEN after gate integration, 20 methods, exit 0, 0.508s. Only new suites present in reconstruction; previous 41-test F0 regression not rerun.
- `python3 -m py_compile *.py tests/*.py`: exit 0.

Test identifiers are unittest method names; raw logs distributed with this patch. The implementation and its tested integration contract pass locally. Publication and full existing-suite regression remain unverified. No F0 global acceptance or F1 work claimed.
