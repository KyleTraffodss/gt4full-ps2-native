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

W4 additional physical SAF result: external restricted PSU export of an independently authored TEST-00001 fixture verified in selected savegame directory. File 4608 bytes, SHA256 6240c0c08e84b1eba4f02aab04c3e8580ee080749f6a8d213ab3a741c7b30c77. Independent desktop parser recovered exact DATA.BIN (5 bytes) and META.DAT (21 bytes), verified app-private source generation pointer and payload unchanged. External reimport to distinct slot and external UI backup/restore NOT RUN; internal self-test PASS. UI cumbersome due long inline report and scroll/keyboard transitions; user requested transient blank after folder selection fix. Phone released; no sustained profile or real-title evidence.

## W5 source checkpoint (2026-12-29; integration in progress)
- Six Ultra-requested specialist dispatches accepted, six active concurrently observed; runtime effort not exposed. CPU/LD-SD/signed branch/JALR, independent 41 authored fixtures (84 total expected), compact UI/SAF lifecycle, one-action synthetic external PSU test, original OpenGL ES2 diagnostic, and offline QA/profile harness.
- Full Python regression: 82 tests, 81 passed, 1 skipped (Windows symlink privilege), exit 0. Targeted Java metric, summary, codec/independent evidence tests passed. Actual W5 host/device oracle and GPU execution pending.
- Authorized local user image read-only metadata inspected: expected USA boot serial and ELF32 MIPS headers match. Primary logical volume length differs from complete image and hybrid UDF recognition observed, so full image compatibility explicitly BLOCKED by current parser. On-device full hash calculated, unchanged source size and modification time, evidence private. No game executable body, soundtrack or assets extracted/transferred; authenticity and title execution not verified.
- Fixed source-level UX issues: giant JSON inline replaced with compact summary and preserved verified raw report; scoped asynchronous folder return with stable status, external one-action synthetic PSU test, GLES diagnostic separate from PS2 GS. Physical blank/resume fix and save/graphics/profile still require handset test.

### W5 verified integration (source 26109a46bc40e094bdf53b1ec37f0913274c864b)
- Native Windows x86_64 execution exit 0, 84/84 independent synthetic fixture outcomes matched. Physical authorized ARM64 APK 0.5.0 updated/launched, installed artifact exact, fresh report 749133 bytes SHA256 8ad56da9d6c0c512bdaebd6d8d2360ab75da66c437452c891d75c7f1031e882a identical to native Windows, independent 84/84 oracle PASS (32 OK, 36 expected faults, 16 explicit rejects). No retail-title CPU coverage claim.
- Android build exit0, versionCode5/name0.5.0 debug signed v3, ELF64 AArch64 and structure checks PASS. APK SHA256 a624b4fbeaac5da69c1cfbca8e9939fc8a0b99bf0d4019f854d376302fe18872; lib SHA256 46d0958afcf5c65fa7fe175fb430f822a32a9679cec049d845b07bf464adbd0b.
- Physical compact CPU report verified 379 characters, not raw 749 KB. Persisted exact SAF grant restored after update. Game listing shows authorized input present; no execution. Original picker-return transient blank retest still UNVERIFIED.
- Actual one-action external synthetic PSU via SAF PASS: independently verified export 4608B, exact authored payload, distinct slot reimport, backup, changed generation, restore and original source/archive unchanged. Actual independent readback matches manifest/payload and backup pointer. Genuine GT4 save and in-game behavior remain unverified.
- Physical original GLES diagnostic FBO COMPLETE 480p/720p/1080p. Visible rotating gradient triangle verified at 480p and 1080p; 720p status only. Device-specific GL identity and measured CPU timing evidence retained privately. GPU elapsed/presentation FPS and actual PS2 GS behavior NOT MEASURED. Long 15-minute diagnostic NOT RUN yet.
- V01 primary metadata and on-device hash PASS, full hybrid image layout unsupported. V03 synthetic CPU AOT PASS on physical ARM64; V04 generic platform/runtime coverage remains partial; V05 install/UI/SAF PASS scoped; V06 synthetic folder/PSU external workflow PASS; V07 81/82 Python pass, 1 skip; V08 15-minute diagnostic/retail performance pending; V09 basic lifecycle/grant PASS, picker blank retest pending; V10 incomplete. No GT4 port claim.

## W6 (2026-12-29)
- Six concurrent specialists: bounded hybrid ISO inspector/remote adapter, independent hybrid oracle, pinned upstream audit, synthetic HLE services, optional GPU timer, and device diagnostic/thermal mitigation. Ultra requested, actual runtime setting not exposed.
- Full Python regression 105 tests, 104 PASS and 1 Windows symlink privilege skip, exit 0. Added explicit primary-metadata mode, bounded UDF recognition/anchor diagnostics; strict mode still rejects unsupported full layouts. Independent 17 hybrid + 6 mock remote adapter tests pass. Actual new adapter remains untested on the user image; no full UDF/game execution claim.
- Official upstream source pin d21b8ac6cdb50e76e9f5417619cc07d5b4b4dac9 (GPL-3.0), selected 31 source-only blobs independently verified; no third-party source included in this repo, no retail title or upstream build. Audit identifies runtime-only Android, touch overlay incomplete, interpreter/HLE IOP, partial graphics and storage integration. Not a proven GT4 port.
- Native synthetic HLE host service runner: initial dynamic launch failure 0xC0000135, static relink PASS 102/102 checks, exit 0. Isolated immutable virtual I/O / timer / input services only, not authentic PS2 syscall or full device ABI.
- Optional GLES EXT timer bounded ring, nonblocking availability and disjoint invalidation, default NOT_MEASURED, targeted C++/Java/SDK checks pass. Actual device GPU elapsed not yet validated.
- Authorized physical 15-minute 480p Canvas diagnostic was cancelled early because OS reported SEVERE thermal status. No 15-minute completion or GT4 FPS claim. Exact device telemetry remains private. Renderer stopped and phone handed back. Local 30 FPS default / 60 opt-in diagnostic pacing, automatic severe stop/latch/manual cool resume and target_fps field implemented and targeted Java tests passed. No device/system setting changes. Physical mitigation unverified; do not retry until user ready and device cooled.
- New 0.6.0 code6 local debug signed ARM64 APK build exit0, structural ABI ELF64 AArch64 and signed/debug gates pass. APK SHA256 edca8e1374f7df03ab2336d0019d3413a2ce8c17c15e96bfa0b42191f826c45f; lib SHA256 4145f713ba4af9851fe5b0ba96a80c8995a92e82b0949fd1e12898e8fe437ffd. W6 not yet installed on handset. No change to proven W5 84-fixture semantics expected; generated 84, 68 translated/16 rejected; physical W6 regression pending.

## W7 source checkpoint (2026-12-29)
- Six distinct concurrent specialists observed: upstream build, upstream gate audit, CPU arithmetic, independent oracle, Android HLE, thermal QA. Ultra requested; runtime setting not exposed.
- Full laptop Python regression 113 tests: 112 PASS, 1 symlink privilege skip, exit 0. 139 authored fixtures (55 new), 103 translated and 36 intentionally rejected. Integrated native host and Android build pending.
- New MULT/MULTU/DIV/DIVU/MFHI/MFLO/MTHI/MTLO semantics and independent synthetic coverage. Local upstream pinned source-only decoder/control-flow executable passed 19 checks; full upstream AOT and retail title remain NOT RUN. No third-party source committed.
- Native HLE self-test 46/46 host checks; app bridge compiled, physical execution NOT RUN. Offline QA validates thermal preflight and bounded report; handset access paused by user. No new phone access, benchmark or GT4 compatibility claim.

### W7 verified integration (source 2683946b37cff42edb0302cdc843294a3def0478)
- Initial native host execution exit 0 but oracle FAIL: A52_unsupported_dmult fault UNSUPPORTED_SPECIAL != UNSUPPORTED_OPCODE. Two independent audits confirmed only the expected diagnostic was wrong (primary opcode 0, SPECIAL function 0x1c); no runtime or acceptance weakening. Focused oracle retest 10/10 PASS.
- Fresh committed-source x86_64 build and executable exit 0; 139/139 actual fixture states matched (66 OK, 37 intentional runtime faults, 36 explicit rejections). Report 1239559 bytes SHA256 4f6635e040ea1a7320a90d94ea8cb84a8ddd114dc10ad944091bbe642a123ee0; identical to initial native report. Generated 103 translated functions/36 rejections. Compiler emitted 83 unused-variable warnings, not errors.
- Android debug 0.7.0 versionCode 7 build exit 0; arm64-v8a ELF64 machine183, v3 signature/debug flag verified. APK SHA256 3b967b65d695e51a38d9bb04e65d86fb41812f6785a953ca28276f022393aba1; lib 6002360 bytes SHA256 b46f7b4268b7f416136f5c974dcf0e606ff75d9021647b658c2181ab27f5e2d9. Local artifact build-tools/android-20261229-184754-831/ps2kit-arm64-debug.apk.
- No phone access, install, native ARM64 execution of W7, genuine title boot or FPS measurement. User requested coding only until handset ready. Upstream decoder test is not standalone full AOT compilation; next gate is source-only synthetic upstream translator execution.

## W8 source checkpoint (2026-12-29)
- Six specialists concurrently observed: upstream translation and independent verification, branch-likely CPU and independent fixture oracle, synthetic guest HLE bridge, GIF packet parser. Ultra requested, runtime setting not exposed.
- Full laptop Python regression 133 tests, 132 PASS, 1 symlink privilege skip, exit 0 (39.018s). 179 authored fixtures (40 new, 1 formerly rejected BLTZL migrated, 138 unchanged). 136 translated expected, 43 deliberately rejected. Fresh native integrated execution and Android build pending.
- Genuine pinned upstream stock translator built locally (489 source and license files verified, ignored source closure); translated both symbol-rich A06 synthetic functions, no stubs/skips/unsupported/decode/correctness-critical fallback/errors. Three native x86_64 executions of unchanged generated code + restricted custom fixture adapter matched oracle, exit 0, report 16774 bytes SHA256 c01ebcc03669a3cc41622403807e1257f9f3f0167bd3ccb16848f1163bd7a64b. Actual ARM64 ELF cross-build exit 0, 5831016 bytes SHA256 6fe5e40ce21c1ed565bac98423a7bd170d9755764cb26afa58c414a54924ba81; build-only, execution NOT RUN. Stock runtime and retail compatibility NOT TESTED. Third-party source/generated code and binaries excluded from Git.
- Synthetic guest-memory HLE bridge 84/84 native host assertions twice; strict GIF packet parser 6699/6699 native host assertions twice. Isolated host modules only; not wired to Android/CPU execution or game renderer. No device contact or FPS benchmark at user request.

### W8 verified integration (source 4c4be6d7eb326eea3939309ac4167da827b934d9)
- Fresh Windows x86_64 native execution exit 0, 179/179 actual fixture states matched independent expectations (93 OK, 43 intentional faults, 43 explicit translation rejects). 136 translated. Report 1596126 bytes SHA256 d74880f4f94899626276e5164c39d2b271fcee7df78a050d58411c0f7aa87836. 92 unused-variable/label warnings, no compile errors.
- Android local signed debug 0.8.0 versionCode 8 build exit 0, verified v3 signature and ELF64 AArch64 arm64-v8a. APK SHA256 56c6fb6ae972e23ac849251dad3331049ed8becc0d201c03d9462bf578d3497a; lib SHA256 3c5efda24446b27db7532de84f4eec30fa395e7069b097bde40ec2752a191752, 6027112 bytes. Local artifact build-tools/android-20261229-190527-316/ps2kit-arm64-debug.apk.
- No handset contact or install/ARM64 execution this wave. No GT4 boot, FPS, real save completion or full upstream runtime claim. Next integration gate: connect isolated HLE and GIF modules to a synthetic guest execution path, retain fixture-oracle and fail-closed boundaries.

## W9 source checkpoint (2026-12-29)
- Six distinct agents active concurrently: synthetic host-service AOT bridge, independent fixture oracle, exact build linkage, GS state assembly, memory-card inspector, upstream GS memory component. Ultra requested; runtime setting not exposed.
- Full Python regression 162 tests: 160 PASS, 2 Windows symlink privilege skips, exit 0 (49.648s). 192 authored fixtures (13 new, all prior179 unchanged), 145 translated/47 static rejects expected. Fresh integrated native host and Android builds pending.
- Explicit fixture opt-in nonarchitectural BREAK hooks connect generated AOT to W8 HLE/GIF modules; default rejects markers, delay slots reject, no PS2 syscall/BIOS claim. A1 12/12 adversarial, A2 15/15 oracle, A3 8/8 link contract; exact host Git archive verifies every selected blob (no CRLF conversion).
- GS assembly original point/line/triangle subset 2734/2734 host assertions twice; not a renderer. Memory-card metadata 15 PASS/1 symlink skip with authored 8 MiB layouts unchanged; FAT/ECC/real save compatibility not verified.
- Actual unmodified pinned upstream GS memory component 1,146,379 host assertions PASS twice for 13 formats, separate independent depth-base crosscheck FAIL 4/4 exit3 (8192 stock vs 4096 reference at bp=8, x=y=0), not hardware-confirmed; do not integrate as accurate depth behavior. ARM64 cross-build-only exit0, ELF64 5794424 bytes SHA256 a47fd757fed11af8a65987117b6e5b38aa7697a9c162343b761ca3914deb8a51. Upstream lab source and binaries excluded from Git.
- No handset contact or benchmark; title boot, actual full graphics and game-specific save remain not tested.

### W9 verified integration (source 78512cb8a0a10ced23c109b66bcb7fc5b485a71c)
- Exact pinned host archive 211 entries, 203/203 selected Git blobs verified byte-identical. Native x86_64 execution exit 0, 192/192 actual fixture states match (102 OK including deliberately typed HLE/GIF error returns, 43 runtime faults, 47 static rejects). Report 1712060 bytes SHA256 f99c8e30ae49be7fbb431892c04978b63c9aa877a4a798679fd3147f2a53834e; 145 translated. 101 unused-variable/label warnings, no compile errors. The fixture-only opt-in genuinely calls linked HLE/GIF native modules at runtime; not a commercial PS2 execution environment.
- Android local signed debug 0.9.0 versionCode9 build exit0; arm64-v8a ELF64 machine183 and v3/debug gates PASS. APK SHA256 8e69b5884a91a8e6d5788f8f9cf0a1b487db89e2382ebb727757627e92dbc256; lib 6057928 bytes SHA256 758748e15992d47b6d8c29472b3aff2a340aae12c428331d296042bcda83fa33. Local artifact build-tools/android-20261229-191711-593/ps2kit-arm64-debug.apk.
- No physical installation/execution, FPS, GT4 boot or real save claims. Upstream depth-base mismatch remains separate FAIL; original GS state assembly is host-only and no rasterization yet. Next gates: safe report partition before more CPU fixtures, real synthetic raster output and memory-card FAT read-only.

## W10 source integration

Continued the W9 worktree. Recovered the zero-byte oracle from the pinned
W9 blob and extended its checks. Two initial assignments (raster and FAT)
were stopped at user request before delivering changes. All subsequent
work was solo. Partition contract, Android UI and host evidence are described
in docs/W10_INTEGRATION.md. Bounded FAT/root tests passed 6/6 on synthetic
inputs. Host raster passed 386 checks with 8x8 RGBA SHA-256
bb06ee68527faba05b9182db56a0fd50e18ea71d4d2413f3a52dea863038b5a0.
Stock depth crosscheck FAIL exit 3. Device preflight rose from LIGHT to
SEVERE before installation. No retail or performance evidence.

### W10 verification (source 9c6e394edff14ff2f7b19e0f8c2d32aa2e4ad03e)

- Python 169 passed, two Windows symlink privilege skips, exit 0.
  Java summary and thermal/pacer checks passed. Generated C ABI test passed
  at 192, 193 and 384 rows including invalid indices and byte overflow.
- Host build exit 0, 203 pinned blobs. 192/192 actual states matched twice
  via partitions and full report. 145 translated, 102 OK, 43 intentional
  faults and 47 explicit rejections. Full report 1712060 bytes matches W9
  SHA-256 f99c8e30ae49be7fbb431892c04978b63c9aa877a4a798679fd3147f2a53834e.
  Partition 0 (856013 bytes) 5fcabe0552637498cb505caa678f0fc77af6feb38f4408b74b0733e2b7b5b97e.
  Partition 1 (856061 bytes) 604377491446fb055b5ffa930fe2fb19f28736e32120848f85cf655df9d62668.
- Android 0.10.0 build exit 0, v3 and arm64-v8a ELF64 verified.
  APK SHA-256 37f9431a42749818f66c417f78b0149d5ddb02a0c55f45f980921230a3b7111e.
  Native library d1398fcbda33e37b0e3cfee9554ff69c86dd3e617022746d712f20f6e8dede90.
  Repeat thermal preflights MODERATE then SEVERE vetoed physical work.
  No installation or device performance measurement this wave.

## W11 source integration

Solo continuation. Added the A65 authored HLE input to GIF framebuffer path,
SLLV, A66 mask and reserved cases, and a private replay slot. See
docs/W11_HOMEBREW.md. The 195-entry suite now requires three partitions.
The first two retain W10 byte equivalence as a mandatory host check.

### W11 verified integration (source 508c6294dc1ac8e435eb0a95c5716a344ac39f60)

- Python regression exit 0, 170 PASS and two Windows symlink privilege skips.
  No subagents. Exact pinned host snapshot 210/210 blobs, x86_64 build
  and oracle exit 0, 195/195 actual states, 147 translated, 104 OK, 43
  intentional runtime faults, 48 explicitly rejected. There were 103
  unused variable or label warnings. Full CLI exit 2 as required above
  192. First two reports match W10 hashes. Third report 26748 bytes,
  SHA-256 9795d06a546ff23e9a1ca35929fb71f47e5e95523a02b097720f783961319bf8.
- Host 25/25 inputs, 16000/16000 RGBA pixels matched the independent
  oracle. Center frame SHA-256 6c073deb7aec006d9c8bb512404609a288839a54771ca12fdc9f812cdaf7f34a.
  Java slot test passed 25 positions and rejected 1800 corrupt or wrong-sized
  values. Separate local host-to-Java replay verified all 25 actual frame
  slots including full-byte readback, checksum and matching rerender.
- Android 0.11.0 debug build exit 0, verified v3 signature, ELF64 AArch64
  machine 183 and native frame and shard exports. 232 tracked Android inputs
  rehashed, all 195 authored ELF inputs identical to the host build.
  Generated C++ raw hashes differ due to 179 CRLF endings in the Windows
  preamble. The complete LF-normalized contents match. The host snapshot
  uses Git bytes and the Android build hashes actual worktree bytes.
  APK SHA-256 3c594b6ab9e91e38796c838c83ef7d1916781b9ea980096cace8733fcda5371a.
  Native library SHA-256 3c0c42a6fbe8d6efef140b8cef3946e29203522ddba788eeca3fc434f5c2a2b7.
- Physical test BLOCKED. Thermal status again changed from LIGHT to SEVERE,
  then ADB had zero transports. Neither new APK was installed. No phone
  save, ISO or system settings changed. Device ABI execution, lifecycle
  and sustained performance remain unverified for this build. W10 depth
  comparison still fails. No retail boot, full UDF loading, complete GS,
  commercial save or 1080p performance claim.

### W11 device gate after reconnect

One transport returned. The first guarded preflight read SEVERE (3).
The local driver stopped with exit 1 before install or launch. No further
workload attempted. Wait for stable NONE or LIGHT before physical testing.

## W12 battery-limited device checks

Solo wave. W11 APK installed with replacement, installed package SHA-256
matched the build, launch returned OK and the CPU page was observed with the
native library ready. An initial window-focus query failed and a second
check using the aggregate window service confirmed the foreground app.
W11 only allows the CPU actions at NONE or LIGHT. Previous thermal stops
remain historical results. W12 separates the manual single-test battery
gate from the existing sustained renderer gate. See docs/W12_DEVICE.md.

### W12 verified on ARM64 (source 98887663e0f3f4177e88719836de28cf919df6d3)

- Solo, zero subagents. Python exit 0, 170 PASS and 2 Windows symlink
  privilege skips. Java thermal/pacing and report tests exit 0. Windows
  x86_64 build exit 0, 210 pinned blobs, 195/195 states, 25/25 software
  frames (16000 pixels) matched. Shard digests unchanged from W11.
- Android 0.12.0 build exit 0. Debug v3 and arm64-v8a machine 183 PASS.
  APK SHA-256 a0f6cd6f3b7b1e777f2f20d9ee7205bd4c3cd345e2169323327fa98b93eade43.
  Native library unchanged from W11, SHA-256
  3c0c42a6fbe8d6efef140b8cef3946e29203522ddba788eeca3fc434f5c2a2b7.
- Installed update with matching on-device APK digest and successful launch.
  Physical UI runs produced three fresh private receipts with distinct IDs
  and exact host bytes, 195/195 verified by the independent oracle, exit 0.
  104 OK, 43 intentional runtime faults, 48 translation rejections.
  HLE 46/46 PASS. Private 70-byte slot contents matched the authored
  encoding. Frame digests matched after movement, saving and loading and
  again after force-stop and cold launch. Details in docs/W12_DEVICE.md.
- Sampled battery remained in the 39.8 to 40.4 C range during W12 checks.
  Continuous rendering and profiling were excluded. No retail title boot,
  native gameplay FPS, full UDF support or real game save claim.

## W13 source integration

Solo wave. Added a native synthetic ISO9660 subset, SYSTEM.CNF resolution,
ELF32 program header checks, compiled text binding, BSS initialization,
non-base entry and a guest stack/call test. A67 uses no service markers.
The desktop --boot command and Android CPU action share the same generated
program. The dedicated C++ parser test passed 126 checks, exit 0.
See docs/W13_BOOT.md. Retail startup and external image loading remain
unverified and outside this synthetic path.

### W13 verification (source ce9c0b3c8fac7d7ab9ddee11c940c1e42fced2c0)

- Python regression exit 0, 174 PASS, 2 Windows symlink privilege skips.
  Host archive 214/214 pinned blobs. Windows x86_64 build and oracle
  exit 0, 196/196 states (148 translated, 105 OK, 43 intentional runtime
  faults, 48 explicit rejects). All 195 W12 rows remained byte-identical.
  Third partition 35653 bytes, SHA-256
  9f460dfc23574240cb846a3f133f08d8340a657b91d170377f5a2ed3404a14b9.
  25 frames, 16000 oracle pixels passed. Native disc test 126 checks passed
  again on the committed build output.
- Two standalone boot invocations gave identical 8919-byte reports matching
  the oracle-verified A67 state, SHA-256
  ccf4838ab5a143be8aa51217ce82e157fb78e96845cdc7ae0c21b78ae5276eea.
  Entry 0x00120008, 16 steps, return 42 and stack pointer 0x00201000.
- Android debug 0.13.0 build exit 0, apksigner v3 and structural checks PASS,
  arm64-v8a ELF64 machine 183, native loader and JNI boot symbols confirmed.
  Rehashed 236 tracked Android inputs. 196 ELF files and the generated disc
  matched the host bytes. Generated C++ matched after CRLF normalization.
  APK SHA-256 567b8ccc3df0f6214b656e97970a0dd7dad301289d75546b75268e6a64ffa124.
  Library SHA-256 bd750a763f5f76c2679c44a43d0ee4996ff633bc14182d872b4f142ab2794cd3.
- Device QA BLOCKED. Repeated ADB inventory returned zero transports.
  Driver exit 1 before battery measurement, transfer, install or launch.
  W12 remains the last physical evidence. No retail image access, game boot
  or gameplay performance result.

### W13 physical verification after reconnect

No subagents. Installed the same signed W13 build over the prior debug
package and confirmed its on-device APK SHA-256. Both the initial boot
and a fresh boot after stopping and relaunching this app produced the
host's exact 8919 bytes, including 16 steps, return 42 and restored stack.
All three partition receipts and both boot receipts had distinct run IDs.
The first driver run stopped on window focus loss after two partitions
(exit 1). The resumed driver rechecked them and completed the full
196-state oracle and 46 HLE assertions (exit 0). One PSS reading was
70604 KiB. Cold restart and private slot replay at X=11 passed (exit 0).
Battery samples across the commands ranged from 39.6 to 40.2 C
(113 readings). No retail media or sustained rendering tested.

## W14 source and direct loader checks

Continuing from 7608e73d5b14079b3ff10b5517b77ce9eed33e61 with zero
subagents. The [mapped boot test](docs/W14_MAPPED_BOOT.md) adds seven
authored fixtures to the W13 corpus. Generation produced 155 translations
and 48 explicit rejections. Standalone native parser tests passed 126
v1 and 266 v2 cases. Five focused Python startup tests passed. All exited
0. Full build and device evidence follow separately.

### W14 pinned host

Source a928c3d160316c60776bd50bdf32f4dcf6548a9f. Python regression
ran 179 tests, 177 passed and two Windows symlink tests skipped due
to unavailable privileges (errno 22), exit 0. The pinned host build
verified all 221 Git blobs and passed the independent x86_64 oracle
for 203 fixture states, exit 0. These comprise 107 successful runs,
48 intentional faults and 48 rejections. All 25 synthetic frames
matched the pixel oracle across 16000 pixels. The legacy 192-row
digest stayed pinned. The W13 and W14 boot actions were deterministic
across two invocations each.

| Output | Bytes | SHA-256 |
|---|---:|---|
| W13 boot | 8919 | ccf4838ab5a143be8aa51217ce82e157fb78e96845cdc7ae0c21b78ae5276eea |
| W14 mapped boot | 8924 | a91369c7bdaa00150713dc9e1f4476737de54583f52c022f4bfd77f75992abd1 |
| Partition 0 | 856013 | 5fcabe0552637498cb505caa678f0fc77af6feb38f4408b74b0733e2b7b5b97e |
| Partition 1 | 856061 | 604377491446fb055b5ffa930fe2fb19f28736e32120848f85cf655df9d62668 |
| Partition 2 | 98045 | d2047e81cbd00977072b0f495dca0c6bfd60672c7050e06f456fa00d01a84a92 |

### W14 Android build and first run

Android build and ABI verification exited 0. Debug 0.14.0 (14) for
arm64-v8a verified with apksigner v3. SHA-256 of the local and installed
APK matched fe675fb1057347bed58e7f362f93bb9aa6d8505abf2ed530ccb8d9d157ad74ed.
Native library SHA-256 was 9c9faab4aba788a3fd23cef040985d7470dc9c1dcd351089aa43a684ca51ca7e.
The same debug package was updated in place without clearing its data.

The monitored physical driver exited 0. Both standalone reports and
all three partitions matched the five pinned outputs above byte for byte.
The handset oracle passed 203 states and the separate HLE check passed
46 assertions. A single PSS sample was 69959 KiB. No sustained render
or FPS measurement was attempted.

### W14 cold replay and receipt audit

Cold replay exited 0 after stopping and relaunching the project app.
The W13 report again completed in 16 steps. The W14 mapped guest took
17 steps, returned 42 and restored SP to 0x241000 and RA to 0x300000.
Both cold outputs matched their host and first-run counterparts exactly.
All seven checked receipts had independent run IDs. Re-reading the
private synthetic slot verified its bytes and the frame at X=11.
The final offline receipt and state audit exited 0. During installation,
live tests and cold replay 132 battery samples ranged from 39.0 to
39.6 C. Android reported LIGHT and SEVERE. Tests were short operations
under the one-shot gate. No retail media or personal save was opened.

W14 PASS covers only the authored segmented boot, test corpus, HLE
and synthetic replay above. Retail boot, retail save compatibility,
completion and 1080p gameplay performance remain unverified.
