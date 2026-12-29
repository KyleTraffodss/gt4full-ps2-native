# W6 diagnostic pacing and thermal interruption

## Prior physical evidence (W5)

An authorized diagnostic ended early due to the Android SEVERE thermal threshold. It was not a completed 15-minute run. Exact device telemetry, report hash, times, and metrics remain private. No retail game was executed. The observed thermal state is not proof of causation or a hardware defect. W6 reduces app work and stops at the OS severe threshold; physical remediation and stable game FPS remain unverified.

## W6 implementation

- Render page offers a 30 FPS application diagnostic cap (default) or opt-in 60.
  It is a scheduling target and never changes the Android display refresh rate,
  brightness, power settings, wake locks or system performance settings.
- FramePacer uses monotonic elapsed nanoseconds, phased deadlines, a bounded
  early tolerance for vsync quantization and a delayed Choreographer callback.
  It drops early pulses and resets after badly missed slots rather than
  queuing all missed work. Actual timing is still subject to scheduling and
  display alignment; the cap is not a promise of a measured frame rate.
- Only accepted paced callbacks trigger invalidation and new Canvas geometry.
  The actual onDraw consumes a pending frame once; layout, duplicate or
  coalesced callbacks do not create synthetic draw counts. Unsolicited redraws
  blit the existing buffer instead. A profile's counters explicitly refer to
  accepted callbacks and diagnostic draw invocations. The existing callback,
  draw arrival, CPU draw work and latest-input series are retained.
- The GLES renderer receives the same 30/60 target using the coordinated
  setTargetFps API; GPU elapsed and presentation metrics remain separate.
- Android API 29+ PowerManager thermal listener is registered on resume and
  removed on pause/destroy. A synchronous current-status read precedes
  starting the diagnostics. SEVERE or worse interrupts an active profile
  with a thermal-specific reason and stops both Canvas and GLES loops.
- The thermal pause latch is retained across Activity recreation and
  app-private preference state. Cooling alone never restarts rendering. An
  explicit "Resume diagnostics after cooling" action is available only below
  SEVERE, after a fresh status read; unknown status cannot clear a hot latch.
  With an unavailable API and no existing latch, the UI explicitly reports
  unavailable monitoring and recommends low cap. A physical retest must use
  an independent safety observer regardless.
- Changing frame cap, resolution, render tab or foreground lifecycle interrupts
  an active profile rather than treating mixed conditions as acceptance.
- A verified saved profile still uses canvas-diagnostic-v1; it now also
  includes target_fps (30 or 60) and an explicit counter scope. Existing
  presentation_fps, gpu_timing_ms, touch_to_photon_ms and
  retail_game_performance fields remain null for the Canvas diagnostic.
  A thermal stop is interrupted, never timer_completed or a pass.

## Focused host verification

FramePacerThermalTest exercises deterministic 60/90/120 Hz clock sequences,
30 and 60 caps, early and duplicate callback rejection, missed-deadline
recovery, invalid caps, lifecycle reset, severe and critical latching,
unknown status after a hot stop, cool manual resume, preference-state
reconstruction, and no fabricated draw counts from accepted callbacks.
DiagnosticMetricsTest retains the earlier deterministic timing tests and
adds cap and thermal interruption metadata checks.

No phone action, APK installation, full Android build, system change or
retail game execution was performed by the W6 implementer.

## Later physical acceptance

After the handset cools and the user explicitly authorizes another run, the
integration owner must verify actual built APK identity. Use 30 cap, 480p,
foreground Canvas and independent monitored thermal status. If severe, stop
and retain the interrupted report; verify the resume control remains disabled
until cooler and does not automatically restart. Do not deliberately heat
hardware merely to trigger the guard. If a natural thermal trigger does not
occur, the on-device severe path remains unverified, regardless of pure-state
tests. Record the exact duration, target cap, real device metrics, GPU and
presentation limitations, and manual resume behavior. Stable 30 FPS of any
retail PS2 game is not yet measurable by this diagnostic.
