# Native virtual deadline scheduler

Base main: 58292fe366b112f89882e1183ae49c34e516836f. Base source blobs verified locally: snn.c a6753a439c5bc120758c4dd62a5a5bedeeb0e60c; snn.h 49b917301c4b146768cdc7a4e033ce87781581bc; generate_weights.py 2e4d264bf31908bc32d96af7cd561c0013900802. No changes to these sources. Linux x86-64, Clang 17.0.0. Fixed virtual nanosecond clock and explicit event sequences, no random seed.

28 independent SNN contexts, one pending frame each: lanes 0–7 P, 8–23 E, 24–27 sparse. Logical labels only: all execute the same native sequential SNN, not different physical cores or specialized engines. No heap allocation in scheduler; sizeof scheduler 14600 bytes on x86-64, excluding stack and code/weights. Caller owns and serializes the scheduler and supplies a trusted monotonic clock. Priority inputs normalized to 0..1000; score=(45*warmth+35*speedup+20*criticality)/100 with floor 50; virtual deadline = saturating virtual time + 500000*1000/score. Each completion advances virtual time by 500000 ns. This is an original heuristic, not Linux scx_lavd. After eight intervening dispatches, aged jobs get FIFO priority, even over expired jobs; at most 27 older pending jobs can precede an aged job (under continued dispatch; no wall-time bound). Expired frames complete with TIME without running; queue time counts against the deadline. No retry, preemption, parallelism, OS scheduling, global resource governor or native cache. State staged before native execution and committed only after final clock check. Cooperative checks cannot guarantee hard real-time or account for final copy overhead. The queue is trusted process-local, not a tenant authorization boundary. No runtime Rust, NDK link, Android device execution or AOSP build.

Reproduce from omnicore/native/snn:

```sh
python3 src/generate_weights.py
clang -std=c11 -Wall -Wextra -Werror -Isrc -fsanitize=address,undefined src/snn.c src/scheduler.c tests/test_scheduler.c -o /tmp/ocr-sched
/tmp/ocr-sched
clang --analyze -std=c11 -Wall -Wextra -Werror -Isrc src/scheduler.c -o /tmp/sched.plist
clang --target=armv7a-linux-androideabi27 -march=armv7-a -mfloat-abi=softfp -std=c11 -ffreestanding -fPIC -Wall -Wextra -Werror -O2 -Isrc -c src/scheduler.c -o /tmp/sched-arm.o
readelf -h /tmp/sched-arm.o
nm -u /tmp/sched-arm.o
```

RED: absent scheduler.c, compile exit 1. Initial GREEN: seven scenarios passed. Regression RED: expired flood starved live job, assertion exit 134. Final GREEN: eight named scenarios in evidence/scheduler-green.log, exit 0, ASan/UBSan enabled; analyzer exit 0, no diagnostics. Tests compare 20 native direct steps against scheduled steps while another context executes 20 steps; verify all 36 outputs and all 68 membrane and refractory values of lane 0. Full prior host/native differential suites not rerun. ARM object is relocatable ELF32 EABI5, unresolved ARM runtime and ocr_snn_step symbols, not linked or executed. SHA256 of object in evidence/scheduler-arm.log. Source and logs verified via Git blob IDs on publication. Mode HYBRID: native actual C execution with deterministic virtual time, not hardware simulation.
