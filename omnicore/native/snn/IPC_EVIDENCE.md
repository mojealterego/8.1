# Stage 12 — Zero-Hop Interprocess Shared Memory Bus

Base main: fcccc9d7fb99faa9e9767ef78951ddec4d8f4401. AGENTS.md preserved. ROADMAP.md, docs/ROADMAP.md, PLAN.md and TODO.md returned 404 at this SHA; this record tracks only the previously agreed stage 12 and does not replace the global roadmap or mark earlier unresolved gates complete.

## Acceptance matrix (native Linux scope)

| ID | Requirement | Evidence | Result |
|---|---|---|---|
| IPC-01 | Actual interprocess shared memory, descriptor-based attachment, no vector serialization | fd_transfer_and_contention, roundtrip | PASS |
| IPC-02 | Exclusive mailbox ownership, bounded single-slot admission, nonblocking contention | fencing, fd_transfer_and_contention | PASS |
| IPC-03 | Monotonic fencing tokens, reject stale operations and repeat execution | fencing, crashes | PASS |
| IPC-04 | Recovery from process death during write, execute and read | crashes | PASS |
| IPC-05 | Real native SNN execution, queue deadline and transactional rollback | roundtrip, deadlines, rollback_and_reader_retry | PASS |
| IPC-06 | Validate descriptor ownership, mode, link count, size and input bounds | invalid | PASS |
| IPC-07 | Preserve earlier Fabric and checkpoint behavior | ipc-checkpoint-regression.log, ipc-fabric-regression.log | PASS |

All seven agreed functional criteria have executed evidence in the stated scope. This is not a measurement of line/branch coverage or an Android system acceptance.

## Implementation

One shared mailbox per logical execution context. Anonymous/unlinked private regular file prepared by the trusted supervisor, ftruncate, mmap(MAP_SHARED), descriptor duplication with CLOEXEC. Attach checks same UID, writable FD, private mode, zero links, exact structure size and magic. Input is written into mapped Q12 storage through a bounded callback; production ocr_snn_step_cached reads that storage and writes the result into mapped storage. The result reader borrows the same mapped result without an extra transport buffer. The worker retains its private SNN/cache and stages state before commit. One pending request or result at a time; a full mailbox or held lock returns BUSY without waiting for the lock. Producer and consumer need an external trusted control channel to exchange tokens and distribute FDs. SCM_RIGHTS is exercised by the real test harness; no standalone authenticated descriptor broker is included.

Synchronization uses nonblocking POSIX fcntl record locks, automatically released at process exit, and a lock-free uint32 dirty transaction marker. When the next holder observes a dirty marker it clears the mailbox, retains the monotonically increasing lock-free token counter, and returns RECOVERED. No implicit retry. Counter exhaustion fails closed (branch not exercised in this test suite). Requests completed before a clean exit are retained until consumed/discarded. A reader callback returning an error leaves its result available. Any interrupted transaction can conservatively discard the mailbox, including a completed result whose reader died. Worker crash can lose private state after the last checkpoint; the stage 11 checkpoint API is separate and not automatically invoked here. No exactly-once claim across worker restarts or new mailbox incarnations.

An initial robust process-shared pthread mutex implementation passed local tests but was rejected because Android Bionic does not support robust mutexes. Final implementation avoids that dependency. Source reference: https://android.googlesource.com/platform/bionic/+/ndk-r17/tests/headers/posix/pthread_h.c (Bionic exclusion of robust mutex API). Final verification uses actual Linux fcntl/mmap, not a Bionic executable.

Trust boundary: participating same-ABI, same-UID processes are trusted and may write the mapping. This is not tenant isolation or protection against malicious mapped peers. Exactly one active handle per process/mailbox, external calls serialized; no closing any FD referencing that inode while an operation is active because POSIX record locks are process-associated. No truncation while mapped. After fork detach inherited handle and attach with the original descriptor; do not fork during an active operation. Callbacks may not retain pointers, reenter, cancel or longjmp; worker state/cache must be exclusively owned and initialized. Callback duration is trusted; lock admission is nonblocking, not a guarantee of bounded callback execution or a hard realtime deadline. Token uniqueness only within one mailbox lifetime. No secure erasure of backing storage, cross-ABI wire portability, production Android Binder integration, or physical device measurement. The file-backed mapping can be paged; use an appropriate private tmpfs on deployment if RAM-only backing is required.

## Verification and reproducibility

Linux x86_64, Clang 17.0.0, Python 3.13.5, Git 2.47.3, page size 4096 bytes. Shared struct measured 272 bytes on this ABI (one mapped page in this environment; excludes private worker state, cache and handle). Mode HYBRID: production native code, actual OS processes, mmap and record locking, deterministic clock and fixed input sequence; no random seed needed. Tests use real fork, waitpid, pipe, socketpair and SCM_RIGHTS. Death injection via _exit(70/71/72) at producer callback, reader callback and 20th clock call in native execution. Explicit two-process barrier makes live contention reproducible. Deadline and regression cases use injected virtual time. The 40-frame test compares all 36 outputs and status/work/MAC counts to direct cached native SNN. The mid-frame fault checks exact prior state/cache and successful recovery. RED: missing ipc_bus.c, exit 1. During adding SCM_RIGHTS test a helper name collided with POSIX send; renamed to submit_frame. Final GREEN: seven named scenarios, exit 0, ASan/UBSan enabled; checkpoint regression 5 and Fabric regression 4 scenarios, exit 0. Analyzer exit 0, no diagnostics. No full earlier host/Rust/AOSP regression, no Android NDK/ART/Bionic run, no measured branch coverage. No later stage was implemented.

From omnicore/native/snn:
```sh
python3 src/generate_weights.py
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/ipc_bus.c tests/test_ipc.c -o /tmp/ocr-ipc-test
timeout 20 /tmp/ocr-ipc-test
clang --analyze -std=c11 -Wall -Wextra -Werror -Isrc src/ipc_bus.c -o /tmp/ocr-ipc-analysis.plist
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/fabric.c tests/test_checkpoint.c -Wl,--wrap=renameat,--wrap=fsync -o /tmp/ocr-ipc-ck-reg
timeout 20 /tmp/ocr-ipc-ck-reg
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/fabric.c tests/test_fabric.c -o /tmp/ocr-ipc-fab-reg
timeout 20 /tmp/ocr-ipc-fab-reg
```

Base blobs verified locally: snn.c 4f1c2e1fab18784ee1f4ec519c0d451324439ad0; snn.h 49b917301c4b146768cdc7a4e033ce87781581bc; r3mem.h 7fbd4b1244ebecc75bfb5a25be21034095c14757; generate_weights.py 2e4d264bf31908bc32d96af7cd561c0013900802; fabric.c c3b13c394f957d921dfcbf01401bd74e8ce29f53; fabric.h 3a083ef4408b1496891d14b31f73a57626bc9aed; priority.h 24fb211b16043fe611f5cdbcea90e3e8c46eee54; checkpoint.inc c2d65398a9b39d2308c595caaad547e6246bde03; test_checkpoint.c 667c23568e5e9d23e5f234c7cffe6a2a367d1ebf; test_fabric.c b4c059cee2625ceeb3169b113347e61a1427f92f. No modification of those files.

SHA256 of executed sources/logs:
f709bdea334f6876a3b0a97530e6438572582170d2eff067b81533931349cc81  src/ipc_bus.h
7e25ea4f6b013ddeb2920a4aac5e5ab1d01ccbeabbe475fdc700d12d4b9ec46e  src/ipc_bus.c
1c0fb7ae5754d432e274c31b11217b27a2ee61ad7ae93e4398e592f7344e9843  tests/test_ipc.c
19eaf43821a7660ec323a87c8457bf74823beb296c39f5e01aa8a683aa50f061  evidence/ipc-analyze.log
5c6119b0e21355ff63a76ef68205de384a93053b5fc9f62de01ca2fb1c6f2bd3  evidence/ipc-checkpoint-regression.log
9568be11e636353f0e09e9e899bea4b3db84bdb8412e3e8a31685d81874bbe60  evidence/ipc-fabric-regression.log
6dfcd2ca00738a092491c22e4d0c5d427418471e3c0f62e4e15b865c6cfacdc0  evidence/ipc-green.log
e91a23c41a22dd772c1b22eb6d276a8a74e6262f8da7c35350806768b08adca4  evidence/ipc-red.log

## Sequential acceptance

Stage 12: PASS within the listed native Linux IPC scope. Stage 13 (Android Binder Native System Service) remains unstarted. Earlier open Rust/Android/Zenoh/AOSP gates remain open; this evidence does not silently convert them to PASS.
