# F0-MAT-001 — publication and repository rename regression

Date: 2026-12-02. Base main: 6936d07fc1bfea448dbba6fd5029fccc198a5a7a. Repository ID 1465953865 verified before publication; canonical name mojealterego/OmniCore-Revolution-System-8.1. Original pinned commit 4a9acdc305c27336f8ef74505800bcc541f6052e re-read from renamed repository; unchanged. No new repository or branch. Historical evidence preserved. The active manifest, preflight and provenance verifier now require the canonical name; old manifests must be updated and resolved locks regenerated. Explicit test rejects the former name. No changes to trust anchor SHA.

Recovery of previous uncommitted F0-MAT-001 ZIP: sha256sum -c SHA256SUMS passed for all 11 entries. Reconstructed the five previous F0 unittest modules and dependencies, checked every reconstructed blob against the remote base. Used real temporary Git repositories and filesystem; upstream transport and trust anchors substituted only in tests. No RNG used in new test. Linux, Python 3.13.5, Git 2.47.3.

Commands from reconstructed omnicore/aosp81:
- python3 -m unittest discover -s tests -v before rename: 61 tests, 0 failures/errors, exit 0, 1.197 s.
- python3 -m unittest discover -s tests -p test_preflight.py -v after adding canonical-name regression but before rename: 7 tests, 1 expected failure, exit 1.
- python3 -m unittest discover -s tests -v after rename: 62 tests, 0 failures/errors, exit 0, 1.107 s.
- python3 -m py_compile *.py tests/*.py: exit 0.
- python3 preflight.py --manifest omnicore.xml: F0_MANIFEST_ONLY PASS, not build/emulator acceptance.

All seven F0 suites executed (previous 41 plus 20 materialization plus one rename regression). Test IDs are unittest method names. Test input files matched base Git blobs except the eight explicitly modified/new files, which have these locally observed and publication-checked blob SHAs:
- preflight.py b955cfd4df1f8179b0e67e9a2461fb45d95d3d5b
- release_provenance.py c1e5c025c6a973ce3dd7e3b7f31a3f3e1e7e8f95
- omnicore.xml c796b847ba0bb39d7789ff74ee819c9e6e3b364a
- tests/test_preflight.py c5b68506c350491bc634e33896f17523903a92b6
- tests/test_release_provenance.py 1d06c7ea428b2360c16757db3a384ba3c70d6ee8
- materialization.py 798d249e0b8d5fd837d746eb295830bd14d717c7
- tests/test_materialization.py e1e6c97923f4c9e0feadd1ea86eb5f7e2a91806d
- tests/test_materialization_integration.py 9251ce732984b5de91436d97279b4e673f973a14

Raw local log SHA256:
0ce91b074b965c13c0cea0e2a80e3678536c7fd07f5675074ac707d6424ff7ed regression-61.log
134809daf428b047397613d00cdca9c885ef94c88e0487f686010ac057776fe8 rename-red.log
ec07f6599ed52ceb61f4e27bfd95144e29e8450637535a420710f513a8bf300e regression-62.log

F0-MAT-001 PASS in verified implementation and HYBRID contract scope. No live full AOSP checkout, upstream tag sync, real repo generation or full repository regression; direct Git transport still DNS unavailable. Remaining F0: compatibility with real repo manifest export, build-host baseline, final audit. No F1/14 work and no global F0 completion claimed.
