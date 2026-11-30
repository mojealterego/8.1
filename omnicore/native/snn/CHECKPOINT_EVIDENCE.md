# Stage 11 — Persistent State & Checkpoint Engine

Base main: 4c4edcea37dc77bb404891d016eb03b2623d6626. Latest intervening commit adds AGENTS.md only; its tree is preserved. ROADMAP.md, docs/ROADMAP.md, PLAN.md and TODO.md were checked at that SHA and returned 404; this ledger records stage 11 only, not a replacement for earlier requirements. Earlier Rust and Android runtime gates remain unclosed. No subsequent stage is started.

## Scope and contract

- [x] Stage 11: native Fabric checkpoint, canonical encoding, atomic replacement, restart restore, corruption and fault-injection acceptance on Linux.
- Version 1 magic OCRSN001 (8 bytes); issued token high-water (8 bytes), dispatched count (8 bytes), 28 lane records (412 bytes each: tick uint64, 68 biased uint32 potentials, 68 uint8 refractory states, 16 biased uint32 feedback values), CRC32 (4 bytes). Big endian, 11564 bytes total. Potentials encoded with bias 10240, feedback with bias 4096. CRC32 uses reflected polynomial 0xedb88320. Version binds current model/weight mapping; bump version for incompatible recurrence or weights.
- Export only at quiescence (all leases released and submitted=dispatched). Import into fresh Fabric only, validation before mutation, dispatch count <= issued and sum of committed ticks <= dispatch count. Restore token high-water, submitted/dispatched and saturated virtual time; reset clock domain. Cold R3Mem cache; no queued jobs, outstanding results, deadlines, raw pointers, or thermal policy persisted. Same SNN trajectory under sufficient budget, not necessarily equal timing or MAC counts after restart.
- POSIX persistence operates relative to a caller-owned private directory FD, with dedicated names snn.checkpoint and .snn.checkpoint.tmp. Cooperating processes acquire a nonblocking exclusive directory flock through a separately opened description; save cleans stale temporary name only under lock. Temporary file created exclusively with O_NOFOLLOW and explicit 0600, written, fsynced, closed, renamed, directory fsynced. Pre-rename failure leaves previous final file; directory fsync failure after rename returns UNCERTAIN. Load checks regular file, ownership, no group/other access, link count 1, exact size, no symlink following, and full codec validation.
- Trusted process-local API, caller serializes operations. Directory must be dedicated and trusted; lock is advisory, not a security boundary against noncooperating same-UID writers. CRC32 detects corruption, not malicious modification; no cryptographic authentication, anti-rollback, secure generation counter, distributed exactly-once, cross-process runtime ownership, power-loss hardware test, or encryption. A stale checkpoint may reissue tokens generated after that checkpoint. No claim of global token uniqueness across independent instances. Filesystem must support rename, fsync and flock. A failed or uncertain save requires explicit operator handling. No automatic retries except EINTR at read/write. Checkpoint is opt-in C API; no periodic persistence, Rust/Java binding or Android service wiring in this stage.

## Verification

Linux x86_64, Clang 17.0.0, Python 3.13.5, Git 2.47.3. Reconstructed exact base Git blobs: snn.h 49b917301c4b146768cdc7a4e033ce87781581bc; snn.c 4f1c2e1fab18784ee1f4ec519c0d451324439ad0; r3mem.h 7fbd4b1244ebecc75bfb5a25be21034095c14757; priority.h 24fb211b16043fe611f5cdbcea90e3e8c46eee54; fabric.h f7d1589c5d121ec03ef6d4753dc6dff167282155; fabric.c ffeedf409d807d060900dd34a24826e60c08f8d1; generate_weights.py 2e4d264bf31908bc32d96af7cd561c0013900802; regression test_fabric.c b4c059cee2625ceeb3169b113347e61a1427f92f. Generated weights SHA256 8809b0de1fd282a8b2ced545e6987007e79d5b9f777509451d2aa4295fa33b74.

Mode HYBRID: actual production C code, real Linux filesystem, flock, fork and exit, deterministic fixed clock, fixed input formula (no random seed), linker-wrapped renameat/fsync errors only for fault injection. No physical power loss or Android filesystem execution. RED: compile exit 1 (20 errors, first nine and last two lines in red excerpt); added validation test failed under restrictive umask, exit 134; corrected explicit permission setting and negative directory FD validation. GREEN: five scenarios with ASan/UBSan and exit 0; previous Fabric four scenarios with ASan/UBSan exit 0; Clang analyzer exit 0, no diagnostics. 84 pre-checkpoint frames; 140 restored frames compared against uninterrupted instance, all 36 outputs each and final canonical snapshot bytes; corrupted bytes every 113 offsets, valid-CRC malformed state and counters, busy phase rejection, crash before rename, failure after rename, lock contention, symlink/hardlink, oversized file. Full host/AOSP/Rust regression not run. No Rust compiler/Android NDK available; changed Cargo rerun dependency only, not tested. No deployment.

From omnicore/native/snn:
```sh
python3 src/generate_weights.py
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/fabric.c tests/test_checkpoint.c -Wl,--wrap=renameat,--wrap=fsync -o /tmp/ocr-ck-test
/tmp/ocr-ck-test
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/fabric.c tests/test_fabric.c -o /tmp/ocr-ck-reg
/tmp/ocr-ck-reg
clang --analyze -std=c11 -Wall -Wextra -Werror -Isrc -pthread src/fabric.c -o /tmp/ocr-ck-analysis.plist
```

Local SHA256:
877ec0445f9c162e8060c9369bf9f64cab9f9c10af072e957a64ecb244cd4d05  src/fabric.c
38dc39c16d6821c98e4df172e8a4fba0ec309902bef72fcbbeaf519dc1d455e3  src/fabric.h
02b93cb0714a7b764b0051ed1e403c1874dc654fc257e4a0433df9d42409f0ea  src/checkpoint.inc
1624be31a3abb690fb9b056adc3e1d72eed5e5dd4193bf019f1f36d33b51824e  tests/test_checkpoint.c
5c6119b0e21355ff63a76ef68205de384a93053b5fc9f62de01ca2fb1c6f2bd3  evidence/checkpoint-green.log
9568be11e636353f0e09e9e899bea4b3db84bdb8412e3e8a31685d81874bbe60  evidence/checkpoint-regression.log

Next stage 12: interprocess shared memory bus. This record does not close previously open Rust, Android, Zenoh or AOSP integration.
