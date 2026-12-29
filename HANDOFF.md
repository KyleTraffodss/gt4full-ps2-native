# Current handoff

Continue in this Git root on main. Use a single agent, serial builds and
a short device run only while monitored battery temperature is at most
45 C and aggregate status is below CRITICAL. Keep sustained render stops
intact. No personal media, handset IDs, keys, vendor sources or generated
artifacts in Git. See CHECKPOINT.md and docs/W13_BOOT.md for provenance.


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

## W14 in progress

W13 remote checkpoint 7608e73d5b14079b3ff10b5517b77ce9eed33e61.
W14 step 1 adds the synthetic-disc-v2 builder and separate RX sections,
constants and data. V1 remains independent. Next wire the C++ loader,
AOT, UI and oracle. Generated builds stay under build-tools.

Step 2 adds native v2 validation, RX/RO read spans, RW relocation and
faults for holes or protected stores. Next connect AOT and exercise the loader.

Step 3 wires noncontiguous PCs into static and indirect dispatch, adds
--boot-mapped, JNI and the Boot mapped ELF action in 0.14.0. The original
legacy access guard remains separate. Next add fixture oracles and run tests.

Step 4 adds A68, A69, and their independent expectations. Two successes
exercise entry in either RX range. Five precise faults exercise protection,
bounds, NX and the gap. Corpus now expects 203 states. Verification pending.

Step 5 generated 203 fixtures (155 translated, 48 rejected). Add direct
C++ atomic rejection tests and Python metadata and cross-gap checks.
The ignored W14 phone driver also checks the new standalone receipt.

Step 6 direct loader checks passed 126 v1 and 266 v2 cases. Five focused
Python tests passed. Initial ADB preflight found one authorized device,
battery 38.9 C and Android SEVERE. Recheck before brief tests. See
docs/W14_MAPPED_BOOT.md for the scope and the acceptance sequence.

Step 7 full Python regression exited 0 with 177 passes and 2 skips. Next validate pinned host and Android builds.
