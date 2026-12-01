# F1 — Product output regression evidence

Date: 2026-12-01. Mode: HYBRID (real Bash wrapper, deterministic AOSP host contract fixture).
Baseline main: 8ba202ce8a07a63f47bec27e93bf19cac6ea15fa.
Fix: fc90e555fe4dd8eaf9b6ce2fdd408dd6c1b2cb9f.
Regression test: 93fdb5f7ff8bc3b3d14ba23cbdbe0257aa6b94f9.

F1-OUT-001: the image checker must receive the actual absolute PRODUCT_OUT selected by AOSP, not a hardcoded generic_x86_64 directory. The old script attempted to verify an absent directory when the selected product was custom_x86_64. This is a reproduced contract defect, not proof that the default upstream product fails to build.

Upstream source check: aosp-mirror/platform_build android-8.1.0_r1 envsetup.sh blob 4cbe3e72503a1dd4a28be4032e6d71a458cf6ee0 defines get_abs_build_var and uses get_abs_build_var PRODUCT_OUT to initialize ANDROID_PRODUCT_OUT.

Verification on Linux, Python 3.13, Bash, using the exact reconstructed base script (Git blob 306a5d444e2af360dbb340a2031ca05ff0547624):
- RED: python3 -m unittest discover -s tests -p test_build_product_out.py -v — 1 test, 1 failure, FileNotFoundError for out/target/product/generic_x86_64/selected-product.
- GREEN: bash -n build_generic.sh — exit 0.
- GREEN: python3 -m unittest discover -s tests -p test_build_product_out.py -v — 1 test, OK, 2.183s, exit 0.
- Working directory: omnicore/aosp81.
- Deterministic fixture creates a temporary tree, models lunch/m/PRODUCT_OUT, and checks the real wrapper passes the selected output to the image-check contract. The source gate, overlay, image checker, AOSP make implementation and Android runtime are not executed in this test. No RNG is used.
- Published blobs re-read and matched local Git object hashes: build_generic.sh ba699e1a08d63e96e62bae5c53826a550e4e4ec0; tests/test_build_product_out.py 3934b8afcf22952bc7f4c2f5954f7fc1f027b710.

SHA256:
061025b0791394a077b85d7db9d32236b311009cc802d1ffdda699dd954ae6ef  build_generic.sh
1a81c95c481dd3b8dd1523eb7777dde18ee492248cb482a1a81439264167229f  tests/test_build_product_out.py

F1-OUT-001: PASS within the tested contract. Full F1 remains open: no complete AOSP checkout, product build, Android runtime boot or full existing regression executed in this session. Direct Git clone failed DNS resolution; GitHub connector read/write worked. No roadmap completion claimed and no stage 14 work started.
