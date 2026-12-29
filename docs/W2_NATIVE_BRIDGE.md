# W2 A6 - Native bridge and ARM64 evidence

## Implemented contract
- runtime/host_runner.cpp calls the actual extern "C" const char* ps2_aot_run_suite() implemented in generated/aot/aot_suite.cpp. It writes only untouched returned JSON bytes to stdout, including Windows binary stdout mode to avoid newline translations. Exit 0 means output delivery, not success of fixture expectations. Null/exception returns 2; output error returns 3.
- android/native/jni_bridge.cpp exports Java_org_dot_ps2kit_MainActivity_nativeRunFixtures, matching the Java private instance method. Calls the same generated suite, copies ASCII JSON via JNI NewStringUTF, throws Java IllegalStateException on null/exception, respects pending JNI exceptions. Neither bridge uses expected states or contains interpreter/JIT. Java uses a single background worker; don't invoke generated static-result-buffer API concurrently.
- Link with C++17 and exceptions enabled, NDK JNI include via clang wrapper, generated/aot/aot_suite.cpp. Android library name libps2kit.so. Host shares exact generated C++ source, no JNI dependency.
- tests/verify_arm64.py validates ELF64 little-endian ET_DYN EM_AARCH64=183, bounded program headers, PT_LOAD extent, alignment, at least one file-backed executable PT_LOAD. APK mode reads ZIP only, rejects duplicate names, requires AndroidManifest.xml, classes.dex, lib/arm64-v8a/libps2kit.so and only valid ARM64 native library entries; returns SHA256 of APK and each ELF. Structural check is not package signature, dynamic link, runtime execution, or AOT semantics. It does not verify arbitrary malicious ELF safety or parse APK resources/manifest.
- Lightweight synthetic verifier test ran via Python -B and in-memory synthetic ELF headers (no actual program); exit0, 1 structurally accepted, 4 malformed/truncated/wrong-machine or wrong-type rejected; result: "Synthetic verifier logic: 1 structural accepted, 4 rejected; no native execution". No C++ compiler/build, physical app test or FPS on A6.

## Evidence procedure for parent integration
From exact workspace, compile the host runner and generated suite with actual installed compiler/version, record command+source hashes+exit, collect stdout exactly to a separate UTF-8/binary artifact (Windows PowerShell legacy redirection can change encoding; prefer Python subprocess.run(...,stdout=opened_binary_file,check=True)). Pass raw JSON to independent test oracle. Failure statuses may be intentional per fixture; do not assert every status must be ok or treat exit0 as correctness. Use same source hash for host and Android.

Run structural validation on the actual native shared lib and APK:
    python tests/verify_arm64.py --elf <out>/libps2kit.so
    python tests/verify_arm64.py --apk <out>/prototype-arm64.apk
Record exact tool output, native library SHA equality to APK internal library, APK digest. Also verify signers using actual apksigner, application package/ABI/minSDK using actual SDK tools and NDK llvm-readelf/llvm-objdump. Structural verifier intentionally returns execution=NOT_RUN. Record link map/symbol/disassembly and inspect generated source for direct native control flow (no runtime guest decoding/JIT). AArch64 ELF64 is architecture evidence only.

Actual physical Android ARM64 device install/run (serial locally selected and not published, no global device logs):
    adb devices -l
    adb -s <authorized-device> install -r <actual-apk>
    adb -s <authorized-device> shell am start -W -n org.dot.ps2kit/.MainActivity
Ensure foreground shows app before input. Tap app's Run native fixtures button, wait for actual NATIVE RETURN output. Verify exact resulting fixture JSON against independent oracle (obtain app-owned artifact via run-as if implemented by Java specialist; otherwise only app-scoped recorded UI, no claim of full JSON equality from a partial screen). For an app-private files/aot-suite.json report, use Python subprocess to capture bytes of adb exec-out run-as org.dot.ps2kit cat files/aot-suite.json; check exit, digest and scope; avoid global logs or device filesystem enumeration. Confirm report was freshly written in this execution, not stale prior launch. Use adb shell pidof org.dot.ps2kit then adb logcat --pid=<PID> -d for current app process only; record error/stack traces and ensure PID has not changed. Do not collect personal phone data. Record actual launched app/correct hash; preserve original user files.

W2 frontend diagnostic Java Canvas is not native GS, emulator wrapper, real game rendering or V08 performance evidence. V03 requires real on-device JSON match and source/disassembly boundary, V05 requires actual install/run, while V04/V08/V09 require separate tested runtime/lifecycle/performance. No GT4 compatibility claim.
