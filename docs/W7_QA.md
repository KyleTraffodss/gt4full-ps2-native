# W7 A6 — Thermal fail-closed QA and bounded evidence

## Current physical status

The previous 0.5.0 Canvas profile ended early at approximately 122 seconds
when Android reported SEVERE. It was cancelled, not a completed 15-minute
test and not a game FPS result. User deferred the next physical test and
requested coding only. W7 A6 therefore performed **no ADB, phone, ISO,
installation, launch, profile or device-settings action**. Current cooldown,
physical W6 pacing/timer behavior, and retail performance remain UNVERIFIED.

## Host harness changes and offline evidence

`scripts/device-qa.py` now requires independent aggregate Android thermal
status of NONE (0) or LIGHT (1) before starting authorized live operations,
immediately before install/launch, before announcing manual start, during
each bounded poll, and after report arrival. MODERATE (2) or higher, absent,
ambiguous, malformed or overridden thermal status, and a failed status command
block new work. An in-run thermal veto ends the host wait and explicitly
requires the operator to stop the app workload. It does not prove that the
app stopped, and does not force-stop, change any Android setting, override
thermal status or reset the app's thermal latch. The report retains the
numeric status/name, phase, sanitized reason, and prior bounded wait samples;
the explicit app-stop flag is false unless separately established outside
the host veto. A fresh report already read can be retained privately before
postflight verification, without asserting successful identity or acceptance.

The independent host threshold is intentionally more conservative than the
app's SEVERE latch. Never heat the phone to exercise that latch. App thermal
interruption and host intervention are different evidence. The validator
preserves the app terminal reason and extracts an exact matching
`Thermal guard: Android status SEVERE (3)` (or 4–6) only for an interrupted
outcome; malformed/inconsistent reasons fail. Paced Canvas v0.6+ profiles
require caller `--target-fps 30` or `60`, an exact matching integer report
cap, exact paced-counter scope, and terminal reason. Legacy reports may
omit a cap only when no expected cap is supplied. Neither a cap, callback
interval, completed diagnostic timer nor a synthetic fixture oracle proves
retail FPS or presentation FPS.

Fixture/report transport uses a 2 MiB (2,097,152-byte) maximum matching
Android W7 fixture report output. Scoped pre-read stat rejects a larger
report; scoped `run-as ... head -c 2097153` bounds actual device output itself
even if a writer races the stat. Exact byte length, strict JSON, post-read
stat and freshness checks remain mandatory. A missing/unsupported Android
`head` command fails closed. The 4 MiB general command-output ceiling stays
in place. HLE reports are separate from the native fixture oracle; no
fixture/HLE/retail inference shares report identity.

Focused read-only-host mock test command:

    python -B -m unittest discover -s tests -p test_device_qa.py -v

PASS 17/17, 0.027 s, exit 0. Tests use synthetic inputs and mock devices only:
exact aggregate thermal lines and overrides, unknown/elevated install and
launch ordering, standalone thermal preflight restrictions, mid-wait veto
before receiving fresh data, explicit cap and interruption semantics, stat/
bounded read growth races and oversize rejection. No physical result is
claimed from these tests.

## Future brief physical test (NOT AUTHORIZED NOW)

Only after a new explicit user confirmation that the handset is available
and cooled, and an integration-owner go-ahead, perform a **brief** W6 check,
not the old 15-minute workload. Pin the actual build under test. A previously
built W6 0.6.0 artifact (not the future W7 build) was read back offline in W7:

- File: `build-tools/android-20261229-183100-978/ps2kit-arm64-debug.apk`
- APK 6,132,187 bytes, SHA-256
  `edca8e1374f7df03ab2336d0019d3413a2ce8c17c15e96bfa0b42191f826c45f`.
- ZIP member `lib/arm64-v8a/libps2kit.so`, 5,958,952 bytes, SHA-256
  `4145f713ba4af9851fe5b0ba96a80c8995a92e82b0949fd1e12898e8fe437ffd`.
- Exact source revision must be pinned by integration owner; artifact
  SHA/readback is not itself proof of source provenance or physical execution.

1. **Before install**, use only the standalone read-only preflight, once
   for the exact currently authorized device:

       python -B scripts/device-qa.py --mode thermal-preflight --allow-device --adb $adb --expected-serial $serial

   Exit 0/THERMAL_PREFLIGHT_CLEAR means only a fresh valid status NONE or
   LIGHT. Exit 2/THERMAL_PREFLIGHT_BLOCKED or unknown/error: no install,
   launch, read of ISO or renderer test; return the phone to the user.
   Do not query or retain raw thermal sensor data, device serial or private
   user data in committed files. Do not retry elevated/unknown status
   without a new cooldown confirmation. No ADB before user authorization.
2. Run offline APK verification using the pinned SHA and official SDK tools.
   If a W6 APK installation is specifically requested, use the existing
   `Device.install` scoped path (it gates thermals again), then independently
   verify the installed monolithic APK SHA, arm64-v8a and package. Use the
   scoped project launch only after another thermal gate. Do not clear app
   storage, change OS settings or install any other package.
3. Select Java Canvas, 480p logical buffer, **30 FPS cap** and keep Render
   visible for at most 10 seconds of workload. Do **not** press Start 15 min.
   Independently check thermal before the mode, about halfway through and
   immediately after (standalone preflight); stop the workload immediately
   on MODERATE+, unavailable status, user request, perceptible heat or
   unexpected behavior. Return to a non-Render page. Capture only app UI:
   visible logical resolution, cap label and paced callback arrival
   average/max/count. These are not displayed-frame or game FPS.
4. Only if still cool and separately permitted by test owner, select GLES
   diagnostic at the same 480p and 30 cap for at most 10 seconds, following
   the same independent checks. Record successful frame count, actual FBO,
   CPU draw-arrival/submission metrics, and precise GPU query status; if
   valid samples appear record EXT elapsed median/p95/p99 and sample count,
   or retain exact NOT_MEASURED reason. Extension advertisement alone does
   not establish a working timer. EGL/swap/display presentation and game
   FPS remain NOT_MEASURED. Do not deliberately provoke thermal elevation.
5. Leave Render, return to non-workload state, confirm independent thermal
   status if still authorized, and release the device; state what was
   observed vs what remained unverified. If host thermal check aborts,
   stop Workload without polling more. Do not automatically resume from a
   thermal latch; only manual app resume after cooling and fresh permission.
   A 15-minute profile or 1080p/60 cap test is a separate authorization,
   not part of this plan.

For a separately approved long diagnostic (currently deferred), the normal
profile CLI must include `--target-fps 30` for W6+. W5 strict identity/freshness
rules remain; attempt only while a responsible operator can immediately
leave Render if independently warned. Host thermal return 3 means stopped
waiting, not completion or confirmed app termination; return 2 is blocked/
failed preflight. App interrupted/cancelled remains return 3.

## Future primary-limited ISO metadata (not run)

When the owner authorizes read-only device access after cooldown, use the
already authorized exact single ISO under `/storage/emulated/0/gt4-native/game/`,
with another read-only preflight. Use `tools/inspect_phone_iso.py` only with
the exact authorized file path, explicit primary-metadata-only mode and
existing authorized device selector. No search of other files, complete
image transfer/extraction, new whole-image hash, content upload, path or
device ID in public repository. Keep results local/private and report only
the structural verdict. W6 primary/UDF anchor detection is bounded and does
not prove UDF filesystem support, boot, retail game data compatibility,
custom save completion or performance. Abort immediately if device thermal
status becomes elevated/unknown; no extraction or new ISO work now.

**Result:** Offline host QA PASS; actual device/ISO adapter/GPU timer/render
performance and stable 1080p/30 gameplay remain UNVERIFIED. Effort header
not exposed.
