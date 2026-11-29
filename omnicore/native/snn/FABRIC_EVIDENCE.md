# Execution Fabric — five-stage acceptance ledger

Base main: 86d744c8404e9daf7e439c9bc93e5064252af080. Mode HYBRID, Linux x86-64, Clang 17.0.0, Python 3.13.5, real C11 SNN and POSIX threads, fixed virtual time for the cache/parity tests, real monotonic time for batch expiry, injected memory snapshots for admission. Original source blobs verified locally: snn.c a6753a439c5bc120758c4dd62a5a5bedeeb0e60c, snn.h 49b917301c4b146768cdc7a4e033ce87781581bc, generate_weights.py 2e4d264bf31908bc32d96af7cd561c0013900802, nano_resources.py 4e2a2103e3d2900a565a5dd1bb94cb508ad39941. Local reconstruction, not a full AOSP checkout. No deployment.

| Stage | Scope | Status |
| --- | --- | --- |
| F-01 R3Mem | exact Q12 input keys; cache pure synaptic sums, not stateful outputs; two FIFO entries per layer in six independent partitions per lane; staged updates and rollback | TESTED (native) |
| F-02 shared buffer bus | 28 process-local slots; FREE/LEASED/QUEUED/DONE lifecycle; token prevents stale release; borrow native input/result storage directly | TESTED (native) |
| F-03 parallel fabric | caller thread plus one joinable POSIX worker; fixed disjoint lane assignment; complete batch joins before return | TESTED (native) |
| F-04 Rust FFI | dependency-free Rust crate, opaque ownership, borrowed result, Drop, typed errors, explicit target tools and static C build | IMPLEMENTED; Rust build/tests BLOCKED (rustc/Cargo unavailable) |
| F-05 NANO | 160 MiB minimum trusted memory snapshot, maximum two workers, 256 KiB child stack, existing NanoGovernor shared admission via ctypes wrapper | TESTED (host) |

28 contexts are logical, not additional physical cores. 336 maximum cached entries across contexts. Fabric allocation sizeof 90952 bytes on x86-64, excludes worker stacks/code/weights. Native direct acquire/result have no separate message buffer copy; Python and Rust submit copy input into the leased storage, Python result copies into immutable tuple. No IPC/shared-memory mapping, physical zero-hop or tenant security boundary. Trusted C caller must obey lifetime/non-aliasing, initialize private cache to zero and serialize all external fabric operations. Borrow tokens do not protect against arbitrary raw-pointer misuse. A per-lane context persists between releases. Native cached and uncached paths use the same stateful recurrence; cache does not approximate or substitute state. Cache updates staged, budget work accounting includes key lookup and insertion, not all copy/allocator overhead. The uncached API retains exact prior work and MAC counts in differential testing. FIFO not resonance-aware or multi-tier hardware cache. No cache acceleration benchmark here.

Parallel batches are a separate executor, NOT wired to the previous virtual deadline scheduler. Lane parity assigns work to threads; global weighted priority, admission across processes, preemption and hard real-time remain open. Deadlines start at submit and include queue wait; final time check before staged commit, with unavoidable commit-copy overhead. Expired jobs complete with TIME. No automatic retry. Thread creation failure returns SYSTEM; unexpected join error is fail-stop. ASan/UBSan do not prove absence of races; no TSan or device scheduling/performance test. NANO snapshot is advisory, not a reservation or a physical RSS limit. To share admission with existing local worker, explicitly pass the same NanoGovernor instance; the existing admit context manager now yields validated available bytes (previous callers may ignore it). No kernel rlimits applied to native in-process threads. No thermal, battery, cgroup, or Android resource control claim. Rust source and one Rust test authored, not compiled. Actual C ABI exercised via ctypes. Rust/Android Bionic linkage and full fabric ARM build remain open; only modified snn.c cross-compiled as relocatable ARMv7 object. No previous full host or scheduler regression run.

Reproduce from omnicore/native/snn in full repo (Linux):
```sh
python3 src/generate_weights.py
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/fabric.c tests/test_fabric.c -o /tmp/ocr-fab
/tmp/ocr-fab
git show 86d744c8404e9daf7e439c9bc93e5064252af080:omnicore/native/snn/src/snn.c >/tmp/ocr-original-snn.c
git hash-object /tmp/ocr-original-snn.c
# expected a6753a439c5bc120758c4dd62a5a5bedeeb0e60c
clang -std=c11 -Wall -Wextra -Werror -Isrc -fsanitize=address,undefined -Docr_snn_step=ocr_snn_step_reference -c /tmp/ocr-original-snn.c -o /tmp/ocr-reference.o
clang -std=c11 -Wall -Wextra -Werror -Isrc -fsanitize=address,undefined src/snn.c tests/test_reference_parity.c /tmp/ocr-reference.o -o /tmp/ocr-parity
/tmp/ocr-parity
PYTHONPATH=../../host python3 -m unittest discover -s tests -p test_governed_fabric.py -v
clang --analyze -std=c11 -Wall -Wextra -Werror -Isrc -pthread src/snn.c -o /tmp/ocr-snn.plist
clang --analyze -std=c11 -Wall -Wextra -Werror -Isrc -pthread src/fabric.c -o /tmp/ocr-fabric.plist
clang --target=armv7a-linux-androideabi27 -march=armv7-a -mfloat-abi=softfp -std=c11 -ffreestanding -fPIC -Wall -Wextra -Werror -O2 -c src/snn.c -o /tmp/ocr-snn-cache-arm.o
readelf -h /tmp/ocr-snn-cache-arm.o
nm -u /tmp/ocr-snn-cache-arm.o
# only when Rust toolchain is available (not executed):
# cargo test --manifest-path rust/Cargo.toml --offline
```

Actual local Python path was host (reconstructed layout); old snn.c restored locally with inverse patch and verified against original Git blob, rather than fetched by git show. RED: missing fabric.h and Python bridge, both exit 1. GREEN: four named C scenarios plus one 200-frame exact parity scenario under ASan/UBSan; two Python unittest scenarios passed in 0.095s, compileall host exit 0. Test IDs in evidence logs. Cache test 100 frames, parity test LCG seed 81, 200 frames, 36 outputs, 68 potential/refractory pairs and 16 feedback values per frame, old/new uncached work and MAC equality. Batch test executes 28 contexts against direct SNN and checks stale token rejection; no measured simultaneous speedup. Clang analyzer exit 0. Modified SNN ARMv7 relocatable ELF32/EABI5 SHA256 in evidence/arm.log; unresolved __aeabi_memclr4 and __aeabi_memcpy8. No full ARM fabric runtime test.

Source SHA256:
a18e3747e9bda1099c86b9eaafc9434d6bf7ac910f31342f190a73da45a58f46  src/snn.c
6333b4c98400bc849e04c70ca5c70c2e8f4517ec193e915a0bf90d2d4f1d17c2  src/r3mem.h
bb40331007d6e11058f994aeb64084f1a5e6f29104330374d62888a428cc38fa  src/fabric.c
33738786a6ff7fbfef61447040511343e9af11c751f1c131930ef7d84163e71e  src/fabric.h
e2915ef7fa18bbc29415254dc835a96ab33366fedf8dd6e1d5cf851a2a12f824  tests/test_fabric.c
3d429ba0907f83079c5baf4a6c62d72228de77408074a9f0098e2fbb69526ab3  tests/test_reference_parity.c
9b9c7a68c1740d9e48631db1c1d45f4039cd3f5f941e89eb0ed0f407bdc4dd3c  tests/test_governed_fabric.py
8f107a242d79eb7a2b58df29b33ebb435a8a8ca624ac1e589024fb00c52e59f9  rust/Cargo.toml
c41b669a7fdb07ef981bf01f9177a908b62bf395ad1ea9f4d93fe7ce04ae300b  rust/build.rs
0c86fc5ab2d04d16a60ed3b3dc549de2f00a89e45c623130d4115ed649ce91ac  rust/src/lib.rs
17592c6e4c004416f4656c5d59f739d06a3b221ba8a3ebecec9bfbe725054d21  ../../host/omnicore_host/nano_resources.py
ffbe068ee449aa906a07618d327d4e376dd67dfea68d842f884fd05e2b013270  ../../host/omnicore_host/native_fabric.py

Next acceptance tasks: combine scheduler priority with parallel fabric, deterministic inter-thread scheduling/fault injection, Rust native build/tests, Android/JNI or native service integration, full device budget and runtime acceptance. AOSP and Zenoh runtime blockers remain; this ledger does not close those roadmap items.
