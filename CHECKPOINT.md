# PS2 ARM64 compatibility toolkit — checkpoints

## W1 (2026-12-29)
- Package audited; 10 ZIP entries matched local files byte for byte. Three authored synthetic ISO inspection tests passed (exit 0).
- Six specialist assignments completed; maximum observed concurrency five. Design and audit outputs: docs/W1_AOT_FIXTURE_DESIGN.md, docs/W1_SAVE_DESIGN.md, docs/UPSTREAM_AUDIT_W1.md.
- ADB connection to a physical ARM64 Android device verified; device-specific evidence retained locally.
- V01: BLOCKED — authorized target ISO has not been provided at a verified local path.
- V02–V10: BLOCKED / not yet demonstrated beyond baseline synthetic ISO tests and designs. No native ARM64 execution, APK, title compatibility, save import or performance claim.
- User authorized a project-isolated public repository; original inputs, test-device evidence and signing material are kept outside version control. Parent worktree is not modified.
- W2 in progress: generic authored-fixture AOT compiler, Android frontend/JNI, transactional save manager, toolchain, independent regression oracle.
