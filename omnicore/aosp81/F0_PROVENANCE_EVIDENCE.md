# F0-PROV-001 — upstream release revision acceptance contract

Date 2026-12-01; base main cfd000908014bf52834ad094f80308bb904267ca. Mode HYBRID: native Git and Python, deterministic transport and clock faults. The gate now checks official HTTPS release tag refs rather than trusting lock and local HEAD agreement alone. Fixed upstream host, isolated Git config and environment, TLS verification, no redirects or interactive credentials, exact tag and peeled annotated tag handling; 30s per-query and 900s total budget. Owner fork retains existing pinned SHA. No revision fetch, checkout mutation or deployment.

Local reconstruction Linux x86_64, Python 3.13.5, Git 2.47.3. Verified original blobs against GitHub: preflight 896eb53f8ccf462fb65c2f9a40e725f362051dc9, git_checkout 9be3effd28c992bcae350ab7b94db31551fa5444, test_source_inventory 93b94f891ec25dfb9d9f93fd7b97b53dfbe1cbeb, test_locked_manifest b2cb596471f08518c6159e111b4924594a27e8dd, test_git_checkout 1334b3a74d503eb6aa54c9723119a7db0da9669f, test_preflight 996499bed2e1f621331b794dc86589d6b37150e3, omnicore.xml 4d5a5e4a37c7f12b861248eb34e30e0a968f07fd.

From reconstructed aosp81 directory: python3 -m unittest discover -s tests -v (only the five F0 suites reconstructed).
- RED: import fails with ModuleNotFoundError for new verifier, exit 1.
- RED integration: 9 tests, 1 failure, old verify_checkout accepted mismatched release ref, exit 1.
- GREEN: 9 tests, 0 failures, 0.058s, exit 0.
- Regression: 41 tests, 0 failures/errors, 0.414s, exit 0.
- python3 -m py_compile preflight.py release_provenance.py tests/*.py: exit 0.

Test IDs are unittest method names. Local real Git fixture creates release commit, annotated tag and later commit, then reads actual ls-remote output; production parser and comparison reject later commit. Seven-project fixture runs real Git worktree checks, with synthetic trusted refs injected at transport boundary. Gate integration test verifies wrong ref and transport failure cause GateError, correct ref yields count. Unit tests inspect network command, environment, malformed tag replies, untrusted names, deadline and failure. No RNG. No full AOSP build or full repository regression.

Tested Git blobs:
- preflight.py 14ab4d095952627987163c3816b230e6c0ccec02
- release_provenance.py dc602a425db80270151b4bf822d8203d237e4ac2
- tests/test_release_provenance.py a62d1165839b6a5555c2b5a024f76b8e56af670b
- tests/test_source_inventory.py 5925e1273c254f3db114498c2da9d248004ab275
- tests/test_locked_manifest.py 276a3a73f5da7cfc0f7d6d15f3b3d281552cc7ba

SHA256:
cac950a881ac554aa4f053332c759b36ba394c65cfd33075cc7db5a7c60af20c  preflight.py
7dc82b73339907a76a9062b63515a3027191b757bd5f825e136ff5c794f6ae5d  release_provenance.py
3d0587d8ab6d1b0168f4cbb728e8bc0bf68ecc9dcf52032df894018e76075b7a  tests/test_release_provenance.py
ad5d304e36338e817297992666594fe50527cb6b43049cdb065e98426f49a0bf  tests/test_source_inventory.py
0b013b9d96227a9f75c656c87731c5fa9d203e60ae9b1b15788e58f386ff91f3  tests/test_locked_manifest.py
f9363b27e44d6d4c02d947bb4a3c2ccb91e3b6b9958a370c7e7140e677c5afe9  local red.log
602a6741b8fd3c1d7512adee0f7b9f75df0b1fbe165687c1500a8cdad81035f6  local red-integration.log
f962bfd63f58b18b46eb391eb49e933b422dbc644b00f98f85ca1cbffb9da116  local green.log
5629a67d85b28e31fd685aa3eed971c9a4f52a8d3a99cf8fb54a5203b5e134c9  local regression.log

F0-PROV-001 implementation and local contract tests PASS. Live git ls-remote against https://android.googlesource.com/platform/art failed DNS (exit 128). No actual 599 upstream refs claimed verified. Trust is current server-advertised tag over TLS, not signed historic provenance; moved official tags are not detected against an independent immutable historical snapshot. Sequential 900s limit may require future tuning on slow hosts; failure remains closed. Materialized copy/link integrity and build-host baseline remain open. No F1 work.
