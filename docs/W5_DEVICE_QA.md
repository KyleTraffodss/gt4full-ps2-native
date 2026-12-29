# Wave 5: guarded device QA harness

## Scope and evidence gate

scripts/device-qa.py is a host-side QA utility for this project's debug package
org.dot.ps2kit. It is not a game launcher, emulator, save editor, or benchmark
of retail gameplay. The user must authorize the current physical device session
before using live mode. The Wave 5 implementer did not touch the actual phone.

The earlier Wave 4 physical ARM64 fixture oracle passed 43/43; that demonstrates
only those synthetic native AOT fixtures, not a GT4 port. Wave 4 SAF persistence
and export of the synthetic PSU were verified; external custom save import and
restoration remain separate gates. The user reported a transient blank screen
after the SAF folder picker; UI recovery requires a physical retest.

Root's bounded read-only physical ISO inspection established primary ISO9660
metadata (volume GRANTURISMO4, BOOT2 USA SCUS-97328 and little-endian ELF32 MIPS
header/PT_LOAD metadata). Primary title metadata: PASS. The declared primary
volume is smaller than the containing image and an additional UDF signature
was observed. Full hybrid layout compatibility: BLOCKED in the existing W3
parser. The full input hash was calculated on the physical device and kept
private. No whole-image transfer or extraction of game body, assets, music,
private saves or identifying device information is included here. Native
retail recompile, launch, gameplay, completion percentage and FPS are NOT TESTED.

## Build identity and offline verification

Run from the project root, using a caller-provided SHA-256 of the exact local
build artifact and full source Git SHA associated with the build. Example
PowerShell command, with argument variables resolved by the integration owner:

    python -B scripts/device-qa.py --mode verify-apk --apk $apk --sha256 $sha256 --aapt2 $aapt2 --apksigner-jar $apksignerJar --java $java

The SDK build-tools 35.0.0 paths can be derived from ANDROID_SDK_ROOT or
ANDROID_HOME; pass absolute tool paths when necessary. The local APK must be
under the project's build-tools directory. The script checks exact hash,
org.dot.ps2kit manifest package, arm64-v8a native ABI, debug marker, native
library structural checks and APK signature verification. Exit 0 denotes
PASS_OFFLINE_STRUCTURE_ONLY, never a live device result.

## Physical fixture procedure

Only after the user has agreed that the phone is available and the current
APK build has been checked, run:

    python -B scripts/device-qa.py --mode fixture --allow-device --apk $apk --sha256 $sha256 --revision $revision --adb $adb --install --launch --aapt2 $aapt2 --apksigner-jar $apksignerJar --java $java

Use --install only if an APK update is desired and --launch only if starting the
project activity is desired. Neither is implicit. Otherwise omit both options
and use the already-running project app, whose installed base APK digest must
match the same caller-provided APK byte-for-byte. If the platform denies reading
that digest, the exact-identity gate is blocked instead of bypassed.

Exactly one authorized ADB device is required; unauthorized, absent, multiple
or ambiguous devices fail. An optional --expected-serial adds a local constraint
but is never recorded. The device ABI must be ARM64. All report operations must
succeed under the package-specific run-as identity. A command returning exit 0
with a shell denial, empty/malformed result or false success message is rejected.

Wait for BASELINE_READY before manually tapping Run native fixtures in the app.
The baseline is fingerprinted first; stale report bytes with unchanged file
identity and metadata are not evidence. A new report is read via adb exec-out
run-as cat, bracketed by file stat checks. Its exact bytes and SHA-256 are
saved privately. The independent fixture oracle runs against the exact caller
revision, rejecting changed fixture/oracle inputs. Any optional run-start log
marker is only supplemental evidence scoped to the app PID, not a substitute
for a fresh report and oracle. Default host wait is 240s.

## Physical 15-minute diagnostic procedure

    python -B scripts/device-qa.py --mode profile --allow-device --apk $apk --sha256 $sha256 --revision $revision --adb $adb --aapt2 $aapt2 --apksigner-jar $apksignerJar --java $java

Wait for BASELINE_READY with the same exact installed APK, then manually
start the Canvas 15-minute profile. The host wait cap is 1080s, with bounded
per-command timeouts; a final command sequence can add limited overhead.
The script does not force screen brightness, wake locks, device settings,
game state, UI taps, termination or release of USB. A person can stop the app's
profile via its controls or interrupt the host wait without modifying the app.
A missing start marker is not inferred to mean a profile started.

The completed app-owned report must identify its Canvas diagnostic, target
900,000ms and terminal status (timer_completed, interrupted, cancelled). Host
samples collect only package-specific PSS in KiB, package-scoped rolling
gfxinfo frame-duration rows and numeric device thermal status read-only at a
bounded interval. Unavailable values are null. Frame duration includes only
completed rows with valid end/start, independently summarized in milliseconds;
it is not a display presentation interval, game FPS, GPU execution timer or
complete 15-minute trace. The rolling snapshots may overlap and are not merged
as a contiguous FPS series. Median FPS equivalent is the reciprocal of the
median duration, and 1%-tail FPS equivalent is the reciprocal of the slowest
1% duration mean. Neither measure is reported as actual presented FPS.
Native/GPU diagnostic status is a separate Render-tab observation: GL version,
render device, offscreen FBO, CPU submission/arrival and timer-query availability
are not GPU throughput, physical frame presentation or retail benchmarks.

Exit 0: valid fixture oracle PASS, or diagnostic timer completed; exit 3:
interrupted/cancelled profile or host Ctrl-C; exit 2: blocked/failed identity,
privacy, report freshness/validation, timeout or oracle gate. Retain raw app
reports and JSON results in a new ignored private/device-qa directory only.
Never commit raw phone reports, device serials, private paths, full ISO
hash, game data or saves. No unfiltered/global logcat, screen recording, personal
data access or device settings operations are used by this harness. UI visual
inspection is coordinated separately.

## Verification performed in Wave 5

    python -B -m unittest discover -s tests -p test_device_qa.py -v

13/13 focused synthetic/mock tests passed, exit 0, 0.007 s. Coverage includes
device ambiguity and denial, stale report rejection, raw report size/stat
gates, malformed/duplicate JSON, profile status validation, evidence path
guards and duration definitions. Example synthetic frame-duration inputs
10/20/30 ms yield 20 ms median (50 reciprocal Hz), 30 ms slow-tail duration
(33.33 reciprocal Hz) and p95/p99 30 ms. These are test data, not physical
performance evidence. Actual phone execution and 15-minute sample collection
remain NOT RUN for this Wave 5 implementation; the integration owner must
test the precise built APK on authorized hardware.
