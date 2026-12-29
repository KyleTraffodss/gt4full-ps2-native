# W4 A5: Windows native synthetic fixture proof and Android debug-only gate

## Host toolchain selection

Initial host audit: no clang++, g++, gcc or MSVC cl on PATH. WSL list returned exit 1 with "The system cannot find the path specified." Existing package-manager gcc/llvm junctions pointed at absent compiler payloads. The Android NDK cross compiler is not evidence of an available Windows CRT. No system installation, WSL installation, global PATH update or account changes were attempted.

Project-local portable LLVM-MinGW selected from the upstream official release metadata (not a mirror):

- Release: https://github.com/mstorsjo/llvm-mingw/releases/tag/20261020 (stable release, LLVM 23.1.4, published 2026-10-21 UTC).
- Public metadata: https://api.github.com/repos/mstorsjo/llvm-mingw/releases/tags/20261020 — asset name, byte size and SHA-256 digest returned by the upstream GitHub release API.
- Archive: https://github.com/mstorsjo/llvm-mingw/releases/download/20261020/llvm-mingw-20261020-ucrt-x86_64.zip
- Download exit 0, exact size 190612575 bytes, actual SHA-256 fd5462b7f5d93b2ff981fcd3f9c7e427e47f3203c64ea91c27bcc444eebd74cd matched API digest.
- Before extraction: 9299 archive entries, all plain files/directories, one fixed top-level directory, 749515686 uncompressed bytes. Checked archive member traversal/unsafe Windows paths, casefold duplicates, and symlink/nonregular modes, and rechecked archive hash; extraction exit 0.
- Compiler actual --version: clang 23.1.4, LLVM commit 7a941dfb2877a0b8cf30323fefa85ad019e0b0f5; -dumpmachine x86_64-w64-windows-gnu; LLVM readobj 23.1.4. Both version probes exit 0.
- Local paths: toolchains/host-only/llvm-mingw-20261020-ucrt-x86_64.zip and unpacked toolchains/host-only/llvm-mingw-20261020-ucrt-x86_64/. All original license notices retained in the unpacked tree. LLVM LICENSE.TXT identifies Apache License 2.0 with LLVM Exceptions. The x86_64-w64-mingw32/share/mingw32/COPYING.MinGW-w64-runtime.txt states some static runtime components require redistributable copyright/license notices. This local proof does not distribute the compiler or compiled binary. If a host binary is distributed later, retain and audit corresponding runtime notices. Source-only Git checkpoint excludes the toolchain archive and binaries through existing ignore rules.

## Actual native W3 proof

New wrapper scripts/build-host.ps1 validates exact isolated project Git root and a full 40-character commit SHA, then archives only tracked synthetic input fixtures, translator, runtime/runner and independent oracle into a fresh ignored build-tools/host-*/snapshot. It checks snapshot path inventory, modes, CRC and limits, and never reads uncommitted working-source changes for execution. No nested Git repo. It invokes the generator and translator in that snapshot, compiles standalone C++17 with the pinned x86_64 target, verifies PE/COFF AMD64 machine via llvm-readobj, executes the compiled program, saves exact stdout bytes and stderr via Python subprocess, and requires the snapshot's independent oracle exit 0. Exit 0 from the native runner alone is not semantic proof. The script fails closed on a malformed snapshot, wrong target or any nonzero command.

Executed on the laptop against exact frozen W3 commit 87c83b721182045d78af1b6395c752734e341717. All command steps and wrapper exited 0. Native compilation produced 11 unused-variable warnings from the W3 generated functions' unused taken flag. Warnings retained in the build log. No native runtime exception/stderr.

| Artifact or evidence | Actual result |
|---|---|
| Git archive snapshot entries | 28 |
| Source archive SHA-256 | 9965BA530EDC1AC22CD6CE0B56680916DE2BDEBBD27AED9F826546317FBE2561 |
| Synthetic ELF generation | 17, translated 14 / explicit rejected 3 |
| Generated C++ SHA-256 | F34F44E2495EAE7052CA9CEE66362060AF1EB384BC7EDE290876F62DAEBF74DF |
| Windows target | x86_64-w64-windows-gnu |
| PE/COFF machine | IMAGE_FILE_MACHINE_AMD64 0x8664, PE32+ |
| Host executable | 1449472 bytes; SHA-256 1E89B948BF8E05DD2032A4BDD5E33C5C0EC4C84602CD17C1DEF7949A1EC00382 |
| Host process execution | exit 0, actual stdout 151512 bytes, stderr 0 bytes |
| Native report SHA-256 | 350B90ED2FEC86968C491BA37DA5E3E43B47B855D2B35B08505596182C0A4475 |
| Independent actual-state oracle | PASS: 17 actual fixture states matched independent expected outcomes; exit 0 |

Private evidence relative directory build-tools/host-20261229-173628-661-87c83b72/: build.log, source-snapshot.zip, snapshot/, native-pe-headers.txt, ps2kit-host.exe, native-report.json, native-stderr.txt, host-evidence.json. No raw game or phone data.

Compared exact generated C++ from the two W3 Android builds and this snapshot. Android generated file SHA-256 AF3E3AD1ACDD390582D9E44FBA1B98424C986C0F0D5B563EB0A076716598A9D4 for both, 23905 bytes; host generated file 23941 bytes. The byte hashes differ because of line endings; Python universal-newline content comparison verified both as exactly equal text (675 lines, zero textual difference). This is a content comparison, not a byte identity claim.

Rerun exact W3:

    pwsh -NoProfile -File scripts/build-host.ps1 -Revision 87c83b721182045d78af1b6395c752734e341717

For W4, first commit the reviewed source and then invoke the same script with that new full commit SHA. The wrapper deliberately rejects an uncommitted snapshot, so a later verified W4 host proof should be recorded in a separate checkpoint commit. W4 host run was not executed as part of A5. Host execution proves the authored synthetic subset on this Windows CPU only, not ARM64 execution, game compatibility, or FPS.

## Debug-only Android verification gate

W3 app install/launch succeeded in parent device testing, but retrieving its private result was blocked by "run-as: package not debuggable". The installed SDK 35.0.0 aapt2 link help explicitly describes --debug-mode as inserting android:debuggable=true in the application node (help exits 1). A minimal, local manifest-only probe using the frozen W3 authored AndroidManifest.xml and aapt2 link --debug-mode exited 0; actual badging returned "application-debuggable", and dump xmltree returned "android:debuggable(0x0101000f)=true". The probe has no guest or Java payload and is not an app-install result.

Targeted change to scripts/build-android.ps1 adds --debug-mode at aapt2 link only, for the existing local signed debug APK. It checks both "application-debuggable" in the actual final signed APK badging and the actual final binary AndroidManifest.xml XML tree true flag. It fails if either condition is missing, while keeping the source/release manifest unchanged. This is a test-only APK, not a release configuration. Signing, ABI/intact source checks and reproducibility process remain unchanged. No full W4 Android build or install by this agent. Wrapper syntax check and git diff --check passed. Parent owns actual W4 build and device execution.