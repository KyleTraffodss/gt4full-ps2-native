# Wave 7 — Android synthetic HLE service diagnostics

## Scope

The CPU tab's **Run synthetic HLE self-test** button invokes
`Java_org_dot_ps2kit_MainActivity_nativeRunHleSelfTest` in
`android/native/hle_bridge.cpp`, linked with the actual
`runtime/hle/services.cpp` implementation and the independent authored
`runtime/hle/selftest.cpp` assertions. This is fixture-only HLE service behavior,
not real PS2 BIOS, IOP or syscall compatibility. There is no retail executable,
game input, save data, interpreter, JIT, external clock or Android controller in
this test. The W6 102-check C++ host runner and service implementation are unchanged.

The 46 assertion rows include independently expected return statuses, virtual
blob bytes and cursor offsets, failed mount and read atomicity, isolated/stale
handles, deterministic clock and timer expiry, time regression rejection,
timer type and overflow rejection, input snapshots and failed injection
atomicity. Each row records the observed value, fixed expected value and pass
flag. The Java parser verifies the exact case IDs/order and fixed expected
values, matching per-case flags and counts, ASCII encoding, size and schema.

## UI and report contract

- The operation uses the existing single native/storage background worker.
  Rendering is stopped through the existing native-busy lifecycle; frame cap,
  thermal controls and GLES query implementation are untouched.
- JNI and Java HLE report limit: 16 KiB. The raw synthetic JSON is stored with
  `AtomicFile` as app-private `files/hle-results.json`. Actual stored length
  and SHA-256 must match the returned JSON; the saved report is parsed again.
- The compact CPU-tab result is a 46-check pass/fail summary, up to three
  failing case IDs, scope disclaimer, byte count and hash. Startup labels
  any prior HLE report as previous rather than evidence of a new execution.
  Failed assertions are retained as FAIL evidence, not relabeled as PASS.
  No raw HLE report is exported to shared storage.
- Fresh log markers: `HLE_RUN_BEGIN id=...`, `HLE_REPORT_SAVED bytes=... sha256=...`,
  `HLE_RUN_END id=... status=pass_report_saved|assertion_failed_report_saved|failed`.
- The ordinary AOT CPU fixture reports now permit exactly 2 MiB and at most
  192 rows (to accommodate the W7 corpus and align the authored fixture builder
  and device QA cap). The JNI copy, Java schema, app-private exact SHA readback
  and explicit savegame export all retain finite bounds. Independent profile
  reports retain the original 1 MiB bound. A fixture count of 139 is accepted;
  192 is the maximum and 193 rejected. The HLE cap stays separate.
- Manifest versionCode 7 / versionName 0.7.0. `scripts/build-android.ps1`
  compiles the new JNI source and HLE implementation/self-test, includes the
  JNI bridge and all runtime sources/headers in original source hashing, and
  checks required source paths. Full APK integration remains a parent-controlled
  gate.

## Actual focused Windows tests (before full APK build)

| Check | Result |
|---|---|
| Android NDK r28c `clang++ --target=aarch64-linux-android28 -std=c++17 -Wall -Wextra -Werror -fsyntax-only -I runtime android/native/hle_bridge.cpp runtime/hle/services.cpp runtime/hle/selftest.cpp android/native/jni_bridge.cpp` | PASS, exit 0; syntax only |
| LLVM-MinGW host C++17 static compile with `-O2 -Wall -Wextra -Werror -static -I runtime runtime/hle/services.cpp runtime/hle/selftest.cpp` and tiny runner printing `run_selftest_json()` | PASS, exit 0 |
| Host runner twice; Python verified all rows against the fixed case expectations, schema, scope, count, flags, 16 KiB cap and exact repeat bytes | PASS, each executable exit 0; 46/46 checks; 4,349 bytes; SHA-256 `ceb8e7793383f4a3d428abe833ad0e0a5bb6de58e2c431445010753a50591af6`; Python exit 0 |
| All app Java sources + `tests/FixtureReportSummaryTest.java`, android-35.jar, `javac -encoding UTF-8 -source 8 -target 8` | PASS, exit 0; 4 existing-style source/target warnings and deprecated API note |
| `java -cp <classes> org.dot.ps2kit.FixtureReportSummaryTest` | PASS, exit 0; exact 2,097,152 bytes accepted; 2,097,153 rejected; invalid/empty/overflow and 139/192 fixture count boundaries checked |
| Parser syntax check on `scripts/build-android.ps1` | PASS |

Host report is retained locally under the ignored
`build-tools/w7-hle-focused-b3913a10d572474db07e2dd9834afeb3/hle-selftest-host.json`.
Do not confuse host x86-64 output with an Android app run. The Android JNI
call sequence, UI, native executable result on ARM64, on-device AtomicFile
readback/hash, full AOT corpus and APK packaging/install have **not been
executed by this worker**. W7 integration/device validation must record those
separately; no GT4 playback or compatibility claim follows from these checks.

## Physical device acceptance after integrated APK build

Only with the device cooled and parent-controlled testing: open the CPU tab,
select **Run synthetic HLE self-test**, observe the compact result, and correlate
the fresh HLE run markers with the current app-private report's exact length,
SHA-256, schema and case assertions. A missed marker, stale report, count or hash
mismatch is FAIL/UNVERIFIED. This verifies only the authored services inside
the ARM64 diagnostic APK. It is not a game-performance benchmark.
