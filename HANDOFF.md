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

## Next checkpoint

W13 physical gate passed. W14 can now expand the AOT boot path to
noncontiguous ELF load segments and enforce segment permissions.
Keep the W13 report as a regression anchor. Never commit device reports.
