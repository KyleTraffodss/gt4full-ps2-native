# W5 A4 - one-action external synthetic SAF save QA

## Contract and scope

`AndroidSaveStore.externalSyntheticRoundtrip(Uri savegameDir) throws IOException` is the single background-worker action agreed with A3. It is an explicitly labeled test using the toolkit-authored **TEST-00001** fixture, never a retail save/game. It does not invoke the normal `fixture` slot and does not open any pre-existing user save. It validates the direct exact `primary:gt4-native/savegame` URI, the persisted read+write grant on `primary:gt4-native`, and the provider directory identity before doing any write. It checks only direct-child name/ID metadata (max 10,000 children, no unrelated payload reads) for collision with the randomly named synthetic output, again immediately before export. The normal game directory is never used. No root, direct shared filesystem or Android/data access.

Every invocation creates an exclusive new app-private run under `files/save-saf-selftest-v1/<32-hex-runId>/` with fresh distinct source and target slots `src-<16-hex>` and `dst-<16-hex>`. Both must be empty; this is a separate store root, not the user's normal save store. Maximum 32 retained runs; the limit fails closed and does not delete or overwrite old evidence. The authored fixture is bounded (DATA.BIN 5 bytes, META.DAT 21 bytes, two files) and the existing store/PSU bounds continue to apply. All local source/pointer/archive comparisons are within the single synthetic run.

The external file is a single new `PS2Kit-SELFTEST-<32-hex-runId>.psu` in the authorized savegame directory. Creation is guarded by UUID and preflight plus the provider's create-new semantics and exact returned document ID. Ordinary `exportPsu` now delegates to the same private `exportPsuArtifact` implementation used by this test instead of duplicating the provider write logic; public signature and return wording remain. Both paths verify actual output byte readback and parsed payload. No existing output is intentionally overwritten. No external deletion or cleanup (including on failure); user may inspect the retained synthetic artifact.

## Real test sequence

1. Validate scope, persisted permission, directory and prospective fresh export name.
2. Create source synthetic variant 65 in the new isolated store; match literal expected payload, read source pointer bytes and manifest.
3. Invoke production PSU export through the actual SAF provider; read the new file independently. The separate pure-Java `ExternalSaveFixtureEvidence` has no production codec calls: for this exact authored fixture it checks 4,608-byte archive size, hand-calculated root/dot/dotdot and two file record offsets, normalized record modes/count/name fields, raw payload slices against hard-coded 5-byte and 21-byte expected values, and payload padding. The production codec separately verifies parse and full payload. Capture file SHA256.
4. Use the real `importPsu` path on the same document URI, with explicit expected TEST-00001, into fresh distinct target slot. Its actual current generation and exact payload must match.
5. Use the store's explicit backup API for the imported slot and read the saved backup pointer back to verify it refers to the imported generation.
6. Publish a changed valid toolkit-authored variant 66 (both DATA.BIN and META.DAT differ), verify its distinct generation and expected bytes.
7. Use the store's restore API with the explicit backup; verify exact original imported pointer and payload returned.
8. Independently re-read source pointer, manifest, payload and original external archive bytes; require exact unchanged values and SHA256. Reapply the fixed-layout oracle.
9. Write and verify an app-private `result.txt` receipt in this run root, then return completed multiline PASS (only if every step and receipt readback succeeded).

Any exception returns to UI as IOException with the actual failed step/error message and already verified PASS lines, with remaining checks NOT RUN or not verified. No overall PASS is displayed before all steps and receipt readback. If export was attempted, the error identifies its potentially retained synthetic name. Partial run/unique output can remain for inspection; do not interpret an incomplete artifact or current state as success. No source/payload non-mutation claim if verification was not reached. In-game compatibility and real/100% save status remain NOT RUN regardless of this test.

## Actual local W5 verification

- `tests/ExternalSyntheticPsuEvidenceTest.java`, JDK-only: verifies normalized variant 65 and 66 archives produced by the existing production codec against the fixed-layout independent oracle; wrong variant, length, root name, mode, count, file name, payload, padding and invalid variant mutations reject. Actual command output: `PASS ExternalSyntheticPsuEvidence: 2 positive normalized synthetic exports + 11 independent rejections`, exit 0.
- Targeted SDK35 Java compilation of `AndroidPsuFormat.java`, `ExternalSaveFixtureEvidence.java`, `AndroidSaveStore.java` with Java 8 source/target: **PASS**, 12 classes, four Java-8/bootstrap warnings, exit 0. No Android APK build or actual device operation by A4.
- Initial invocation exposed Windows PowerShell read-only variable Host and trailing literal backslash-n in two newly created Java files; fixed script identifier and file terminators, then reran the above checks successfully.

Reproduce lightweight tests from project root:

```powershell
$run=Join-Path 'build-tools' ('external-qa-test-'+[Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $run | Out-Null
$pkg='android/app/src/main/java/org/dot/ps2kit/'
javac -encoding UTF-8 -d $run "${pkg}AndroidPsuFormat.java" "${pkg}ExternalSaveFixtureEvidence.java" tests/ExternalSyntheticPsuEvidenceTest.java
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
java -cp $run org.dot.ps2kit.ExternalSyntheticPsuEvidenceTest
```

## Actual external provider acceptance - pending W5 APK

W4 already established physical SAF export readback, internal transaction test and actual persisted grant, but did not establish distinct external reimport. This W5 button is the concrete missing gate, not a passed test merely because code compiles. Parent builds the APK, verifies exact current revision and debug-scoped access, uses authorized handset and selects `gt4-native`, then invokes only the labeled synthetic roundtrip action. Verify UI receipt and independently read the app-private run's `result.txt` if permitted. Verify the exact named external artifact only, match independent desktop PSU parser to DATA.BIN and META.DAT, hash archive before/after, and ensure original source and restored imported target pointer/payload match. External provider execution, backup/restore in this action, and device receipt are **NOT RUN** until observed. No real GT4 save/ISO supplied; actual format/region compatibility, raw cards, wider PSU metadata and gameplay remain unverified.
