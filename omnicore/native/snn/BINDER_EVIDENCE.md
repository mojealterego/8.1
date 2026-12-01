# Stage 13 — Android Binder service with native OMEGA-X backend

Base main: e1d2ae0148266883d6de50eb544ca497181ad75d. AGENTS.md preserved. ROADMAP.md, docs/ROADMAP.md, PLAN.md and TODO.md returned 404 at this revision. This is the stage-specific acceptance ledger; it does not mark earlier incomplete Rust/Android/Zenoh/AOSP requirements complete. Stage 14 has not been started.

## Contract and integration

OmniCoreSnn is a system-image **bound Android Service** in a separate app process (:engine), not a globally registered native servicemanager daemon or a SystemServer service. It deliberately avoids system UID, privileged permissions, shared UID, network access, and new SELinux rules. The generic emulator product includes OmniCoreSnn and preserves OmniCoreHome and the original base product. Its AIDL interface version is 1. The manifest declares a signature permission; each of the seven service operations independently checks that permission and obtains the UID via Binder.getCallingUid(). A signed client must request org.omnicore.snn.permission.ACCESS, bind explicitly to org.omnicore.snn/.OmniSnnService, use IOmniSnn.Stub.asInterface, and provide its own client-process Binder lifetime object. Only one active owner UID/session epoch exists per service instance, even among signed clients. All calls are synchronous; use a background client thread. Epochs are process-instance-local, not global durable identifiers. Within one UID the processes are mutually trusted. A supplied lifetime object must genuinely belong to the client; the API does not independently establish its creator. A trusted but faulty signed client can occupy the single session until explicit close, death or service destruction. Test-key system images are not secure production releases; use private release signing keys.

openSession creates a real NativeFabric with 28 lanes; submit accepts exactly 16 Q12 integers (-4096..4096), lane 0..27, work 1..8192, budget 1..50,000,000 ns, priority inputs 0..1000. Native lane ownership bounds outstanding frames to 28. pump uses service-owned ActivityManager.MemoryInfo and sticky ACTION_BATTERY_CHANGED (clear/restore calling identity). Invalid or unavailable telemetry is pressure status 3, not permission to run. Available memory is an advisory OS snapshot; battery temperature in tenths of a degree is converted to milli-Celsius and is **not CPU junction temperature**. A lowMemory signal reduces admitted memory to zero. Native run uses the existing thermal hysteresis, battery and memory policy. Native fabric status 0 means pump completed, not that every job committed; status 3 means pressure; status 4 can mean partial progress with unresolved queued frames. No automatic retry. result returns 39 ints (status, work, MACs, 36 Q12 outputs); verify frame status before using output. A not-yet-completed or stale lane/token is rejected. release frees completed result only. closeSession or death destroys the entire per-session engine (including queued work and private state). A new owner never inherits the preceding owner's SNN/cache. AIDl carries bounded vectors; stage 12 mmap mailbox and stage 11 checkpoint APIs remain separate, not wired to this Binder service. No cross-process exactly-once or durable session recovery claimed.

SessionController uses a single ReentrantLock; ordinary calls reject contention instead of queuing in Java. Death and service destruction serialize with active native calls before cleanup. No forced thread cancellation. The native budget is cooperative, not a hard wall-time guarantee, and OS telemetry or JNI calls may block. The model tests cover ordinary cleanup, death during active run, and backend run exceptions; not every VM/OOM/cleanup failure or adversarial signed caller. Binder transport, Parcel allocation, framework permission enforcement and SELinux are outside the model. The real AIDL source is authored, but generated AIDL code is not compiled by the local model.

AOSP installer still requires the existing pinned source gate. It stages the 16 approved SNN build files in a private temporary directory, excludes tests, evidence, Rust files and any pre-generated weights.inc, validates missing/symlink inputs before copying, includes the service in the same conflict-checked overlay transaction, and preserves existing destination files. Android.mk generates immutable weights via Python 3 and builds the existing C11/JNI sources against SDK 27, with Java language 1.8. The existing overlay policy is deliberately non-overwriting: a prior overlay installation with different content must be reconciled in a fresh isolated build tree, not silently replaced. AOSP 8.1 source references checked: this fork core/java/android/app/IActivityManager.aidl blob 18117481b0eab38ccaffd23e0314e132d4fe86a7 (in IBinder), core/java/android/os/IBinder.java blob e74b0bb9e3f0eb7ecc40b2aa82c0edb2c96d238c (death callbacks); aosp-mirror/platform_build android-8.1.0_r1 core/definitions.mk blob 95e9a020d2c0bc47ca5e04e262e9310a52df167d (module class requirement for generated path); core/java_common.mk (Java 8 for SDK >=24), core/binary.mk (additional dependencies). These source checks are not an actual Android compile.

## Acceptance matrix

| ID | Requirement | Executed evidence | Result |
| --- | --- | --- | --- |
| BND-01 | System-image bound service declaration, signature permission, versioned AIDL, curated native build inputs | manifest/Make contract check and overlay tests | PASS, model/source |
| BND-02 | Actual service permission calls and UID/session fencing | ServiceModelTest first scenario, SessionTest | PASS, model |
| BND-03 | Client death, stale callback, failed link, concurrent call rejection and native state reset | SessionTest and ServiceModelTest | PASS, hybrid |
| BND-04 | Native C11/JNI execution and numerical parity | 20 frames, all 39 result ints compared | PASS, native |
| BND-05 | Trusted telemetry, thermal hysteresis, memory pressure and fail-closed missing data | ServiceModelTest and SessionTest | PASS, hybrid |
| BND-06 | Staged build generation, safety and overlay regression | run_binder_model.sh, test_install_overlay.py | PASS, hybrid |
| BND-07 | Actual Android AIDL generation, APK/Bionic linkage, installation, Binder driver/ART/SELinux execution | not executed | BLOCKED |
| BND-08 | Global native service registration / SystemServer integration if required | deliberately not implemented by this bound-service design | OPEN |

The six locally verifiable contract criteria are covered. This is not 100% branch coverage or full Android service acceptance. Do not start stage 14 while the unresolved scope is still required.

## Verification

Linux x86_64, Python 3.13.5, OpenJDK javac 21.0.12.1, Clang 17.0.0, Git 2.47.3. Reconstructed exact base native files, verified Git blobs: snn.c 4f1c2e1fab18784ee1f4ec519c0d451324439ad0; snn.h 49b917301c4b146768cdc7a4e033ce87781581bc; r3mem.h 7fbd4b1244ebecc75bfb5a25be21034095c14757; priority.h 24fb211b16043fe611f5cdbcea90e3e8c46eee54; fabric.c c3b13c394f957d921dfcbf01401bd74e8ce29f53; fabric.h 3a083ef4408b1496891d14b31f73a57626bc9aed; checkpoint.inc c2d65398a9b39d2308c595caaad547e6246bde03; generate_weights.py 2e4d264bf31908bc32d96af7cd561c0013900802; fabric_jni.c 6f3bcb8c024af57d7da22f3f95fc021de34aad30; NativeFabric.java 078f69287fb011ce7d281f51e3b5b01f7a5ad4a4. Existing installer, product makefile, overlay test, preflight and git_checkout verified against base before edits. No changes to native C, JNI or NativeFabric sources.

Mode HYBRID: model of UID permission decisions, Binder lifetime, sticky battery intent and memory sample, actual Java service/session/controller, actual host C11/JNI SNN execution. Separate session test uses a bounded lane/ownership contract model with event barriers and injected failure, not a replacement SNN. ServiceModelTest uses real native backend, fixed input formula, 20 frame comparisons against direct native calls. Real monotonic clock for C execution, 50ms cooperative budget; no random seed required. Host tests use JNI -Xcheck:jni, Clang -Wall -Wextra -Werror and UBSan trap, javac --release 8 -Xlint:all,-options -Werror. Actual GNU Make generation rule executed using a minimal make contract model; generated weights SHA256 8809b0de1fd282a8b2ced545e6987007e79d5b9f777509451d2aa4295fa33b74. No AIDL compiler, Android SDK/NDK, ART, Kati/Ninja product build, Android device or emulator available. No full prior host/C/Rust/AOSP regression rerun. No APK, no deployment, no device measurement.

RED: SessionTest compiled before SessionController existed, exit 1 (8 errors). Service model compile failed due to helper name collision with model Binder.caller(int), exit 1 (7 errors); renamed service method authorizedUid and added serialVersionUID to model exception. First and last lines of each error log in evidence/*-red-excerpt.log. GREEN: four session groups, four service model groups, 20 real JNI parity frames, curated overlay/manifest check and staged build checks, script exit 0. Overlay unittest: nine tests (six existing scenarios adapted to third component, three new), 0.060s, exit 0; tests inject source-gate result for fixture installation while missing-checkout case calls real gate. Final output captured in evidence/binder-model-final.log and evidence/overlay-green.log.

Reproduce from repository root:
```sh
bash omnicore/native/snn/tests/run_binder_model.sh
python3 -m unittest discover -s omnicore/aosp81/tests -p test_install_overlay.py -v
```
The actual local reconstruction was /mnt/data/ocrs-stage13 with aosp81 directly beneath that root, so OCRS_AOSP81_ROOT=$PWD/aosp81 was passed to the script. It stages the exact production sources before building.

Local SHA256:
03955744820f5904a4ee05d4504304e4b517af1ebce501f30f75adacb5cf7df3  Android.mk
f09eac5d1c82fb6213fb3daaef227cf1ac99d0e98fc1a881fae1270fdeb3dc4b  android/AndroidManifest.xml
93dd7358dc3a535061772346570720f5f654944fd13a1c5a2bc1481091ca9987  android/src/org/omnicore/snn/IOmniSnn.aidl
997f5155a3abfbff0a55db946f61d30afdb42aac9d76872be522aede5ceef575  android/src/org/omnicore/snn/NativeBackend.java
18d8c7c5ec35bf4068d4722f166e7780363d2e804b655f3b7a140a8a7f40cafd  android/src/org/omnicore/snn/OmniSnnService.java
6a00118d828bcb390eadea4ef474fc429cdafd4ce7fcf18ff6454e727463af47  android/src/org/omnicore/snn/SessionController.java
bd3fb23750ced5fd38b3734e0286272d32a5e006d073a612b908183d2698c353  tests/SessionTest.java
c183b718036d4f2894583ffca0680b47a08a77f6562691cd87fdc461ef555e25  tests/ServiceModelTest.java
60f09c48100f2e04eb0a26b7295715682147e249fe5d0c5a801db2f0b8c3bb8a  tests/build_android_model.py
c97493875162473b1ca5a587b6df8aed873977b4a4a8650514f77c78064dd83c  tests/run_binder_model.sh
e6c7b592ffa205b12b1c99c60c5174c7643721ef9240be1a7958de8cdffa4978  ../../aosp81/install_overlay.py
f9a2eb69bd64ee43164157fec40a23ec302a6bfff1e3643719f21c072949d4ae  ../../aosp81/snn_overlay.py
a2521ed11cb34f4ad34258e1743f3a24e4ce5d01f137d78baa25e291e76b9993  ../../aosp81/tests/test_install_overlay.py
0175e1de4ecaad1e5021ed40c442ac158e5248602a81dfae8b86b64078650899  ../../aosp81/product/device/omnicore/generic/omnicore_emulator_x86_64.mk
92abbc885ac5a407869d12a63356706417e2e4b354c8173ff1b1e8d1dccfa895  evidence/binder-model-final.log
92c6fefdb850b59a16dfe86433faefc061fb0525060c3a4b2eff9c4276b6e7c1  evidence/overlay-green.log
