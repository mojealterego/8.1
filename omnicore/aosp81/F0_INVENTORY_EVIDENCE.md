# F0-INV-001 — exact source inventory acceptance

Date: 2026-12-01; base main d301da079e8c01ce2306496a98a4636c4f93cf98.
Mode: HYBRID (native Python/Git, deterministic synthetic manifest scale and Git fault fixtures).
Reference: aosp-mirror/platform_manifest default.xml at android-8.1.0_r1, Git blob db59d0d1005e159ea18559d744e9635e6a02883f, fetched via GitHub connector. 600 project declarations, 8 with notdefault group; build/make rather than build is the platform/build project. No include or project-level revision/remote override. Full inventory policy includes all groups; initialize source checkout with repo init -g all.

Implementation: compare exact identities and paths, remote and copy/link declarations against a pinned upstream manifest plus owner replacement; reject omitted/unexpected projects, duplicate paths, unpinned revisions, altered upstream manifest, unresolved lock directives and unsafe paths. Read bounded UTF-8 XML; hash the same lock bytes parsed. Existing Git clean-tree check unchanged. The owner commit remains 4a9acdc305c27336f8ef74505800bcc541f6052e.

Native environment Linux, Python 3.13.5, Git 2.47.3. Reconstructed exact base blobs preflight.py cc11b06f3e1183043f6281b8f1779f7743426677, git_checkout.py 9be3effd28c992bcae350ab7b94db31551fa5444, test_preflight.py 996499bed2e1f621331b794dc86589d6b37150e3, test_git_checkout.py 1334b3a74d503eb6aa54c9723119a7db0da9669f, omnicore.xml 4d5a5e4a37c7f12b861248eb34e30e0a968f07fd. Commands from reconstructed aosp81 subset:
- RED: python3 -m unittest discover -s tests -p test_source_inventory.py -v — exit 1, 8 methods, 9 errors (new inventory API absent and old contract incompatible).
- GREEN: same command — exit 0, 8 methods, 0.289s.
- Regression: python3 -m unittest discover -s tests -v — exit 0, 32 methods, 0.524s. Four F0 test modules only; not full AOSP suite.
- A synthetic 600-project XML fixture exercises exact cardinality (599 rejected, 600 accepted). A seven-repository fixture creates and commits actual Git files, injects only fixture trust anchors and detects tracked-file tampering. Existing isolated lock tests still use test doubles at Git boundary; no simulated checkout reported as actual AOSP. No RNG. Test method names identify scenarios.

Tested blobs: preflight.py 896eb53f8ccf462fb65c2f9a40e725f362051dc9; tests/test_locked_manifest.py b2cb596471f08518c6159e111b4924594a27e8dd; tests/test_source_inventory.py 93b94f891ec25dfb9d9f93fd7b97b53dfbe1cbeb.
SHA256:
3e49a4dc7eff7c74bb9ddcce776b20fd237fa046b8d3be5d4f6feceb33c25a4d  preflight.py
88f2cadfe69833f68d906425b7769df0f3b086f0b95d4bf5f0a0b586f2915cd4  tests/test_locked_manifest.py
fcdfb040c03f5113520b8d232d4b172ebb76269632a11877076fac4fd78a09c0  tests/test_source_inventory.py
45ec866a15e2c1e43b7f4ca1ec8ac7430236fca3a0b5e2427e96987d91faa5bb  local red.log
00595fbf29d16791499a36f849a04bebe43bbcb2b7c81fd76bbe883a5c087323  local green.log
a2cf1f89fbb821e833fe67c479dd2b6c3fd5c351b1a847f01ee6508eb118adf8  local regression.log

F0-INV-001 PASS for executed inventory/Git contracts. Remaining F0: independent upstream per-project release SHA provenance, materialized copy/link integrity, real resolved repo output compatibility and full checkout/build-host baseline. The official manifest was inspected remotely but not executed through the local parser; direct Git access failed DNS. A synthetic manifest is not evidence that real upstream source revisions were synchronized. No F1/14 work and no global F0 completion claimed.
