# Unified execution fabric — acceptance ledger, stages 6–10

Base main: 82b4f2bb7d5fa84805094b7a7775caba5c62a5f3. Linux x86_64, Clang 17.0.0, Python 3.13.5, OpenJDK 21.0.12.1, Git 2.47.3. Local reconstruction, not full AOSP. Base blobs verified: snn.c 4f1c2e1fab18784ee1f4ec519c0d451324439ad0, snn.h 49b917301c4b146768cdc7a4e033ce87781581bc, r3mem.h 7fbd4b1244ebecc75bfb5a25be21034095c14757, generate_weights.py 2e4d264bf31908bc32d96af7cd561c0013900802, fabric.c 3294cd1c7bbc0cf9deb6daf6fa97fd2cf07a7b85, fabric.h 8bff0a54881ebfee016a1820e3c9c949e8fb4b35, scheduler.c 6f1f5665a8b7d9b7ddef4ea6933ddec9b4866253, scheduler.h f71f966a3857168c9581fa7b415324e9098fa965, old test_scheduler.c 5727956d0297d160d84d0e5b603e91672c9ab93f and test_fabric.c b4c059cee2625ceeb3169b113347e61a1427f92f.

| Stage | Scope | Status |
| --- | --- | --- |
| 6 | Shared priority policy and ranked one/two-worker waves | TESTED native |
| 7 | Deterministic clock faults, injected pthread creation failure, rollback and recovery | TESTED hybrid |
| 8 | Fixed-width result ABI validated by C static assertions on x86-64 and ARMv7; Cargo header dependency updated | PARTIAL; Rust compile/runtime BLOCKED |
| 9 | JNI bridge and Java 8-compatible API exercised on JVM with -Xcheck:jni | PARTIAL; Android Native System Service, NDK build, ART and SELinux integration OPEN/BLOCKED |
| 10 | Sample-driven adaptive admission, thermal hysteresis, battery frame cap | TESTED hybrid for policy and actual host execution; real sensors/energy/device governor OPEN |

Shared priority.h preserves the existing 45/35/20 score, aging after eight bypasses, expired FIFO and weighted virtual deadline. Fabric selects at most two jobs per wave, excludes the first when selecting the second, and joins before next wave. Rank is admission-to-wave order, not measured start or completion order. Original submit API uses zero-valued priority inputs; explicit submit_priority allows real caller-supplied values. Tie break by lease token, not actual submission time. Lane ownership remains single external owner; trusted injected clock must be thread-safe. Each worker has independent state/cache and clock guard. Final per-job check prevents publishing late state. A failing second pthread_create (linker wrap in tests only) leaves that wave queued; earlier completed wave remains committed, explicit rerun executes remaining jobs. No automatic retry of completed frames. One lane can commit even if its peer fails in the same wave. Unexpected join failure remains fail-stop. No hard real-time guarantee, TSan, persistent worker pool, proof of arbitrary interleavings, global process admission, or measured throughput gain.

Adaptive policy: trusted milli-Celsius sample; stop at >=43000, remain hot until <=39500; deny under 160 MiB MemAvailable; if not charging and battery <=15%, one worker/one frame per call; if >=40000 or below 192 MiB, one worker/max four frames; otherwise two workers/max 28. These are selected engineering defaults, not MT6580 measurements. A sample is not reservation, sensor acquisition or energy metering. Caller must refresh telemetry and enforce invocation cadence; no global energy budget. JNI wrapper owns thermal state, serializes Java calls, and requires explicit close; process-local trusted API, not a security sandbox or Binder service. Native handles must not be forged by reflection/native code. Java copies input and output arrays. C result struct 156 bytes, align 4, offsets 0/4/8/12 verified on both targets; Rust repr(C) is intended to match but not compiled. Full ARM JNI/Fabric link and execution not performed.

Reproduce from omnicore/native/snn:
```sh
python3 src/generate_weights.py
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/fabric.c tests/test_unified.c -Wl,--wrap=pthread_create -o /tmp/ocr-unified
/tmp/ocr-unified
clang -std=c11 -Wall -Wextra -Werror -Isrc -fsanitize=address,undefined src/snn.c src/scheduler.c tests/test_scheduler.c -o /tmp/ocr-sched-reg
/tmp/ocr-sched-reg
clang -std=c11 -Wall -Wextra -Werror -Isrc -pthread -fsanitize=address,undefined src/snn.c src/fabric.c tests/test_fabric.c -o /tmp/ocr-fab-reg
/tmp/ocr-fab-reg
JDK=$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")
mkdir -p /tmp/ocr-java
javac --release 8 -d /tmp/ocr-java java/org/omnicore/snn/NativeFabric.java tests/JniSmoke.java
clang -std=c11 -Wall -Wextra -Werror -Isrc -I"$JDK/include" -I"$JDK/include/linux" -shared -fPIC -pthread src/snn.c src/fabric.c src/fabric_jni.c -o /tmp/ocr-java/libocr_fabric_jni.so
java -Xcheck:jni -Djava.library.path=/tmp/ocr-java -cp /tmp/ocr-java JniSmoke
clang -std=c11 -Wall -Wextra -Werror -Isrc -c tests/abi_contract.c -o /tmp/ocr-abi-host.o
clang --target=armv7a-linux-androideabi27 -march=armv7-a -mfloat-abi=softfp -ffreestanding -std=c11 -Wall -Wextra -Werror -Isrc -c tests/abi_contract.c -o /tmp/ocr-abi-arm.o
readelf -h /tmp/ocr-abi-arm.o
clang --analyze -std=c11 -Wall -Wextra -Werror -Isrc -pthread src/fabric.c -o /tmp/ocr-unified.plist
clang --analyze -std=c11 -Wall -Wextra -Werror -Isrc -I"$JDK/include" -I"$JDK/include/linux" src/fabric_jni.c -o /tmp/ocr-jni.plist
```

Actual RED: compilation of new test against original API failed, exit 1, 18 errors; excerpt logged (first six and final two lines). JNI RED missing library exit 1. GREEN: five named unified scenarios, ASan/UBSan, exit 0; existing scheduler 8 and fabric 4 scenarios exit 0, same verified tests. Fabric sizeof 91672 bytes on x86-64. JNI smoke exit 0, Java compiler warning about obsolete source/target 8; no JNI diagnostics. Host and ARM C ABI contract compile exit 0, ARM relocatable object only. Static analysis of fabric and JNI exit 0, no diagnostics. Mode HYBRID: deterministic fixed clock, controlled mid-frame regression, real SNN and threads, injected EAGAIN at pthread_create boundary, injected memory/temperature/battery. No random seed needed. Test names and raw output in evidence. Full host, Rust, prior 200-frame parity and AOSP regression suites not rerun; no physical deployment. Rust/Cargo, NDK, adb and repo unavailable.

SHA256 (locally verified sources):
b66bd4ea5fac5767fe9751d46725466d7880fe6b8c7aec6999a518b3a90ff4e6  src/fabric.c
cf20c73a5751725f01824232c4c6c7c72a06cc12c441660a869af1f3c1c98add  src/fabric.h
677d0bfb3736402e42a6f1d532fe0636e378566026fdc96d1b668dc29d47d9b8  src/priority.h
a1ee1fdb37aa60fb0ea876d79b43c6f12700b9753cdfc67084e9299bfa5a7598  src/scheduler.c
0d01055d27fc9888483dc4bf955d91f35630c811829b069a22b1610089c4731f  src/fabric_jni.c
2524120eaf5c3ecd51b9232974fb2b7f828cc543db2b37f0625de4dbccf75129  tests/test_unified.c
4b75eabfb1b7583c4f5bd763c01d071f3bf1acaf790936fbe7f6f76084f8af7c  tests/abi_contract.c
90480822b103351d40ae679df03b99681bcc7fd4b3aa6f2df546241789ab21c7  tests/JniSmoke.java
9bee2f3a52e06f818bea3301356d829bd29d016de4ad6a16ccc01e4256826dc6  java/org/omnicore/snn/NativeFabric.java
