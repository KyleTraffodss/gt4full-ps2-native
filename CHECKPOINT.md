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
