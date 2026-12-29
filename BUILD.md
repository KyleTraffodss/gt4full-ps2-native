# Build and local Android installation

Status: W2 source build procedure. No port of GT4 claimed. App content is generated synthetic fixture code plus generic Java/JNI frontend.

## Required versions / provenance

- Windows host, Python 3.14.7, Java/Javac Temurin 21.0.13+9.
- Android SDK API 35 platform rev2, build-tools 35.0.0, command-line tools 12.0 (existing local SDK; do not reinstall).
- Android NDK r28c, revision 28.2.13676358, Windows x86-64.
  Official direct archive: https://dl.google.com/android/repository/android-ndk-r28c-windows.zip
  Published 748118221 bytes; SHA-1 086bba43ff2f5eb0e387b15c8278bb4e0d89ba1d, verified from https://developer.android.com/ndk/downloads/older_releases (official Android NDK unsupported releases wiki). This historical pin matches upstream documented version, not current LTS.
  Download verified exact bytes and SHA-1; SHA-256 6BEC98AC2354D8A919760889A1A41D020132E5E8CFA1B1FE51610A72C36A466B. NDK licenses and notices retained locally.
- Existing platform-tools adb 37.0.3-16887417; no Gradle required for this explicit SDK tool route.
- SDK terms and component licenses apply; no redistributing the SDK or debug key. Third-party source license obligations remain separate.

## Invocation

From the exact project root on the laptop, set ANDROID_SDK_ROOT to the existing SDK path and JAVA_HOME to the existing JDK path. The NDK folder must exist at toolchains/android-ndk-r28c and carry the exact revision; never fetch unverified third-party binaries.

    pwsh -NoProfile -File scripts/build-android.ps1
    # Alternative on Windows with PowerShell:
    powershell -NoProfile -File scripts/build-android.ps1

The script compiles only android/native/jni_bridge.cpp and generated/aot/aot_suite.cpp with API28 arm64 target, C++17, clang++, and static C++ runtime. It emits a JNI shared library with 16KiB max page alignment and checks ELF64 / AArch64 via NDK tools. The script records readelf/objdump, compiles Java 8-compatible source using platform SDK, uses aapt2, d8, a ZIP packager, zipalign, and apksigner, then checks package native ABI and signed artifact. It does not build the guest game.

Outputs: build-tools/android-<timestamp>/build.log, native-readelf.txt, native-disassembly.txt, ps2kit-arm64-debug.apk, source-independent APK and library SHA-256. The run is fresh and does not overwrite an existing run. Keep build-tools and toolchains out of version control; the debug key in build-tools/private/debug.keystore must never be committed or shared. The debug signing credentials are conventional Android debug only and are not production signing credentials.

Source/tool versions pinned support procedural repeatability; APK byte identity across separately generated signatures/timestamps is not established. Actual compile/package/test logs and execution evidence are required for PASS.

## Device-only validation (orchestrator runs separately)

Identify exact authorized serial with adb devices -l. Use adb -s SERIAL install -r <APK> (only this project package org.dot.ps2kit), then adb -s SERIAL shell am start -W -n org.dot.ps2kit/.MainActivity; record result, scoped logcat, independent oracle comparison, lifecycle and profiling. Device install and runtime proof separate from ABI verification. No system settings, data outside own app, or personal files. No actual GT4 input until authorized source and compatibility route permit.

Regenerate the authored inputs and translated source before building:

    python tools/build_aot_fixture.py --fixtures fixtures/aot --out generated/aot
    python tools/aot_translate.py --input-dir generated/aot --out generated/aot
    python -B -m unittest discover -s tests -v

W2 build succeeded with the stated pin. Use the actual device oracle before claiming AOT semantics or installability. See CHECKPOINT.md.

## W3 build change: automatic clean generation

The build script now regenerates synthetic fixture ELF and AOT C++ from authored `fixtures/aot` and pinned Python generators in **each new build run**, at `build-tools/android-*/generated/aot`. No manual generation in the ignored root `generated/aot` is needed to create an APK; the manual commands above remain useful for authoring/test workflows only. It checks generated source SHA against translation_manifest.json and records `source-sha256.json`, checking no tracked build inputs changed during the run. Explicit manifest versionCode/versionName are required and final aapt badging compared to source package/version. W3 authored version is 3 / 0.3.0.

ZIP packaging uses normalized metadata/order, bounded allowed entries, and strict path/duplicate/native header/DEX naming guards. 15 focused synthetic packager tests passed. Build log and output SHA are evidence, not a claim that repeat signed builds are byte-identical; compare actual artifacts and per-entry contents using the same key, tools and sources. See docs/W3_BUILD_REPRODUCIBILITY.md.

## W10 integration

Use the current scripts for the exact source lists including HLE, GIF and
generated AOT. Run the regression command above and then
`pwsh -NoProfile -File scripts/build-host.ps1 -Revision FULL_COMMIT_SHA`.
The build verifies committed input blobs and actual partition results.
See [W10](docs/W10_INTEGRATION.md) for additional native tests.
The Android command above builds from the working tree and never contacts
a handset. Keep all signed outputs and personal evidence local.

## W13 startup check

The pinned host build runs --boot twice and compares its single state to
the independently verified partition. It writes boot-results.json in the
fresh host output directory. To test the parser separately, compile
tests/boot_disc_test.cpp with runtime/boot/disc.cpp, C++17 and assertions
enabled. Pass the generated snapshot/generated/aot/A67_disc_startup.disc-fixture
as the only argument to the test executable. Keep both files in ignored
build output. Android uses the same runtime source and embeds only the
bounded authored synthetic image. See [W13](docs/W13_BOOT.md).

## W14 mapped startup check

Run the pinned host script as above. Its oracle invokes --boot-mapped
twice and saves mapped-results.json. Compile tests/boot_mapped_test.cpp
with runtime/boot/disc.cpp using C++17 and assertions enabled. Pass
snapshot/generated/aot/A68_segmented_startup.disc-fixture from that
build as its only argument. Run the W13 parser test separately. See
[W14](docs/W14_MAPPED_BOOT.md) for hardware acceptance and limitations.
