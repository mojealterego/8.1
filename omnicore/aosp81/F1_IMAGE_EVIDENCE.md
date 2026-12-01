# F1-IMG-001 — sparse framing acceptance evidence

2026-12-01; base 12bb5eae18de92febed2e56a901c2606d988443a. Mode NATIVE (Python parser executing deterministic binary fixtures). Source contract: aosp-mirror/platform_system_core android-8.1.0_r1 libsparse/sparse_format.h, Git blob 779e0385d8c548b4afc6b457310abb2b6f3ed91e.

Defects: original magic-only sparse check accepted arbitrary content, rejected valid small sparse containers by physical size, and followed a symlink in the system directory. Changes: parse v1 framing, verify file/chunk header lengths, declared block count, logical minimum size, chunk type/payload bounds, truncation and trailing bytes, reject symlinked system directory, hash from same opened file. Raw ext4 magic-only behavior is intentionally unchanged. CRC fields are parsed for framing, not verified. This is not a filesystem integrity check, provenance proof, hardened concurrent untrusted filesystem reader, or an Android boot test.

Local base file Git blob dda9587a9cb470306893920f0325951ad2333e3d matched repository. Linux / Python 3.13.5. Working directory reconstructed aosp81 subset. Command: python3 -m unittest discover -s tests -v (only test_image_gate.py present locally).
RED exit 1: Ran 11 tests in 0.024s; FAILED (failures=14, errors=1), including incorrect rejection of valid compact sparse image and acceptance of magic-only image.
GREEN exit 0: Ran 11 tests in 0.017s; OK. Test methods in test_image_gate.py are scenario identifiers. Includes 8 malformed chunk and 3 malformed header subcases. No random seed, no AOSP or device execution.
Git blobs of tested files: dbe6a9bc6fd84e01e050431588248ef29e19449e (parser), a44a72d7cb995d35b23a4a957da4c151baab1646 (tests).
SHA256:
c65a782d01c95ccbddf0dd30f41d1016fad33984d30e6b0f5c40ffc902745316  verify_generic_build.py
534ee013c104a4bc43a1e2706670c33abb76895547a390ce8e31df33362605ba  tests/test_image_gate.py
cf35b49e59aed9e38ace8e99b92ab5216ce01646affeb6a5febbbd7a5e6097da  local red.log
8b4da5ef07098c38b2a5d7e841a94a2b0af876db48441213886a861f2b6c89e8  local green.log

F1-IMG-001: PASS for sparse framing contract and static symlink regression. Full F1 remains open; full AOSP regression suite not executed (direct git access failed DNS; reconstructed focused files). Raw ext4 structural checks, CRC validation, source build and emulator boot not covered. No stage 14 work and no global roadmap completion claimed.
