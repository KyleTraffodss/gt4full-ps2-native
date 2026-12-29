# W5 A3 — UI / lifecycle and report presentation

## Evidence and scope

The user reported a short blank interval after returning from Android's folder
chooser; W4 also printed the full native JSON (approximately 383 KB) inline.
The W4 source at `7b07c34` already dispatched folder listing to a worker.
It lacked a persistent busy indicator and kept a Canvas frame loop alive when
the render view was not the currently used tool. Large report rendering and
chooser lifecycle transitions are plausible contributors; a physical-device
retest is required before claiming the blank has been fixed or its cause proven.

## Changes

- Stable dark window and content shell; persistent header/status/progress and
  four sections: CPU, Storage, Saves, Render. No full layout replacement after
  returning from the chooser. Native library loading, previous report reading,
  persisted grant acquisition, exact folder validation/listing and successful
  preference commit run on a serial worker. User can see the loading state;
  operations cannot overlap, and callbacks that arrive after destruction are
  discarded. Selected section/resolution/renderer/picker flow are saved through
  Activity instance state.
- Exact internal shared-storage root remains `gt4-native` with `game` and
  `savegame` children. The system picker asks for persisted read/write grant to
  that root only. Game selection stays metadata-only and opens just one byte
  read-only; no ISO execution, copying or compatibility claim. The list refreshes
  after successful external save operations and the save receipt stays visible.
- CPU runs display bounded native-reported fixture counts and exact report
  byte size/SHA-256 rather than a giant JSON TextView. The app still stores
  the complete original UTF-8 result in `files/fixture-results.json` via
  AtomicFile with byte-count/hash readback. Previous saved reports are explicitly
  not new runs. The optional export button writes only the raw synthetic report
  to a newly created UUID-named JSON within the granted savegame folder; checks
  provider identity, exact name and readback. It never overwrites an existing
  named file. If the provider rejects or renames the new document, no payload
  is written; a partial newly created file may remain on an I/O failure.
- Both internal synthetic save self-test and new external SAF synthetic
  roundtrip have one-touch labeled controls. External receipt distinguishes
  each check, runs the A4 isolated workflow, and requires a granted exact
  savegame child tree. No real save is implied.
- Canvas and GLES diagnostics are separate Render modes; GLES lazily created
  and lifecycle-gated. Canvas callbacks stop when its page/mode loses focus or
  Activity pauses. Only one diagnostic mode is active; neither is retail
  gameplay or a PS2 GS. Profile remains Canvas-only, requires visibility, and
  writes the existing app-private report with explicit interruption if visibility,
  mode, resolution or foreground conditions change.
- Preserved log event formats `FIXTURE_REPORT_SAVED bytes=... sha256=...` and
  `PROFILE_REPORT_SAVED bytes=... sha256=...`; added run-specific UUID begin/end
  markers (`FIXTURE_RUN_BEGIN/END`, `PROFILE_RUN_BEGIN/END`) without changing raw
  oracle payload. End status denotes report save state or interruption, not game
  compatibility or independent correctness.

Manifest version 5 / 0.5.0. No new storage permission, external upload, game
content, emulator, or retail-playability claim.

## Executed evidence

On development host, pure Java unit test:
`javac -encoding UTF-8 -d <isolated test directory> android/app/src/main/java/org/dot/ps2kit/FixtureReportSummary.java tests/FixtureReportSummaryTest.java`
exit 0, then
`java -cp <isolated test directory> org.dot.ps2kit.FixtureReportSummaryTest`
exit 0. Output:
`FixtureReportSummaryTest PASS (counts, duplicates, statuses, bounds, independent oracle distinction)`.
Fixture count sample 43 (14 reported OK, 22 runtime faults, 7 translation
rejections) is a synthetic unit-test scenario, not this wave's actual native run.
No APK build, installation, physical test or observed return transition was
performed by A3; parent performs integration and device verification.

## Physical integration checklist

- Use the Storage section, choose exact gt4-native, allow, verify the shell
  remains visible or measure any transition blank; confirm status advances
  to FOLDER READY and both child listings appear. Cancel and invalid selection
  produce explicit status, no unrelated tree access. Relaunch app and check
  persisted grant. Inspect an existing game file read-only; its existence and
  readable byte are not game execution.
- Run CPU fixtures, verify bounded displayed counts, actual app-owned JSON
  and matching save log; run independent expected-state comparison. Compare
  optional exported bytes if explicitly selected, not merely its filename.
- Run external synthetic save control; inspect receipt and verify external
  readback/fixture using A4 evidence procedure. Do not touch a user save.
- Switch Canvas/GLES and sections, background and resume, verify diagnostic
  labels and actual device behavior; profile interrupted during mode/focus
  change must not be accepted as a completed 15-minute run. Actual GPU/CPU
  timing and renderer identity must come from device evidence.
