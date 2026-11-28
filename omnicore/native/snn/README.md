# OMEGA-X Neuromorphic native SNN

Base main: 89ccb2f40184a33bee37e321862ed348644a481e. The reference Python source was reconstructed locally and verified as Git blob 4c21ab4cf0e4d0a0c32368718c2b49950dc34801 before differential testing. Native implementation is C11, not Rust. Caller allocates and serializes zero-initialized state; inputs and outputs are signed Q12 values. No heap allocation, no external model training, no parallel core claims. Synthetic weights generated at build time using the same SHA256 mapping as the reference. Native cache disabled by design; the reference test uses cache_capacity=0. Six sequential layers, 68 membrane/refractory states, 16 feedback values, 36 output values. Bounds validation and rollback on cooperative clock/work-budget failure. Output zeroed on failure; use status before interpreting output. Clock must be trusted and nonblocking. Work units match reference logical count, not actual CPU cycles or all dense row scans. No hard realtime claim.

Build and test from this directory:
```sh
python3 src/generate_weights.py
clang -std=c11 -Wall -Wextra -Werror -O2 -c src/snn.c -o /tmp/snn.o
python3 -m unittest discover -s tests -v
clang --analyze -std=c11 -Wall -Wextra -Werror src/snn.c -o /tmp/snn-analysis.plist
clang --target=armv7a-linux-androideabi27 -march=armv7-a -mfloat-abi=softfp -std=c11 -ffreestanding -fPIC -Wall -Wextra -Werror -O2 -c src/snn.c -o /tmp/snn-arm.o
readelf -h /tmp/snn-arm.o
nm -u /tmp/snn-arm.o
```
Actual tests ran in reconstructed isolated tree using OCRS_HOST_ROOT=$PWD/host; in repo default lookup resolves omnicore/host. Environment Linux x86_64 Python 3.13.5 Clang 17.0.0. RED missing C module; intermediate load error due to UBSan runtime not linked into ctypes shared object. Changed test to UBSan trap mode; initial analyzer warning for dots addressed by explicit initialization, then final tests 7/7 in 1.629s, analyzer exit 0 with no diagnostics. Seed 81, 200 frames, compare exact Q12 outputs, all membrane/refractory values, feedback, tick, work and MAC counts against real reference. Other scenarios: invalid input/state, overflow, regression of clock, time and work rollback, zero input. Full host regression not run. Raw logs in evidence. Generated weights SHA256 8809b0de1fd282a8b2ced545e6987007e79d5b9f777509451d2aa4295fa33b74. Final cross-compiled object ELF32 ARM EABI5, relocatable only, SHA256 125285a34569f0d34d88256054e042d8900ff5bb84a5d360026ebab117dbdc18. Unresolved __aeabi_memclr4 and __aeabi_memcpy8 require ARM runtime; no Android linking or execution, NDK not available. Object 9544 bytes; no hardware performance measured. No scheduler, NANO governor integration, Rust binding, R3Mem native cache, Android runtime or game integration in this stage. These remain open.

Source SHA256:
a23bb6c7bbeebbdb179fec79c20d73328f6edef4e482bf296d86090e3b229265  src/snn.c
b878a040740a8c64376de02382b0d3f5eef9d8c62aad3fd49315f55724e3c303  src/snn.h
56cd569655954e96673e3b862fb81a12645af4703c767efc85730df5046c005c  src/generate_weights.py
b9bf2fa7aab31fb23ed9916ddbdef86027f7b06d18533d4cef56171c25edcc00  tests/test_native.py
