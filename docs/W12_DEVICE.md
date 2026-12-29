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

## Physical results for 0.12.0

Replacement install preserved app data. An existing report was visible at
startup and excluded. On the CPU page the Draw, Left, Save, Right and Load
actions gave X values 12, 11, 11, 12 and 11. The device reported RGBA hashes
matching host frame 12 (6c073deb7aec006d9c8bb512404609a288839a54771ca12fdc9f812cdaf7f34a)
and frame 11 (e59f03b0a4a25f0b121786b4b1e90e851c3d5c0acbe98a7dda35dfc98225b031).
Readback matched the independently constructed 70-byte slot exactly.
Force-stopping only the test package and relaunching it reproduced frame
11 and the same slot on explicit Load, exit 0.

The initial UI driver stopped with exit 1 after partition 0 because the
Saves tab was visible. No external save action ran. A second attempt
stopped with exit 1 on the spinner popup. After confirming the focused
popup belonged to this app, the driver rechecked the first partition bytes,
completed both remaining partitions and verified HLE, exit 0.
All 96 + 96 + 3 states matched host bytes and the independent oracle.
HLE JSON SHA-256 ceb8e7793383f4a3d428abe833ad0e0a5bb6de58e2c431445010753a50591af6.
The 46 case IDs, expectations, observations and pass flags matched the
independent Java case list. One post-partition sample measured 75693 KiB
PSS. This is neither a peak nor a sustained memory benchmark.

147 battery samples across W12 installation and test commands ranged from
39.8 to 40.4 C. Aggregate thermal statuses sampled were LIGHT and SEVERE.
The readings are discrete and do not cover gaps between commands.
No render benchmark, system setting changes or personal game input.
