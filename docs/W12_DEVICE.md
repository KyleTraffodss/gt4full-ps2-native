# W12 bounded device QA

Use only the verified local debug package on a user-authorized device.
The W12 single-test path reads the sticky Android ACTION_BATTERY_CHANGED
broadcast immediately before a foreground user action. The
[temperature field](https://developer.android.com/reference/android/os/BatteryManager#EXTRA_TEMPERATURE)
uses [tenths of a degree Celsius](https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/main/health/aidl/android/hardware/health/HealthInfo.aidl).
The user-selected ceiling is 450, inclusive. Nonpositive, missing or
unreadable battery data blocks execution. The aggregate Android status
must be known and no higher than SEVERE. The 45 C limit is an operating
constraint for this test, without implying a device safety rating.

This exception is limited to a single bounded fixture partition, the HLE
self-test, or one software frame including the private demo Save and Load
actions. Each request uses the serial worker. A test already executing can
finish between samples. The application does not override Android thermal
controls, reset the renderer latch or change power settings.
[Android SEVERE](https://developer.android.com/reference/android/os/PowerManager#THERMAL_STATUS_SEVERE)
indicates significant throttling. Rendering remains paused until cooling
and explicit resume. Do not infer sustained performance from this procedure.

The separate local operator harness checks battery and Android thermal
status during installation and tests. Stop on a reading above 45 C,
critical status, unknown or overridden readings, or loss of monitoring.
The original scripts/device-qa.py sustained diagnostic policy remains
unchanged. For short fixture validation, use fresh private receipts
as in W11. Check the installed package digest, identity and focus before
UI interaction. Verify all partition hashes and states against the pinned
host build. Compare the frame digest at two positions, save a synthetic
demo position, move and load to compare the restored output. Only the
demo slot is written by that save test. Keep device logs and reports
outside Git.
