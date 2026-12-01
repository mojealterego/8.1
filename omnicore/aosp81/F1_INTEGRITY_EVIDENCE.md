# F1-IMG-002 — sparse CRC and raw ext4 geometry

Date: 2026-12-01. Base main: 198c24493ef78e8348d63357d12367c9500769e4.
Mode: NATIVE Python production parser with deterministic synthetic binary fixtures.
References: Android 8.1 libsparse/sparse_read.cpp and sparse_format.h at android-8.1.0_r1; Linux ext4 on-disk superblock documentation https://docs.kernel.org/filesystems/ext4/super.html.

- CRC over RAW/FILL/DONT_CARE (zero bytes), cumulative CRC chunks and nonzero header checksum. Distinguishes VERIFIED (whole expanded image), PARTIAL (prefix only), NOT_PRESENT, NOT_APPLICABLE. CRC is not authenticity.
- Explicit 16 GiB expanded sparse image cap for generic target; 1 MiB CRC chunks, 4 MiB SHA-256 read chunks; no expanded file written. Limit is a project engineering policy, not a format maximum.
- Raw ext4: superblock geometry checks, declared size, block and inode parameters, revision and conditional high block count. Not e2fsck, not ext4 checksums or inode/tree validation. Sparse payload is not checked for an embedded ext4 filesystem. No hostile concurrent filesystem guarantee.
- Local reconstruction exact base blobs: dbe6a9bc6fd84e01e050431588248ef29e19449e, a44a72d7cb995d35b23a4a957da4c151baab1646.
- Environment Linux x86_64, Python 3.13.5, git 2.47.3. Command: python3 -m unittest discover -s tests -v (focused reconstructed directory, only test_image_gate.py). Seed not used.
- RED exit 1: 14 methods, 10 failures and 2 errors; RED-prefix exit 1: 15 methods, 1 failure, VERIFIED instead of PARTIAL.
- GREEN exit 0: 15 methods, 0 failures/errors, 0.046 s. Tests named in tests/test_image_gate.py. 3 CRC corruption subcases, 8 invalid ext4 field subcases, magic-only rejection, absent/partial/full CRC and oversized sparse.
- Tested git blobs cddf16f4247aba622647b50ea376ab547f38465f and d63f7826c4d7c9c0d85261154e77cfdd29eacf42.
SHA256:
6cb07699f06041fbe9b1f43b142d524ec562bf0d75e2c6f6e5f72fa281dda89b  verify_generic_build.py
0c01ca3930ae22580f35c9c853d6c936d6fd0e3b5d36854bb7b2298eb0999a93  tests/test_image_gate.py
7c5994cc62f34e9dcccfe9d462a7753bfb09a828d81d0714e4fe3c47ac50513a  local red.log
640dde75b146b967d55527bfed4d3f369be06b5cac6eca9fb7602410cb4677f6  local red-prefix.log
9badbc2d559c4fbe9fd7659c0c1714090adcfd2dc627c9136129cc9f360c171f  local green.log

PASS for the executed F1-IMG-002 test contract only. Full repository regression, real ext4 filesystem creation/check, Android build and emulator boot not executed. No stage 14 work. No global roadmap completion claimed.
