# Current handoff

Continue in this Git root on main. Use a single agent, serial builds and
a short device run only while monitored battery temperature is at most
45 C and aggregate status is below CRITICAL. Keep sustained render stops
intact. No personal media, handset IDs, keys, vendor sources or generated
artifacts in Git. The latest completed wave is W14. See [W14](docs/W14_MAPPED_BOOT.md)
and [checkpoint](CHECKPOINT.md) for results and limits. To find the
evidence commit use git log -1 -- CHECKPOINT.md on main.


### W13 physical verification after reconnect

No subagents. Installed the same signed W13 build over the prior debug
package and confirmed its on-device APK SHA-256. Both the initial boot
and a fresh boot after stopping and relaunching this app produced the
host's exact 8919 bytes, including 16 steps, return 42 and restored stack.
All three partition receipts and both boot receipts had distinct run IDs.
The first driver run stopped on window focus loss after two partitions
(exit 1). The resumed driver rechecked them and completed the full
196-state oracle and 46 HLE assertions (exit 0). One PSS reading was
70604 KiB. Cold restart and private slot replay at X=11 passed (exit 0).
Battery samples across the commands ranged from 39.6 to 40.2 C
(113 readings). No retail media or sustained rendering tested.

## W14 execution history

W13 remote checkpoint 7608e73d5b14079b3ff10b5517b77ce9eed33e61.
Step 1 adds the synthetic-disc-v2 builder and separate RX sections,
constants and data. V1 remains independent. Generated builds stay under build-tools.

Step 2 adds native v2 validation, RX/RO read spans, RW relocation and
faults for holes or protected stores.

Step 3 wires noncontiguous PCs into static and indirect dispatch, adds
--boot-mapped, JNI and the Boot mapped ELF action in 0.14.0. The original
legacy access guard remains separate.

Step 4 adds A68, A69, and their independent expectations. Two successes
exercise entry in either RX range. Five precise faults exercise protection,
bounds, NX and the gap. Corpus now expects 203 states.

Step 5 generated 203 fixtures (155 translated, 48 rejected). Add direct
C++ atomic rejection tests and Python metadata and cross-gap checks.
The ignored W14 phone driver also checks the new standalone receipt.

Step 6 direct loader checks passed 126 v1 and 266 v2 cases. Five focused
Python tests passed. Initial ADB preflight found one authorized device,
battery 38.9 C and Android SEVERE. See
docs/W14_MAPPED_BOOT.md for the scope and the acceptance sequence.

Step 7 full Python regression exited 0 with 177 passes and 2 skips.

Step 8 pinned host a928c3d160316c60776bd50bdf32f4dcf6548a9f passed 221 Git blob checks and the full native oracle (exit 0).

Step 9 Android build exited 0. Local APK build-tools/android-20261229-203712-180/ps2kit-arm64-debug.apk has SHA-256 fe675fb1057347bed58e7f362f93bb9aa6d8505abf2ed530ccb8d9d157ad74ed.

Step 10 verified APK signature v3, ABI and installed digest. Both physical boot actions matched pinned host bytes on launch.

Step 11 full physical sweep exited 0. All 203 states and 46 HLE cases passed. One PSS reading was 69959 KiB.

Step 12 cold restart and final offline audit exited 0. Seven receipts
were unique. Both boot paths again matched the host. The demo slot
loaded at X=11 with exact saved bytes. Across 132 battery readings the
range was 39.0 to 39.6 C. Android reported LIGHT and SEVERE. No sustained
rendering. Local evidence is under build-tools/w14-local and
build-tools/host-20261229-203627-914-a928c3d1/device. Keep these ignored.

## Next work after W14

Preserve the W13 and W14 boot hashes. The next suggested experiment
is an authored caller and callee compiled in separate translation units
sharing one state, including a delay-slot fault and a bounded recursive
call. W14 still emits both spans inside a single function. No retail
boot, real save compatibility or gameplay FPS has been demonstrated.
