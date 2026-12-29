# PS2 ARM64 compatibility toolkit — checkpoints

## W1 (2026-12-29)
- Package audited; 10 ZIP entries matched local files byte for byte. Three authored synthetic ISO inspection tests passed (exit 0).
- Six specialist assignments completed; maximum observed concurrency five. Design and audit outputs: docs/W1_AOT_FIXTURE_DESIGN.md, docs/W1_SAVE_DESIGN.md, docs/UPSTREAM_AUDIT_W1.md.
- ADB connection to a physical ARM64 Android device verified; device-specific evidence retained locally.
- V01: BLOCKED — authorized target ISO has not been provided at a verified local path.
- V02–V10: BLOCKED / not yet demonstrated beyond baseline synthetic ISO tests and designs. No native ARM64 execution, APK, title compatibility, save import or performance claim.
- User authorized a project-isolated public repository; original inputs, test-device evidence and signing material are kept outside version control. Parent worktree is not modified.
- W2 in progress: generic authored-fixture AOT compiler, Android frontend/JNI, transactional save manager, toolchain, independent regression oracle.

## W2 (2026-12-29)
- Six specialist assignments completed, all six observed concurrently: AOT core, independent oracle, Android frontend/lifecycle, save manager, official build tooling, native bridge/ABI verification.
- 17 independently authored synthetic ELF fixtures generated; 14 translated to static C++ and 3 rejected explicitly. No runtime guest opcode interpreter or JIT in this claimed fixture path. Actual semantic execution on ARM64 is still pending.
- Laptop regression: 31 tests, 30 passed, 1 skipped (Windows symlink creation errno 22), exit 0. Save manager supports only toolkit folder-v1; transactional import/export, multiple slots, backup/restore and fault recovery tested. Actual PS2 save formats and in-game completion unverified.
- NDK r28c revision 28.2.13676358 pinned and official SHA-1/size matched. Native AArch64 ELF64 shared library and signed debug APK built successfully; signed APK verification and independent structural check passed, no physical installation/execution claim.
- APK SHA256 4d20ca6d8043ee0254ed8eab609e5233413a9988a7ca211585237fe81fd39329. Native library SHA256 a9299b5ea0e8f9d8f524831551a4714ae175cd0a8c94afef0adc8badbc53ffeb. Local build logs retained privately; generated artifacts not committed.
- V02 build/structural verification PASS scoped to this build, repeat-build identity not established. V03–V05 physical execution and semantic comparison BLOCKED pending reconnect; V06 folder-v1 test PASS only; V07 30 passed/1 skip; V08 no actual FPS, V09 lifecycle unverified, V10 incomplete. V01 authorized title ISO path remains missing.
- User requests shared Android storage folder PS2Kit/game and PS2Kit/savegame using user-selected SAF tree, without root or reliance on Android/data. Next wave will integrate safe external folder and Android save UI while awaiting device. No GT4 port claim.

## W3 (2026-12-29)
- Six specialists dispatched and observed active concurrently. A1 hardened AOT input/ELF, manifest invalidation and indirect jump dispatch; A2 read-only ISO9660 BOOT2/ELF metadata, extent checks; A3 scoped SAF tree and Android UI; A4 bounded synthetic PSU import/export + folder-v1; A5 pinned reproducible packaging and adversarial tests; A6 Android transactional folder-v1 save engine.
- Full Windows regression: 65 tests, 64 passed, 1 skipped (symlink privilege errno22), exit 0. Genuine input/real PS2 completion remain unverified.
- Two independent fresh per-run W3 builds both exit 0; each regenerated 17 authored ELFs, 14 translated and 3 rejected. Signed version 0.3.0 APK arm64-v8a SHA256 9879c122cac615a1e0af2f6435ea6eea8ee519f05ad3fbf87072ac9bf0d83bd2 identical; native lib SHA256 4134637dd841c7141b250470c883d2fcd51eecc7bc259fca33802e40da92eb4b identical. ELF64 machine183, signed v3 verified. Repeatability scoped to this exact laptop, SDK/NDK/JDK and same local debug key; not universal.
- External user-selected SAF tree requested /storage/emulated/0/GT4 native/ with game/ for lawful local ISO, savegame/ for custom saves. Scoped permissions, folder validation and Android save engine compiled, not physically tested. Desktop restricted flat PSU parser checked on independently authored fixtures; other formats and actual retail save compatibility unsupported/unverified.
- V02 two matched signed builds PASS; V03/V04/V05/V09 actual native app, SAF, lifecycle and runtime pending device reconnect. V06 Windows folder-v1 and synthetic PSU payload roundtrip PASS; Android save NOT RUN. V07 64 pass/1 skip. V08 FPS/thermal NOT RUN. V01 input path not provided, V10 incomplete. No claim of retail title compatibility.

## W4 source checkpoint (2026-12-29; integration in progress)
- Six subagent dispatches requested Ultra and accepted, six active observed. Actual runtime effort not exposed. Scoped tasks: CPU semantics, independent oracle, Canvas profiling/SAF UI, Android PSU support, host toolchain/debug build, physical W3 test.
- 26 new independent authored fixtures, 43 total expected states. Full Python regression 67 tests, 66 passed, 1 skipped (Windows symlink privilege), exit 0. W4 native semantic build execution pending.
- W3 frozen x86_64 Windows native host execution demonstrated: 17/17 oracle matches, exit 0. W3 signed APK installed/launched on an authorized physical ARM64 device; native JSON shown, full oracle blocked by run-as package not debuggable. Physical report retained privately. W4 local debug build now explicitly applies and checks debug-only aapt2 flag; source manifest does not grant production debug.
- Android storage exact lowercase gt4-native/game and gt4-native/savegame selected via SAF; restricted PSU Java codec 19/19 synthetic tests and normalized cross-language payload/archive roundtrip, Android class compilation; Canvas metric Java harness passed. Actual Android save/SAF/profile pending.
- No GT4 ISO supplied; no retail AOT, assets, FPS or genuine save compatibility claim.

### W4 verified native execution (exact source 34d0db6c7384e083e4bd54d09aa59d35ff2bb94e)
- Windows x86_64 native host executable compiled with official pinned LLVM-MinGW and ran exit 0, 383460-byte report; independent oracle PASS 43/43 (14 OK, 22 intentional runtime faults, 7 explicit translation rejections).
- Local-only signed debug APK 0.4.0 built exit 0; ELF64 AArch64 machine 183, ABI arm64-v8a, v3 signature and debug flag verified. APK SHA256 24899b468a00ec1bc6bcf2e76e4c808c7475928afa1289e5b063c17b93da20aa; library SHA256 2f10355f3b8f9adc58de16b33fded1bd8bbf43eae3cb13f2e29bb685f01a14a6.
- Actual authorized ARM64 Android device update/install and launch succeeded (exit 0). Native execution through UI, actual app-private report read, independent oracle PASS 43/43, SHA256 643ee0dbd8b2a880990f670f375de0bfc5397a8e385aa37225a74cc0f47d7d41 precisely identical to Windows host report. This establishes synthetic CPU subset native ARM64 AOT; not complete PS2 emulation or GT4 compatibility.
- Android actual scoped selection primary:gt4-native persisted across ordinary app restart; game and savegame child listings successful. Internal synthetic save self-test: generation, backup/restore, region rejection, restricted PSU codec 19 cases, transactional import/restore, normalized export and malformed rejection observed PASS on physical device. External SAF PSU roundtrip pending.
- User reported brief blank after returning from folder picker; app normal afterward, no app-scoped error observed, cause unverified. Giant inline native JSON makes controls impractical. Fix compact summary and lifecycle/resume UI next; preserve raw report internally. No actual presentation/GPU/FPS/15-minute performance claim. Genuine ISO and real save still unavailable.
