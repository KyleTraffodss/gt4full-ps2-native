# W4 A4 Android PSU adapter and scoped storage

## Scope and source

The Android storage engine now supports the same restricted flat EMS/PSU payload subset as the host W3 codec (`tools/psu_format.py`, `docs/W3_PSU.md`). It is an original Java implementation of the documented format layout; no third-party code bundled, no commercial save fetched or read, no game-specific payload semantics. Primary layout sources already checked in W3: public-domain mymc `ps2save.py` EMS functions and `ps2mc_dir.py` directory record structure at https://github.com/ps2dev/mymc ; 32-byte name field cross-check https://github.com/PCSX2/myMCpp/blob/master/docs/memcard.md . No new external runtime dependency.

- `AndroidPsuFormat.java`: 512-byte root/dot/dotdot and file records, root count includes dot records, unsigned little-endian lengths, file payload 1024-byte aligned and zero padded. Bounds: 8 MiB total payload, 1024 entries, derived container cap 9,961,984 bytes. Exact end-of-input, type/mode mask, 32-byte restricted ASCII filenames, case duplicates, reserved and extended areas, path escapes, malformed sizes/padding all validated. No filename-extension trust; no PSU container magic/checksum invented.
- Region gate: explicit TEST-00001 synthetic identifier or recognized BA + SCUS/SLUS name prefix and five digits; caller's expected ID must exactly match. BASCUS-97328GAMEDATA tested only as synthetic root-name association, not authenticated GT4 save. Unknown region or protected/hidden/unsupported mode flags fail closed.
- Payload conversion to folder-v1 stores exact bytes with SHA-256 per-entry manifest and existing immutable generation, backup and AtomicFile pointer machinery. PSU root suffix/comments/timestamps/attribute/cluster/file order metadata intentionally not preserved. Export requires caller-supplied root name matching slot ID; creates sorted records with deterministic normalized mode/timestamp (2020-01-01 JST). Exact payload roundtrip, not original archive identity unless source already normalized. Source never written.
- Scope exact `primary:gt4-native` User-selected SAF tree (not legacy GT4 native), `game/` and `savegame/` children. `AndroidSaveStore` verifies `com.android.externalstorage.documents` authority, persisted tree ID and direct savegame child document ID. No root permission, broad filesystem, Android/data, or new storage selection logic. A3 owns spinner/tree UI. Restricted PSU import requires direct persisted-tree file URI and explicit slot/expected ID; validated archive read twice before publishing a generation. Export uses UUID-suffixed new file, exact provider output path check, byte readback plus parse and per-file payload comparison; errors leave source/slot intact and report incomplete new output, never delete/truncate a pre-existing chosen source.

## A3 integration contract

```java
String importPsu(Uri sourceFile, String slot, String expectedId) throws Exception
String exportPsu(String slot, Uri savegameDir, String rootName) throws Exception
```

Input file is from the exact SAF savegame direct-child list. Root-name prompt for export must be explicit; TEST-00001 for the synthetic fixture, a verified PS2-save root name only when actually known. Do not infer a custom save is playable just because container parsing passes.

Existing `selfTest()` now runs the 19-case codec self-test and app-private isolated TEST-00001 transaction checks: convert/import two variants, backup/restore, normalized PSU re-export, malformed PSU rejection with current generation unchanged. Actual Android run remains NOT RUN until orchestrator runs it on authorized hardware. No real save is touched by self-test.

## Actual W4 evidence

1. Lightweight Java-only codec compiled by existing Windows JDK and invoked via a temporary package-local harness in ignored `build-tools/`. `AndroidPsuFormat.selfTest()` 19/19 PASS. Independent manually assembled numeric-layout input includes payload lengths 0, 1, 1023, 1024, 1025; positive normalized payload roundtrip, order determinism and association metadata; rejected wrong/unknown region, short header, protected flags, oversized count/unsigned length, bad dot, reserved and extended bytes, duplicate/case collision, nonzero padding, unsafe name, truncation, trailing bytes, wrong export root. Actual output "Codec independent fixture cases PASS=19; Python-generated PSU parsed and Java re-exported 5 payloads."
2. Cross-language test: Python W3 `encode` built TEST-00001 with five files named F0.BIN..F4.BIN and payload lengths 0,1,1023,1024,1025; byte `(j*37+i*11)&255` for file i at offset j. Java parsed and re-encoded with same root/ID; Python W3 parser independently verified the exact payloads and byte identity of normalized archive. Both actual files 9,216 bytes SHA-256 `92a0fae9fdffc5cf315ab23459ffc048b5af33b579becf64693be556d00eed3f`, exit 0. These are synthetic, normalized archives, not proof of general original PSU archive equivalence.
3. Targeted `javac -encoding UTF-8 -source 8 -target 8 -classpath <SDK>/platforms/android-35/android.jar -d <ignored-test-dir> AndroidPsuFormat.java AndroidSaveStore.java` exit 0; 10 classes generated with 4 Java-8/bootstrap/obsolete warnings. This proves Java source compilation only, not production APK build or Android execution. No ADB access, no full build or Git operation by A4. Temporary fixtures/harness/classes retained under ignored build-tools, no private user data.

## Remaining proof gates

- Android app integration/build, actual exact gt4-native user-selected tree and persisted permissions, actual SAF provider read/write/export verification, and on-device self-test must be run separately. Suggested dedicated fixture slot procedure: select gt4-native tree, verify game/savegame, create synthetic TEST-00001 slot, export explicit TEST-00001 root to new PSU, refresh savegame list, import PSU to a different slot with TEST-00001, inspect hashes/backup/restore, and check source artifact unchanged. Keep device IDs, SAF URIs and local save evidence private.
- Restricted PSU payload support is not arbitrary PS2 memory card support; raw card/ECC/FAT, PSV/MAX/CBS, unsupported metadata, genuine GT4 file and in-game completion remain unverified. No claim of GT4 gameplay or 100% completion. No user save or game assets distributed.
